"""Record explicitly selected source edits; never repin models or original history."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path

import assemble


def record(platform, selected, version, reason):
    root = assemble.ROOT
    map_path = root / 'packaging' / platform / 'source-map.json'
    original_bytes = map_path.read_bytes()
    mapping = json.loads(original_bytes)
    history = root / ('docs/history/refactoring/ui-final.json' if platform == 'windows'
                      else 'docs/history/linux/source-manifest.json')
    pin = 'original_manifest_sha256' if platform == 'windows' else 'repository_manifest_sha256'
    if hashlib.sha256(history.read_bytes()).hexdigest() != mapping[pin]:
        raise ValueError('Original historical manifest differs; do not repin it')
    baseline = json.loads(history.read_bytes())['files']
    if platform == 'windows':
        # The Windows ui-final manifest covers source only. Its model pins are
        # shared with the independently preserved Linux asset manifest.
        asset_history = root / 'docs/history/linux/source-manifest.json'
        linux_map = json.loads((root / 'packaging/linux/source-map.json').read_bytes())
        if hashlib.sha256(asset_history.read_bytes()).hexdigest() != linux_map['repository_manifest_sha256']:
            raise ValueError('Public asset manifest differs')
        asset_baseline = json.loads(asset_history.read_bytes())['files']
        baseline = baseline | {name: asset_baseline[name] for name in mapping.get('external_files', {})}
    if mapping['schema'] == 'garim-source-layout-v2':
        asset_baseline = baseline
        baseline = assemble.layout_baseline(mapping) | {name: asset_baseline[name] for name in mapping.get('external_files', {})}
    else:
        expected_names = set(mapping['files']) | set(mapping.get('external_files', {}))
        if set(baseline) != expected_names:
            raise ValueError('Source map membership differs from the original manifest')
    if not version.strip() or not reason.strip():
        raise ValueError('A source version and reason are required')
    selected = set(selected)
    known = {item['repository_path'] for item in mapping['files'].values()}
    if not selected or not selected <= known or any(not p.startswith(f'src/{platform}/') for p in selected):
        raise ValueError('Select existing src/<platform>/ files only; assets and model/config pins are not editable here')
    for name, item in mapping.get('external_files', {}).items():
        if item != baseline[name]:
            raise ValueError('External model/font pin differs: ' + name)
    changes = mapping.setdefault('post_import_changes', {})
    if set(changes) - set(mapping['files']):
        raise ValueError('Unknown post-import change entry')
    new_records = []
    for name, item in mapping['files'].items():
        expected = baseline[name]
        previous_change = changes.get(name)
        if previous_change:
            if previous_change['before'] != expected or previous_change['before'] == previous_change['after']:
                raise ValueError('Historical change does not match the original: ' + name)
            expected = previous_change['after']
        current = {key: item[key] for key in ('bytes', 'sha256')}
        if current != expected:
            raise ValueError('Current source map disagrees with change history: ' + name)
        path = root / assemble.relative(item['repository_path'])
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Source escapes repository')
        data = path.read_bytes()
        actual = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        if actual == current:
            continue
        if item['repository_path'] not in selected:
            raise ValueError('Unselected file also changed: ' + item['repository_path'])
        if actual == baseline[name]:
            raise ValueError('Restoring an original version requires reviewing its previous change record separately')
        trail = copy.deepcopy(previous_change.get('history', [])) if previous_change else []
        if previous_change and not trail:
            trail.append({key: previous_change[key] for key in ('before', 'after', 'reason')})
        trail.append({'before': current, 'after': actual, 'reason': reason})
        changes[name] = {'before': baseline[name], 'after': actual, 'reason': reason, 'history': trail}
        item.update(actual)
        new_records.append(item['repository_path'])
    if set(new_records) != selected:
        raise ValueError('Every selected file must contain a change')
    mapping['version'] = version
    text = json.dumps(mapping, ensure_ascii=False, indent=2) + '\n'
    if b'\r\n' in original_bytes:
        text = text.replace('\n', '\r\n')
    temporary = map_path.with_name(map_path.name + '.next')
    with temporary.open('x', encoding='utf-8', newline='') as stream:
        stream.write(text)
    os.replace(temporary, map_path)
    assemble.verified_files(platform)
    return {'platform': platform, 'version': version, 'recorded_files': new_records,
            'scope': 'Source bytes recorded; tests and review are still required. Original/model/font pins unchanged.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=('windows', 'linux'), required=True)
    parser.add_argument('--file', action='append', required=True, help='Repository-relative src/<platform>/ path; repeat for multiple edits')
    parser.add_argument('--version', required=True)
    parser.add_argument('--reason', required=True)
    args = parser.parse_args()
    print(json.dumps(record(args.platform, args.file, args.version, args.reason), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
