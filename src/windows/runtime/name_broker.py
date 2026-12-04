"""FreshController 소유 스레드가 상주 CPU NER Job과 요청 ticket을 관리한다.

모델 재사용은 complete만으로 허용되지 않는다. release로 요청 쓰기권을 반납하고
부모가 결과 채택·요청 디렉터리 정리를 마친 뒤 ACK해야 다음 ticket을 예약한다.
phase는 이 교환 순서, dispatch_seq는 같은 모델 세션 안의 요청 번호다.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]

import os
import hashlib
from pathlib import Path
import time
import uuid

import windows.runtime.request_protocol as protocol
import windows.runtime.model_protocol as resident
from windows.runtime.windows_process import ManagedProcess, ProcessError

HERE = _APP_ROOT / 'src/windows'
NER_PY = _APP_ROOT / 'runtime/ner/python.exe'
RELEASE_SCHEMA = 'gui06-ner-release-v1'


def binding(epoch, dispatch_seq):
    return {**{name: epoch[name] for name in ('session_id', 'epoch', 'pins_sha256')},
            'dispatch_seq': dispatch_seq}


def verify_release_receipt(directory, request):
    """Both OCR worker and GUI consumer independently recheck closed artifacts."""
    directory = Path(directory).resolve(strict=True)
    descriptor = request['ner_session']
    if descriptor is None:
        raise protocol.ProtocolError('ner_session_missing')
    session = directory.parent.parent
    runtime = resident.runtime_dir(session, descriptor['epoch'])
    epoch = resident.read_control(runtime / 'epoch.json')
    resident.verify_epoch_sources(epoch)
    if descriptor != binding(epoch, descriptor['dispatch_seq']):
        raise protocol.ProtocolError('ner_session_identity')
    ticket = resident.make_ticket(directory, descriptor['dispatch_seq'])
    if ticket['request_sha256'] != protocol.digest(request):
        raise protocol.ProtocolError('ner_request_changed')
    receipt = resident.read_control(directory / 'ner-release.json')
    if not isinstance(receipt, dict) or set(receipt) != {'schema', 'complete', 'released'} or receipt['schema'] != RELEASE_SCHEMA:
        raise protocol.ProtocolError('ner_release_schema')
    complete, released = receipt['complete'], receipt['released']
    resident.validate_state(complete, epoch)
    resident.validate_state(released, epoch)
    if (complete['stage'] != 'complete' or released['stage'] != 'released'
            or complete['ticket'] != ticket or released['ticket'] != ticket
            or released['complete_sha256'] != protocol.digest(complete)
            or released['artifacts'] != complete['artifacts']
            or released['state_seq'] != complete['state_seq'] + 1
            or released['command_seq'] != complete['command_seq'] + 1):
        raise protocol.ProtocolError('ner_release_identity')
    resident.verify_artifacts(directory, released['artifacts'])
    run = protocol.read_bound_json(directory / 'ner/run.json',
                                  released['artifacts']['ner/run.json']['sha256'],
                                  released['artifacts']['ner/run.json']['bytes'])
    provenance = run.get('resident')
    if (not isinstance(provenance, dict)
            or 'isolated' in run or not resident.valid_run_metadata(run)
            or any(provenance.get(key) != epoch[key] for key in ('session_id', 'epoch', 'pins_sha256'))
            or provenance.get('ticket') != ticket
            or provenance.get('model_reused') != complete['model_reused']
            or provenance.get('model_forward') != complete['model_forward']
            or provenance.get('memory') != complete['memory']
            or any(provenance.get(key) != complete['timing'][key] for key in
                   ('initial_library_import_seconds', 'initial_constructor_seconds', 'inference_seconds'))
            or any(run.get(key) != complete['timing'][key] for key in
                   ('library_import_seconds', 'constructor_seconds'))):
        raise protocol.ProtocolError('ner_runtime_provenance')
    return receipt


class NerBroker:
    """FreshController의 소유 스레드만 호출한다. Qt 스레드가 phase를 바꾸지 않는다."""
    def __init__(self, session_dir, *, process_factory=ManagedProcess, interpreter=NER_PY,
                 allocate_runtime=None, expected_sources=None):
        self.session_dir = Path(session_dir).resolve(strict=True)
        self.epoch = resident.make_epoch(self.session_dir, uuid.uuid4().hex)
        if expected_sources is not None and (
                set(expected_sources) != set(resident.GUI_SOURCES)
                or any(self.epoch['pins'].get(str(HERE / name)) != value
                       for name, value in expected_sources.items())):
            raise protocol.ProtocolError('application_sources_changed')
        self.directory = resident.runtime_dir(self.session_dir, self.epoch['epoch'])
        if allocate_runtime is None:
            self.directory.mkdir()
        elif allocate_runtime(self.epoch['epoch']) != self.directory:
            raise protocol.ProtocolError('ner_runtime_allocation')
        resident.write_control(self.directory / 'epoch.json', self.epoch)
        self.process_factory, self.interpreter = process_factory, interpreter
        self.process = None
        self.dispatch_seq = self.command_seq = self.state_seq = 0
        self.state_digest = None
        self.stage = None
        self.ticket = self.complete = self.released = None
        self.request = self.request_directory = None
        self.phase = 'idle'
        self.launch_seconds = 0.0
        self.model_ready_at = self.input_ready_at = self.dispatch_at = None
        self.forward_used = False
        self._bootstrap_pin = None

    def descriptor(self):
        if self.phase != 'idle':
            raise protocol.ProtocolError('ner_not_idle')
        resident.verify_epoch_sources(self.epoch)
        self.dispatch_seq += 1
        self.input_ready_at = self.dispatch_at = None
        self.phase = 'reserved'
        return binding(self.epoch, self.dispatch_seq)

    def attach(self, directory, request):
        if self.phase != 'reserved' or request.get('ner_session') != binding(self.epoch, self.dispatch_seq):
            raise protocol.ProtocolError('ner_request_identity')
        self.request_directory, self.request = Path(directory), request
        self.phase = 'waiting_input'

    def start(self):
        """이번 OCR Job에 GO를 보낸 뒤에만 소유 스레드가 호출한다."""
        if self.phase != 'waiting_input':
            raise protocol.ProtocolError('ner_start_state')
        if self.process is not None:
            return
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                   HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
        started = time.perf_counter()
        try:
            from windows.runtime.name_worker import _locked_stream
            self._bootstrap_pin = _locked_stream(_APP_ROOT / 'src/windows/runtime/name_worker.py')
            if hashlib.file_digest(self._bootstrap_pin, 'sha256').hexdigest() != self.epoch['pins'][str(_APP_ROOT / 'src/windows/runtime/name_worker.py')]:
                raise protocol.ProtocolError('ner_launcher_changed')
            self.process = self.process_factory(
                [str(self.interpreter), '-B', '-I', '-S', '-X', 'utf8',
                 str(_APP_ROOT / 'src/windows/runtime/name_worker.py'), '--runtime-dir', str(self.directory)], self.directory, env)
        except ProcessError as error:
            self.process = error.pending
            raise
        finally:
            self.launch_seconds = time.perf_counter() - started

    def _command(self, action, complete_sha256=None):
        self.command_seq += 1
        message = resident.make_command(self.epoch, self.command_seq, action, self.ticket, complete_sha256)
        resident.write_control(self.directory / 'command.json', message)

    def _state(self):
        if self.process is None:
            return None, False
        exited = self.process.poll() is not None
        path = self.directory / 'state.json'
        try:
            state = resident.read_control(path)
        except (FileNotFoundError, PermissionError):
            if exited:
                raise protocol.ProtocolError('ner_worker_exited') from None
            return None, False
        resident.validate_state(state, self.epoch)
        signature = protocol.digest(state)
        if (state['state_seq'] < self.state_seq
                or (state['state_seq'] == self.state_seq and signature != self.state_digest)):
            raise protocol.ProtocolError('ner_state_order')
        changed = state['state_seq'] > self.state_seq
        if changed:
            if state['command_seq'] > self.command_seq:
                raise protocol.ProtocolError('ner_unsolicited_state')
            if state['stage'] == 'failure':
                raise protocol.ProtocolError(state['code'])
            self.state_seq, self.state_digest, self.stage = state['state_seq'], signature, state['stage']
            if self.stage == 'model_ready':
                self.model_ready_at = time.perf_counter()
        if exited:
            raise protocol.ProtocolError('ner_worker_exited')
        return state, changed

    def poll(self):
        """Service bounded control messages while the independent OCR Job runs."""
        state, changed = self._state()
        if self.phase == 'waiting_input' and self.ticket is None:
            path = self.request_directory / 'ner-input.json'
            if path.is_file():
                resident.verify_epoch_sources(self.epoch)
                self.ticket = resident.make_ticket(self.request_directory, self.dispatch_seq)
                if self.ticket['request_sha256'] != protocol.digest(self.request):
                    raise protocol.ProtocolError('ner_request_changed')
                self.input_ready_at = time.perf_counter()
        if state is None:
            return
        if self.phase == 'waiting_input':
            stages = resident.STARTUP_STAGES if self.dispatch_seq == 1 else {'idle'}
            if state['stage'] not in stages or state['command_seq'] != self.command_seq:
                raise protocol.ProtocolError('ner_start_state')
            # Any validated startup publication proves the child acquired its
            # own source handles. Earlier states may have been overwritten.
            if self._bootstrap_pin is not None:
                self._bootstrap_pin.close()
                self._bootstrap_pin = None
            if self.ticket is not None and state['stage'] in {'model_ready', 'idle'}:
                self._command('analyze')
                self.dispatch_at = time.perf_counter()
                self.phase = 'analyzing'
            return
        if not changed:
            return
        if self.phase == 'analyzing':
            if (state['ticket'] != self.ticket or state['command_seq'] != self.command_seq
                    or state['stage'] not in {'request_prepare', 'infer', 'complete'}):
                raise protocol.ProtocolError('ner_analysis_state')
            if state['stage'] == 'complete':
                forward = state['model_forward']
                if forward['first_in_epoch'] != bool(forward['count'] and not self.forward_used):
                    raise protocol.ProtocolError('ner_forward_history')
                resident.verify_artifacts(self.request_directory, state['artifacts'])
                self.forward_used |= bool(forward['count'])
                self.complete = state
                self._command('release', protocol.digest(state))
                self.phase = 'releasing'
        elif self.phase == 'releasing':
            if (state['stage'] != 'released' or state['ticket'] != self.ticket
                    or state['command_seq'] != self.command_seq
                    or state['complete_sha256'] != protocol.digest(self.complete)
                    or state['artifacts'] != self.complete['artifacts']
                    or state['state_seq'] != self.complete['state_seq'] + 1):
                raise protocol.ProtocolError('ner_release_state')
            resident.verify_artifacts(self.request_directory, state['artifacts'])
            self.released = state
            receipt = dict(schema=RELEASE_SCHEMA, complete=self.complete, released=state)
            resident.write_control(self.request_directory / 'ner-release.json', receipt)
            self.phase = 'released'
        elif self.phase == 'acknowledging':
            if state['stage'] != 'idle' or state['ticket'] is not None or state['command_seq'] != self.command_seq:
                raise protocol.ProtocolError('ner_ack_state')
            self.ticket = self.complete = self.released = None
            self.request = self.request_directory = None
            self.phase = 'idle'
        elif self.phase in {'released', 'idle', 'reserved', 'waiting_input'}:
            raise protocol.ProtocolError('ner_unexpected_state')

    def request_timing(self, started):
        timing = dict(ner_launch_seconds=self.launch_seconds if self.dispatch_seq == 1 else 0.0,
                      ner_input_ready_observed_seconds=self.input_ready_at - started,
                      ner_dispatch_seconds=self.dispatch_at - started)
        if self.dispatch_seq == 1:
            timing['ner_model_ready_observed_seconds'] = self.model_ready_at - started
        return timing

    def require_released(self):
        if self.phase != 'released' or self.released is None:
            raise protocol.ProtocolError('ner_release_missing')
        self.poll()
        receipt = verify_release_receipt(self.request_directory, self.request)
        if receipt != dict(schema=RELEASE_SCHEMA, complete=self.complete, released=self.released):
            raise protocol.ProtocolError('ner_release_replaced')
        return receipt

    def acknowledge(self):
        if self.phase != 'released' or self.request_directory.exists():
            raise protocol.ProtocolError('ner_cleanup_before_ack')
        self._command('ack', protocol.digest(self.complete))
        self.phase = 'acknowledging'

    def cancel(self):
        if self.process is not None:
            self.process.cancel()

    @property
    def quiet(self):
        return self.process is None or self.process.finished

    def close(self):
        if self.process is not None:
            if not self.process.finished:
                raise protocol.ProtocolError('ner_process_running')
            self.process.close()
            self.process = None
        if self._bootstrap_pin is not None:
            self._bootstrap_pin.close()
            self._bootstrap_pin = None
        self.ticket = self.complete = self.released = None
        self.request = self.request_directory = None
        self.phase = 'closed'
