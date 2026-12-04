"""Protect downloads/extraction and preserve the original source/model checks."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import setup_source


class SourceSetup(unittest.TestCase):
    def test_archive_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'release.zip'
            path.write_bytes(b'expected public archive')
            record = {'bytes': path.stat().st_size, 'sha256': setup_source.digest(path)}
            setup_source.verify_archive(path, record)
            path.write_bytes(b'changed public archive!')
            with self.assertRaises(ValueError):
                setup_source.verify_archive(path, record)

    def test_zip_escape_is_rejected_before_any_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as package:
                package.writestr('runtime/safe.txt', 'safe')
                package.writestr('../escape.txt', 'escape')
            with self.assertRaises(ValueError):
                setup_source.unpack_windows(archive, root / 'output')
            self.assertFalse((root / 'output').exists())
            self.assertFalse((root / 'escape.txt').exists())

    def test_case_collision_and_existing_output_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(FileExistsError):
                setup_source.safe_new(root)
            archive = root / 'duplicate.zip'
            with zipfile.ZipFile(archive, 'w') as package:
                package.writestr('runtime/a.dll', 'a')
                package.writestr('runtime/A.dll', 'b')
            with self.assertRaises(ValueError):
                setup_source.unpack_windows(archive, root / 'output')
            self.assertFalse((root / 'output').exists())

    def test_output_check_preserves_source_and_model_hash_requirements(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pinned = {'bytes': 4, 'sha256': hashlib.sha256(b'good').hexdigest()}
            mapping = {'files': {'source.py': pinned}, 'external_files': {'model.onnx': pinned}}
            for name in ('source.py', 'model.onnx'):
                (root / name).write_bytes(b'good')
            with patch.object(setup_source.assemble, 'verified_files', return_value=(mapping, {})):
                setup_source.verify_output('linux', root)
                (root / 'model.onnx').write_bytes(b'evil')
                with self.assertRaises(ValueError):
                    setup_source.verify_output('linux', root)
                (root / 'model.onnx').write_bytes(b'good')
                (root / 'source.py').write_bytes(b'edit')
                with self.assertRaises(ValueError):
                    setup_source.verify_output('linux', root)


if __name__ == '__main__':
    unittest.main()
