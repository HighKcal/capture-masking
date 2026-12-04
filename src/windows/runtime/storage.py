"""FreshController 소유 스레드의 입력 스냅샷·요청·NER 임시 디렉터리 저장소.

사용자 파일은 읽기만 하고, 세션 아래 잠근 RGB8 PNG로 파일/캡처 입력을 통일한다.
Windows 파일 핸들과 디렉터리 identity를 유지해 경로 교체를 검출한다. 요청별
파일은 해당 Job 종료 후 controller가 지우며, 입력은 재시도를 위해 더 오래 남는다.
이미지/OCR/후보를 영구 기록하는 저장소가 아니다. 종료/다음 실행 정리도 소유권을
확인한 세션에만 적용한다. 입력 형식/크기 정책은 _decode_rgb8_png와 fresh_protocol.
"""

from __future__ import annotations

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]

import ctypes
import hashlib
import importlib
import io
import json
import os
import stat
import sys
import uuid
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as wt
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

import numpy as np
from PIL import Image

from windows.capture.input import CapturedInput, CaptureInputError, thaw_metadata
from windows.runtime.request_protocol import (
    ENGINE_VERSION, REQUEST_SCHEMA, MAX_EVENT_BYTES, MAX_PIXELS, MAX_PNG_BYTES, MAX_SIDE,
    ProtocolError, atomic_json, canonical, hex_value, validate_request,
)
from windows.runtime.windows_process import _kernel
from windows.runtime.validated_input import ValidatedInput


_RUNTIME = _APP_ROOT / 'src/windows/engine/accounts'
_OWNER_FILE = "owner.json"
_OWNER_SCHEMA = "capture-masking-gui02-session-v1"
_MAX_SNAPSHOTS = 3
_REPARSE = 0x0400
_DIRECTORY = 0x0010
_OPEN_REPARSE_POINT = 0x00200000
_BACKUP_SEMANTICS = 0x02000000
_READ_ATTRIBUTES = 0x0080
_DELETE = 0x00010000
_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_SHARE_READ = 0x01
_DIR_SHARE = 0x03
_OPEN_EXISTING = 3
_CREATE_NEW = 1
_INVALID_HANDLE = ctypes.c_void_p(-1).value


class StorageError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, eq=False)
class Snapshot:
    """소유권 확인용 객체. rgb는 불변 bytes를 보는 uint8[height,width,3] 배열이다.

    file_sha256은 내부 input.png 바이트의 해시다. RGBA 정규화/직접 캡처에서는
    사용자가 고른 원본 파일의 해시가 아니다. rgb_sha256은 알파 제거 후 RGB 해시다.
    path의 읽기 잠금은 Storage가 보유하며 Snapshot 자체가 핸들을 해제하지 않는다.
    """
    image_id: str
    path: Path
    file_sha256: str
    rgb_sha256: str
    width: int
    height: int
    rgb: np.ndarray
    kind: str = "file"
    metadata: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}), repr=False)

    def input_info(self):
        return dict(image_id=self.image_id, kind=self.kind, metadata=thaw_metadata(self.metadata))


class _FileInfo(ctypes.Structure):
    _fields_ = [
        ("attributes", wt.DWORD), ("creation", wt.FILETIME), ("access", wt.FILETIME),
        ("write", wt.FILETIME), ("volume", wt.DWORD), ("size_high", wt.DWORD),
        ("size_low", wt.DWORD), ("links", wt.DWORD), ("index_high", wt.DWORD),
        ("index_low", wt.DWORD),
    ]


