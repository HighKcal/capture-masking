"""Linux 요청별 OCR/상세좌표 자식 프로세스 진입점.

새 프로세스 그룹에 소속되고 부모 사망 신호를 설정한 뒤 GO를 받아야 모델을 연다.
입력/소스 핀·쓰기 경계를 검증하며 event에는 단계/상태/해시만 싣는다.
GUI consumer가 그룹 종료 후 현재 입력과 후처리/좌표를 독립적으로 재검증한다.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
import sys as _sys
_sys.path.insert(0, str(_APP_ROOT / 'src'))

import argparse
from contextlib import contextmanager
import hashlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import sys
import time


HERE = _APP_ROOT / 'src/linux'


def _load_local(name, loaded):
    path = (_APP_ROOT / 'src').joinpath(*name.split('.')).with_suffix('.py')
    __import__(name.rpartition('.')[0])
    source = path.read_bytes()
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(source, str(path), 'exec'), module.__dict__)
    loaded[path] = hashlib.sha256(source).hexdigest()
    return module


@contextmanager
def _bound_imports(pins, loaded):
    from linux.runtime.request_protocol import ProtocolError

    for module in tuple(sys.modules.values()):
        filename = vars(module).get('__file__') if module is not None else None
        if isinstance(filename, str):
            path = Path(filename).absolute()
            if path in pins and path != _APP_ROOT / 'src/linux/runtime/analysis_worker.py' and loaded.get(path) != pins[path]:
                raise ProtocolError('worker_source_changed')

    original = SourceFileLoader.get_code

    def get_code(loader, name):
        path = Path(loader.path).absolute()
        expected = pins.get(path)
        if expected is None:
            return original(loader, name)
        source = loader.get_data(loader.path)
        if hashlib.sha256(source).hexdigest() != expected:
            raise ProtocolError('worker_source_changed')
        return loader.source_to_code(source, loader.path)

    # 동결 단계는 spec.loader.exec_module로도 로드된다. 일반 import와 같은
    # 실제 경로로 검사하고 pyc 대신 검사한 소스 바이트를 컴파일한다.
    SourceFileLoader.get_code = get_code
    try:
        yield
    finally:
        SourceFileLoader.get_code = original


def _epoch_pins(directory, descriptor, resident):
    from linux.runtime.request_protocol import ProtocolError

    session = directory.parent.parent
    runtime = resident.runtime_dir(session, descriptor['epoch'])
    epoch = resident.read_control(runtime / 'epoch.json')
    resident.verify_epoch_sources(epoch)
    if (session.name != 'session-' + descriptor['session_id']
            or any(epoch[key] != descriptor[key] for key in ('session_id', 'epoch', 'pins_sha256'))):
        raise ProtocolError('ner_session_identity')
    return {Path(path): value for path, value in epoch['pins'].items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--request-dir', required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(HERE))
    loaded = {}
    _load_local('linux.runtime.linux_process', loaded).arm_parent_death()
    if sys.stdin.buffer.readline(4) != b'GO\n':
        return 1

    started = time.perf_counter()
    request_dir = args.request_dir.resolve(strict=True)
    if request_dir != args.request_dir:
        return 1
    sys.path.insert(0, str(HERE))
    sys.dont_write_bytecode = True
    protocol = _load_local('linux.runtime.request_protocol', loaded)
    bootstrap = _load_local('linux.runtime.name_bootstrap', loaded)
    resident = _load_local('linux.runtime.model_protocol', loaded)

    request_path = request_dir / 'request.json'
    if request_path.resolve(strict=True) != request_path:
        return 1
    request = protocol.validate_request(protocol.read_json(request_path, protocol.MAX_EVENT_BYTES))
    if (request_dir.name != 'request-' + request['request_id']
            or request_dir.parent.name != 'image-' + request['image_id']):
        return 1

    verify = bootstrap.install_guard(request_dir)
    os.chdir(request_dir)
    bootstrap.configure_caches(request_dir)
    if sys.flags.no_site:
        import site

        site.main()

    identity = {key: request[key] for key in ('request_id', 'image_id', 'generation')}
    phase, seq = 'startup', 0

    def emit(stage, *, status='running', **safe_fields):
        nonlocal phase, seq
        phase, seq = stage, seq + 1
        protocol.atomic_json(request_dir / 'event.json', dict(schema=protocol.EVENT_SCHEMA, **identity,
                             seq=seq, stage=stage, status=status, **safe_fields), protocol.MAX_EVENT_BYTES)

    emit('startup')
    engine = None
    try:
        engine = _load_local('linux.engine.analysis', loaded)
        sources = engine.frozen_sources()
        pins = {_APP_ROOT / name: value for name, value in sources.items()}
        if request['ner_session'] is not None:
            epoch_pins = _epoch_pins(request_dir, request['ner_session'], resident)
            if any(epoch_pins.get(path) != value for path, value in pins.items()):
                raise protocol.ProtocolError('worker_source_changed')
            pins = epoch_pins
        if any(pins.get(path) != value for path, value in loaded.items()):
            raise protocol.ProtocolError('worker_source_changed')
        with _bound_imports(pins, loaded):
            result = engine.analyze(request, request_dir, emit, source_hashes=sources,
                                    worker_startup_seconds=time.perf_counter() - started)
        if sources != engine.frozen_sources():
            raise protocol.ProtocolError('worker_source_changed')
        verify()
        path = request_dir / 'result.json'
        protocol.atomic_json(path, dict(schema=protocol.RESULT_SCHEMA, **identity,
                             engine_version=request['engine_version'], snapshot=request['snapshot'], **result))
        emit('complete', status='complete', result_sha256=protocol.sha(path), result_bytes=path.stat().st_size)
    except Exception as error:
        code = phase + '_failed'
        if isinstance(error, protocol.ProtocolError) or (engine is not None and isinstance(error, engine.EngineFailure)):
            code = error.code
        try:
            verify()
        except bootstrap.IsolationViolation:
            code = 'isolation_blocked'
        emit('failure', status='failure', code=code)
        return 1
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        # 제어 메시지가 없거나 실패하거나 종료 코드가 0이 아니면 GUI가 차단한다.
        sys.exit(1)
