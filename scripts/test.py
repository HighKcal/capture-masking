"""Run public synthetic tests; saved-case tests require separate private fixtures."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    'gui': ('src/gui', ['test_capture_backend', 'test_capture_input', 'test_capture_notice',
        'test_capture_overlay', 'test_fresh_storage', 'test_gui07_input', 'test_clipboard', 'test_gui03_fixture']),
    'coordinates': ('src/ocr-coordinate-refinement-v0', ['test_refine']),
    'masks': ('src/ocr-coordinate-refinement-v1', ['test_method']),
    'labels': ('src/gui', ['test_renderer', 'test_pixels']),
    'layout': ('src/gui', ['test_layout']),
}
SAVED = ['test_core', 'test_compact_window', 'test_flow_state', 'test_gui03_app',
         'test_gui07_modes', 'test_individual_preview', 'test_capture_copy']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('public', 'saved', 'private-geometry', *GROUPS), default='public')
    args = parser.parse_args()
    selected = list(GROUPS.items()) if args.suite == 'public' else (
        [('gui', ('src/gui', SAVED))] if args.suite == 'saved' else
        [('contact_geometry', ('src/contact-coordinate-fix-v0', ['test_geometry']))]
        if args.suite == 'private-geometry' else [(args.suite, GROUPS[args.suite])])
    failures = []
    for group, (source, modules) in selected:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', QT_QPA_PLATFORM='offscreen')
        paths = [ROOT / source, ROOT / 'src/gui', ROOT / 'tests/support', ROOT / 'tests' / group]
        env['PYTHONPATH'] = os.pathsep.join(str(path) for path in paths)
        print(f'Running {group}: {", ".join(modules)}', flush=True)
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'unittest', *modules],
                                cwd=ROOT / 'tests' / group, env=env)
        if result.returncode:
            failures.append(group)
    if failures:
        print('FAILED suites: ' + ', '.join(failures), file=sys.stderr)
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
