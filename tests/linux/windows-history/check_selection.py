"""Windows smoke of the deployed GUI, generated synthetic input and real CF_DIB.

Run using <extraction>/runtime/gui/python.exe -B -X utf8 this_file.py
--app-root <extraction> --work <new folder>. Uses the packaged engines/models.
The extraction must already have completed the documented first preparation.
"""
import argparse
import ctypes
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import time

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    root = args.app_root.resolve()
    assert Path(sys.executable).resolve() == root / 'runtime/gui/python.exe'
    args.work.mkdir(parents=True, exist_ok=False)
    gui = root / 'experiments/gui-selection-v0'
    sys.path.insert(0, str(gui))
    import numpy as np
    import PySide6
    from PIL import Image, ImageDraw, ImageFont
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QCursor, QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    import app
    from win_clipboard import current_sequence

    assert Path(app.__file__).resolve().parent == gui
    qt = QApplication([])
    assert qt.platformName() == 'windows'
    image = Image.new('RGB', (1120, 540), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts/malgun.ttf'), 42)
    draw.text((70, 100), '이름: 김민준', fill='black', font=font)
    draw.text((70, 220), '이메일: sample.notice@example.net', fill='black', font=font)
    synthetic = args.work / 'synthetic-name-email.png'
    image.save(synthetic)
    w = app.Window()
    report = dict(python=sys.version.split()[0], pyside=PySide6.__version__,
                  application_sha256=sha((root / 'application.sha256').read_bytes()),
                  flow_view_sha256=sha((gui / 'flow_view.py').read_bytes()),
                  input_sha256=sha(synthetic.read_bytes()), input_kind='generated synthetic', steps=[])

    def wait(predicate):
        until = time.monotonic() + 120
        while not predicate():
            if time.monotonic() > until:
                raise TimeoutError(w.status.text())
            QApplication.processEvents()
            time.sleep(.01)

    def ready():
        if w.session.analysis_state == 'failed':
            raise AssertionError(w.status.text())
        return (w.session.result is not None and not w.fresh.active and w.copy_button.isEnabled()
                and w.session.result_token == w.session.output_token())

    def rgb(qimage):
        qimage = qimage.convertToFormat(QImage.Format.Format_RGB888)
        return np.frombuffer(qimage.constBits(), np.uint8).reshape(qimage.height(), qimage.bytesPerLine())[:, :qimage.width()*3].reshape(qimage.height(), qimage.width(), 3).copy()

    try:
        w.show()
        assert QTest.qWaitForWindowExposed(w)
        QTest.mouseClick(w.compact.settings_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(w.compact.individual_button, Qt.MouseButton.LeftButton)
        sequence = current_sequence()
        w.open_image(str(synthetic.resolve()))
        wait(ready)
        session, tree = w.session, w.tree
        assert sorted(c['type'] for c in session.doc.candidates) == ['EMAIL', 'NAME']
        rows = {tree.topLevelItem(i).text(0): tree.topLevelItem(i)
                for i in range(tree.topLevelItemCount())}
        item, vp = rows['EMAIL'], tree.viewport()
        cid = item.data(0, Qt.ItemDataRole.UserRole)
        rect = tree.visualItemRect(item)
        outer = rect.adjusted(2, 2, -3, -4)
        box = QRect(outer.left()+12, outer.center().y()-10, 20, 20)
        QCursor.setPos(w.flow.title.mapToGlobal(w.flow.title.rect().center()))
        QTest.qWait(90)
        checked_mark = vp.grab(box).toImage()
        all_result = session.result.copy()
        masks = {key: value.astype(bool) for key, value in session.plan.masks.items()}
        doc, generation = session.doc, session.generation
        for label, point, checked in [
            ('checkbox-off', box.center(), False), ('row-on', rect.center(), True),
            ('row-off', rect.center(), False), ('checkbox-on', box.center(), True)]:
            QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=point)
            assert session.result is None and not w.copy_button.isEnabled()
            wait(ready)
            QCursor.setPos(w.flow.title.mapToGlobal(w.flow.title.rect().center()))
            QTest.qWait(90)
            assert item.checkState(0) == (Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            assert (cid in session.selected) == checked
            assert (vp.grab(box).toImage() == checked_mark) == checked
            assert session.doc is doc and session.generation == generation
            assert current_sequence() == sequence
            expected = all_result if checked else doc.rgb
            assert np.array_equal(session.result[masks[cid]], expected[masks[cid]])
            pixmap = next(x for x in w.result_view.scene().items() if hasattr(x, 'pixmap')).pixmap()
            assert np.array_equal(rgb(pixmap.toImage()), session.result)
            report['steps'].append(dict(action=label, checked=checked, selected=len(session.selected),
                                        preview_pixel_match=True, clipboard_unchanged=True))
        # Return to name-only masking, then read the published Windows DIB pixels.
        QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=box.center())
        wait(ready)
        w.copy_action()
        wait(lambda: w.receipt is not None)
        user, kernel = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
        user.OpenClipboard.argtypes = [W.HWND]
        user.GetClipboardData.argtypes = [W.UINT]
        user.GetClipboardData.restype = W.HANDLE
        user.GetClipboardOwner.restype = W.HWND
        kernel.GlobalLock.argtypes = [W.HANDLE]
        kernel.GlobalLock.restype = ctypes.c_void_p
        kernel.GlobalUnlock.argtypes = [W.HANDLE]
        assert user.GetClipboardOwner() == int(w.winId())
        assert user.OpenClipboard(int(w.winId()))
        try:
            handle = user.GetClipboardData(8)
            pointer = kernel.GlobalLock(handle)
            try:
                header = ctypes.string_at(pointer, 40)
                size, width, height, planes, bits, compression = struct.unpack_from('<IiiHHI', header)
                assert (size, width, height, planes, bits, compression) == (40, 1120, 540, 1, 24, 0)
                stride = (width*3+3)&~3
                pixels = ctypes.string_at(pointer+40, stride*height)
                copied = np.frombuffer(pixels, np.uint8).reshape(height, stride)[:, :width*3].reshape(height, width, 3)[::-1, :, ::-1]
                assert np.array_equal(copied, session.result)
            finally:
                kernel.GlobalUnlock(handle)
        finally:
            user.CloseClipboard()
        report['copy'] = dict(format='Windows CF_DIB', width=width, height=height,
                              different_pixels=0, selected_types=['NAME'],
                              result_rgb_sha256=sha(session.result.tobytes()))
        report['status'] = 'pass'
    finally:
        w.close()
        wait(lambda: not w.isVisible() and w.fresh.finished.is_set())
        QApplication.processEvents()
        (args.work / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
