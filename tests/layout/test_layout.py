"""Public checks for checkout relocation and launch/build entry points."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LayoutTests(unittest.TestCase):
    def test_every_handoff_file_has_a_new_location(self):
        mapping = json.loads((ROOT / 'docs/project-layout.json').read_text(encoding='utf-8'))['files']
        self.assertEqual(len(mapping.values()), len(set(mapping.values())))
        for old, new in mapping.items():
            with self.subTest(file=old):
                self.assertTrue((ROOT / new).is_file())
                self.assertFalse((ROOT / old).is_file())

    def test_rc1_uses_new_source_locations_and_keeps_original_lock(self):
        build = load('rc1_build_layout_test', 'packaging/rc1/build.py')
        self.assertEqual(build.source_path('gui-selection-v0/app.py'), ROOT / 'src/gui/app.py')
        self.assertEqual(build.source_path('ocr-adapters-v0/common.py'), ROOT / 'src/ocr-adapters-v0/common.py')
        with self.assertRaises(ValueError):
            build.source_path('../outside.py')
        lock = json.loads((ROOT / 'packaging/rc1/source-lock.json').read_text(encoding='utf-8'))
        self.assertEqual(lock['gui-selection-v0/flow_view.py'],
                         'e284017bdd6793a5f6c15734a20feb219bcb80e530bb22fc5fad49e5dec92d6f')

    def test_synthetic_fixture_retains_the_pinned_bytes(self):
        data = (ROOT / 'assets/fixtures/q020.png').read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '19c3e562473ff80c4dfbd447975866784041be103ebbf706d272cb8cc465f29d')

    def test_launch_help_works_outside_repo_without_private_inputs(self):
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'run.py'), '--help'],
                                cwd=ROOT.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--check', result.stdout)

    def test_preflight_does_not_import_the_gui(self):
        launcher = load('checkout_launcher_test', 'run.py')
        before = set(sys.modules)
        report = launcher.check()
        self.assertNotIn('app', set(sys.modules) - before)
        self.assertIn('missing_files', report)
        self.assertTrue(all(not Path(name).is_absolute() for name in report['missing_files']))


if __name__ == '__main__':
    unittest.main()
