"""Native X11/Wayland frame -> real region selection -> real inference/output/cancel.

Wayland permission UI is operated by the enclosing nested-desktop test session.
All pixels belong to synthetic_desktop.py, never the Windows host desktop.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app import Window
from linux_clipboard import image_rgb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('Garim Capture Test')
    app.setDesktopFileName('org.capturemasking.Garim')
    wm = subprocess.Popen(['openbox'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if app.platformName() == 'xcb' else None
    if wm is not None:
        QTest.qWait(300)
    font = QFontDatabase.addApplicationFont(str(ROOT / 'assets/fonts/NotoSansCJKkr-Regular.otf'))
    app.setFont(QFont(QFontDatabase.applicationFontFamilies(font)[0], 10))
    background = subprocess.Popen([sys.executable, '-B', str(ROOT / 'tests/synthetic_desktop.py'),
                                   '--image', str(args.image), '--ready', str(args.output / 'background.ready')])
    window = None

    def wait(predicate, timeout=120):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if predicate():
                return
            time.sleep(.015)
        raise AssertionError(('timeout', None if window is None else window.flow.status.text()))

    try:
        wait(lambda: (args.output / 'background.ready').exists(), 20)
        window = Window()
        window.show()
        QTest.qWait(500)
        (args.output / 'app.ready').write_text('ready')
        wait(lambda: window.isActiveWindow(), 15)
        app.clipboard().setText('capture sentinel')
        print('clipboard before:', repr(app.clipboard().text()), app.clipboard().ownsClipboard(), flush=True)
        assert app.clipboard().text() == 'capture sentinel'
        events = []
        window.capture.finished.connect(lambda reason, payload: events.append((reason, payload)))
        window.start_capture()
        (args.output / 'capture.started').write_text(app.platformName())
        wait(lambda: window.capture.overlay is not None or events, 115)
        assert not events, events
        wait(lambda: window.capture.overlay is not None and window.capture.overlay.armed, 10)
        overlay = window.capture.overlay
        original = np.asarray(Image.open(args.image).convert('RGB'))
        captured = image_rgb(overlay.image)
        height, width = original.shape[:2]
        assert np.array_equal(captured[120:120 + height, 80:80 + width], original), (
            'native captured source pixels differ', captured.shape, original.shape)
        transform = overlay.transform()
        region = (80, 120, 80 + width, 120 + height)
        x0, y0, x1, y1 = transform.pixels_to_viewport(region)
        assert all(float(v).is_integer() for v in (x0, y0, x1, y1)), 'test needs integer Qt pointer edges'
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(int(x0), int(y0)))
        QTest.mouseMove(overlay, QPoint(int(x1), int(y1)), 50)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(int(x1), int(y1)))
        wait(lambda: bool(events))
        assert events[0][0] == 'confirmed', events[0][0]
        payload = events[0][1]
        assert payload.rgb_bytes == original.tobytes()
        wait(lambda: window.session.result is not None or window.last_error is not None)
        assert window.last_error is None, window.last_error
        expected = np.asarray(Image.open(args.baseline / 'all.png').convert('RGB'))
        assert np.array_equal(window.session.result, expected), 'captured-input output differs from Windows PNG baseline'
        print('clipboard after capture:', repr(app.clipboard().text()), app.clipboard().ownsClipboard(), flush=True)
        assert app.clipboard().text() == 'capture sentinel', 'clipboard changed during capture'
        Image.fromarray(window.session.result).save(args.output / 'captured-result.png')
        window.grab().save(str(args.output / 'capture-result-gui.png'))
        window.copy_action()
        assert window.receipt is not None, window.flow.status.text()
        receiver = subprocess.Popen([sys.executable, '-B', str(ROOT / 'tests/paste_receiver.py'),
                                     '--output', str(args.output / 'captured-pasted.png')])
        wait(lambda: receiver.poll() is not None, 20)
        assert receiver.returncode == 0
        assert np.array_equal(np.asarray(Image.open(args.output / 'captured-pasted.png').convert('RGB')), expected)
        # Cancellation before acquisition must not replace the current input or clipboard.
        generation = window.session.generation
        receipt = window.receipt
        window.start_capture()
        window.capture.finish('cancelled')
        QTest.qWait(250)
        assert window.session.generation == generation
        assert np.array_equal(image_rgb(app.clipboard().image()), expected)
        result = dict(result='passed', platform=app.platformName(),
                      backend=payload.metadata['backend'], source_pixels_equal=True,
                      viewport=list(payload.metadata['viewport_size']), raster=list(payload.metadata['raster_size']),
                      roi=list(region), input_rgb_sha256=hashlib.sha256(payload.rgb_bytes).hexdigest(),
                      windows_output_equal=True, independent_paste_equal=True,
                      no_automatic_clipboard=True, cancelled_capture_preserved_input=True)
        (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps(result), flush=True)
    finally:
        if window is not None:
            window.close()
            wait(lambda: window.fresh.finished.is_set(), 20)
            assert window.fresh.cleanup_error is None
        background.terminate()
        background.wait(timeout=10)
        if wm is not None:
            wm.terminate()
            wm.wait(timeout=10)
        app.processEvents()


if __name__ == '__main__':
    main()
