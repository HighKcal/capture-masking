"""Launch an assembled Windows or Linux tree; inspect it with --check."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('source_assembly', ROOT / 'scripts/assemble.py')
assembly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assembly)


def inspect(platform, app_root):
    manifest, _ = assembly.verified_files(platform)
    missing, changed = [], []
    # Historical build notes/index are replaced when a fresh release is built.
    required = {name: item for name, item in manifest['files'].items()
                if name.startswith(('src/', 'config/', 'assets/', 'models/'))}
    required.update(manifest.get('external_files', {}))
    for name, item in required.items():
        path = app_root / name
        if not path.is_file():
            missing.append(name)
            continue
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != item['sha256']:
            changed.append(name)
    runtime = app_root / ('runtime/gui/python.exe' if platform == 'windows' else 'runtime/linux-paths.json')
    if not runtime.is_file():
        missing.append(runtime.relative_to(app_root).as_posix())
    return {'platform': platform, 'source_version': manifest['version'], 'app_root': str(app_root),
            'missing': missing, 'changed': changed,
            'host_supported': (sys.platform == 'win32') if platform == 'windows' else sys.platform == 'linux'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=('windows', 'linux'),
                        default='windows' if sys.platform == 'win32' else 'linux')
    parser.add_argument('--app-root', type=Path)
    parser.add_argument('--check', action='store_true')
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument('--image')
    inputs.add_argument('--case')
    args = parser.parse_args()
    app_root = (args.app_root or ROOT / '.local' / args.platform).absolute()
    report = inspect(args.platform, app_root)
    ready = report['host_supported'] and not report['missing'] and not report['changed']
    if args.check or not ready:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if not ready:
            print('Prepare a platform bundle first; see docs/development.md.', file=sys.stderr)
        return 0 if ready else 2
    if args.platform == 'windows':
        command = [str(app_root / 'runtime/gui/python.exe'), '-B', '-X', 'utf8', str(app_root / 'src/windows/start.py')]
    else:
        command = [sys.executable, '-B', '-X', 'utf8', str(app_root / 'src/linux/runtime/launcher.py')]
    if args.image:
        command.extend(['--image', args.image])
    if args.case:
        command.extend(['--case', args.case])
    return subprocess.call(command, cwd=app_root)


if __name__ == '__main__':
    raise SystemExit(main())
