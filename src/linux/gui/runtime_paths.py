"""Interpreter paths written by setup_linux.py; preserve the venv symlink itself."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def python_for(role):
    config = ROOT / 'runtime/linux-paths.json'
    if not config.is_file():
        raise RuntimeError('Run python3 setup_linux.py before starting the application')
    paths = json.loads(config.read_text(encoding='utf-8'))
    path = Path(paths[role])
    if not path.is_absolute() or not path.is_file() or path.name != 'python':
        raise RuntimeError('Invalid Linux runtime path')
    return path
