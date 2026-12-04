"""Check the configured Linux interpreters and installed package versions, without models."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
import sys as _sys
_sys.path.insert(0, str(_APP_ROOT / 'src'))
import json
from pathlib import Path
import subprocess
import sys

ROOT = _APP_ROOT
PROBE = '''import importlib.metadata as m,json,platform,sys
names=json.loads(sys.argv[1])
print(json.dumps(dict(python=list(sys.version_info[:2]),machine=platform.machine(),
                     packages={name:m.version(name) for name in names})))'''


def verify():
    paths = json.loads((_APP_ROOT / 'runtime/linux-paths.json').read_text(encoding='utf-8'))
    result = {}
    for role in ('gui', 'ocr', 'ner'):
        expected = dict(line.strip().split('==', 1) for line in
                        (_APP_ROOT / 'requirements' / (role + '.txt')).read_text().splitlines() if line.strip())
        reply = subprocess.run([paths[role], '-I', '-B', '-c', PROBE, json.dumps(list(expected))],
                               capture_output=True, text=True, timeout=30, check=True)
        actual = json.loads(reply.stdout)
        if (actual['python'] != [3, 12] or actual['machine'] != 'x86_64'
                or actual['packages'] != expected):
            raise RuntimeError('Runtime versions changed: ' + role + '. Run python3 src/linux/runtime/setup.py again.')
        result[role] = actual
    return result


if __name__ == '__main__':
    print(json.dumps(verify(), indent=2))
