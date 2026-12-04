"""POSIX storage primitives. No-follow descriptors and owned private sessions.

flock coordinates this app's processes; it is not a Windows deny-write handle.
Consumers additionally verify the descriptor identity and content hashes.
"""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat


def local_path(path):
    return Path(os.path.abspath(path))


def identity(fd):
    info = os.fstat(fd)
    return info.st_dev, info.st_ino


@contextmanager
def directory(path, *, delete=False):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        yield fd
    finally:
        os.close(fd)


def pin_directories(stack, path, *, create=False):
    for item in (*reversed(path.parents), path):
        try:
            stack.enter_context(directory(item))
        except FileNotFoundError:
            if not create:
                raise
            item.mkdir(mode=0o700, exist_ok=True)
            stack.enter_context(directory(item))


def open_regular(path, access=0, share=1, *, create=False):
    writable = bool(access & 0x40000000)
    flags = (os.O_RDWR if writable else os.O_RDONLY) | os.O_NOFOLLOW | os.O_CLOEXEC
    if create:
        flags |= os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Single-link regular file required')
        fcntl.flock(fd, (fcntl.LOCK_EX if share == 0 else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        return os.fdopen(fd, 'r+b' if writable else 'rb')
    except BaseException:
        os.close(fd)
        raise


def private_root(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        raise ValueError('Private user-owned session root required')
    return path


def _purge_fd(fd):
    # All operations are relative to pinned directories, never symlink targets.
    for name in os.listdir(fd):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if info.st_uid != os.getuid():
            raise ValueError('Foreign session entry')
        if stat.S_ISDIR(info.st_mode):
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                if not os.path.samestat(info, os.fstat(child)):
                    raise ValueError('Changed session entry')
                _purge_fd(child)
            finally:
                os.close(child)
            os.rmdir(name, dir_fd=fd)
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            os.unlink(name, dir_fd=fd)
        else:
            raise ValueError('Redirected or foreign session entry')


def remove(path, parent, name, owner=None, *, expected_identity=None):
    if path != parent / name or path.resolve(strict=True) != path:
        raise ValueError('Unexpected session path')
    with directory(parent) as parent_fd, directory(path) as fd:
        if expected_identity is not None and identity(fd) != expected_identity:
            raise ValueError('Owned directory replaced')
        _purge_fd(fd)
        if not os.path.samestat(os.stat(name, dir_fd=parent_fd, follow_symlinks=False), os.fstat(fd)):
            raise ValueError('Owned directory replaced')
        os.rmdir(name, dir_fd=parent_fd)
    if owner is not None:
        owner.close()


def reap(root):
    from linux.runtime.request_protocol import canonical, hex_value, MAX_EVENT_BYTES
    count = 0
    for path in root.iterdir():
        sid = path.name.removeprefix('session-')
        if path.name != 'session-' + sid or not hex_value(sid, 32):
            continue
        try:
            with directory(path) as fd, open_regular(path / 'owner.json', share=0) as owner:
                raw = owner.read(MAX_EVENT_BYTES + 1)
                record = json.loads(raw)
                if (len(raw) > MAX_EVENT_BYTES or type(record) is not dict
                        or set(record) != {'schema', 'session_id', 'owner_pid'}
                        or record['schema'] != 'capture-masking-linux-session-v1'
                        or record['session_id'] != sid or canonical(record) != raw
                        or type(record['owner_pid']) is not int or record['owner_pid'] <= 0):
                    continue
                try:
                    os.kill(record['owner_pid'], 0)
                except ProcessLookupError:
                    if not workers_quiet(path):
                        continue
                    remove(path, root, path.name, expected_identity=identity(fd))
                    count += 1
        except (OSError, ValueError, RecursionError):
            continue
    return count


def workers_quiet(session):
    from linux.runtime.linux_process import group_active_count
    for parent, directories, files in os.walk(session, followlinks=False):
        for name in directories:
            info = (Path(parent) / name).lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
                raise ValueError('Redirected session entry')
        if 'process-owner.json' not in files:
            continue
        with open_regular(Path(parent) / 'process-owner.json') as stream:
            record = json.loads(stream.read(4096))
        if (type(record) is not dict or set(record) != {'schema', 'pgid'}
                or record['schema'] != 'garim-process-group-v1'
                or type(record['pgid']) is not int or record['pgid'] <= 1):
            raise ValueError('Invalid process ownership receipt')
        if group_active_count(record['pgid']):
            return False
    return True
