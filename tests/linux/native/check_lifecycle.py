"""Actual Linux process-group death and storage integrity tests; synthetic files only."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
from process_group import ManagedProcess, arm_parent_death, group_active_count
from linux_files import workers_quiet, reap, open_regular


def wait(predicate, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError('lifecycle timeout')


def fixture(mode, directory):
    if mode == 'supervisor':
        from fresh_storage import Storage
        storage = Storage(directory / 'sessions')
        request = storage.session_dir / 'request-test'
        request.mkdir(mode=0o700)
        process = ManagedProcess([sys.executable, '-B', __file__, '--mode', 'worker', '--directory', str(request)],
                                 request, os.environ)
        (directory / 'supervisor.json').write_text(json.dumps(dict(pgid=process.pid, session=str(storage.session_dir))))
    else:
        arm_parent_death()
        if mode == 'worker':
            assert sys.stdin.buffer.readline(4) == b'GO\n'
            subprocess.Popen([sys.executable, '-B', __file__, '--mode', 'child', '--directory', str(directory)],
                             env=dict(os.environ, CAPTURE_MASKING_PARENT_PID=str(os.getpid())))
        (directory / (mode + '.pid')).write_text(str(os.getpid()))
    while True:
        if mode != 'supervisor':
            (directory / (mode + '.tick')).write_text(str(time.monotonic()))
        time.sleep(.025)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=('worker', 'child', 'supervisor'))
    parser.add_argument('--directory', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.mode:
        fixture(args.mode, args.directory)
        return
    results = []
    with tempfile.TemporaryDirectory(prefix='garim-lifecycle-') as name:
        directory = Path(name)
        request = directory / 'normal'
        request.mkdir(mode=0o700)
        process = ManagedProcess([sys.executable, '-B', __file__, '--mode', 'worker', '--directory', str(request)],
                                 request, os.environ)
        try:
            wait(lambda: (request / 'child.pid').is_file())
            assert process.active_count() == 2
            assert not workers_quiet(directory), 'live group must block cleanup'
            process.cancel()
            wait(lambda: process.finished)
            process.close()
            assert group_active_count(process.pid) == 0
            assert workers_quiet(directory)
            results.append(dict(case='cancel', root_and_child_stopped=True))
        finally:
            if not process.finished:
                process.cancel()
                wait(lambda: process.finished)
                process.close()

        supervisor_dir = directory / 'crash'
        supervisor_dir.mkdir(mode=0o700)
        supervisor = subprocess.Popen([sys.executable, '-B', __file__, '--mode', 'supervisor',
                                       '--directory', str(supervisor_dir)])
        try:
            wait(lambda: (supervisor_dir / 'supervisor.json').is_file())
            record = json.loads((supervisor_dir / 'supervisor.json').read_text())
            session = Path(record['session'])
            wait(lambda: (session / 'request-test/child.pid').exists())
            assert reap(supervisor_dir / 'sessions') == 0, 'live GUI session was reaped'
            supervisor.kill()
            supervisor.wait(timeout=5)
            # Immediately attempt cleanup. Live workers are either already killed
            # by PDEATHSIG, or their group receipt must defer removal.
            count = reap(supervisor_dir / 'sessions')
            if count:
                assert group_active_count(record['pgid']) == 0
            wait(lambda: group_active_count(record['pgid']) == 0)
            if not count:
                count = reap(supervisor_dir / 'sessions')
            assert count == 1 and not session.exists()
            results.append(dict(case='parent_sigkill', root_and_child_stopped=True, stale_session_reaped=True))
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait()

        # Never accept a symlink or a hardlink as an image/session input.
        original = directory / 'original'
        original.write_bytes(b'synthetic protected file')
        symlink = directory / 'symlink'
        symlink.symlink_to(original)
        hardlink = directory / 'hardlink'
        os.link(original, hardlink)
        for path in (symlink, hardlink):
            try:
                with open_regular(path):
                    pass
            except (ValueError, OSError):
                pass
            else:
                raise AssertionError('redirected input accepted')
        assert original.read_bytes() == b'synthetic protected file'
        results.append(dict(case='redirected_file', symlink_and_hardlink_rejected=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2))
    print(json.dumps(results))


if __name__ == '__main__':
    main()
