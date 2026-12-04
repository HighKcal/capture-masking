"""User-triggered Qt image clipboard; the running application owns the pixels."""
from dataclasses import dataclass
import hashlib
import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtGui import QGuiApplication, QImage


class ClipboardError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Receipt:
    width: int
    height: int
    rgb_sha256: str


def image_rgb(image):
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    if image.isNull():
        raise ClipboardError('clipboard_empty')
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())
    return rows[:, :image.width() * 3].reshape(image.height(), image.width(), 3).copy()


def _clipboard():
    app = QGuiApplication.instance()
    if app is None or QThread.currentThread() != app.thread():
        raise ClipboardError('clipboard_wrong_thread')
    return app.clipboard()


def current_sequence():
    raise ClipboardError('automatic_copy_disabled')


def publish_rgb(rgb, hwnd=None, *, expected_sequence=None):
    if expected_sequence is not None:
        raise ClipboardError('automatic_copy_disabled')
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3):
        raise ClipboardError('clipboard_invalid_image')
    pixels = np.ascontiguousarray(rgb)
    height, width, _ = pixels.shape
    image = QImage(pixels.data, width, height, pixels.strides[0], QImage.Format.Format_RGB888).copy()
    if image.isNull():
        raise ClipboardError('clipboard_allocation_failed')
    receipt = Receipt(width, height, hashlib.sha256(pixels.tobytes()).hexdigest())
    _clipboard().setImage(image)
    verify_current(receipt)
    return receipt


def verify_current(receipt):
    clipboard = _clipboard()
    if not clipboard.ownsClipboard():
        raise ClipboardError('clipboard_changed')
    image = clipboard.image()
    if (image.width(), image.height()) != (receipt.width, receipt.height):
        raise ClipboardError('clipboard_changed')
    if hashlib.sha256(image_rgb(image).tobytes()).hexdigest() != receipt.rgb_sha256:
        raise ClipboardError('clipboard_changed')
    return True
