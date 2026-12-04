"""Native separate-process clipboard lock contention and identity preservation."""
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src/windows/output'))
import numpy as np
from PySide6.QtWidgets import QApplication, QWidget
import windows_clipboard as clip

HOLDER = '''
import ctypes,sys,time
u=ctypes.WinDLL('user32');end=time.monotonic()+3
while not u.OpenClipboard(None):
    if time.monotonic()>end: raise RuntimeError('holder lock')
    time.sleep(.01)
try:
    if sys.argv[2]=='change': assert u.EmptyClipboard()
    print('locked',flush=True)
    time.sleep(float(sys.argv[1]))
finally: u.CloseClipboard()
'''


def hold(seconds, change=False):
    child = subprocess.Popen([sys.executable, '-B', '-c', HOLDER, str(seconds),
                              'change' if change else 'keep'], stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == 'locked'
    return child


def finish(child):
    assert child.wait(timeout=5) == 0


def main():
    app = QApplication([])
    window = QWidget()
    window.show()
    app.processEvents()
    rgb = np.full((32, 48, 3), 127, dtype=np.uint8)
    results = []
    try:
        child = hold(.08)
        started = time.monotonic()
        receipt = clip.publish_rgb(rgb, int(window.winId()))
        finish(child)
        assert np.array_equal(clip.read_own_rgb(receipt), rgb)
        results.append({'case': 'temporary foreign lock', 'result': 'PASS', 'seconds': time.monotonic()-started})

        child = hold(.6)
        started = time.monotonic()
        try:
            clip.publish_rgb(255-rgb, int(window.winId()))
            raise AssertionError('persistent lock accepted')
        except clip.ClipboardError as error:
            assert error.code == 'busy'
        elapsed = time.monotonic()-started
        assert .20 <= elapsed < .55
        finish(child)
        assert np.array_equal(clip.read_own_rgb(receipt), rgb)
        results.append({'case': 'persistent lock bounded; previous pixels preserved', 'result': 'PASS', 'seconds': elapsed})

        before = clip.current_sequence()
        child = hold(.08, change=True)
        try:
            clip.publish_rgb(rgb, int(window.winId()), expected_sequence=before)
            raise AssertionError('intervening clipboard change overwritten')
        except clip.ClipboardError as error:
            assert error.code == 'superseded'
        finish(child)
        assert not ctypes.WinDLL('user32').IsClipboardFormatAvailable(8)
        results.append({'case': 'changed automatic sequence preserved', 'result': 'PASS'})
        print(json.dumps({'status': 'PASS', 'cases': results}, indent=2))
    finally:
        window.close()


if __name__ == '__main__':
    main()
