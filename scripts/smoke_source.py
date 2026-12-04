"""Run the real GUI/models on the repository's public synthetic PNG only.

Use the assembled GUI Python. This checks PNG analysis and actual masked pixels;
it does not capture a screen or write to the clipboard.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    app_root = args.app_root.absolute()
    image = ROOT / 'assets/linux/examples/synthetic.png'
    if hashlib.sha256(image.read_bytes()).hexdigest() != '9bdbf7533720cf1fd583b6abc6c3a06ef17afd84e558ac07d533ead2015e7dcd':
        raise ValueError('Public synthetic fixture changed')
    args.output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(app_root / 'src'))
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFontDatabase, QFont
    if sys.platform == 'win32':
        from windows.gui.window import Window
    else:
        from linux.gui.window import Window
    from PIL import Image
    import numpy as np
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    if sys.platform == 'linux':
        font = QFontDatabase.addApplicationFont(str(app_root / 'assets/fonts/NotoSansCJKkr-Regular.otf'))
        app.setFont(QFont(QFontDatabase.applicationFontFamilies(font)[0], 10))
    window = Window()
    started = time.monotonic()
    try:
        window.show()
        window.open_image(str(image))
        while time.monotonic() - started < 180:
            app.processEvents()
            if window.last_error:
                raise AssertionError('Analysis failed: ' + str(window.last_error))
            if window.session.result is not None:
                break
            time.sleep(.02)
        result = window.session.result
        assert result is not None, 'Analysis timeout'
        assert len(window.session.doc.candidates) == 5, 'Synthetic fixture candidate count differs'
        original = np.asarray(Image.open(image).convert('RGB'))
        assert result.shape == original.shape and np.any(result != original), 'Masked pixels missing'
        Image.fromarray(result).save(args.output / 'masked.png')
        window.grab().save(str(args.output / 'gui.png'))
        report = {'status': 'PASS', 'platform': sys.platform, 'candidate_count': 5,
                  'image_size': list(Image.open(image).size), 'masked_pixels_changed': True,
                  'seconds': round(time.monotonic() - started, 3),
                  'scope': 'Real GUI/OCR/NER with public PNG; no screen capture or clipboard test'}
    finally:
        window.close()
        deadline = time.monotonic() + 20
        while not window.fresh.finished.is_set() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.02)
        assert window.fresh.finished.is_set(), 'Worker shutdown timeout'
        assert window.fresh.cleanup_error is None, window.fresh.cleanup_error
        app.processEvents()
    # A result is PASS only after normal worker shutdown has also succeeded.
    report['worker_shutdown'] = 'PASS'
    (args.output / 'result.json').write_text(json.dumps(report, indent=2) + '\n', 'utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
