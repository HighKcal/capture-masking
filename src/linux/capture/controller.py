"""X11 RAM capture or Wayland ScreenCast portal, followed by the same region selector.

The Wayland backend uses a single PipeWire frame; it does not invoke the GNOME
Screenshot UI, write an unmasked screenshot file, or change the clipboard.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
from dataclasses import dataclass
from pathlib import Path
import time
import uuid
import numpy as np
from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication, QToolTip, QWidget
import linux.capture.backend as backend
from linux.capture.input import CapturedInput
from linux.runtime.request_protocol import digest, MAX_PIXELS, MAX_SIDE
from linux.output.linux_clipboard import image_rgb


@dataclass(frozen=True)
class RasterSize:
    width: int
    height: int


@dataclass(frozen=True)
class ScreenBinding:
    monitor: RasterSize
    viewport: tuple
    stamp: str
    source: str

    @property
    def generation(self):
        return digest(self.metadata())

    def metadata(self):
        return dict(backend=self.source, display_stamp=self.stamp,
                    coordinate_origin='selected_frame_top_left', viewport=list(self.viewport))


class SelectionOverlay(QWidget):
    confirmed = Signal(object)
    cancelled = Signal(str)
    painted = Signal()

    def __init__(self, frame, binding, attempt_id, *, validator):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        if (frame.dtype != np.uint8 or frame.shape != (binding.monitor.height, binding.monitor.width, 3)
                or not frame.flags.c_contiguous):
            raise backend.CaptureError('capture RGB is invalid')
        h, w, _ = frame.shape
        # This is the only full-frame Qt buffer. It is detached before the
        # acquisition future and numpy buffer are released.
        self.image = QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_RGB888).copy()
        if self.image.isNull() or (self.image.width(), self.image.height()) != (w, h):
            raise backend.CaptureError('capture display allocation failed')
        self.binding, self.attempt_id, self.validator = binding, attempt_id, validator
        self.start_point = None
        self.pixel_box = None
        self.dragging = False
        self.armed = False
        self.ending = False
        self.first_paint = False
        self.viewport_at_arm = None
        self.selection_started = None
        self.selection_error = ''
        self.setAccessibleDescription('드래그를 놓으면 캡처 · 전체 화면은 Ctrl+A 후 Enter · Esc 취소')
        self.setWindowTitle('가림캡처 · 캡처 영역 선택')
        self.focus_icon = QIcon(str(_APP_ROOT / 'assets/linux/gui/flow_icons/overlay-focus.svg'))
        self.hud_font = QFont('Noto Sans CJK KR')
        self.hud_font.setPixelSize(13)
        self.hud_font.setWeight(QFont.Weight.Medium)
        self.hud_bold = QFont(self.hud_font)
        self.hud_bold.setPixelSize(16)
        self.hud_bold.setBold(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

    def transform(self):
        return backend.RasterTransform(self.width(), self.height(), self.image.width(), self.image.height())

    def ready(self):
        if self.ending or self.armed or not self.first_paint or not self.isActiveWindow():
            return False
        if (not self.validator(self.binding)
                or (self.width(), self.height()) != self.binding.viewport):
            raise backend.CaptureError('overlay coverage changed')
        self.viewport_at_arm = (self.width(), self.height())
        self.armed = True
        self.selection_started = time.perf_counter()
        self.update()
        return True

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(QRectF(0, 0, self.width(), self.height()), self.image,
                          QRectF(0, 0, self.image.width(), self.image.height()))
        w, h = self.width(), self.height()
        shade = QColor(23, 28, 44, 112)
        selection = QRectF()
        if self.pixel_box:
            left, top, right, bottom = self.transform().pixels_to_viewport(self.pixel_box)
            selection = QRectF(left, top, right - left, bottom - top)
            for outside in (QRectF(0, 0, w, top), QRectF(0, bottom, w, h-bottom),
                            QRectF(0, top, left, bottom-top), QRectF(right, top, w-right, bottom-top)):
                painter.fillRect(outside, shade)
            self.paint_selection(painter, selection)
        else:
            painter.fillRect(self.rect(), shade)
        self.paint_instructions(painter, selection)
        painter.end()
        if not self.first_paint:
            self.first_paint = True
            self.painted.emit()

    def paint_selection(self, painter, selection):
        # Paint onto the overlay only. accept_selection copies the untouched input QImage.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor('#4640b8'), 2))
        painter.drawRect(selection)
        painter.setPen(QPen(QColor('#4640b8'), 1))
        painter.setBrush(QColor('white'))
        for corner in (selection.topLeft(), selection.topRight(), selection.bottomLeft(), selection.bottomRight()):
            painter.drawRect(QRectF(corner.x()-3, corner.y()-3, 6, 6))
        x0, y0, x1, y1 = self.pixel_box
        size = f'{x1-x0} × {y1-y0} px'
        painter.setFont(self.hud_bold)
        width = painter.fontMetrics().horizontalAdvance(size) + 24
        x = max(0, min(selection.left(), self.width()-width))
        y = selection.top()-38 if selection.top() >= 38 else min(self.height()-32, selection.top()+7)
        badge = QRectF(x,y,width,32)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#302b86'))
        painter.drawRoundedRect(badge,5,5)
        painter.setPen(QColor('white'))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, size)

    def paint_instructions(self, painter, selection):
        width = min(500, max(1, self.width()-16))
        panel = QRectF((self.width()-width)/2, min(36, self.height()/12), width, 62)
        if not selection.isEmpty() and self.dragging and panel.intersects(selection):
            panel.moveBottom(self.height()-12)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#171c2c'))
        painter.drawRoundedRect(panel,10,10)
        self.focus_icon.paint(painter, int(panel.x()+18), int(panel.center().y()-12), 24, 24)
        text = panel.adjusted(56, 4, -78, -4)
        painter.setPen(QColor('white'))
        painter.setFont(self.hud_bold)
        title = '놓으면 캡처' if self.armed else '정지 화면 준비 중'
        if self.pixel_box and not self.dragging:
            title = 'Enter로 전체 화면 캡처'
        elif self.selection_error:
            title = '영역을 다시 선택하세요'
        painter.drawText(text.adjusted(0,0,0,-24), Qt.AlignmentFlag.AlignVCenter, title)
        painter.setFont(self.hud_font)
        subtitle = self.selection_error or '주 모니터 · 선택 범위를 드래그하세요.  전체 화면 Ctrl+A'
        painter.drawText(text.adjusted(0,23,0,0), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, int(text.width())))
        painter.drawText(panel.adjusted(0,0,-18,0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, 'Esc  취소')

    def mousePressEvent(self, event):
        if not self.armed or self.ending or event.button() != Qt.MouseButton.LeftButton:
            return
        self.start_point = (event.position().x(), event.position().y())
        self.pixel_box = None
        self.dragging = True
        self.set_selection_error('')
        self.update()

    def mouseMoveEvent(self, event):
        if not self.dragging or self.ending:
            return
        self.choose((event.position().x(), event.position().y()))

    def choose(self, end):
        error = ''
        try:
            box = self.transform().selection_to_pixels(self.start_point, end)
            x0, y0, x1, y1 = box
            if x1-x0 > MAX_SIDE or y1-y0 > MAX_SIDE or (x1-x0)*(y1-y0) > MAX_PIXELS:
                self.pixel_box = None
                error = '입력 한도를 넘었어요. 더 작은 영역을 선택하세요.'
            else:
                self.pixel_box = box
        except backend.SelectionError:
            self.pixel_box = None
            error = '화면 안에서 너비와 높이가 있는 영역을 드래그하세요.'
        self.set_selection_error(error)
        self.update()

    def set_selection_error(self, message):
        if self.selection_error != message:
            self.selection_error = message
            self.setAccessibleDescription(
                message + ' · Esc 취소' if message else
                '드래그를 놓으면 캡처 · 전체 화면은 Ctrl+A 후 Enter · Esc 취소')

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.dragging:
            self.choose((event.position().x(), event.position().y()))
            self.dragging = False
            self.accept_selection()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.abort('cancelled')
        elif (event.key() == Qt.Key.Key_A and event.modifiers() & Qt.KeyboardModifier.ControlModifier
              and self.armed and not self.dragging and not self.ending):
            # The last physical pixel is not an outer edge pointer position.
            # Explicit selection makes all [0,width) x [0,height) reachable.
            self.start_point = (0.0, 0.0)
            self.choose((float(self.width()), float(self.height())))
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.pixel_box and self.armed and not self.dragging:
            self.accept_selection()
        else:
            super().keyPressEvent(event)

    def accept_selection(self):
        if self.ending or not self.armed or self.dragging or self.pixel_box is None:
            return
        try:
            if (not self.isActiveWindow() or not self.validator(self.binding)
                    or self.viewport_at_arm != (self.width(), self.height())
                    or (self.width(), self.height()) != self.binding.viewport):
                self.abort('screen_changed')
                return
            x0, y0, x1, y1 = self.pixel_box
            crop = self.image.copy(x0, y0, x1-x0, y1-y0)
            if crop.isNull() or (crop.width(), crop.height()) != (x1-x0, y1-y0):
                raise backend.CaptureError('crop allocation failed')
            rows = np.frombuffer(crop.constBits(), dtype=np.uint8).reshape(crop.height(), crop.bytesPerLine())
            selected = rows[:, :crop.width()*3].reshape(crop.height(), crop.width(), 3)
            metadata = dict(self.binding.metadata(), raster_size=[self.image.width(), self.image.height()],
                            viewport_size=[self.width(), self.height()], roi=list(self.pixel_box),
                            overlay_dpi=self.logicalDpiX(),
                            selection_seconds=time.perf_counter() - self.selection_started)
            payload = CapturedInput.from_rgb(selected, self.attempt_id, self.binding.generation, metadata)
            self.ending = True
            self.release_frame()
            self.confirmed.emit(payload)
        except Exception:
            self.abort('capture_failed')

    def release_frame(self):
        self.image = QImage()
        self.start_point = self.pixel_box = None
        self.dragging = self.armed = False

    def abort(self, reason):
        if not self.ending:
            self.ending = True
            self.release_frame()
            self.cancelled.emit(reason)

    def event(self, event):
        if hasattr(self, 'armed') and self.armed and not self.ending:
            if event.type() == QEvent.Type.WindowDeactivate:
                self.abort('focus_lost')
            elif event.type() in (QEvent.Type.ScreenChangeInternal, QEvent.Type.DevicePixelRatioChange):
                self.abort('screen_changed')
        return super().event(event)

    def closeEvent(self, event):
        if not self.ending:
            self.abort('cancelled')
        event.accept()


class CaptureFlow(QObject):
    finished = Signal(str, object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.attempt_id = None
        self.overlay = None
        self.closed = False
        self.hidden = []
        self.media = self.screen_capture = self.sink = None
        self.frame_pending = False
        self.previous_quit = None
        self._finishing = False
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(lambda: self.finish('capture_timeout'))
        self.watchdog = QTimer(self)
        self.watchdog.setInterval(100)
        self.watchdog.timeout.connect(self.check_screen)

    @property
    def active(self):
        return self.attempt_id is not None

    @property
    def quiet(self):
        return not self.active and self.screen_capture is None

    def display_stamp(self):
        values = []
        for screen in QGuiApplication.screens():
            rect = screen.geometry()
            values.append([screen.name(), rect.x(), rect.y(), rect.width(), rect.height(),
                           screen.devicePixelRatio(), screen.logicalDotsPerInch(), str(screen.orientation())])
        return digest(values)

    def start(self):
        if self.closed or self.active:
            return False
        self.attempt_id = uuid.uuid4().hex
        attempt = self.attempt_id
        self.stamp = self.display_stamp()
        self.screen = self.window.screen() or QGuiApplication.primaryScreen()
        self.previous_quit = QApplication.quitOnLastWindowClosed()
        QApplication.setQuitOnLastWindowClosed(False)
        QToolTip.hideText()
        self.hidden = [w for w in QApplication.topLevelWidgets() if w.isVisible()
                       and w.windowType() not in (Qt.WindowType.ToolTip, Qt.WindowType.Popup)]
        for widget in self.hidden:
            widget.hide()
        self.timeout.start(120000)
        self.watchdog.start()
        # Wait for the application's hide request to reach the compositor.
        QTimer.singleShot(180, lambda: self.acquire(attempt))
        return True

    def acquire(self, attempt):
        if attempt != self.attempt_id or self.closed:
            return
        try:
            platform = QGuiApplication.platformName()
            if platform.startswith('wayland'):
                from PySide6.QtMultimedia import QMediaCaptureSession, QScreenCapture, QVideoSink
                self.media = QMediaCaptureSession(self)
                self.screen_capture = QScreenCapture(self)
                self.sink = QVideoSink(self)
                self.media.setScreenCapture(self.screen_capture)
                self.media.setVideoSink(self.sink)
                self.screen_capture.setMaximumFrameRate(5.0)
                self.screen_capture.errorOccurred.connect(
                    lambda *_: self.finish('capture_permission_or_service_failed') if attempt == self.attempt_id else None)
                self.sink.videoFrameChanged.connect(lambda frame: self.received_frame(attempt, frame))
                self.screen_capture.start()
            elif platform == 'xcb':
                image = self.screen.grabWindow(0).toImage()
                self.show_frame(attempt, image, 'x11-qscreen')
            else:
                self.finish('capture_unavailable')
        except Exception:
            self.finish('capture_failed')

    def received_frame(self, attempt, frame):
        if attempt != self.attempt_id or self.frame_pending or not frame.isValid():
            return
        if frame.width() * frame.height() * 15 > 256 * 1024 * 1024:
            self.finish('capture_limit')
            return
        image = frame.toImage()
        if image.isNull():
            return
        self.frame_pending = True
        # Stop the video stream outside its frame callback before showing the selector.
        QTimer.singleShot(0, lambda: self.show_frame(attempt, image, 'wayland-pipewire'))

    def stop_media(self):
        capture, media, sink = self.screen_capture, self.media, self.sink
        self.screen_capture = self.media = self.sink = None
        if capture is not None:
            capture.blockSignals(True)
            capture.stop()
        if sink is not None:
            sink.blockSignals(True)
        if media is not None:
            media.setScreenCapture(None)
            media.setVideoSink(None)
        for obj in (capture, media, sink):
            if obj is not None:
                obj.deleteLater()

    def show_frame(self, attempt, image, source):
        if attempt != self.attempt_id or self.closed:
            return
        self.stop_media()
        try:
            if (image.isNull() or image.width() * image.height() * 15 > 256 * 1024 * 1024
                    or self.display_stamp() != self.stamp):
                raise backend.CaptureError('capture frame invalid')
            self.timeout.stop()
            frame = image_rgb(image)
            rect = self.screen.geometry()
            binding = ScreenBinding(RasterSize(image.width(), image.height()),
                                    (rect.width(), rect.height()), self.stamp, source)
            self.overlay = SelectionOverlay(frame, binding, attempt, validator=self.current)
            self.overlay.confirmed.connect(lambda payload: self.finish('confirmed', payload))
            self.overlay.cancelled.connect(self.finish)
            self.overlay.painted.connect(self.arm)
            self.overlay.winId()
            self.overlay.windowHandle().setScreen(self.screen)
            self.overlay.setGeometry(rect)
            self.overlay.showFullScreen()
            self.overlay.raise_()
            self.overlay.activateWindow()
            self.arm_deadline = time.monotonic() + 5
            QTimer.singleShot(25, self.arm)
        except Exception:
            self.finish('capture_failed')

    def current(self, binding):
        return self.active and binding.stamp == self.display_stamp()

    def arm(self):
        if not self.active or self.overlay is None or self.overlay.armed:
            return
        try:
            if self.overlay.ready():
                return
        except Exception:
            self.finish('screen_changed')
            return
        if time.monotonic() > getattr(self, 'arm_deadline', float('inf')):
            self.finish('capture_failed')
        else:
            QTimer.singleShot(25, self.arm)

    def check_screen(self):
        if self.active and self.display_stamp() != self.stamp:
            self.finish('screen_changed')

    def finish(self, reason, payload=None):
        if not self.active or self._finishing:
            return
        self._finishing = True
        self.timeout.stop()
        self.watchdog.stop()
        self.attempt_id = None
        self.stop_media()
        overlay, self.overlay = self.overlay, None
        if overlay is not None:
            overlay.ending = True
            overlay.release_frame()
            overlay.close()
            overlay.deleteLater()
        if not self.closed:
            for widget in self.hidden:
                widget.show()
            self.window.raise_()
            self.window.activateWindow()
        self.hidden.clear()
        if self.previous_quit is not None:
            QApplication.setQuitOnLastWindowClosed(self.previous_quit)
            self.previous_quit = None
        self.frame_pending = False
        self._finishing = False
        self.finished.emit(reason, payload)

    def shutdown(self):
        self.closed = True
        self.finish('cancelled')
        self.stop_media()


