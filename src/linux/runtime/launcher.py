"""Ubuntu launcher. No model download, no automatic clipboard write."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
import sys as _sys
_sys.path.insert(0, str(_APP_ROOT / 'src'))
import json
import os
from pathlib import Path
import sys

ROOT = _APP_ROOT


def main():
    if sys.platform != 'linux':
        raise SystemExit('This copy is for Ubuntu. Use the original build on Windows.')
    try:
        python = json.loads((_APP_ROOT / 'runtime/linux-paths.json').read_text())['gui']
    except (OSError, ValueError, KeyError):
        raise SystemExit('First run: python3 src/linux/runtime/setup.py') from None
    if not os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
        raise SystemExit('Open a terminal in your Ubuntu desktop to start the app.')
    from linux.runtime.verify import verify
    try:
        verify()
    except Exception as error:
        raise SystemExit('Linux runtime check failed. Run python3 src/linux/runtime/setup.py again.\n' + str(error)) from None
    if os.environ.get('WAYLAND_DISPLAY') and 'QT_QPA_PLATFORM' not in os.environ:
        os.environ['QT_QPA_PLATFORM'] = 'wayland;xcb'
    os.environ.setdefault('QT_MEDIA_BACKEND', 'ffmpeg')
    os.environ.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                      HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    os.execv(python, [python, '-B', '-X', 'utf8', str(_APP_ROOT / 'src/linux/start.py'), *sys.argv[1:]])


if __name__ == '__main__':
    main()
