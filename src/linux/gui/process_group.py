"""Linux worker ownership: new process group, parent-death chain, drain before adoption."""
import os
import json
from pathlib import Path
import signal
import subprocess


class ProcessError(RuntimeError):
    def __init__(self, code, pending=None):
        self.code, self.pending = code, pending
        super().__init__(code)


def arm_parent_death():
    # Called in the child entry point, not in subprocess preexec_fn from a thread.
    import ctypes
    parent = int(os.environ['CAPTURE_MASKING_PARENT_PID'])
    if os.getppid() != parent or ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0):
        raise RuntimeError('worker_parent_lost')
    if os.getppid() != parent:
        os.kill(os.getpid(), signal.SIGKILL)


def group_active_count(pgid):
    count = 0
    for item in Path('/proc').iterdir():
        if not item.name.isdecimal():
            continue
        try:
            fields = (item / 'stat').read_text().rsplit(')', 1)[1].split()
            if int(fields[2]) == pgid and fields[0] not in {'Z', 'X'}:
                count += 1
        except (FileNotFoundError, ProcessLookupError):
            continue
    return count


class ManagedProcess:
    def __init__(self, command, cwd, env):
        self._closed = False
        self._process = None
        try:
            self._process = subprocess.Popen(
                command, cwd=cwd, env=dict(env, CAPTURE_MASKING_PARENT_PID=str(os.getpid())),
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True, close_fds=True,
            )
            self.pid = self._process.pid
            # Durable ownership receipt precedes GO. A crash reaper must wait for
            # this entire group to stop, even when the GUI owner is already dead.
            record = json.dumps(dict(schema='garim-process-group-v1', pgid=self.pid)).encode()
            fd = os.open(Path(cwd) / 'process-owner.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(record)
                stream.flush()
                os.fsync(stream.fileno())
            self._process.stdin.write(b'GO\n')
            self._process.stdin.close()
        except (OSError, ValueError):
            if self._process is not None:
                self.cancel()
                raise ProcessError('bootstrap_gate_failed', self) from None
            raise ProcessError('worker_start_failed') from None

    def poll(self):
        return self._process.poll()

    def active_count(self):
        if self._closed:
            return 0
        # Zombies cannot write files. The direct child's wait status is reaped by poll.
        return group_active_count(self.pid)

    @property
    def finished(self):
        return self.poll() is not None and self.active_count() == 0

    def cancel(self):
        if self._closed:
            return
        try:
            os.killpg(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            raise ProcessError('job_termination_failed', self) from None

    def close(self):
        if not self.finished:
            raise ProcessError('process_running', self)
        if self._process.stdin is not None and not self._process.stdin.closed:
            self._process.stdin.close()
        self._closed = True

    def __del__(self):
        if self._process is not None and not self._closed:
            self.cancel()
