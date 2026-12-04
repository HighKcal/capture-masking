import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import record_source_change as change


def spec(data):
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def fixture(root, platform):
    names = ('experiments/gui-selection-v0/core.py', 'experiments/gui-selection-v0/app.py')
    source = {n: spec(b'original') for n in names}
    baseline = {'files': source | ({'model.onnx': spec(b'model')} if platform == 'linux' else {})}
    history = root / ('docs/history/refactoring/ui-final.json' if platform == 'windows'
                      else 'docs/history/linux/source-manifest.json')
    history.parent.mkdir(parents=True)
    history.write_text(json.dumps(baseline), 'utf-8')
    files = {}
    for n in names:
        relative = f'src/{platform}/gui/' + {'core.py': 'session.py', 'app.py': 'window.py'}[n.split('/')[-1]]
        p = root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'original')
        files[n] = dict(spec(b'original'), repository_path=relative)
    mapping = {'schema': 'garim-source-layout-v1', 'platform': platform, 'version': 'original',
               'files': files, 'external_files': {'model.onnx': spec(b'model')},
               ('original_manifest_sha256' if platform == 'windows' else 'repository_manifest_sha256'):
                   hashlib.sha256(history.read_bytes()).hexdigest()}
    target = root / f'packaging/{platform}/source-map.json'
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(mapping), 'utf-8')
    if platform == 'windows':
        assets = root / 'docs/history/linux/source-manifest.json'
        assets.parent.mkdir(parents=True)
        assets.write_text(json.dumps({'files': {'model.onnx': spec(b'model')}}), 'utf-8')
        linux_map = root / 'packaging/linux/source-map.json'
        linux_map.parent.mkdir(parents=True)
        linux_map.write_text(json.dumps({'repository_manifest_sha256': hashlib.sha256(assets.read_bytes()).hexdigest()}), 'utf-8')
    return target, history


class RecordSourceChange(unittest.TestCase):
    def test_records_two_edits_without_changing_original_or_model_pin(self):
        for platform in ('windows', 'linux'):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as tmp:
                # Match assemble.ROOT: resolve Windows TEMP short-name aliases.
                root = Path(tmp).resolve()
                target, history = fixture(root, platform)
                original = history.read_bytes()
                selected = f'src/{platform}/gui/session.py'
                with patch.object(change.assemble, 'ROOT', root):
                    for n in (1, 2):
                        (root / selected).write_text(f'edit {n}', 'utf-8')
                        change.record(platform, [selected], f'dev-{n}', f'Reason {n}')
                    mapping = json.loads(target.read_text('utf-8'))
                    record = mapping['post_import_changes']['experiments/gui-selection-v0/core.py']
                    self.assertEqual(record['before'], spec(b'original'))
                    self.assertEqual(len(record['history']), 2)
                    self.assertEqual(mapping['external_files'], {'model.onnx': spec(b'model')})
                    self.assertEqual(history.read_bytes(), original)
                    change.assemble.verified_files(platform)

    def test_unselected_change_rejects_entire_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            target, _ = fixture(root, 'linux')
            original_map = target.read_bytes()
            (root / 'src/linux/gui/session.py').write_bytes(b'edit')
            (root / 'src/linux/gui/window.py').write_bytes(b'unselected')
            with patch.object(change.assemble, 'ROOT', root), self.assertRaises(ValueError):
                change.record('linux', ['src/linux/gui/session.py'], 'dev-1', 'Reason')
            self.assertEqual(target.read_bytes(), original_map)

    def test_model_repin_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            target, _ = fixture(root, 'linux')
            mapping = json.loads(target.read_text('utf-8'))
            mapping['external_files']['model.onnx'] = spec(b'other model')
            target.write_text(json.dumps(mapping), 'utf-8')
            (root / 'src/linux/gui/session.py').write_bytes(b'edit')
            with patch.object(change.assemble, 'ROOT', root), self.assertRaises(ValueError):
                change.record('linux', ['src/linux/gui/session.py'], 'dev-1', 'Reason')


if __name__ == '__main__':
    unittest.main()
