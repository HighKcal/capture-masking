"""Real worker OFF/zero/failure/cancel/shutdown and stale output tests."""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from app import Window
from process_group import ManagedProcess, group_active_count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    empty = args.output / 'empty.png'
    Image.new('RGB', (600, 300), 'white').save(empty)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    window = Window()
    pids, results = [], []

    def factory(*a, **kw):
        process = ManagedProcess(*a, **kw)
        pids.append(process.pid)
        return process

    window.fresh.process_factory = factory

    def wait(predicate, timeout=120):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if predicate():
                return
            time.sleep(.01)
        raise AssertionError(('timeout', window.last_error, window.flow.status.text()))

    try:
        window.show()
        app.clipboard().setText('transition sentinel')
        window.waiting_enabled_changed(False)
        window.open_image(str(empty))
        wait(lambda: window.session.result is not None)
        assert not window.session.enabled and window.session.doc is None and not pids
        assert np.all(window.session.result == 255)
        results.append(dict(case='new_off_input', no_worker=True, verified_original=True))

        window.flow.masking_on.setChecked(True)
        wait(lambda: window.session.doc is not None or window.last_error is not None)
        assert window.last_error is None, window.last_error
        wait(lambda: window.session.result is not None)
        assert len(window.session.doc.candidates) == 0 and np.all(window.session.result == 255)
        assert app.clipboard().text() == 'transition sentinel'
        results.append(dict(case='normal_zero', success_distinct_from_failure=True, no_automatic_copy=True))

        interpreter = window.fresh.interpreter
        window.fresh.interpreter = Path('/nonexistent/garim-python')
        window.open_image(str(args.image))
        wait(lambda: window.last_error is not None and not window.fresh.active)
        assert window.session.analysis_state == 'failed'
        assert window.session.result is None and not window.copy_button.isEnabled()
        assert not window.flow.save_button.isEnabled()
        window.fresh.interpreter = interpreter
        results.append(dict(case='worker_launch_failure', failure_not_zero=True, output_blocked=True))

        window.open_image(str(args.image))
        wait(lambda: window.fresh.active and len(pids) >= 2)
        window.cancel_analysis()
        wait(lambda: not window.fresh.active and window.session.analysis_state == 'cancelled')
        assert window.session.result is None
        assert all(group_active_count(pid) == 0 for pid in pids)
        assert not list(window.fresh._snapshot.path.parent.glob('request-*'))
        results.append(dict(case='real_analysis_cancel', all_workers_stopped=True, request_files_removed=True))

        # A delayed frame from an old attempt must not stop a new media session.
        flow = window.capture
        class MediaSentinel:
            pass
        sentinel = MediaSentinel()
        flow.attempt_id, flow.screen_capture = 'current', sentinel
        flow.show_frame('old', QImage(), 'wayland-pipewire')
        assert flow.screen_capture is sentinel
        flow.attempt_id, flow.screen_capture = None, None
        results.append(dict(case='stale_frame', new_capture_untouched=True))

        window.open_image(str(args.image))
        wait(lambda: window.fresh.active and len(pids) >= 3)
        window.close()
        wait(lambda: window.fresh.finished.is_set(), 20)
        assert all(group_active_count(pid) == 0 for pid in pids)
        assert window.fresh.cleanup_error is None
        assert app.clipboard().text() == 'transition sentinel'
        results.append(dict(case='close_during_analysis', workers_stopped=True, cleanup_ok=True, clipboard_preserved=True))
        (args.output / 'result.json').write_text(json.dumps(results, indent=2))
        print(json.dumps(results), flush=True)
    finally:
        window.close()
        wait(lambda: window.fresh.finished.is_set(), 20)
        app.processEvents()


if __name__ == '__main__':
    main()
