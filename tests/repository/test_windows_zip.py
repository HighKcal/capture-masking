"""A new launcher and source overlay must preserve donor runtime bytes."""
import copy
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_windows


class WindowsZip(unittest.TestCase):
    def test_overlay_changes_code_and_adds_files_without_recompressing_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            original, final = Path(tmp) / 'donor.zip', Path(tmp) / 'final.zip'
            with zipfile.ZipFile(original, 'x', compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('runtime/lib.bin', bytes(range(256)) * 200)
                z.writestr('start.py', b'print("old")\n')
                z.comment = b'preserved runtime'
            build_windows.overlay_zip(original, final, {'start.py': b'print("new")\n', 'LICENSE': b'MIT\n'}, lambda name: name.startswith('runtime/'))
            with zipfile.ZipFile(original) as a, zipfile.ZipFile(final) as b:
                self.assertIsNone(b.testzip())
                self.assertEqual(a.read('runtime/lib.bin'), b.read('runtime/lib.bin'))
                self.assertEqual(b.read('start.py'), b'print("new")\n')
                self.assertEqual(b.read('LICENSE'), b'MIT\n')
                self.assertEqual(a.comment, b.comment)
                a_info, b_info = a.getinfo('runtime/lib.bin'), b.getinfo('runtime/lib.bin')
                self.assertEqual(a_info.CRC, b_info.CRC)
                # The first compressed member is copied byte-for-byte, not only decoded equivalence.
                boundary_a = a.getinfo('start.py').header_offset
                boundary_b = b.getinfo('start.py').header_offset
                self.assertEqual(original.read_bytes()[:boundary_a], final.read_bytes()[:boundary_b])


if __name__ == '__main__':
    unittest.main()