@lru_cache(maxsize=1)
def _files():
    api = _kernel()
    signatures = (
        ("CreateFileW", wt.HANDLE, wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p,
         wt.DWORD, wt.DWORD, wt.HANDLE),
        ("GetDriveTypeW", wt.UINT, wt.LPCWSTR),
        ("GetFileType", wt.DWORD, wt.HANDLE),
        ("GetFileInformationByHandle", wt.BOOL, wt.HANDLE, ctypes.POINTER(_FileInfo)),
        ("SetFileInformationByHandle", wt.BOOL, wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD),
        ("OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD),
    )
    for name, result, *args in signatures:
        function = getattr(api, name)
        function.restype = result
        function.argtypes = args
    return api


def _local_path(path):
    path = Path(os.path.abspath(path))
    if (len(path.drive) != 2 or path.drive[1] != ":" or not path.is_absolute()
            or _files().GetDriveTypeW(path.anchor) not in (2, 3, 5, 6)
            or any(":" in part or part.endswith((" ", ".")) or Path(part).is_reserved()
                   for part in path.parts[1:])):
        raise ValueError("Local path required")
    return path


def _open_handle(path, access, share, *, creation=_OPEN_EXISTING):
    api = _files()
    handle = api.CreateFileW(
        str(path), access, share, None, creation, _OPEN_REPARSE_POINT | _BACKUP_SEMANTICS, None,
    )
    if handle == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _file_info(handle):
    api = _files()
    info = _FileInfo()
    if (api.GetFileType(handle) != 1
            or not api.GetFileInformationByHandle(handle, ctypes.byref(info))
            or info.attributes & _REPARSE):
        raise ValueError("Reparse point or nondisk file")
    return info


def _file_identity(handle):
    info = _file_info(handle)
    return info.volume, info.index_high, info.index_low


@contextmanager
def _directory(path, *, delete=False):
    access = _READ_ATTRIBUTES | (_DELETE if delete else 0)
    handle = _open_handle(path, access, _DIR_SHARE)
    try:
        if not _file_info(handle).attributes & _DIRECTORY:
            raise ValueError("Directory required")
        yield handle
    finally:
        _files().CloseHandle(handle)


def _pin_directories(stack, path, *, create=False):
    for directory in (*reversed(path.parents), path):
        try:
            stack.enter_context(_directory(directory))
        except FileNotFoundError:
            if not create or directory == Path(directory.anchor):
                raise
            try:
                directory.mkdir()
            except FileExistsError:
                pass
            stack.enter_context(_directory(directory))


def _open_regular(path, access, share, *, create=False):
    import msvcrt

    handle = _open_handle(path, access, share, creation=_CREATE_NEW if create else _OPEN_EXISTING)
    try:
        info = _file_info(handle)
        if info.attributes & _DIRECTORY or info.links != 1:
            raise ValueError("Single-link regular file required")
        flags = os.O_BINARY | (os.O_RDWR if access & _GENERIC_WRITE else os.O_RDONLY)
        descriptor = msvcrt.open_osfhandle(handle, flags)
    except BaseException:
        _files().CloseHandle(handle)
        raise
    try:
        return os.fdopen(descriptor, "r+b" if access & _GENERIC_WRITE else "rb")
    except BaseException:
        os.close(descriptor)
        raise


def _delete_handle(handle):
    # FileDispositionInfo identifies the already-open object. The final entry
    # is never followed through a reparse point or reopened by name to delete.
    delete = wt.BOOL(True)
    if not _files().SetFileInformationByHandle(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
        raise ctypes.WinError(ctypes.get_last_error())


def _plain_tree(path):
    with os.scandir(path) as children:
        for child in children:
            info = os.stat(child.path, follow_symlinks=False)
            if info.st_file_attributes & _REPARSE:
                raise ValueError("Redirected session entry")
            if stat.S_ISDIR(info.st_mode):
                with _directory(child.path):
                    _plain_tree(Path(child.path))
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Foreign session entry")


def _purge(path, directory, owner=None):
    import msvcrt

    with os.scandir(path) as children:
        for child in children:
            if owner is not None and child.name == _OWNER_FILE:
                continue
            info = child.stat(follow_symlinks=False)
            if info.st_file_attributes & _REPARSE:
                raise ValueError("Redirected session entry")
            if stat.S_ISDIR(info.st_mode):
                with _directory(child.path, delete=True) as handle:
                    _purge(Path(child.path), handle)
            else:
                handle = _open_handle(child.path, _READ_ATTRIBUTES | _DELETE, _DIR_SHARE)
                try:
                    info = _file_info(handle)
                    if info.attributes & _DIRECTORY or info.links != 1:
                        raise ValueError("Foreign session entry")
                    _delete_handle(handle)
                finally:
                    _files().CloseHandle(handle)
    if owner is not None:
        _delete_handle(msvcrt.get_osfhandle(owner.fileno()))
        owner.close()
    _delete_handle(directory)


def _remove_pinned(path, parent, name, directory, owner):
    if path != parent / name or path.resolve(strict=True) != path:
        raise ValueError("Unexpected session path")
    _plain_tree(path)
    _purge(path, directory, owner)


def _remove(path, parent, name, owner=None, *, expected_identity=None):
    with _directory(path, delete=True) as directory:
        if expected_identity is not None and _file_identity(directory) != expected_identity:
            raise ValueError("Owned directory replaced")
        _remove_pinned(path, parent, name, directory, owner)


def _owner_dead(pid):
    api = _files()
    handle = api.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE only.
    if not handle:
        return ctypes.get_last_error() == 87  # ERROR_INVALID_PARAMETER, no such PID.
    try:
        return api.WaitForSingleObject(handle, 0) == 0
    finally:
        api.CloseHandle(handle)


def _reap(root):
    count = 0
    for path in root.iterdir():
        session_id = path.name.removeprefix("session-")
        if path.name != "session-" + session_id or not hex_value(session_id, 32):
            continue
        try:
            with _directory(path, delete=True) as directory, \
                    _open_regular(path / _OWNER_FILE, _GENERIC_READ | _DELETE, 0) as owner:
                payload = owner.read(MAX_EVENT_BYTES + 1)
                if len(payload) > MAX_EVENT_BYTES:
                    continue
                record = json.loads(payload)
                if (not isinstance(record, dict) or set(record) != {"schema", "session_id", "owner_pid"}
                        or record["schema"] != _OWNER_SCHEMA or record["session_id"] != session_id
                        or type(record["owner_pid"]) is not int or not 0 < record["owner_pid"] < 2**32
                        or canonical(record) != payload
                        or not _owner_dead(record["owner_pid"])):
                    continue
                _remove_pinned(path, root, "session-" + session_id, directory, owner)
            count += 1
        except (OSError, ValueError, RecursionError):
            continue
    return count


def _ordinary(path):
    location = str(_RUNTIME)
    sys.path.insert(0, location)
    try:
        module = importlib.import_module("windows.engine.accounts.joint_inputs")
        if Path(module.__file__).resolve() != _APP_ROOT / 'src/windows/engine/accounts/joint_inputs.py':
            raise ImportError("Unexpected input guard")
        return module.ordinary(path)
    finally:
        sys.path.remove(location)


def _read_image(path):
    try:
        path = _local_path(path)
        with ExitStack() as stack:
            _pin_directories(stack, path.parent)
            metadata = _open_handle(path, _READ_ATTRIBUTES, _DIR_SHARE)
            stack.callback(_files().CloseHandle, metadata)
            info = _file_info(metadata)
            if info.attributes & _DIRECTORY or info.links != 1:
                raise ValueError("Single-link regular file required")
            if _ordinary(path) != path:
                raise ValueError("Redirected image")
            stream = stack.enter_context(_open_regular(path, _GENERIC_READ, _SHARE_READ))
            data = stream.read(MAX_PNG_BYTES + 1)
    except (OSError, ValueError, RuntimeError, ImportError):
        raise StorageError("image_rejected") from None
    pixels, width, height = _decode_rgb8_png(data, allow_opaque_rgba=True)
    return data, pixels, width, height


def _decode_rgb8_png(data, *, allow_opaque_rgba=False):
    if len(data) > MAX_PNG_BYTES:
        raise StorageError("image_limit")
    # 파일 입력의 불투명 RGBA는 RGB8로 정규화한다. Pillow는 일부 16비트 PNG도
    # 비트를 줄인 RGB/RGBA로 열기 때문에 파일 헤더의 비트 깊이를 먼저 확인한다.
    allowed = (b"\x08\x02", b"\x08\x06") if allow_opaque_rgba else (b"\x08\x02",)
    if (data[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" or data[24:26] not in allowed):
        raise StorageError("unsupported_format")
    # Pillow가 무시할 수 있는 RGBA+tRNS와 1프레임 APNG도 거부한다. 압축 데이터의
    # 우연한 문자열이 아니라 길이를 검증한 PNG 청크 헤더를 순서대로 읽는다.
    offset = 8
    while True:
        if offset + 12 > len(data):
            raise StorageError("unsupported_format")
        length = int.from_bytes(data[offset:offset+4], "big")
        chunk = data[offset+4:offset+8]
        following = offset + 12 + length
        if following > len(data) or chunk in (b"tRNS", b"acTL", b"fcTL", b"fdAT"):
            raise StorageError("unsupported_format")
        if chunk == b"IEND":
            if length:
                raise StorageError("unsupported_format")
            break
        offset = following
    try:
        with Image.open(io.BytesIO(data), formats=("PNG",)) as image:
            width, height = image.size
            if not 0 < width <= MAX_SIDE or not 0 < height <= MAX_SIDE or width * height > MAX_PIXELS:
                raise StorageError("image_limit")
            expected_mode = "RGB" if data[25] == 2 else "RGBA"
            if (image.format != "PNG" or image.mode != expected_mode or image.n_frames != 1
                    or "transparency" in image.info or image.getexif().get(274, 1) != 1):
                raise StorageError("unsupported_format")
            if image.mode == "RGBA":
                with image.getchannel("A") as alpha:
                    if alpha.getextrema() != (255, 255):
                        raise StorageError("transparent_image")
                with image.convert("RGB") as normalized:
                    pixels = normalized.tobytes()
            else:
                pixels = image.tobytes()
    except Image.DecompressionBombError:
        raise StorageError("image_limit") from None
    except (OSError, ValueError, SyntaxError, OverflowError):
        raise StorageError("unsupported_format") from None
    return pixels, width, height


class Storage:
    """소유 작업 종료까지 세션/입력을 잠근다. 실제 Job 종료 확인은 controller 책임."""

    def __init__(self, root=None):
        self._pins = ExitStack()
        self._session_pin = ExitStack()
        self._images = {}
        self._requests = {}
        self._runtimes = {}
        self._closing = False
        self._owner = None
        self._session_identity = None
        self.session_dir = None
        try:
            if root is None:
                root = Path(os.environ["LOCALAPPDATA"]) / "capture-masking" / "gui-selection-v0" / "sessions"
            self.root = _local_path(root)
            _pin_directories(self._pins, self.root, create=True)
            self.reaped_sessions = _reap(self.root)
            session_id = uuid.uuid4().hex
            directory = self.root / f"session-{session_id}"
            directory.mkdir()
            self.session_dir = directory
            self._session_identity = _file_identity(self._session_pin.enter_context(_directory(directory)))
            self._owner = _open_regular(directory / _OWNER_FILE, _GENERIC_READ | _GENERIC_WRITE | _DELETE,
                                        0, create=True)
            self._owner.write(canonical(dict(schema=_OWNER_SCHEMA, session_id=session_id, owner_pid=os.getpid())))
            self._owner.flush()
            os.fsync(self._owner.fileno())
        except (OSError, ValueError, RuntimeError, KeyError):
            try:
                self.close()
            except StorageError:
                if self._owner is not None:
                    self._owner.close()
                self._pins.close()
            raise StorageError("session_setup_failed") from None

    def _check_open(self):
        if self._closing:
            raise StorageError("session_closed")

    def _check_snapshot_slot(self):
        self._check_open()
        if len(self._images) >= _MAX_SNAPSHOTS:
            raise StorageError("snapshot_limit")

    def capture(self, path):
        self._check_snapshot_slot()
        data, pixels, width, height = _read_image(path)
        if data[25] == 6:
            # RGBA 원본 바이트를 RGB 분석 스냅샷이라고 넘기지 않는다.
            # 다시 인코딩하기 전에 소스 버퍼를 해제하며 원본 파일은 수정하지 않는다.
            data = None
        return self._snapshot(pixels, width, height, file_data=data)

    def capture_rgb(self, payload: CapturedInput) -> Snapshot:
        self._check_snapshot_slot()
        if type(payload) is not CapturedInput:
            raise StorageError("capture_input_invalid")
        try:
            payload.validate_rgb()
        except CaptureInputError as error:
            raise StorageError(error.code) from None
        metadata = MappingProxyType(dict(payload.metadata, attempt_id=payload.attempt_id,
                                         screen_generation=payload.screen_generation))
        return self._snapshot(payload.rgb_bytes, payload.width, payload.height, capture_metadata=metadata)

    def _snapshot(self, pixels, width, height, *, file_data=None, capture_metadata=None):
        image_id = uuid.uuid4().hex
        directory = self.session_dir / f"image-{image_id}"
        input_path = directory / "input.png"
        locks = ExitStack()
        created = False
        identity = None
        try:
            directory.mkdir()
            created = True
            identity = _file_identity(locks.enter_context(_directory(directory)))
            data = file_data
            encoded_input = file_data is None or capture_metadata is not None
            if encoded_input:
                with Image.frombytes("RGB", (width, height), pixels) as image, io.BytesIO() as encoded:
                    image.save(encoded, format="PNG")
                    data = encoded.getvalue()
                if len(data) > MAX_PNG_BYTES:
                    raise StorageError("image_limit")
            with input_path.open("xb") as stream:
                stream.write(data)
            stream = locks.enter_context(_open_regular(input_path, _GENERIC_READ, _SHARE_READ))
            locked_data = stream.read(MAX_PNG_BYTES + 1)
            if locked_data != data:
                raise StorageError("snapshot_changed")
            provenance = {}
            if encoded_input:
                try:
                    decoded = _decode_rgb8_png(locked_data)
                except StorageError:
                    raise StorageError("snapshot_changed") from None
                if decoded != (pixels, width, height):
                    raise StorageError("snapshot_changed")
            if capture_metadata is not None:
                provenance = dict(kind="capture", metadata=capture_metadata)
            snapshot = Snapshot(image_id, input_path, hashlib.sha256(data).hexdigest(),
                                hashlib.sha256(pixels).hexdigest(), width, height,
                                np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 3),
                                **provenance)
            self._images[image_id] = snapshot, stream, locks, identity
            return snapshot
        except Exception as error:
            locks.close()
            if created:
                try:
                    _remove(directory, self.session_dir, f"image-{image_id}", expected_identity=identity)
                except (OSError, ValueError, RecursionError):
                    raise StorageError("cleanup_failed") from None
            raise StorageError(error.code if isinstance(error, StorageError) else "snapshot_failed") from None

    def _owned_snapshot(self, snapshot):
        owned = self._images.get(snapshot.image_id)
        if owned is None or owned[0] is not snapshot:
            raise StorageError("snapshot_changed")
        return owned

    def _verify_snapshot_file(self, snapshot):
        self._check_open()
        _, stream, _, _ = self._owned_snapshot(snapshot)
        try:
            stream.seek(0)
            data = stream.read(MAX_PNG_BYTES + 1)
            if (snapshot.path != self.session_dir / ('image-' + snapshot.image_id) / 'input.png'
                    or len(data) > MAX_PNG_BYTES or hashlib.sha256(data).hexdigest() != snapshot.file_sha256
                    or not os.path.samestat(os.stat(snapshot.path, follow_symlinks=False), os.fstat(stream.fileno()))):
                raise StorageError('snapshot_changed')
        except (OSError, ValueError):
            raise StorageError('snapshot_changed') from None

    def validate_input(self, snapshot):
        self._verify_snapshot_file(snapshot)
        try:
            if (snapshot.rgb.dtype != np.uint8 or snapshot.rgb.shape != (snapshot.height, snapshot.width, 3)
                    or snapshot.rgb.flags.writeable):
                raise ValueError
            return ValidatedInput.from_snapshot(snapshot)
        except (ValueError, ProtocolError):
            raise StorageError('snapshot_changed') from None

    def create_runtime(self, epoch):
        self._check_open()
        if not hex_value(epoch, 32) or self._runtimes:
            raise StorageError('runtime_not_retired')
        directory = self.session_dir / ('runtime-ner-' + epoch)
        locks = ExitStack()
        try:
            directory.mkdir()
            identity = _file_identity(locks.enter_context(_directory(directory)))
        except (OSError, ValueError):
            locks.close()
            raise StorageError('runtime_create_failed') from None
        self._runtimes[directory] = locks, identity
        return directory

    def discard_runtime(self, directory):
        self._check_open()
        owned = self._runtimes.get(directory)
        if owned is None:
            raise StorageError('runtime_not_owned')
        locks, identity = owned
        locks.close()
        try:
            _remove(directory, self.session_dir, directory.name, expected_identity=identity)
        except (OSError, ValueError, RecursionError):
            raise StorageError('cleanup_failed') from None
        del self._runtimes[directory]

    def request(self, snapshot, generation, *, ner_session=None):
        self._verify_snapshot_file(snapshot)
        request_id = uuid.uuid4().hex
        request = dict(schema=REQUEST_SCHEMA, request_id=request_id, image_id=snapshot.image_id,
                       generation=generation, engine_version=ENGINE_VERSION,
                       ner_session=ner_session,
                       snapshot=dict(file="../input.png", file_sha256=snapshot.file_sha256,
                                     rgb_sha256=snapshot.rgb_sha256, width=snapshot.width, height=snapshot.height))
        directory = snapshot.path.parent / f"request-{request_id}"
        locks = ExitStack()
        created = False
        identity = None
        try:
            validate_request(request)
            directory.mkdir()
            created = True
            identity = _file_identity(locks.enter_context(_directory(directory)))
            atomic_json(directory / "request.json", request, MAX_EVENT_BYTES)
        except (OSError, ValueError, ProtocolError):
            locks.close()
            if created:
                try:
                    _remove(directory, snapshot.path.parent, f"request-{request_id}", expected_identity=identity)
                except (OSError, ValueError, RecursionError):
                    raise StorageError("cleanup_failed") from None
            raise StorageError("request_failed") from None
        self._requests[directory] = snapshot, locks, identity
        return directory, request

    def discard_request(self, directory):
        self._check_open()
        owned = self._requests.get(directory)
        if owned is None:
            raise StorageError("request_failed")
        snapshot, locks, identity = owned
        locks.close()
        try:
            _remove(directory, snapshot.path.parent, directory.name, expected_identity=identity)
        except (OSError, ValueError, RecursionError):
            raise StorageError("cleanup_failed") from None
        del self._requests[directory]

    def discard(self, snapshot):
        self._check_open()
        _, _, locks, identity = self._owned_snapshot(snapshot)
        if any(owned[0] is snapshot for owned in self._requests.values()):
            raise StorageError("snapshot_in_use")
        locks.close()
        try:
            _remove(snapshot.path.parent, self.session_dir, f"image-{snapshot.image_id}", expected_identity=identity)
        except (OSError, ValueError, RecursionError):
            raise StorageError("cleanup_failed") from None
        del self._images[snapshot.image_id]

    def close(self):
        self._closing = True
        if self.session_dir is None:
            self._pins.close()
            return
        for _, locks, _ in self._requests.values():
            locks.close()
        for _, _, locks, _ in self._images.values():
            locks.close()
        for locks, _ in self._runtimes.values():
            locks.close()
        self._session_pin.close()
        owner = self._owner if self._owner is not None and not self._owner.closed else None
        try:
            _remove(self.session_dir, self.root, self.session_dir.name, owner,
                    expected_identity=self._session_identity)
        except (OSError, ValueError, RecursionError):
            raise StorageError("cleanup_failed") from None
        self.session_dir = None
        self._requests.clear()
        self._images.clear()
        self._runtimes.clear()
        self._pins.close()
