"""Launch the Windows app from the source checkout, or inspect prerequisites."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
GUI = ROOT / 'src/gui'
REQUIRED = (
    'src/gui/catalog.json',
    'src/gui/flow_icons/tick.svg',
    'src/account-field-link-v1/METHOD_FREEZE.json',
    'src/text-detection-ab-v0/models.json',
    'src/ocr-adapters-v0/preparation/rapid-assets.json',
    'src/ocr-ner-link-v0/results/evaluation/ocr-run.json',
)


def check():
    """Report prerequisites without importing the GUI, reading images or downloading."""
    packages = ('numpy', 'PIL', 'PySide6', 'cv2')
    missing = [name for name in REQUIRED if not (ROOT / name).is_file()]
    cache = Path(os.environ.get('LOCALAPPDATA', '.')) / 'capture-masking'
    workers = ('ocr-adapters-v0/env-rapid/Scripts/python.exe', 'TXT-01/venv/Scripts/python.exe')
    return {
        'windows': sys.platform == 'win32',
        'missing_files': missing,
        'missing_packages': [name for name in packages if importlib.util.find_spec(name) is None],
        'missing_worker_interpreters': [name for name in workers if not (cache / name).is_file()],
        'scope': 'Presence check only; model/source digests are checked by the engine at runtime.',
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Report missing runtime prerequisites without starting the app')
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument('--image', help='Open an opaque RGB/RGBA PNG')
    inputs.add_argument('--case', help='Open a privately prepared saved synthetic case')
    parser.add_argument('--analysis-mode', choices=('resident-ner', 'isolated'), default='resident-ner')
    args = parser.parse_args(argv)
    report = check()
    ready = report['windows'] and not any(report[key] for key in
        ('missing_files', 'missing_packages', 'missing_worker_interpreters'))
    if args.check or not ready:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if not ready:
            print('Runtime preparation is required. See docs/development.md.', file=sys.stderr)
        return 0 if ready else 2
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(GUI))
    forwarded = ['--analysis-mode', args.analysis_mode]
    if args.image:
        forwarded += ['--image', args.image]
    if args.case:
        forwarded += ['--case', args.case]
    sys.argv = [str(GUI / 'app.py'), *forwarded]
    runpy.run_path(str(GUI / 'app.py'), run_name='__main__')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
