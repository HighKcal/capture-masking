"""Save only the explicitly supplied private Xvfb test display."""
import sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
image = app.primaryScreen().grabWindow(0).toImage()
assert image.save(sys.argv[1])
