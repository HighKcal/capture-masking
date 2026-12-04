"""Verify exported source bytes, independent historical pins and path handling."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('assemble', ROOT / 'scripts/assemble.py')
assemble = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assemble)


class SourceLayout(unittest.TestCase):
    def relocated_expected(self, mapping, expected):
        if mapping['schema'] != 'garim-source-layout-v2':
            return expected
        previous_path = ROOT / mapping['layout_baseline']['repository_path']
        self.assertEqual(hashlib.sha256(previous_path.read_bytes()).hexdigest(), mapping['layout_baseline']['sha256'])
        previous = json.loads(previous_path.read_bytes())
        for name, change in previous.get('post_import_changes', {}).items():
            self.assertEqual(expected[name], change['before'])
            expected[name] = change['after']
        old_files = {name: {key: item[key] for key in ('bytes', 'sha256')} for name, item in previous['files'].items()}
        old_files.update(previous.get('external_files', {}))
        if mapping['platform'] == 'windows':
            old_files = {name: item for name, item in old_files.items() if name in expected}
        self.assertEqual(old_files, expected)
        self.assertEqual(set(mapping['relocations']) | set(mapping['retired_from_package']), set(previous['files']))
        self.assertFalse(set(mapping['relocations']) & set(mapping['retired_from_package']))
        result = {new: expected[old] for old, new in mapping['relocations'].items()}
        for name in mapping.get('external_files', {}):
            self.assertEqual(mapping['external_files'][name], previous['external_files'][name])
            if name in expected:
                result[name] = expected[name]
        return result

    def test_windows_matches_final_historical_manifest(self):
        original = ROOT / 'docs/history/refactoring/ui-final.json'
        mapping, data = assemble.verified_files('windows')
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), mapping['original_manifest_sha256'])
        expected = json.loads(original.read_text(encoding='utf-8'))['files']
        actual = {name.as_posix(): {'bytes': len(value), 'sha256': hashlib.sha256(value).hexdigest()}
                  for name, value in data.items()}
        expected = self.relocated_expected(mapping, expected)
        for name, change in mapping.get("post_import_changes", {}).items():
            self.assertEqual(expected[name], change["before"])
            self.assertNotEqual(change["before"], change["after"])
            expected[name] = change["after"]
        self.assertEqual(actual, expected)

    def test_linux_matches_tested_source_and_external_asset_manifest(self):
        mapping, data = assemble.verified_files('linux')
        original = ROOT / 'docs/history/linux/source-manifest.json'
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), mapping['repository_manifest_sha256'])
        expected = json.loads(original.read_text(encoding='utf-8'))['files']
        actual = {name.as_posix(): {'bytes': len(value), 'sha256': hashlib.sha256(value).hexdigest()}
                  for name, value in data.items()}
        self.assertFalse(set(actual) & set(mapping['external_files']))
        actual.update(mapping['external_files'])
        expected = self.relocated_expected(mapping, expected)
        # Explicit, reviewed code changes retain the original manifest and external pins.
        for name, change in mapping.get('post_import_changes', {}).items():
            self.assertIn(name, mapping['files'])
            self.assertNotIn(name, mapping['external_files'])
            self.assertEqual(expected[name], change['before'])
            self.assertNotEqual(change['before'], change['after'])
            expected[name] = change['after']
        self.assertEqual(actual, expected)

    def test_both_exports_restore_canonical_paths_and_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for platform in ('windows', 'linux'):
                output = Path(tmp) / platform
                assemble.assemble(platform, output)
                _, expected = assemble.verified_files(platform)
                actual = {p.relative_to(output).as_posix(): p for p in output.rglob('*') if p.is_file()}
                self.assertEqual(set(actual), {name.as_posix() for name in expected})
                for name, data in expected.items():
                    with self.subTest(platform=platform, name=str(name)):
                        self.assertEqual(hashlib.sha256(actual[name.as_posix()].read_bytes()).digest(),
                                         hashlib.sha256(data).digest())
                with self.assertRaises(FileExistsError):
                    assemble.assemble(platform, output)

    def test_unsafe_archive_paths_are_rejected(self):
        for name in ('../escape', '/absolute', 'C:/absolute', 'x\\y', 'a/../b', 'a//b', ''):
            with self.subTest(name=name), self.assertRaises(ValueError):
                assemble.relative(name)

    def test_all_published_platform_python_parses(self):
        for platform in ('windows', 'linux'):
            _, data = assemble.verified_files(platform)
            for name, content in data.items():
                if name.suffix == '.py':
                    with self.subTest(platform=platform, name=str(name)):
                        compile(content, str(name), 'exec')


if __name__ == '__main__':
    unittest.main()
