"""Real Wayland portal cancellation and window exit while permission is pending."""
import argparse
import json
from pathlib import Path
import sys
import time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
from PySide6.QtWidgets import QApplication
from app import Window

parser = argparse.ArgumentParser()
parser.add_argument('--output', required=True, type=Path)
parser.add_argument('--image')
parser.add_argument('--baseline')
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
window = Window()
events = []
window.capture.finished.connect(lambda reason, payload: events.append(reason))


def wait(predicate, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError(('timeout', events))


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(.02)


try:
    window.show()
    wait(window.isActiveWindow)
    app.clipboard().setText('permission cancel sentinel')
    window.start_capture()
    wait(lambda: window.capture.screen_capture is not None)
    (args.output / 'permission.pending').write_text('ready')
    pump(3)
    start = time.monotonic()
    window.capture.finish('cancelled')
    wait(lambda: window.capture.quiet)
    pump(1)
    assert events == ['cancelled'], events
    assert window.session.input is None and window.session.result is None
    assert app.clipboard().text() == 'permission cancel sentinel'
    first = time.monotonic() - start
    window.start_capture()
    wait(lambda: window.capture.screen_capture is not None)
    pump(3)
    start = time.monotonic()
    window.close()
    wait(lambda: window.fresh.finished.is_set() and window.capture.quiet)
    pump(1)
    assert window.fresh.cleanup_error is None
    result = dict(result='passed', cancel_pending_seconds=first,
                  close_pending_seconds=time.monotonic() - start, no_output=True, events=events)
    (args.output / 'result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
finally:
    window.close()
    wait(lambda: window.fresh.finished.is_set())
