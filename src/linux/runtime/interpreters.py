"""Interpreter paths written by setup_linux.py; preserve the venv symlink itself."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
import json
from pathlib import Path

ROOT = _APP_ROOT


def python_for(role):
    config = _APP_ROOT / 'runtime/linux-paths.json'
    if not config.is_file():
        raise RuntimeError('Run python3 setup_linux.py before starting the application')
    paths = json.loads(config.read_text(encoding='utf-8'))
    path = Path(paths[role])
    if not path.is_absolute() or not path.is_file() or path.name != 'python':
        raise RuntimeError('Invalid Linux runtime path')
    return path
