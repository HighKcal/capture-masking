"""Synthetic clipboard tests. Native tests explicitly replace the Windows clipboard."""

import ctypes
import os
import struct
import subprocess
import sys
import threading
import unittest
from contextlib import contextmanager
from ctypes import wintypes
from unittest.mock import patch

import numpy as np

import win_clipboard as clipboard


_SYNTHETIC_RGB = np.array(
    [[[17, 45, 221], [203, 6, 33], [71, 52, 13]],
     [[28, 93, 131], [222, 79, 43], [155, 67, 21]]], dtype=np.uint8,
)


class ClipboardDouble:
    history = 0xC000
    cloud = 0xC001
    hwnd = 15

    def __init__(self):
        self.handles = {}
        self.current = {}
        self.owner = 22
        self.sequence = 7
        self.opened = False
        self.window = None
        self.events = []
        self.reads = []
        self.busy = False
        self.fail_alloc_at = None
        self.fail_format = None
        self.corrupt_format = None
        self.change_on_open = False
        self.change_on_close = False

    def _replace_externally(self):
        self.owner = 22
        self.sequence += 1
        self.current.clear()

    def RegisterClipboardFormatW(self, name):
        return {
            "CanIncludeInClipboardHistory": self.history,
            "CanUploadToCloudClipboard": self.cloud,
        }[name]

    def GetWindowThreadProcessId(self, hwnd, pid):
        if hwnd == self.hwnd:
            pid._obj.value = os.getpid()
            return self.GetCurrentThreadId()
        return 0

    def GetCurrentThreadId(self):
        return 27

    def OpenClipboard(self, hwnd):
        self.events.append(("open", hwnd))
        if self.change_on_open:
            self._replace_externally()
        if self.busy:
            return False
        self.opened, self.window = True, hwnd
        return True

    def CloseClipboard(self):
        self.events.append(("close",))
        self.opened = False
        if self.change_on_close:
            self._replace_externally()
        return True

    def EmptyClipboard(self):
        assert self.opened
        self.events.append(("empty",))
        self.owner = self.window
        self.sequence += 1
        for handle in self.current.values():
            del self.handles[handle]
        self.current.clear()
        return True

    def SetClipboardData(self, fmt, handle):
        assert self.opened and self.owner == self.hwnd
        self.events.append(("set", fmt))
        if fmt == self.fail_format:
            return None
        if fmt == self.corrupt_format:
            self.handles[handle][0] = b"\x01"
        self.current[fmt] = handle
        self.sequence += 1
        return handle

    def GetClipboardData(self, fmt):
        assert self.opened
        self.reads.append(fmt)
        return self.current.get(fmt)

    def GetClipboardOwner(self):
        return self.owner

    def GetClipboardSequenceNumber(self):
        return self.sequence

    def GlobalAlloc(self, flags, length):
        assert flags == clipboard._GMEM_MOVEABLE
        self.events.append(("alloc",))
        if self.fail_alloc_at == len(self.handles):
            return None
        block = ctypes.create_string_buffer(length)
        address = ctypes.addressof(block)
        self.handles[address] = block
        return address

    def GlobalLock(self, handle):
        return handle if handle in self.handles else None

    def GlobalUnlock(self, handle):
        assert handle in self.handles
        return False  # Last lock released with last-error zero.

    def GlobalSize(self, handle):
        return len(self.handles[handle])

    def GlobalFree(self, handle):
        assert handle not in self.current.values()
        del self.handles[handle]
        return None


