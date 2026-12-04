"""Independent desktop application: paste clipboard image without knowing its source."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QImage, QPixmap, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QLabel

parser = argparse.ArgumentParser()
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
app = QApplication([])
view = QLabel('Paste receiver — Ctrl+V')
view.setWindowTitle('Independent paste receiver')
view.resize(800, 550)
result = 1


def paste():
    global result
    image = app.clipboard().image().convertToFormat(QImage.Format.Format_RGB888)
    if not image.isNull():
        image.save(str(args.output))
        view.setPixmap(QPixmap.fromImage(image).scaled(view.size(), Qt.AspectRatioMode.KeepAspectRatio))
        result = 0
    QTimer.singleShot(150, app.quit)


shortcut = QShortcut(QKeySequence('Ctrl+V'), view)
shortcut.activated.connect(paste)
view.show()
view.activateWindow()
QTimer.singleShot(400, paste)
QTimer.singleShot(10000, app.quit)
app.exec()
raise SystemExit(result)
