"""Launch the platform GUI from the bundled src tree."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[2]
import sys as _sys
_sys.path.insert(0, str(_APP_ROOT / 'src'))
import runpy
import sys
from pathlib import Path

directory = _APP_ROOT / 'src/windows'
sys.path.insert(0, str(directory))
runpy.run_path(str(_APP_ROOT / 'src/windows/gui/window.py'), run_name='__main__')
