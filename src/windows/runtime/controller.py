"""Qt 밖의 단일 소유 스레드에서 입력 스냅샷·OCR Job·상주 NER를 관리한다.

GUI 호출은 Condition 아래 다음 Work 하나를 예약/교체한다. 실제 파일과 프로세스
생성·정리·결과 검증은 _loop 스레드가 직렬로 맡는다. 취소 요청은 즉시 결과를
무효화하지만 프로세스 종료는 비동기다. 소유 Job의 종료를 확인한 뒤에만 요청
파일을 지우고 다음 작업을 시작한다. notify는 UI 직접 호출이 아니라 Bridge 신호다.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
from dataclasses import dataclass, field, replace
import os
from pathlib import Path
import threading
import time

from windows.capture.input import CapturedInput, CaptureInputError
from windows.runtime.result_consumer import adopt
import windows.runtime.request_protocol as protocol
from windows.runtime.storage import Snapshot, Storage
from windows.runtime.validated_input import ValidatedInput
from windows.runtime.windows_process import ManagedProcess, ProcessError

HERE = _APP_ROOT / 'src/windows'
OCR_PY = _APP_ROOT / 'runtime/ocr/python.exe'
MAX_REQUEST_SECONDS = 600
CLEANUP_ERRORS = {'cleanup_failed', 'runtime_not_retired', 'snapshot_in_use'}
ANALYSIS_ERRORS_WITH_VALID_INPUT = {
    'analysis_timeout', 'ner_model_prepare_failed', 'ner_model_inference_failed',
    'ocr_failed', 'ocr_budget_exceeded', 'detail_budget_exceeded', 'candidate_budget_exceeded',
}


@dataclass
class Work:
    """한 번의 입력/재시도/정리 요청. generation/intent는 Window에서 온 값이다.

    path와 capture는 신규 입력, retry는 기존 Snapshot 재사용이다. request_id는
    이 객체가 아니라 Storage.request가 매 분석마다 만든다. *_seconds는
    perf_counter 기반 경과 초이며 submitted_at은 같은 프로세스 내 기준 시각이다.
    input_ready는 저장소에서 분리한 불변 원본이다. ON 새 분석은 입력 검증 직후
    분석 전에 UI로 보내고, OFF/분석 재사용은 현재 작업을 마친 finally 경로에서
    보낸다. 입력 표시용 전달과 원본 복사 허가 발급은 별개다.
    """
    generation: int
    path: Path | None = None
    retry: bool = False
    retire: bool = False
    capture: CapturedInput | None = None
    input_prepare_seconds: float = 0.0
    submitted_at: float = field(default_factory=time.perf_counter)
    queue_seconds: float = 0.0
    stop_runtime: bool = False
    analyze: bool = True
    intent: int | None = None
    reuse_analysis: bool = False
    cancel_only: bool = False
    input_ready: ValidatedInput | None = field(default=None, repr=False)


class FreshController:
    """원본 복사 허가와 재시도 가능 여부까지 작업 소유권에 묶는 조정자."""
    def __init__(self, notify, *, storage_factory=Storage, process_factory=ManagedProcess,
                 consumer=adopt, interpreter=OCR_PY, analysis_mode='isolated', broker_factory=None):
        if analysis_mode not in {'isolated', 'resident-ner'}:
            raise ValueError('Unknown analysis mode')
        self.notify = notify
        self.storage_factory, self.process_factory = storage_factory, process_factory
        self.consumer, self.interpreter = consumer, interpreter
        self.analysis_mode, self.broker_factory = analysis_mode, broker_factory
        self._ner = None
        self._ner_directory = None
        self._blocked = False
        from windows.runtime.model_protocol import GUI_SOURCES
        self._startup_sources = {name: protocol.sha(HERE / name) for name in GUI_SOURCES}
        self._condition = threading.Condition()
        self._pending = None
        self._running = None
        self._active = False
        self._cancel = False
        self._closing = False
        self._snapshot = None
        self._ready = False
        self._desired_generation = None
        self._desired_intent = None
        self._analysis_enabled = True
        self._input_generation = None
        self._input_failed = False
        self._original_permit = None
        self.cleanup_error = None
        self.finished = threading.Event()
        self.thread = threading.Thread(target=self._loop, name='gui-fresh-owner', daemon=False)
        self.thread.start()

    @property
    def has_snapshot(self):
        with self._condition:
            return self._ready and not self._blocked

    @property
    def blocked(self):
        return self._blocked

    @property
    def active(self):
        with self._condition:
            return self._active or self._pending is not None

    def submit(self, path, generation, *, analyze=True, intent=None):
        return self._submit(Work(generation, Path(path), analyze=analyze, intent=intent))

    def submit_capture(self, payload: CapturedInput, generation: int, *, analyze=True, intent=None):
        if type(payload) is not CapturedInput:
            raise CaptureInputError('capture_input_invalid')
        return self._submit(Work(generation, capture=payload, analyze=analyze, intent=intent))

    def _submit(self, work):
        with self._condition:
            if self._closing:
                return False
            if self._blocked:
                self._emit_work(work, 'fresh_error', 'analysis_cleanup_blocked')
                return False
            self._pending = work
            self._desired_generation = work.generation
            self._desired_intent = work.intent
            self._analysis_enabled = work.analyze
            self._input_failed = False
            self._original_permit = None
            self._ready = False
            self._cancel = True
            self._condition.notify()
            return True

    def retry(self, generation, *, intent=None):
        with self._condition:
            if self._closing or self._blocked or not self._ready:
                return False
            self._pending = Work(generation, retry=True, intent=intent)
            self._desired_generation = generation
            self._desired_intent = intent
            self._input_generation = generation
            self._analysis_enabled = True
            self._original_permit = None
            self._cancel = True
            self._condition.notify()
            return True

    def _queue_current(self, generation, intent, *, analyze, reuse_analysis=False, cancel_only=False):
        if (self._closing or self._blocked or self._input_failed
                or generation != self._desired_generation):
            return False
        pending = self._pending
        if pending is not None and not (pending.retry or pending.retire or pending.stop_runtime):
            self._pending = replace(pending, analyze=analyze, intent=intent,
                                    reuse_analysis=reuse_analysis, cancel_only=cancel_only)
        elif self._input_generation == generation or self._running is not None:
            # 실행 중 입력 검증은 같은 소스를 끝까지 확보한다. 후속 요청은 소유
            # 스레드가 확보를 마친 뒤 그 스냅샷을 재사용한다.
            self._pending = Work(generation, retry=True, analyze=analyze, intent=intent,
                                 reuse_analysis=reuse_analysis, cancel_only=cancel_only)
        else:
            return False
        self._desired_intent = intent
        self._original_permit = None
        self._cancel = True
        self._condition.notify()
        return True

    def set_analysis_enabled(self, enabled, generation, *, intent=None, reuse_analysis=False):
        with self._condition:
            accepted = self._queue_current(generation, intent, analyze=enabled, reuse_analysis=reuse_analysis)
            if accepted:
                self._analysis_enabled = enabled
            return accepted

    def can_copy_original(self, proof, generation, intent):
        # OFF여도 종료/입력 검증이 끝나야 한다. 단순히 같은 내용이 아니라 소유
        # 스레드가 발급한 바로 그 proof 객체여야 이전 입력 허가를 재사용하지 않는다.
        with self._condition:
            permit = self._original_permit
            return (not self._closing and not self._blocked and not self._input_failed
                    and not self._analysis_enabled and not self._active and self._pending is None
                    and permit is not None and (generation, intent) == permit[:2] and proof is permit[2])

    def retire(self):
        with self._condition:
            self._pending = Work(0, retire=True)
            self._desired_generation = None
            self._desired_intent = None
            self._original_permit = None
            self._ready = False
            self._cancel = True
            self._condition.notify()

    def cancel(self, *, intent=None):
        with self._condition:
            if intent is not None:
                return self._queue_current(self._desired_generation, intent, analyze=False, cancel_only=True)
            replacement = self._pending is not None and not self._pending.retry
            self._pending = Work(0, retire=True) if replacement else None
            if replacement:
                self._ready = False
                self._desired_generation = None
            self._original_permit = None
            self._cancel = True
            self._condition.notify()

    def shutdown(self):
        with self._condition:
            self._closing = True
            self._pending = None
            self._original_permit = None
            self._cancel = True
            self._condition.notify()

    def cancelled(self):
        with self._condition:
            return self._cancel or self._closing

    def emit(self, kind, generation, value):
        self.notify(kind, generation, value)

    def _emit_work(self, work, kind, value):
        if work.intent is not None:
            value = dict(intent=work.intent, value=value)
        self.emit(kind, work.generation, value)

    def _verify_sources(self):
        try:
            unchanged = all(protocol.sha(HERE / name) == value for name, value in self._startup_sources.items())
        except OSError:
            unchanged = False
        if not unchanged:
            raise protocol.ProtocolError('application_sources_changed')

    def _loop(self):
        """예약 인수 → 입력 확보 → 선택적 분석 → 정리/원본 허가 순서를 유지한다.

        오류가 난 시점과 종류에 따라 입력의 재사용 가능 여부가 달라진다.
        분석 오류 일부는 원본을 유지한다. 입력 소속 오류는 _input_failed로 현재
        입력을 차단하며 새 입력은 받을 수 있다. 정리 오류는 _blocked로 이후
        작업까지 전역 차단한다.
        이 경로를 단일 '실패/후보 없음' 처리로 합치지 않는다.
        """
        storage = None
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._pending is not None or self._closing
                                             or (self._cancel and self._ner is not None))
                    if self._closing:
                        break
                    work, self._pending = self._pending, None
                    if work is None:
                        work = Work(self._desired_generation or 0, stop_runtime=True)
                    if self._blocked:
                        self._cancel = False
                        self._emit_work(work, 'fresh_error', 'analysis_cleanup_blocked')
                        self._emit_work(work, 'fresh_idle', False)
                        continue
                    self._active, self._cancel = True, False
                    self._running = work
                    work.queue_seconds = time.perf_counter() - work.submitted_at
                notice_work = work
                try:
                    snapshot_is_current = work.retry and self._ready
                    claimed_snapshot: Snapshot | None = None
                    analyzing = False
                    if work.stop_runtime:
                        self._retire_ner(storage, work.generation)
                        continue
                    if work.retire:
                        self._retire_ner(storage, work.generation)
                        if storage is not None and self._snapshot is not None:
                            storage.discard(self._snapshot)
                            self._snapshot = None
                            self._input_generation = None
                        continue
                    if storage is None:
                        storage = self.storage_factory()
                    if not work.retry:
                        # 새 입력만 스냅샷을 바꾼다. retry/ON 전환/취소 후 원본 확인은
                        # 이미 잠근 같은 input.png와 RGB를 재사용한다.
                        if self._snapshot is not None:
                            storage.discard(self._snapshot)
                            self._snapshot = None
                            self._input_generation = None
                        started = time.perf_counter()
                        if work.capture is None:
                            self._snapshot = storage.capture(work.path)
                        else:
                            self._snapshot = storage.capture_rgb(work.capture)
                            work.capture = None
                        work.input_prepare_seconds = time.perf_counter() - started
                        snapshot_is_current = True
                        with self._condition:
                            self._input_generation = work.generation
                    claimed_snapshot = self._snapshot
                    if work.intent is not None and (self._input_failed or self._snapshot is None
                                                    or self._input_generation != work.generation):
                        raise protocol.ProtocolError('snapshot_changed')
                    if work.intent is None:
                        with self._condition:
                            self._ready = (self._snapshot is not None and not self._input_failed
                                           and work.generation == self._desired_generation)
                        self._emit_work(work, 'fresh_snapshot', True)
                    if self.cancelled():
                        continue
                    if not work.analyze:
                        self._retire_ner(storage, work.generation)
                    if work.intent is not None or not work.analyze:
                        self._verify_sources()
                        work.input_ready = storage.validate_input(self._snapshot)
                        with self._condition:
                            if work.generation == self._desired_generation and work.intent == self._desired_intent:
                                self._ready = True
                        if work.intent is not None:
                            self._emit_work(work, 'fresh_snapshot', True)
                    if work.analyze and not work.reuse_analysis and not self.cancelled():
                        analyzing = True
                        if work.input_ready is not None:
                            self._emit_work(work, 'fresh_input_ready', work.input_ready)
                        self._run(storage, work)
                except Exception as error:
                    code = getattr(error, 'code', 'fresh_processing_failed')
                    if code in CLEANUP_ERRORS:
                        self._blocked = True
                    if self._blocked:
                        self.cleanup_error = getattr(error, 'code', 'storage_cleanup_failed')
                        self.emit('fresh_error', 0, self.cleanup_error)
                    with self._condition:
                        same_snapshot = claimed_snapshot is not None and claimed_snapshot is self._snapshot
                        if (work.generation == self._desired_generation
                                or (same_snapshot and self._input_generation == self._desired_generation)):
                            if work.intent is not None:
                                input_unsafe = (not analyzing or code not in ANALYSIS_ERRORS_WITH_VALID_INPUT
                                                or self._blocked)
                                if input_unsafe:
                                    self._input_failed = True
                                    self._original_permit = None
                                    if self._pending is not None and self._pending.retry:
                                        notice_work = self._pending
                                        self._pending = None
                                        self._cancel = False
                            self._ready = (not self._blocked and not self._input_failed and snapshot_is_current
                                           and self._snapshot is not None)
                    work.input_ready = None
                    self._emit_work(notice_work, 'fresh_error', code)
                finally:
                    work.capture = None
                    claimed_snapshot = None
                    with self._condition:
                        self._active = False
                        self._running = None
                        latest = (not self._closing and not self._blocked and not self._input_failed
                                  and self._pending is None and work.generation == self._desired_generation
                                  and work.intent == self._desired_intent)
                        publish_input = (latest and work.input_ready is not None
                                         and (not work.analyze or work.reuse_analysis))
                        if publish_input and not self._analysis_enabled and not work.cancel_only:
                            # 분석 취소는 OFF 선택이 아니다. cancel_only에는 원본 복사
                            # 허가를 발급하지 않으며, 새 의도가 없는 마지막 작업만 허가한다.
                            self._original_permit = (work.generation, work.intent, work.input_ready)
                    if publish_input:
                        self._emit_work(work, 'fresh_input_ready', work.input_ready)
                        if work.cancel_only:
                            self._emit_work(work, 'fresh_cancelled', 'cancelled')
                    self._emit_work(notice_work, 'fresh_idle', self.has_snapshot)
        finally:
            if storage is not None:
                try:
                    self._retire_ner(storage, 0)
                except Exception as error:
                    self.cleanup_error = getattr(error, 'code', 'storage_cleanup_failed')
                    self.emit('fresh_cleanup_error', 0, getattr(error, 'code', 'storage_cleanup_failed'))
                try:
                    storage.close()
                    self.cleanup_error = None
                except Exception as error:
                    self.cleanup_error = getattr(error, 'code', 'storage_cleanup_failed')
                    self.emit('fresh_cleanup_error', 0, self.cleanup_error)
            with self._condition:
                self._snapshot = None
                self._ready = False
            self.finished.set()

    def _allocate_runtime(self, storage, epoch):
        self._ner_directory = storage.create_runtime(epoch)
        return self._ner_directory

    def _prepare_ner(self, storage):
        if self._ner is None:
            from windows.runtime.name_broker import NerBroker
            factory = self.broker_factory or NerBroker
            self._ner = factory(storage.session_dir, process_factory=self.process_factory,
                                allocate_runtime=lambda epoch: self._allocate_runtime(storage, epoch),
                                expected_sources=self._startup_sources)
        return self._ner.descriptor()

    def _retire_ner(self, storage, generation):
        self._drain_owned(None, generation)
        if self._ner_directory is not None:
            storage.discard_runtime(self._ner_directory)
            self._ner_directory = None

    def _request_stop(self, process, generation):
        # 한 Job의 종료 API 실패가 다른 Job의 종료 요청까지 막으면 안 된다.
        for owned in (process, self._ner):
            if owned is not None:
                try:
                    owned.cancel()
                except Exception as error:
                    self._notify_pending_cleanup(generation, getattr(error, 'code', 'process_stop_pending'))

    def _notify_pending_cleanup(self, generation, code):
        # 소유 작업이 아직 살아 있는 동안의 일시적 진단이다. 최종 정리 실패는
        # generation=0의 별도 전역 차단 경로로 전달한다.
        work = getattr(self, '_running', None)
        if work is not None and work.generation == generation:
            self._emit_work(work, 'fresh_cleanup_pending', code)
        else:
            self.emit('fresh_cleanup_pending', generation, code)

    def _drain_owned(self, process, generation):
        reported = set()
        while process is not None or self._ner is not None:
            for kind, owned in (('ocr', process), ('ner', self._ner)):
                if owned is None:
                    continue
                try:
                    owned.cancel()
                except Exception as error:
                    code = getattr(error, 'code', 'process_stop_pending')
                    if (kind, code) not in reported:
                        self._notify_pending_cleanup(generation, code)
                        reported.add((kind, code))
                try:
                    quiet = owned.finished if kind == 'ocr' else owned.quiet
                    if quiet:
                        owned.close()
                        if kind == 'ocr':
                            process = None
                        else:
                            self._ner = None
                except Exception as error:
                    code = getattr(error, 'code', 'process_cleanup_pending')
                    if (kind, code) not in reported:
                        self._notify_pending_cleanup(generation, code)
                        reported.add((kind, code))
            if process is not None or self._ner is not None:
                time.sleep(.05)

    def _run(self, storage, work):
        """worker 결과를 검증·정리한 뒤 fresh_ready를 보낸다.

        OCR은 요청별 새 프로세스, resident-ner에서는 NER 모델만 재사용한다.
        요청 파일과 OCR/후처리 결과를 재사용하는 모드가 아니다. 결과 채택 전
        consumer가 부모의 Snapshot과 대조하고, NER 쓰기권 반납도 확인한다.
        """
        request_started = time.perf_counter()
        directory = None
        try:
            self._verify_sources()
            if self.analysis_mode == 'resident-ner':
                descriptor = self._prepare_ner(storage)
                directory, request = storage.request(self._snapshot, work.generation, ner_session=descriptor)
                self._ner.attach(directory, request)
            else:
                directory, request = storage.request(self._snapshot, work.generation)
        except Exception:
            try:
                self._retire_ner(storage, work.generation)
            finally:
                if directory is not None:
                    try:
                        storage.discard_request(directory)
                    except Exception:
                        self._blocked = True
                        raise
            raise
        request_prepare_seconds = time.perf_counter() - request_started
        process = None
        event, sequence, event_digest = None, 0, None
        started = time.perf_counter()
        launch = started
        cancelled = False
        error_code = None
        ready = None
        last_ner_stage = None
        cleanup_seconds = 0.0
        bootstrap_pin = None
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                   HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                   TMP=str(directory), TEMP=str(directory), XDG_CACHE_HOME=str(directory / 'cache'),
                   HF_HOME=str(directory / 'cache/hf'), HF_HUB_CACHE=str(directory / 'cache/hf/hub'),
                   TORCH_HOME=str(directory / 'cache/torch'), MPLCONFIGDIR=str(directory / 'cache/mpl'))
        try:
            try:
                from windows.runtime.name_worker import _locked_stream
                import hashlib
                bootstrap_pin = _locked_stream(_APP_ROOT / 'src/windows/runtime/analysis_worker.py')
                if hashlib.file_digest(bootstrap_pin, 'sha256').hexdigest() != self._startup_sources['runtime/analysis_worker.py']:
                    raise protocol.ProtocolError('worker_launcher_changed')
                process = self.process_factory([str(self.interpreter), '-B', '-I', '-S', '-X', 'utf8',
                                                str(_APP_ROOT / 'src/windows/runtime/analysis_worker.py'), '--request-dir', str(directory)],
                                               directory, env)
            except ProcessError as error:
                process = error.pending
                error_code = error.code
                if process is None:
                    raise
            launch = time.perf_counter()
            if error_code is None and self._ner is not None and not self.cancelled():
                # NER 시작 실패가 소유하는 Job은 OCR Job과 다르다. OCR의
                # ProcessError 처리로 NER 오류를 감싸 process를 바꾸지 않는다.
                self._ner.start()
            while True:
                if self.cancelled() or time.perf_counter() - started > MAX_REQUEST_SECONDS or error_code:
                    cancelled = self.cancelled()
                    if not cancelled and not error_code:
                        error_code = 'analysis_timeout'
                    self._request_stop(process, work.generation)
                if not cancelled and not error_code:
                    if self._ner is not None:
                        try:
                            self._ner.poll()
                            if self._ner.stage != last_ner_stage:
                                last_ner_stage = self._ner.stage
                                if last_ner_stage == 'infer':
                                    self._emit_work(work, 'fresh_stage', 'ner')
                        except Exception as error:
                            error_code = getattr(error, 'code', 'ner_runtime_failed')
                            self._request_stop(process, work.generation)
                    path = directory / 'event.json'
                    if path.exists():
                        try:
                            current = protocol.validate_event(protocol.read_json(path, protocol.MAX_EVENT_BYTES), request)
                            current_digest = protocol.digest(current)
                            if current['seq'] < sequence or (current['seq'] == sequence and current_digest != event_digest):
                                raise protocol.ProtocolError('event_order')
                            if current['seq'] > sequence:
                                event, sequence, event_digest = current, current['seq'], current_digest
                                stage = event['stage']
                                if (stage in ('prepare', 'ocr') and self._ner is not None
                                        and self._ner.stage in (None, 'ready', 'model_prepare')):
                                    stage = 'ocr_ner_prepare'
                                self._emit_work(work, 'fresh_stage', stage)
                        except PermissionError:
                            pass  # 원자적 파일 교체 중에는 경로가 잠깐 잠길 수 있다.
                        except Exception as error:
                            error_code = getattr(error, 'code', 'event_invalid')
                            self._request_stop(process, work.generation)
                if process.finished:
                    break
                time.sleep(.05)
            exit_code = process.poll()
            process.close()
            process = None
            if error_code and error_code != 'analysis_timeout':
                raise protocol.ProtocolError(error_code)
            if cancelled or self.cancelled():
                cancelled = True
            elif error_code:
                raise protocol.ProtocolError(error_code)
            else:
                # 프로세스 트리 전체가 종료된 뒤 최종 이벤트를 다시 읽는다.
                event = protocol.validate_event(protocol.read_json(directory / 'event.json', protocol.MAX_EVENT_BYTES), request)
                if event['seq'] < sequence or (event['seq'] == sequence and protocol.digest(event) != event_digest):
                    raise protocol.ProtocolError('event_order')
                if exit_code != 0 or event['status'] != 'complete':
                    raise protocol.ProtocolError(event.get('code', 'worker_exit_failed'))
                if self._ner is not None:
                    self._ner.require_released()
                self._emit_work(work, 'fresh_stage', 'adoption')
                doc, adoption_seconds = self.consumer(directory, request, self._snapshot, event)
                # total_seconds는 worker 시작 직전~채택 완료까지다. 아래 ready에서
                # 더하는 controller_ready_seconds는 큐/입력/정리/NER ack까지 포함한다.
                timing = dict(input_prepare_seconds=work.input_prepare_seconds, queue_seconds=work.queue_seconds,
                              request_prepare_seconds=request_prepare_seconds, launch_seconds=launch - started,
                              process_seconds=time.perf_counter() - launch - adoption_seconds,
                              adoption_seconds=adoption_seconds, total_seconds=time.perf_counter() - started)
                if self._ner is not None:
                    timing.update(self._ner.request_timing(started))
                ready = dict(document=doc, timing=timing)
        finally:
            # Job 전체가 종료되기 전에는 파일 정리/다음 요청을 진행하지 않는다.
            # 상태 확인 실패가 반복돼도 소유권을 버리지 않고 대기 상태를 알린다.
            if process is not None:
                self._drain_owned(process, work.generation)
            if bootstrap_pin is not None:
                bootstrap_pin.close()
            cleanup_started = time.perf_counter()
            try:
                if ready is None or cancelled or self.cancelled():
                    self._retire_ner(storage, work.generation)
                storage.discard_request(directory)
            except Exception:
                self._blocked = True
                self._retire_ner(storage, work.generation)
                raise
            cleanup_seconds = time.perf_counter() - cleanup_started
        if cancelled or self.cancelled():
            self._retire_ner(storage, work.generation)
            self._emit_work(work, 'fresh_cancelled', 'cancelled')
        elif ready is not None:
            acknowledgment_started = time.perf_counter()
            try:
                if self._ner is not None:
                    self._ner.acknowledge()
                    while self._ner.phase != 'idle':
                        if self.cancelled():
                            self._retire_ner(storage, work.generation)
                            self._emit_work(work, 'fresh_cancelled', 'cancelled')
                            return
                        if time.perf_counter() - acknowledgment_started > 10:
                            raise protocol.ProtocolError('ner_ack_timeout')
                        self._ner.poll()
                        if self._ner.phase != 'idle':
                            time.sleep(.025)
            except Exception:
                self._retire_ner(storage, work.generation)
                raise
            ready['timing'].update(request_cleanup_seconds=cleanup_seconds,
                                   ner_ack_seconds=time.perf_counter() - acknowledgment_started,
                                   controller_ready_seconds=time.perf_counter() - work.submitted_at)
            ready['input_info'] = self._snapshot.input_info()
            self._emit_work(work, 'fresh_ready', ready)