class ClipboardTests(unittest.TestCase):
    def setUp(self):
        self.api = ClipboardDouble()
        self.enterContext(patch.object(clipboard, "_win32", return_value=(self.api, self.api)))

    def publish(self, rgb=_SYNTHETIC_RGB):
        return clipboard.publish_rgb(rgb, self.api.hwnd)

    def assert_code(self, code, fn, *args):
        with self.assertRaises(clipboard.ClipboardError) as raised:
            fn(*args)
        self.assertEqual(raised.exception.code, code)

    def test_bottom_up_bgr_and_stride_for_noncontiguous_rgb(self):
        rgb = _SYNTHETIC_RGB[:, ::-1]
        receipt = self.publish(rgb)
        self.assertEqual((receipt.width, receipt.height), (3, 2))
        dib = self.api.handles[self.api.current[clipboard._CF_DIB]].raw
        self.assertEqual(struct.unpack_from("<IiiHHIIiiII", dib), (40, 3, 2, 1, 24, 0, 24, 0, 0, 0, 0))
        self.assertEqual(dib[40:52], bytes([21, 67, 155, 43, 79, 222, 131, 93, 28, 0, 0, 0]))
        self.assertEqual(dib[52:64], bytes([13, 52, 71, 33, 6, 203, 221, 45, 17, 0, 0, 0]))
        np.testing.assert_array_equal(clipboard.read_own_rgb(receipt), rgb)
        self.assertEqual(self.api.handles[self.api.current[self.api.history]].raw, bytes(4))
        self.assertEqual(self.api.handles[self.api.current[self.api.cloud]].raw, bytes(4))
        self.assertEqual(self.api.events[:8], [
            ("alloc",), ("alloc",), ("alloc",), ("open", self.api.hwnd), ("empty",),
            ("set", self.api.history), ("set", self.api.cloud), ("set", clipboard._CF_DIB),
        ])

    def test_invalid_input_and_failed_allocation_leave_existing_item_untouched(self):
        self.assert_code("input", self.publish, _SYNTHETIC_RGB.astype(np.int32))
        self.assert_code("input", self.publish, _SYNTHETIC_RGB[:0])
        self.assert_code("input", self.publish, _SYNTHETIC_RGB[:, :, 0])
        self.assert_code("owner", clipboard.publish_rgb, _SYNTHETIC_RGB, 0)
        self.api.fail_alloc_at = 2
        self.assert_code("allocation", self.publish)
        self.assertEqual(self.api.events, [("alloc",)] * 3)
        self.assertEqual((self.api.owner, self.api.sequence), (22, 7))
        self.assertFalse(self.api.handles)

    def test_busy_does_not_replace_existing_item(self):
        self.api.busy = True
        self.assert_code("busy", self.publish)
        self.assertNotIn(("empty",), self.api.events)
        self.assertFalse(self.api.handles)

    def test_second_exclusion_publish_failure_never_sets_image(self):
        self.api.fail_format = self.api.cloud
        self.assert_code("exclusion", self.publish)
        self.assertNotIn(("set", clipboard._CF_DIB), self.api.events)
        self.assertEqual(self.api.events.count(("empty",)), 2)
        self.assertFalse(self.api.current)
        self.assertFalse(self.api.handles)

    def test_corrupt_exclusion_never_sets_image(self):
        self.api.corrupt_format = self.api.cloud
        self.assert_code("exclusion", self.publish)
        self.assertNotIn(("set", clipboard._CF_DIB), self.api.events)
        self.assertFalse(self.api.handles)

    def test_failed_or_corrupt_image_rolls_back_while_open(self):
        self.api.fail_format = clipboard._CF_DIB
        self.assert_code("image", self.publish)
        self.assertFalse(self.api.handles)
        self.api.fail_format = None
        self.api.corrupt_format = clipboard._CF_DIB
        self.assert_code("image", self.publish)
        self.assertFalse(self.api.handles)
        self.assertEqual(self.api.events[-2:], [("empty",), ("close",)])

    def test_current_check_reads_flags_and_image_and_never_mutates(self):
        receipt = self.publish()
        self.api.events.clear()
        self.api.handles[self.api.current[self.api.history]][0] = b"\x01"
        self.assert_code("exclusion", clipboard.verify_current, receipt)
        self.api.handles[self.api.current[self.api.history]][0] = b"\x00"
        self.api.handles[self.api.current[clipboard._CF_DIB]][40] = b"\x00"
        self.assert_code("image", clipboard.verify_current, receipt)
        self.assertEqual(self.api.events, [("open", None), ("close",)] * 2)

    def test_current_check_does_not_read_replacement_item(self):
        receipt = self.publish()
        self.api.reads.clear()
        self.api.change_on_open = True
        self.assert_code("changed", clipboard.read_own_rgb, receipt)
        self.assertFalse(self.api.reads)

    def test_copy_does_not_clear_concurrent_replacement_after_close(self):
        self.api.change_on_close = True
        self.assert_code("changed", self.publish)
        self.assertEqual(self.api.events.count(("empty",)), 1)

    def test_same_window_replacement_invalidates_prior_sequence(self):
        first = self.publish()
        second = self.publish()
        self.assertNotEqual(first.sequence, second.sequence)
        self.assert_code("changed", clipboard.verify_current, first)
        clipboard.verify_current(second)


