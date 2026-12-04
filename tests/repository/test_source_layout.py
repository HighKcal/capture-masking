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
    def test_windows_matches_final_historical_manifest(self):
        original = ROOT / 'docs/history/refactoring/ui-final.json'
        mapping, data = assemble.verified_files('windows')
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), mapping['original_manifest_sha256'])
        expected = json.loads(original.read_text(encoding='utf-8'))['files']
        actual = {name.as_posix(): {'bytes': len(value), 'sha256': hashlib.sha256(value).hexdigest()}
                  for name, value in data.items()}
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
