"""Restore a verified platform source tree from the repository layout.

This copies source/configuration only. Model weights and interpreter binaries are
distributed separately in the platform release. It does not update any pins.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil

ROOT = Path(__file__).resolve().parents[1]


def relative(value):
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or path.as_posix() != value
            or '\\' in value or ':' in value or '..' in path.parts
            or PureWindowsPath(value).is_absolute()):
        raise ValueError(f'Invalid relative path: {value!r}')
    return path


def layout_baseline(manifest):
    """Verify relocation provenance and return the previous bytes at new paths."""
    info = manifest['layout_baseline']
    raw = (ROOT / relative(info['repository_path'])).read_bytes()
    if hashlib.sha256(raw).hexdigest() != info['sha256']:
        raise ValueError('Previous source map differs')
    previous = json.loads(raw)
    if previous['platform'] != manifest['platform'] or previous['schema'] != 'garim-source-layout-v1':
        raise ValueError('Unexpected previous source map')
    moves = manifest['relocations']
    retired = manifest['retired_from_package']
    if (set(moves) & set(retired) or set(moves) | set(retired) != set(previous['files'])
            or len(set(moves.values())) != len(moves) or set(moves.values()) != set(manifest['files'])):
        raise ValueError('Incomplete or overlapping source relocation')
    if manifest.get('external_files', {}) != previous.get('external_files', {}):
        raise ValueError('Model/font pins differ from previous release')
    for name, item in retired.items():
        if (item['repository_path'] != previous['files'][name]['repository_path']
                or not item['repository_path'].startswith(('docs/history/', 'tests/', 'packaging/'))):
            raise ValueError('Active source cannot be retired from the package')
    baseline = {}
    for old, new in moves.items():
        relative(old)
        relative(new)
        item = previous['files'][old]
        if manifest['files'][new]['repository_path'] != item['repository_path']:
            raise ValueError('Relocation changed repository source identity')
        baseline[new] = {key: item[key] for key in ('bytes', 'sha256')}
    return baseline


def verified_files(platform):
    manifest = json.loads((ROOT / 'packaging' / platform / 'source-map.json').read_text(encoding='utf-8'))
    if manifest['platform'] != platform or manifest['schema'] not in ('garim-source-layout-v1', 'garim-source-layout-v2'):
        raise ValueError('Source map platform/schema differs')
    if manifest['schema'] == 'garim-source-layout-v2':
        baseline = layout_baseline(manifest)
        changes = manifest.get('post_import_changes', {})
        if set(changes) - set(baseline):
            raise ValueError('Unknown source change')
        for name, before in baseline.items():
            change = changes.get(name)
            if change and (change['before'] != before or change['before'] == change['after'] or not change['reason'].strip()):
                raise ValueError('Source change disagrees with previous release: ' + name)
            expected = change['after'] if change else before
            if {key: manifest['files'][name][key] for key in ('bytes', 'sha256')} != expected:
                raise ValueError('Source map disagrees with change record: ' + name)
    files = {}
    names = set()
    for name, spec in manifest['files'].items():
        target = relative(name)
        if name.casefold() in names:
            raise ValueError('Case-colliding destination')
        names.add(name.casefold())
        source = ROOT / relative(spec['repository_path'])
        if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
            raise ValueError('Source escapes repository')
        data = source.read_bytes()
        if len(data) != spec['bytes'] or hashlib.sha256(data).hexdigest() != spec['sha256']:
            raise ValueError(f'Source differs from map: {spec["repository_path"]}')
        files[target] = data
    return manifest, files


def assemble(platform, output, assets_from=None):
    manifest, files = verified_files(platform)
    assets = {}
    if assets_from is not None:
        for name, spec in manifest.get('external_files', {}).items():
            source = assets_from / relative(name)
            with source.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            if digest != spec['sha256'] or source.stat().st_size != spec['bytes']:
                raise ValueError(f'External asset differs: {name}')
            assets[name] = source
    output = output.absolute()
    if output.exists():
        raise FileExistsError('Choose a new output directory; existing trees are preserved')
    for parent in output.parents:
        if parent.is_symlink() or getattr(parent, 'is_junction', lambda: False)():
            raise ValueError('Output has a redirected parent')
    output.mkdir(parents=True)
    for name, data in files.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
    for name, source in assets.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)
        with path.open('rb') as stream:
            copied = hashlib.file_digest(stream, 'sha256').hexdigest()
        if copied != manifest['external_files'][name]['sha256']:
            raise ValueError(f'External asset changed during copy: {name}')
    return {'platform': platform, 'version': manifest['version'], 'files': len(files),
            'external_assets_copied': len(assets),
            'output': str(output), 'scope': 'source only; runtime and model assets are separate'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=('windows', 'linux'), required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--assets-from', type=Path, help='Verified existing platform bundle containing pinned model/font assets')
    args = parser.parse_args()
    if args.check:
        manifest, files = verified_files(args.platform)
        result = {'platform': args.platform, 'version': manifest['version'],
                  'verified_files': len(files), 'status': 'PASS'}
    else:
        if args.output is None:
            parser.error('--output is required unless --check is used')
        result = assemble(args.platform, args.output, args.assets_from)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