@contextmanager
def _native_owner():
    user, _ = clipboard._win32()
    create = user.CreateWindowExW
    create.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                       wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
    create.restype = wintypes.HWND
    destroy = user.DestroyWindow
    destroy.argtypes = [wintypes.HWND]
    destroy.restype = wintypes.BOOL
    hwnd = create(0, "STATIC", "", 0, 0, 0, 1, 1, None, None, None, None)
    if not hwnd:
        raise RuntimeError("Could not create the synthetic test owner window.")
    try:
        yield hwnd
    finally:
        if not destroy(hwnd):
            raise RuntimeError("Could not destroy the synthetic test owner window.")


@unittest.skipUnless(sys.platform == "win32" and os.getenv("GUI_SELECTION_TEST_NATIVE_CLIPBOARD") == "1",
                     "native tests overwrite the clipboard with synthetic RGB")
class NativeClipboardTests(unittest.TestCase):
    def test_native_roundtrip_and_busy_clipboard(self):
        user, _ = clipboard._win32()
        with _native_owner() as hwnd:
            receipt = clipboard.publish_rgb(_SYNTHETIC_RGB, hwnd)
            np.testing.assert_array_equal(clipboard.read_own_rgb(receipt), _SYNTHETIC_RGB)
            ready = threading.Event()
            release = threading.Event()
            opened = []

            def hold_clipboard():
                opened.append(bool(user.OpenClipboard(None)))
                ready.set()
                if opened[0]:
                    release.wait(timeout=10)
                    user.CloseClipboard()

            holder = threading.Thread(target=hold_clipboard)
            holder.start()
            try:
                self.assertTrue(ready.wait(timeout=5) and opened == [True])
                with self.assertRaises(clipboard.ClipboardError) as raised:
                    clipboard.publish_rgb(_SYNTHETIC_RGB[::-1], hwnd)
                self.assertEqual(raised.exception.code, "busy")
            finally:
                release.set()
                holder.join(timeout=5)
            self.assertFalse(holder.is_alive())
            np.testing.assert_array_equal(clipboard.read_own_rgb(receipt), _SYNTHETIC_RGB)

    def test_native_synthetic_image_survives_publisher_exit(self):
        result = subprocess.run(
            [sys.executable, "-B", __file__, "--publish-synthetic"], check=True,
            capture_output=True, text=True, timeout=15,
        )
        sequence = int(result.stdout.strip())
        user, kernel = clipboard._win32()
        expected, _, _ = clipboard._pack_dib(_SYNTHETIC_RGB)
        formats = clipboard._exclusion_formats(user)
        with clipboard._opened(user, None):
            # Read only the item our child published, never an intervening item.
            self.assertEqual(user.GetClipboardSequenceNumber(), sequence)
            clipboard._check_exclusions(user, kernel, formats)
            actual = clipboard._read_bytes(user, kernel, clipboard._CF_DIB, len(expected), "image")
            self.assertEqual(actual, expected)
            self.assertEqual(user.GetClipboardSequenceNumber(), sequence)


if __name__ == "__main__":
    if sys.argv[1:] == ["--publish-synthetic"] and os.getenv("GUI_SELECTION_TEST_NATIVE_CLIPBOARD") == "1":
        with _native_owner() as window:
            print(clipboard.publish_rgb(_SYNTHETIC_RGB, window).sequence)
    else:
        unittest.main()
