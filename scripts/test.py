"""Run repository checks or the platform's scoped integration tests."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

# The public Windows embedded Python does not add the script directory to sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assemble

ROOT = assemble.ROOT
HISTORICAL = {'original': '1fe4794bccc278f5d4b6dd6f5899e08641d7aee3',
              'round3': '8f93051a889c82f749c5aff756f9be96d1f4962f',
              'pre-layout': '64511bc804776c7c5d0139399636ce3fa30aad78'}


def historical_export(version, output, platform='windows', assets_from=None):
    """Read immutable Git snapshots; no checkout or working-tree modification."""
    raw = subprocess.check_output(['git', 'archive', HISTORICAL[version]], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        manifest = json.load(archive.extractfile(f'packaging/{platform}/source-map.json'))
        if version != 'pre-layout' and manifest['version'] != version:
            raise ValueError('Historical snapshot version differs')
        for name, item in manifest['files'].items():
            data = archive.extractfile(item['repository_path']).read()
            if hashlib.sha256(data).hexdigest() != item['sha256'] or len(data) != item['bytes']:
                raise ValueError('Historical source differs: ' + name)
            path = output / assemble.relative(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    if assets_from is not None:
        for name, item in manifest.get('external_files', {}).items():
            original = assets_from / assemble.relative(name)
            with original.open('rb') as stream:
                value = hashlib.file_digest(stream, 'sha256').hexdigest()
            if value != item['sha256'] or original.stat().st_size != item['bytes']:
                raise ValueError('Historical asset differs: ' + name)
            destination = output / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('repository', 'windows-boundaries', 'linux-lifecycle'), default='repository')
    parser.add_argument('--work', type=Path, help='New directory for scoped test outputs')
    parser.add_argument('--assets-from', type=Path, help='Existing verified bundle for model/font pin checks; no inference is run by Windows boundary tests')
    args = parser.parse_args()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    if args.suite == 'repository':
        return subprocess.call([sys.executable, '-B', '-X', 'utf8', '-m', 'unittest',
            'discover', '-s', str(ROOT / 'tests/repository'), '-v'], cwd=ROOT, env=env)
    work = args.work.absolute() if args.work else Path(tempfile.mkdtemp(prefix='garim-tests-')) / 'run'
    work.mkdir(parents=True, exist_ok=False)
    print('Historical suite: commit ' + HISTORICAL['pre-layout'] + '; not a current-release GUI check.', flush=True)
    if args.suite == 'windows-boundaries':
        if sys.platform != 'win32':
            parser.error('windows-boundaries requires Windows and the GUI Python dependencies')
        if args.assets_from is None:
            parser.error('windows-boundaries requires --assets-from for real model-file hash checks')
        current = work / 'refactor/source'
        historical_export('pre-layout', current, assets_from=args.assets_from)
        historical_export('original', work / 'PRIVATE-EVAL-20261123/publish-source')
        historical_export('round3', work / 'refactor/snapshots/round3-source')
        baseline = work / 'refactor/evidence/round3/test-gc/result.json'
        baseline.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / 'tests/fixtures/windows-round3-pins.json', baseline)
        command = [sys.executable, '-B', '-X', 'utf8', str(current / 'validation/check_refactor_round4.py'),
                   '--app-root', str(current), '--work', str(work / 'result'), '--stage', 'all']
    else:
        if sys.platform != 'linux':
            parser.error('linux-lifecycle requires Linux and the platform dependencies')
        current = work / 'source'
        historical_export('pre-layout', current, platform='linux')
        command = [sys.executable, '-B', '-X', 'utf8', str(current / 'tests/check_lifecycle.py'),
                   '--output', str(work / 'lifecycle.json')]
    print('Test records: ' + str(work), flush=True)
    return subprocess.call(command, env=env)


if __name__ == '__main__':
    raise SystemExit(main())
