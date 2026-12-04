"""An independent full-screen, synthetic-only target for native capture tests."""
import argparse
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtWidgets import QApplication, QWidget

parser = argparse.ArgumentParser()
parser.add_argument('--image', required=True)
parser.add_argument('--ready', required=True, type=Path)
args = parser.parse_args()
app = QApplication([])


class Desktop(QWidget):
    def __init__(self):
        super().__init__()
        self.image = QImage(args.image)
        self.counter = 0
        self.setWindowTitle('Synthetic capture target')
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(300)

    def tick(self):
        self.counter += 1
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#e8ecf4'))
        # Test fixture is always drawn at its native physical pixel size.
        painter.scale(1 / self.devicePixelRatioF(), 1 / self.devicePixelRatioF())
        painter.drawImage(80, 120, self.image)
        painter.fillRect(0, 0, 32, 32, QColor('white' if self.counter % 2 else 'black'))
        if self.width() * self.devicePixelRatioF() >= 1360 and self.height() * self.devicePixelRatioF() >= 840:
            args.ready.write_text(str((self.width(), self.height())))


view = Desktop()
view.setGeometry(app.primaryScreen().geometry())
view.showFullScreen()
app.exec()
