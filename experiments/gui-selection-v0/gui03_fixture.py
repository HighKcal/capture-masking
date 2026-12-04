"""RAM-only primary-screen fixtures for GUI-03 native pixel checks.

Run with the existing GUI Python and `-B gui03_fixture.py --scene grid`.
The 1/2/3 keys select grid/text/blank. Escape closes the window.
"""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget


TITLE = 'GUI-03 · 합성 캡처 시험 화면'
SCENES = ('grid', 'text', 'blank')
BLANK_RGB = (236, 240, 244)
TEXT_ROI = (120, 120, 1100, 860)
# This is the q020 path and SHA-256 in catalog.json.
Q020_PATH = Path(__file__).resolve().parent.parent / 'ocr-fixtures-v1/sealed/eval/images/q020.png'
Q020_SHA256 = '19c3e562473ff80c4dfbd447975866784041be103ebbf706d272cb8cc465f29d'
_GRID_EDGES = ((251, 84, 24), (34, 219, 110), (65, 126, 250), (215, 47, 208))
_GRID_CORNERS = ((255, 255, 0), (0, 255, 255), (255, 0, 255), (20, 20, 20))


def scene_roi(width, height, scene='grid'):
    """Known half-open physical ROI, relative to the monitor's top left."""
    if type(width) is not int or type(height) is not int or width < 1 or height < 1:
        raise ValueError('positive integer raster dimensions required')
    if scene not in SCENES:
        raise ValueError('unknown fixture scene')
    if scene == 'text':
        if width < TEXT_ROI[2] or height < TEXT_ROI[3]:
            raise ValueError('text scene needs at least 1100 × 860 physical pixels')
        return TEXT_ROI
    return min(120, width // 4), min(120, height // 4), min(420, width), min(360, height)


def _q020_pixels():
    data = Q020_PATH.read_bytes()
    if hashlib.sha256(data).hexdigest() != Q020_SHA256:
        raise ValueError('q020 fixture SHA-256 differs from the catalog')
    with Image.open(BytesIO(data), formats=('PNG',)) as image:
        if image.mode != 'RGB' or image.size != (980, 740) or image.n_frames != 1:
            raise ValueError('q020 fixture is not the expected RGB8 PNG')
        return np.array(image, dtype=np.uint8)


def make_frame(width, height, scene='grid'):
    """Build one deterministic RGB8 raster in memory, without the mode banner."""
    left, top, right, bottom = scene_roi(width, height, scene)
    frame = np.empty((height, width, 3), dtype=np.uint8)
    if scene == 'grid':
        x, y = np.arange(width), np.arange(height)[:, None]
        frame[..., 0] = (17 + 3 * x) % 256
        frame[..., 1] = (29 + 5 * y) % 256
        frame[..., 2] = (53 + 41 * (x // 40)) % 256
        frame[150:180, 150:195] = (213, 43, 67)
        frame[195:225, 240:315] = (31, 185, 97)
        frame[250:310, 345:395] = (45, 99, 231)
        frame[0], frame[-1], frame[:, 0], frame[:, -1] = _GRID_EDGES
        frame[0, 0], frame[0, -1], frame[-1, 0], frame[-1, -1] = _GRID_CORNERS
    else:
        frame[:] = BLANK_RGB
        if scene == 'text':
            frame[top:bottom, left:right] = _q020_pixels()
    return frame


class FixtureWidget(QWidget):
    def __init__(self, width, height, scene='grid'):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(TITLE)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._raster = (width, height)
        self._image = QImage()
        self.scene = None
        self._mode_error = False
        self.set_scene(scene)

    def set_scene(self, scene):
        rgb = make_frame(*self._raster, scene)
        width, height = self._raster
        image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()
        if image.isNull():
            raise RuntimeError('cannot construct the fixture image')
        self._image, self.scene, self._mode_error = image, scene, False
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        try:
            dpr = painter.device().devicePixelRatioF()
            self._image.setDevicePixelRatio(dpr)
            # The source DPR matches the backing store. Each native RGB
            # sample paints to a single device pixel even at 125% scaling.
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.drawImage(QPointF(0, 0), self._image)
            width, height = self._raster
            if width >= 360 and height >= 240:
                banner = QRectF(16 / dpr, 12 / dpr, 322 / dpr, 32 / dpr)
                painter.fillRect(banner, QColor(15, 22, 34))
                painter.setPen(QColor(242, 246, 250))
                font = painter.font()
                font.setPixelSize(max(9, round(15 / dpr)))
                painter.setFont(font)
                label = f'합성 {self.scene.upper()}   1/2/3 전환   Esc 닫기'
                if self._mode_error:
                    label = f'장면 전환 실패   현재 {self.scene.upper()}'
                painter.drawText(banner, Qt.AlignmentFlag.AlignCenter, label)
        finally:
            painter.end()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        key = event.key() - Qt.Key.Key_1
        if not 0 <= key < len(SCENES):
            super().keyPressEvent(event)
            return
        if SCENES[key] != self.scene:
            try:
                self.set_scene(SCENES[key])
            except (OSError, ValueError, RuntimeError):
                self._mode_error = True
                self.update()


def main(argv=None):
    # These helpers inspect monitor/window geometry only. The fixture never
    # invokes capture_primary, reads desktop pixels or saves a frame.
    from capture_backend import CaptureError, native_window_rect, primary_monitor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', choices=SCENES, default='grid')
    arguments = parser.parse_args(argv)
    app = QApplication([sys.argv[0]])
    try:
        monitor = primary_monitor()
        screen = app.primaryScreen()
        if screen is None:
            raise RuntimeError('Qt did not identify a primary screen')
        widget = FixtureWidget(monitor.width, monitor.height, arguments.scene)
        widget.setGeometry(screen.geometry())
        widget.winId()
        widget.windowHandle().setScreen(screen)
        widget.showFullScreen()
        app.processEvents()
        if native_window_rect(int(widget.winId())) != monitor.rect:
            widget.close()
            raise RuntimeError('fixture window does not cover the native primary monitor')
    except (CaptureError, OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f'{error}\n')
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
