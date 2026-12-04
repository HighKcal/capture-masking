"""Synthetic-only real worker/Qt integration smoke. Not a substitute for capture tests."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase, QFont
from app import Window


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    font = QFontDatabase.addApplicationFont(str(ROOT / 'assets/fonts/NotoSansCJKkr-Regular.otf'))
    app.setFont(QFont(QFontDatabase.applicationFontFamilies(font)[0], 10))
    window = None
    started = time.monotonic()
    try:
        window = Window()
        window.show()
        window.open_image(str(args.image))
        while time.monotonic() - started < 120:
            app.processEvents()
            if window.last_error:
                raise AssertionError('analysis failure: ' + str(window.last_error))
            if window.session.result is not None:
                break
            time.sleep(.02)
        assert window.session.result is not None, ('result timeout', window.flow.status.text())
        from PIL import Image
        Image.fromarray(window.session.result).save(args.output / 'all.png')
        window.grab().save(str(args.output / 'gui.png'))
        report = dict(result='passed', seconds=time.monotonic() - started,
                      candidate_count=len(window.session.doc.candidates),
                      stages=window.session.doc.analysis['statuses']['stages'],
                      status=window.flow.status.text(), timing=window.fresh_timing)
        (args.output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False), flush=True)
    finally:
        if window is not None:
            window.close()
            deadline = time.monotonic() + 20
            while not window.fresh.finished.is_set() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(.02)
            assert window.fresh.finished.is_set(), 'worker shutdown timeout'
            assert window.fresh.cleanup_error is None, window.fresh.cleanup_error
        app.processEvents()


if __name__ == '__main__':
    main()
