"""Ubuntu launcher. No model download, no automatic clipboard write."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def main():
    if sys.platform != 'linux':
        raise SystemExit('This copy is for Ubuntu. Use the original build on Windows.')
    try:
        python = json.loads((ROOT / 'runtime/linux-paths.json').read_text())['gui']
    except (OSError, ValueError, KeyError):
        raise SystemExit('First run: python3 setup_linux.py') from None
    if not os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
        raise SystemExit('Open a terminal in your Ubuntu desktop to start the app.')
    from verify_linux import verify
    try:
        verify()
    except Exception as error:
        raise SystemExit('Linux runtime check failed. Run python3 setup_linux.py again.\n' + str(error)) from None
    if os.environ.get('WAYLAND_DISPLAY') and 'QT_QPA_PLATFORM' not in os.environ:
        os.environ['QT_QPA_PLATFORM'] = 'wayland;xcb'
    os.environ.setdefault('QT_MEDIA_BACKEND', 'ffmpeg')
    os.environ.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                      HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    os.execv(python, [python, '-B', '-X', 'utf8', str(ROOT / 'start.py'), *sys.argv[1:]])


if __name__ == '__main__':
    main()
