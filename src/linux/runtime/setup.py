"""Prepare three pinned CPU environments. Downloads packages, never user images."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
import sys as _sys
_sys.path.insert(0, str(_APP_ROOT / 'src'))
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import urllib.request
import venv

ROOT = _APP_ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime-root', type=Path,
                        default=Path.home() / '.local/share/capture-masking/runtimes/linux-v0')
    parser.add_argument('--pip-runner', type=Path)
    args = parser.parse_args()
    if sys.platform != 'linux' or platform.machine() != 'x86_64' or sys.version_info[:2] != (3, 12):
        parser.error('Ubuntu x86-64 with Python 3.12 is required')
    base = args.runtime_root.absolute()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    runner = args.pip_runner or base / 'pip.pyz'
    if not runner.is_file():
        with urllib.request.urlopen('https://bootstrap.pypa.io/pip/pip.pyz', timeout=60) as response:
            data = response.read(5 * 1024 * 1024)
        with runner.open('xb') as stream:
            stream.write(data)
    paths = {}
    for role in ('gui', 'ocr', 'ner'):
        env = base / role
        if not (env / 'pyvenv.cfg').is_file():
            venv.EnvBuilder(with_pip=False).create(env)
        python = env / 'bin/python'
        subprocess.run([str(python), str(runner), 'install', '--disable-pip-version-check',
                        '--only-binary=:all:', '--extra-index-url', 'https://download.pytorch.org/whl/cpu',
                        '-r', str(_APP_ROOT / 'requirements' / (role + '.txt'))], check=True)
        subprocess.run([str(python), str(runner), 'check'], check=True)
        paths[role] = str(python)
    output = _APP_ROOT / 'runtime/linux-paths.json'
    temporary = _APP_ROOT / 'runtime/linux-paths.tmp'
    temporary.write_text(json.dumps(paths, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, output)
    print('Ready. Start with: python3 src/linux/runtime/launcher.py')


if __name__ == '__main__':
    main()
