"""Real Linux Qt + pinned CPU inference, selection, copy to another app, and saved pixels."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from app import Window


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    font = QFontDatabase.addApplicationFont(str(ROOT / 'assets/fonts/NotoSansCJKkr-Regular.otf'))
    app.setFont(QFont(QFontDatabase.applicationFontFamilies(font)[0], 10))
    window = Window()
    reports = []

    def wait(predicate, timeout=120):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if predicate():
                return
            time.sleep(.01)
        raise AssertionError(('timeout', window.last_error, window.flow.status.text()))

    def ready():
        wait(lambda: window.session.result is not None and window.session.result_token == window.session.output_token())
        assert window.last_error is None, window.last_error
        wait(lambda: window.flow.copy_button.isEnabled() and window.flow.save_button.isVisible())

    def image(path):
        with Image.open(path) as im:
            return np.asarray(im.convert('RGB')).copy()

    def verify_output(name):
        expected = window.session.result.copy()
        assert np.array_equal(expected, image(args.baseline / (name + '.png'))), 'Windows baseline pixels differ'
        target = args.output / (name + '-saved.png')
        original_dialog = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = lambda *a, **k: (str(target), 'PNG image (*.png)')
        try:
            QTest.mouseClick(window.flow.save_button, Qt.MouseButton.LeftButton)
        finally:
            QFileDialog.getSaveFileName = original_dialog
        assert target.is_file(), window.flow.status.text()
        assert np.array_equal(expected, image(target)), 'saved pixels differ'
        QTest.mouseClick(window.flow.copy_button, Qt.MouseButton.LeftButton)
        assert window.receipt is not None, window.flow.status.text()
        output = args.output / (name + '-pasted.png')
        receiver = subprocess.Popen([sys.executable, '-B', str(ROOT / 'tests/paste_receiver.py'), '--output', str(output)])
        wait(lambda: receiver.poll() is not None, 20)
        assert receiver.returncode == 0, 'independent paste failed'
        assert np.array_equal(expected, image(output)), 'pasted pixels differ'
        reports.append(dict(case=name, windows_rgb_equal=True, saved_rgb_equal=True, pasted_rgb_equal=True,
                            rgb_sha256=hashlib.sha256(expected.tobytes()).hexdigest()))

    try:
        window.show()
        app.clipboard().setText('synthetic clipboard sentinel')
        window.open_image(str(args.image))
        ready()
        assert app.clipboard().text() == 'synthetic clipboard sentinel', 'automatic clipboard write'
        assert len(window.session.doc.candidates) == 5
        (args.output / 'candidates.json').write_text(json.dumps(window.session.doc.candidates, ensure_ascii=False, indent=2))
        (args.output / 'stages.json').write_text(json.dumps(window.session.doc.analysis['statuses'], indent=2))
        verify_output('all')
        window.grab().save(str(args.output / 'automatic.png'))

        window.flow.mode_combo.setCurrentIndex(window.flow.mode_combo.findData('individual'))
        wait(lambda: window.session.plan is not None)
        assert len(window.session.selected) == 5, 'individual approval must start with all selected'
        names = {c['id'] for c in window.session.doc.candidates if c['type'] == 'NAME'}
        for i in range(window.flow.tree.topLevelItemCount()):
            item = window.flow.tree.topLevelItem(i)
            if item.data(0, Qt.ItemDataRole.UserRole) in names:
                item.setCheckState(0, Qt.CheckState.Unchecked)
        ready()
        assert len(window.session.selected) == 3
        verify_output('without_names')
        window.grab().save(str(args.output / 'individual.png'))

        window.flow.masking_on.setChecked(False)
        ready()
        assert np.array_equal(window.session.result, image(args.image)), 'OFF original differs'
        window.flow.masking_on.setChecked(True)
        ready()
        assert len(window.session.selected) == 3, 'individual choice lost across ON/OFF'
        assert np.array_equal(window.session.result, image(args.baseline / 'without_names.png'))

        # New invalid input must revoke a prior ready output and preserve the clipboard.
        old_receipt = app.clipboard().image().copy()
        bad = args.output / 'invalid.png'
        bad.write_bytes(b'not a png')
        window.open_image(str(bad))
        wait(lambda: window.last_error is not None and not window.fresh.active)
        assert window.session.result is None
        assert not window.flow.copy_button.isEnabled() and not window.flow.save_button.isEnabled()
        assert app.clipboard().image() == old_receipt
        reports.append(dict(case='invalid_input', stale_output_blocked=True, clipboard_preserved=True))
        (args.output / 'result.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2))
        print(json.dumps(reports, ensure_ascii=False), flush=True)
    finally:
        window.close()
        wait(lambda: window.fresh.finished.is_set(), 20)
        assert window.fresh.cleanup_error is None, window.fresh.cleanup_error
        app.processEvents()


if __name__ == '__main__':
    main()
