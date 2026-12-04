"""요청 스냅샷 하나를 OCR → NER/규칙 → 좌표 보정으로 처리하는 worker 로직.

request의 image_id/request_id/generation과 파일·RGB 해시를 끝까지 붙여 반환한다.
OCR/NER 원문은 요청 디렉터리의 산출물에만 담고 event에는 넣지 않는다. 탐지 후보의
구간은 OCR 원문 코드 포인트 [start,end), 좌표는 원본 이미지 픽셀이다. 단계 순서와
동결 알고리즘/모델 핀은 정책의 일부이며 버전명에 v0가 있어도 현재 제품 경로다.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]

import hashlib
import importlib.util
import math
from pathlib import Path
import re
import subprocess
import sys
import time

from windows.runtime.request_protocol import (rc1_frozen_files, rc1_ocr_metadata,
    ANALYSIS_SCHEMA, ENGINE_VERSION, MAX_CANDIDATES, MAX_DETAIL_TOKENS, MAX_MASK_BYTES,
    MAX_RESULT_BYTES, MAX_SEGMENTS, MAX_TEXT, MAX_UNITS, ProtocolError, atomic_json, digest,
    read_bound_json, read_json, sha, validate_snapshot,
)
from windows.runtime.model_protocol import (REAL_FIX_DIR, REAL_FIX_VERSION, real_fix_pins, read_real_fix_source, ACCOUNT_JOINT_SOURCE, ACCOUNT_JOINT_VERSION,
                               SPACED_EMAIL_SOURCE, SPACED_EMAIL_VERSION, read_spaced_email_source,
                               CONTACT_CANDIDATES_SOURCE, CONTACT_CANDIDATES_VERSION, DETAIL_GEOMETRY_SOURCE,
                               DETAIL_GEOMETRY_VERSION, contact_coordinate_pins, read_contact_candidates_source,
                               read_detail_geometry_source,
                               EMAIL_TAIL_SOURCE, EMAIL_TAIL_VERSION, MODEL_PIN, METHOD_SHA, additional_source_pins,
                               NAME_ACCOUNT_FEATURES, NAME_ACCOUNT_SOURCE, NAME_ACCOUNT_VERSION,
                               PRODUCER_SOURCES, read_account_joint_source, read_email_tail_source, read_name_account_source,
                               valid_model_result)


HERE = _APP_ROOT / 'src/windows'
EXPERIMENTS = _APP_ROOT / 'src/windows'
ACCOUNT2 = _APP_ROOT / 'src/windows/engine/accounts'
OCR_CONFIGURATION = _APP_ROOT / 'config/windows/ocr-ner-link-v0/ocr-settings.json'
NER_REVISION = MODEL_PIN['revision']
NER_WEIGHTS = MODEL_PIN['weights_sha256']
DETECTION_STATUSES = {'ok', 'failure', 'partial_failure'}
REASON_EXCEPTION = re.compile(r'^([A-Za-z_][A-Za-z_0-9]*): ')


class EngineFailure(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def strip_exception_text(value):
    """OCR/후보 원문·상태는 보존하고 예외 진단의 자유 서술만 제거한다."""
    if isinstance(value, list):
        return [strip_exception_text(entry) for entry in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for key, entry in value.items():
        if key == 'message':
            out[key] = 'diagnostic_message_omitted'
        elif key == 'reasons' and isinstance(entry, list):
            out[key] = [REASON_EXCEPTION.match(reason)[1]
                        if isinstance(reason, str) and REASON_EXCEPTION.match(reason) else reason
                        for reason in entry]
        else:
            out[key] = strip_exception_text(entry)
    return out


def load_runtime():
    # 배포본의 account-field-link-v1/runtime/run.py가 기존 단계 API를 묶는다.
    # 개발본 LOCALAPPDATA 경로로 되돌리면 배포용 모델/설정 결합이 깨진다.
    runtime_dir = _APP_ROOT / 'src/windows/engine/accounts'
    sys.path.insert(0, str(runtime_dir))
    name = 'gui02_account2_run'
    spec = importlib.util.spec_from_file_location(name, _APP_ROOT / 'src/windows/engine/accounts/runner.py')
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    return run


def _load_stage(name, path, source):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(source, str(path), 'exec'), module.__dict__)
    return module


def load_account_joint():
    module = _load_stage('_gui_account2_block_fix', ACCOUNT_JOINT_SOURCE, read_account_joint_source())
    if module.VERSION != ACCOUNT_JOINT_VERSION:
        raise EngineFailure('account2_version_mismatch')
    return module.supplement


def _load_name_account():
    module = _load_stage('_gui_name_account', NAME_ACCOUNT_SOURCE, read_name_account_source())
    if module.VERSION != NAME_ACCOUNT_VERSION or module.FEATURES != NAME_ACCOUNT_FEATURES:
        raise EngineFailure('name_account_version_mismatch')
    return module.improve


def repair_detail_geometry(rgb, ocr, identity, detail):
    module = _load_stage('_gui_detail_geometry', DETAIL_GEOMETRY_SOURCE, read_detail_geometry_source())
    if module.VERSION != DETAIL_GEOMETRY_VERSION:
        raise EngineFailure('detail_geometry_version_mismatch')
    return module.repair(rgb, ocr, identity, detail)


def contact_candidate_receipt(detection):
    audit = detection['contact_candidates_audit']
    return dict(version=CONTACT_CANDIDATES_VERSION, status=audit['status'],
                phone_added=len(audit['phone_actions']), account_trimmed=len(audit['account_actions']),
                audit_sha256=digest(audit))


def build_postprocess_baseline(run, item, recall, account01):
    module = _load_stage('_gui_email_tail', EMAIL_TAIL_SOURCE, read_email_tail_source())
    if module.VERSION != EMAIL_TAIL_VERSION:
        raise EngineFailure('email_tail_version_mismatch')
    started = time.perf_counter()
    ocr, case, baseline = (item[key] for key in ('ocr', 'case', 'baseline'))
    replacement, audit = module.supplement(ocr, case, baseline, run.api.field.improved_contacts)
    if audit['actions']:
        require_candidate_budget(replacement['configs']['FULL'], ocr['input']['width'], ocr['input']['height'])
    receipt = dict(version=EMAIL_TAIL_VERSION, status=audit['status'],
                   added_count=len(audit['actions']), audit_sha256=digest(audit))
    item['timing']['EMAIL_TAIL_seconds'] = time.perf_counter() - started

    contacts = _load_stage('_gui_contact_candidates', CONTACT_CANDIDATES_SOURCE, read_contact_candidates_source())
    if contacts.VERSION != CONTACT_CANDIDATES_VERSION:
        raise EngineFailure('contact_candidates_version_mismatch')
    started = time.perf_counter()
    replacement, account_actions = contacts.account_overlay(ocr, case, replacement)
    item['timing']['CONTACT_ACCOUNT_seconds'] = time.perf_counter() - started
    rgb = item['rgb']
    run.api.verify_detection(case, replacement)
    field = run.api.field

    def relate(source, pixels):
        return contacts.phone_relations(field, source, pixels, replacement)

    started = time.perf_counter()
    detection, relations = field.supplement(ocr, replacement, rgb, relation_fn=relate)
    item['timing']['FIELD_seconds'] = time.perf_counter() - started
    phone_actions = relations.get('phone_split_actions', [])
    if phone_actions:
        require_candidate_budget(detection['configs']['FULL'], ocr['input']['width'], ocr['input']['height'])
    contact_status = 'applied' if contacts.eligible(ocr, replacement) else 'skipped_upstream'
    if relations['status'] != 'ok':
        contact_status = 'field_failure'
    detection['contact_candidates_audit'] = dict(version=CONTACT_CANDIDATES_VERSION, status=contact_status,
                                                 input_case_sha256=digest(case),
                                                 account_actions=account_actions, phone_actions=phone_actions)
    contact_sha = digest(detection['contact_candidates_audit'])
    started = time.perf_counter()
    detection, relations = recall(ocr, case, replacement, detection, relations, rgb)
    item['timing']['PII_RECALL_seconds'] = time.perf_counter() - started
    started = time.perf_counter()
    detection, relations = account01(ocr, detection, relations, rgb)
    item['timing']['ACCOUNT01_seconds'] = time.perf_counter() - started
    if digest(detection.get('email_tail_audit')) != receipt['audit_sha256']:
        raise EngineFailure('email_tail_audit_changed')
    if digest(detection.get('contact_candidates_audit')) != contact_sha:
        raise EngineFailure('contact_candidates_audit_changed')
    return detection, relations, receipt


def apply_name_account(ocr, case, baseline, detection, relations):
    if 'name_account_audit' in detection or 'name_account_stage' in relations:
        raise EngineFailure('name_account_duplicate')
    width, height = ocr['input']['width'], ocr['input']['height']
    before = detection['configs']['FULL']
    # Preserve the ACCOUNT2 limit even when the rule could remove a candidate.
    require_candidate_budget(before, width, height)
    apply = _load_name_account()
    inputs = (ocr, case, baseline, detection, relations)
    input_sha = digest(inputs)
    eligible = (ocr['status'] == baseline['raw_names_status'] == detection['status'] == relations['status'] == 'ok'
                and all(status == 'ok' for status in detection['config_statuses'].values()))
    try:
        result, updated = apply(*inputs, features=NAME_ACCOUNT_FEATURES)
    except Exception:
        raise EngineFailure('name_account_failed') from None
    if digest(inputs) != input_sha:
        raise EngineFailure('name_account_input_changed')
    after = result['configs']['FULL']
    require_candidate_budget(after, width, height)

    stage = dict(version=NAME_ACCOUNT_VERSION, features=list(NAME_ACCOUNT_FEATURES),
                 status='applied' if eligible else 'skipped_upstream', applied_count=int(eligible))
    if not eligible:
        if result != detection or updated != relations:
            raise EngineFailure('name_account_result_invalid')
        return result, updated, stage

    kept_detection = {key: value for key, value in result.items() if key not in ('configs', 'name_account_audit')}
    kept_relations = {key: value for key, value in updated.items() if key not in ('relations', 'name_account_stage')}
    configs = {key: value for key, value in result['configs'].items() if key != 'FULL'}
    audit = result.get('name_account_audit')
    expected_audit = dict(version=NAME_ACCOUNT_VERSION, features=stage['features'], case_id=case['id'],
                          input_case_sha256=digest(case), before_candidate_version=digest(before),
                          after_candidate_version=digest(after))
    if (kept_detection != {key: value for key, value in detection.items() if key != 'configs'}
            or kept_relations != {key: value for key, value in relations.items() if key != 'relations'}
            or configs != {key: value for key, value in detection['configs'].items() if key != 'FULL'}
            or not isinstance(audit, dict) or audit != updated.get('name_account_stage')
            or any(audit.get(key) != value for key, value in expected_audit.items())):
        raise EngineFailure('name_account_result_invalid')
    return result, updated, stage


def relations_without_replay_times(relations):
    """독립 재계산마다 달라지는 세 단계의 측정 초만 비교에서 제외한다.

    원본 dict를 바꾸지 않는다. 다른 중첩 seconds나 timing은 의미 자료로 남긴다.
    producer의 입력 영수증과 consumer의 재계산 비교가 같은 범위를 사용한다.
    """
    stable = {key: value for key, value in relations.items() if key != 'seconds'}
    for stage in ('account_stage', 'account_joint'):
        if stage in stable:
            stable[stage] = {key: value for key, value in stable[stage].items() if key != 'seconds'}
    return stable


def apply_real_fix(ocr, case, baseline, detection, relations, rgb):
    if 'real_fix_audit' in detection or 'real_fix_stage' in relations:
        raise EngineFailure('real_fix_duplicate')
    before = digest((ocr, case, baseline, detection, relations))
    eligible = (ocr['status'] == baseline['raw_names_status'] == detection['status'] == relations['status'] == 'ok'
                and all(value == 'ok' for value in detection['config_statuses'].values()))
    if not eligible:
        return detection, relations, dict(version=REAL_FIX_VERSION, status='skipped_upstream', actions=0)
    require_candidate_budget(detection['configs']['FULL'], ocr['input']['width'], ocr['input']['height'])
    try:
        modules = {name: _load_stage('_gui_real_fix_' + name[:-3], REAL_FIX_DIR / name, read_real_fix_source(name))
                   for name in ('layout.py', 'phones.py', 'names.py')}
        result, updated, phone_actions = modules['phones.py'].apply(ocr, detection, relations, rgb, layout=modules['layout.py'])
        result, updated, name_actions = modules['names.py'].apply(ocr, baseline, result, updated, rgb, layout=modules['layout.py'])
    except Exception:
        raise EngineFailure('real_fix_failed') from None
    if before != digest((ocr, case, baseline, detection, relations)):
        raise EngineFailure('real_fix_input_changed')
    require_candidate_budget(result['configs']['FULL'], ocr['input']['width'], ocr['input']['height'])
    stable_relations = relations_without_replay_times(relations)
    audit = dict(version=REAL_FIX_VERSION, input_sha256=digest((ocr, case, baseline, detection, stable_relations)),
                 before_candidate_version=digest(detection['configs']['FULL']),
                 after_candidate_version=digest(result['configs']['FULL']),
                 phone_actions=phone_actions, name_actions=name_actions)
    result['real_fix_audit'] = audit
    updated['real_fix_stage'] = audit
    stage = dict(version=REAL_FIX_VERSION, status='applied',
                 actions=len(phone_actions)+len(name_actions), audit_sha256=digest(audit))
    return result, updated, stage


def apply_spaced_email(ocr, case, baseline, detection, relations, rgb, legacy_contacts):
    if 'spaced_email_audit' in detection or 'spaced_email_stage' in relations:
        raise EngineFailure('spaced_email_duplicate')
    eligible = (ocr['status'] == baseline['raw_names_status'] == detection['status'] == relations['status'] == 'ok'
                and all(value == 'ok' for value in detection['config_statuses'].values()))
    if not eligible:
        return detection, relations, dict(version=SPACED_EMAIL_VERSION, status='skipped_upstream', added_count=0)
    before = digest((ocr, case, baseline, detection, relations))
    require_candidate_budget(detection['configs']['FULL'], ocr['input']['width'], ocr['input']['height'])
    try:
        module = _load_stage('_gui_spaced_email', SPACED_EMAIL_SOURCE, read_spaced_email_source())
        if module.VERSION != SPACED_EMAIL_VERSION:
            raise ValueError('spaced_email_version_mismatch')
        layout = _load_stage('_gui_real_fix_layout', REAL_FIX_DIR / 'layout.py', read_real_fix_source('layout.py'))
        result, updated, actions = module.apply(ocr, case, detection, relations, rgb, legacy_contacts, layout=layout)
    except Exception:
        raise EngineFailure('spaced_email_failed') from None
    if before != digest((ocr, case, baseline, detection, relations)):
        raise EngineFailure('spaced_email_input_changed')
    require_candidate_budget(result['configs']['FULL'], ocr['input']['width'], ocr['input']['height'])
    stable = relations_without_replay_times(relations)
    audit = dict(version=SPACED_EMAIL_VERSION, input_sha256=digest((ocr, case, baseline, detection, stable)),
                 before_candidate_version=digest(detection['configs']['FULL']),
                 after_candidate_version=digest(result['configs']['FULL']), actions=actions)
    result['spaced_email_audit'] = audit
    updated['spaced_email_stage'] = audit
    return result, updated, dict(version=SPACED_EMAIL_VERSION, status='applied',
                                 added_count=len(actions), audit_sha256=digest(audit))


def frozen_sources():
    """고정 방법 해시와 이번 실행의 GUI 생산 소스 해시를 함께 반환한다.

    METHOD_FREEZE 및 개별 *_SHA는 고정 계약, PRODUCER_SOURCES는 시작 당시
    바이트를 요청/epoch에 묶는 계약이다. 새 소스 작업본에서 GUI 수정은 가능하지만
    실행 중 변경은 거부된다. 역사적 application.sha256을 갱신하는 함수가 아니다.
    """
    method = _APP_ROOT / 'config/windows/account-field-link-v1/METHOD_FREEZE.json'
    try:
        frozen = rc1_frozen_files(method, METHOD_SHA)
    except ProtocolError:
        raise EngineFailure('method_pin_mismatch') from None
    # The constructors verify local weights themselves. Verify the code/settings
    # used here without rehashing all model files or opening evaluation inputs.
    sources = {Path(path) for path in frozen if Path(path).suffix == '.py'}
    sources.update({OCR_CONFIGURATION, _APP_ROOT / 'config/windows/text-detection-ab-v0/models.json'})
    hashes = {path: sha(path) for path in sorted(sources)}
    if any(path.resolve() != path or frozen.get(str(path)) != value for path, value in hashes.items()):
        raise EngineFailure('method_source_mismatch')
    hashes[method] = METHOD_SHA
    # 읽기/거부 순서는 worker 경계에 남긴다. 고정 구성원만 공통 선언에서 받는다.
    read_account_joint_source()
    read_name_account_source()
    read_email_tail_source()
    contact_coordinate_pins(verify=True)
    real_fix_pins(verify=True)
    read_spaced_email_source()
    hashes.update(additional_source_pins())
    for name in PRODUCER_SOURCES:
        hashes[HERE / name] = sha(HERE / name)
    return {path.relative_to(_APP_ROOT).as_posix(): value for path, value in hashes.items()}


def verify_ner_reply(request_dir, case, job_sha, *, receipt=None):
    job_path = request_dir / 'ner-input.json'
    output = request_dir / 'ner'
    paths = (job_path, output / 'run.json', output / '000.json')
    if any(path.resolve(strict=True) != path or not path.is_file() for path in paths):
        raise ValueError('Redirected NER artifact')
    artifacts = receipt['released']['artifacts'] if receipt is not None else None
    if artifacts is None:
        run = read_json(paths[1], MAX_RESULT_BYTES)
        result_bytes = None
    else:
        run_binding = artifacts['ner/run.json']
        run = read_bound_json(paths[1], run_binding['sha256'], run_binding['bytes'])
        result_bytes = artifacts['ner/000.json']['bytes']
    records = run['records']
    if (run['input_sha256'] != job_sha or sha(job_path) != job_sha
            or not isinstance(records, list) or len(records) != 1):
        raise ValueError('NER job binding or record count mismatch')
    record = records[0]
    if record['id'] != case['id'] or record['output'] != '000.json':
        raise ValueError('NER record identity or output mismatch')
    if artifacts is not None and record['sha256'] != artifacts['ner/000.json']['sha256']:
        raise ValueError('Invalid NER result size or digest')
    try:
        result = read_bound_json(paths[2], record['sha256'], result_bytes)
    except ProtocolError:
        raise ValueError('Invalid NER result size or digest') from None
    if (result['id'] != case['id']
            or result['input_case_sha256'] != digest(case)
            or result['status'] != record['status'] or result['status'] not in DETECTION_STATUSES
            or result['config_statuses']['FULL'] != result['status']
            or record['candidates'] != len(result['configs']['FULL'])):
        raise ValueError('NER result digest, status or count mismatch')
    if not valid_model_result(result, run, receipt['complete'] if receipt is not None else None):
        raise ValueError('NER model, results or metrics differ from the CPU pin')
    for seconds in (run['library_import_seconds'], run['constructor_seconds'],
                    result['timing']['single_path_ms'], record['detection_ms']):
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
            raise ValueError('Invalid NER timing')
    if record['detection_ms'] != result['timing']['single_path_ms']:
        raise ValueError('NER detection timing mismatch')
    return strip_exception_text(result), strip_exception_text(run)


def _run_isolated_ner(request_dir, executable, emit, timing, job_sha, source_hashes):
    from windows.runtime.name_worker import _locked_stream

    bootstrap = _APP_ROOT / 'src/windows/runtime/name_bootstrap.py'
    command = [str(executable), '-B', '-I', '-S', '-X', 'utf8',
               str(bootstrap), '--request-dir', str(request_dir), '--input-sha256', job_sha,
               '--producer-sha256', digest(source_hashes)]
    started = time.perf_counter()
    with _locked_stream(bootstrap) as pin:
        if hashlib.file_digest(pin, 'sha256').hexdigest() != source_hashes.get(
                bootstrap.relative_to(_APP_ROOT).as_posix()):
            raise EngineFailure('ner_isolated_sources_changed')
        process = subprocess.Popen(command, cwd=request_dir, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        timing['NER_launch_seconds'] = time.perf_counter() - started
        announced = False
        while True:
            if not announced and (request_dir / 'ner/run.json').is_file():
                # An empty records array is progress only.
                emit('ner')
                announced = True
            try:
                exit_code = process.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                continue
            break
    timing['NER_process_seconds'] = time.perf_counter() - started
    if exit_code == 2:
        raise EngineFailure('ner_isolation_blocked')
    if exit_code != 0:
        raise EngineFailure('ner_process_failed')
    if not announced:
        emit('ner')


def _wait_for_ner_release(request_dir, request, timing):
    from windows.runtime.name_broker import verify_release_receipt

    started = time.perf_counter()
    path = request_dir / 'ner-release.json'
    # The GUI owns the Jobs and the deadline. It publishes the atomic receipt
    # only after the NER runtime has surrendered this request's write scope.
    while True:
        try:
            path.lstat()
            break
        except FileNotFoundError:
            time.sleep(.025)
    receipt = verify_release_receipt(request_dir, request)
    timing['NER_handoff_seconds'] = time.perf_counter() - started
    return receipt


def run_ner(case, request_dir, executable, emit, timing, *, request=None, source_hashes=None):
    job = request_dir / 'ner-input.json'
    atomic_json(job, dict(schema='ocr-link-ner-input-v1', cases=[case]))
    job_sha = sha(job)
    resident = request is not None and request['ner_session'] is not None
    receipt = None
    if resident:
        receipt = _wait_for_ner_release(request_dir, request, timing)
    else:
        _run_isolated_ner(request_dir, executable, emit, timing, job_sha,
                          frozen_sources() if source_hashes is None else source_hashes)
    try:
        result, run = verify_ner_reply(request_dir, case, job_sha, receipt=receipt)
    except (KeyError, OSError, ProtocolError, TypeError, ValueError):
        raise EngineFailure('ner_reply_invalid') from None
    if resident:
        timing.update({'NER_' + key: value for key, value in receipt['complete']['timing'].items()})
    else:
        timing.update(NER_library_import_seconds=run['library_import_seconds'],
                      NER_constructor_seconds=run['constructor_seconds'],
                      NER_single_path_ms=result['timing']['single_path_ms'],
                      NER_forward_wall_ms=result['timing']['forward_wall_ms'],
                      NER_forward_cuda_event_ms=result['timing']['forward_cuda_event_ms'],
                      NER_inference_seconds=run['isolated']['inference_seconds'])
    return result, run, receipt['released']['memory_idle'] if receipt is not None else None


def require_candidate_budget(candidates, width, height):
    if (len(candidates) > MAX_CANDIDATES or (len(candidates) + 4) * width * height > MAX_MASK_BYTES
            or sum(len(candidate['segments']) for candidate in candidates) > MAX_SEGMENTS):
        raise EngineFailure('candidate_budget_exceeded')


def analyze(request, request_dir, emit, *, worker_startup_seconds=None, source_hashes=None):
    """추론 결과를 반환한다. 마스크 선택·렌더·클립보드 게시까지 하지 않는다.

    timing의 *_seconds는 perf_counter 경과 초, NER의 *_ms는 밀리초다.
    첫 모델 준비와 추론 시간은 별도 필드로 보존한다. 상태가 실패여도 빈 후보를
    정상 결과로 바꾸지 않으며, GUI consumer가 같은 결합/후처리를 독립 재계산한다.
    """
    started = time.perf_counter()
    emit('prepare')
    hashes = frozen_sources() if source_hashes is None else source_hashes
    run = load_runtime()
    api = run.api
    if run.inputs.OCR_CONFIGURATION != OCR_CONFIGURATION:
        raise EngineFailure('ocr_configuration_mismatch')
    snapshot = request['snapshot']
    path = validate_snapshot(request_dir, request)
    row = dict(image_id=request['image_id'], image_path=str(path), width=snapshot['width'],
               height=snapshot['height'], sha256=snapshot['file_sha256'], split='local',
               family_id='gui02-snapshot', _path=path, _manifest=None)
    decoding = time.perf_counter()
    rgb, transforms = api.support.decode(row)
    if hashlib.sha256(rgb.tobytes()).hexdigest() != snapshot['rgb_sha256']:
        raise EngineFailure('snapshot_rgb_mismatch')
    timing = dict(runtime_preparation_seconds=decoding - started,
                  decode_seconds=time.perf_counter() - decoding)
    if worker_startup_seconds is not None:
        timing['worker_startup_seconds'] = worker_startup_seconds
    run_id = 'rapid-gui02-' + request['request_id']

    with api.support.ocr_runner.python_network_guard():
        from windows.engine.ocr.rapid import Adapter

        preparing_ocr = time.perf_counter()
        adapter = Adapter(api.support.ASSETS)
        if adapter.metadata != rc1_ocr_metadata(run.inputs.OCR_CONFIGURATION):
            raise EngineFailure('ocr_configuration_mismatch')
        timing['OCR_preparation_seconds'] = time.perf_counter() - preparing_ocr
        emit('ocr')
        infer_started = time.perf_counter()
        try:
            raw = adapter.infer(rgb)
        except Exception as error:
            raw = dict(status='failure', units=[], errors=[dict(stage='OCR', type=type(error).__name__)])
        timing['OCR_inference_seconds'] = time.perf_counter() - infer_started
        transforms.extend(raw.get('transforms', []))
        serial_fields = ('status', 'units', 'errors', 'details', 'metrics')
        ocr = api.support.finalize(strip_exception_text({key: raw[key] for key in serial_fields if key in raw}),
                                   row, run_id, adapter.metadata)
        ocr['artifacts'] = {'transforms': 'transforms'}
        if len(ocr['units']) > MAX_UNITS or sum(len(unit['text']) for unit in ocr['units']) > MAX_TEXT:
            raise EngineFailure('ocr_budget_exceeded')
        identity, case = api.link.bind_ocr(ocr, row, transforms, rgb, run_id)
        source = dict(input_path=str(path), identity=identity, input_manifest=None)

        emit('ner_prepare')
        baseline, ner_run, ner_idle_memory = run_ner(case, request_dir, api.support.NER_PY, emit, timing,
                                                     request=request, source_hashes=hashes)

        emit('detail')
        detail_started = time.perf_counter()
        detail_prepared = None
        try:
            extractor = api.detail_adapter.DetailExtractor(api.support.ASSETS)
            detail_prepared = time.perf_counter()
            detail = extractor.extract(rgb, ocr, identity)
        except Exception as error:
            detail = dict(schema_version='ocr-coordinate-details-v0', identity=identity,
                          status='failure', units=[], reasons=[type(error).__name__])
        detail_finished = time.perf_counter()
        timing['detail_preparation_seconds'] = (detail_prepared or detail_finished) - detail_started
        if detail_prepared is not None:
            timing['detail_extract_seconds'] = detail_finished - detail_prepared
        detail = strip_exception_text(detail)
        if sum(len(unit.get('tokens', [])) for unit in detail['units']) > MAX_DETAIL_TOKENS:
            raise EngineFailure('detail_budget_exceeded')

    repair_started = time.perf_counter()
    effective_detail, geometry_receipt = repair_detail_geometry(rgb, ocr, identity, detail)
    if sum(len(unit.get('tokens', [])) for unit in effective_detail['units']) > MAX_DETAIL_TOKENS:
        raise EngineFailure('detail_budget_exceeded')
    timing['detail_geometry_seconds'] = time.perf_counter() - repair_started
    emit('postprocess')
    # 순서가 결과의 일부다: 이메일 꼬리/연락처 → FIELD → RECALL → ACCOUNT01
    # → ACCOUNT2 → 이름·계정 → 실제 사례 보정 → 공백 이메일 → 최종 좌표 연결.
    # 새 규칙은 여기와 fresh_consumer의 재검증 경로를 함께 검토해야 한다.
    recall = run.load('_account02_previous_recall', _APP_ROOT / 'src/windows/engine/detection/recall.py').improve
    account01 = run.load('_account02_previous_account', _APP_ROOT / 'src/windows/engine/accounts/fields.py').supplement
    joint = load_account_joint()
    item = dict(ocr=ocr, case=case, rgb=rgb, baseline=baseline, identity=identity, timing=timing)
    previous, relations, email_tail = build_postprocess_baseline(run, item, recall, account01)
    contact_candidates = contact_candidate_receipt(previous)
    detection, relations = run.apply_joint(item, previous, relations, joint)
    detection, relations = strip_exception_text(detection), strip_exception_text(relations)
    name_account_started = time.perf_counter()
    detection, relations, name_account = apply_name_account(ocr, case, baseline, detection, relations)
    timing['NAME_ACCOUNT_seconds'] = time.perf_counter() - name_account_started
    real_fix_started = time.perf_counter()
    detection, relations, real_fix = apply_real_fix(ocr, case, baseline, detection, relations, rgb)
    timing['REAL_FIX_seconds'] = time.perf_counter() - real_fix_started
    spaced_email_started = time.perf_counter()
    detection, relations, spaced_email = apply_spaced_email(
        ocr, case, baseline, detection, relations, rgb, api.field.improved_contacts)
    timing['SPACED_EMAIL_seconds'] = time.perf_counter() - spaced_email_started
    api.verify_detection(case, detection)
    run.old.verify_relation_binding(identity, relations)
    candidates = detection['configs']['FULL']
    refine_started = time.perf_counter()
    refined = api.refine.refine_candidates(rgb, ocr, identity, candidates, effective_detail)
    timing['refinement_seconds'] = time.perf_counter() - refine_started
    statuses = api.aggregate_status(ocr, baseline, detection, relations, effective_detail, refined)
    timing['engine_seconds'] = time.perf_counter() - started
    analysis = dict(schema=ANALYSIS_SCHEMA, analysis_version=1, arm='fresh_improved',
                    analysis_id='fresh-' + request['request_id'], request_id=request['request_id'],
                    image_id=request['image_id'], generation=request['generation'], engine_version=ENGINE_VERSION,
                    identity=identity, source=source, candidate_version=digest(candidates), statuses=statuses,
                    execution=dict(OCR='fresh', NER='fresh', detail='fresh', reused_analysis=None,
                                   name_account=name_account, email_tail=email_tail, real_fix=real_fix,
                                   spaced_email=spaced_email,
                                   contact_candidates=contact_candidates, detail_geometry=geometry_receipt,
                                   timing=timing, ocr_packages=ocr['engine']['packages'], ner_run=ner_run,
                                   ner_release_memory_idle=ner_idle_memory,
                                   ocr_python=sys.version, ocr_executable=sys.executable),
                    producer=dict(name='src/windows/engine/analysis.py', version=ENGINE_VERSION, files=hashes))
    analysis['analysis_digest'] = digest(analysis)
    return dict(analysis=analysis, blobs=dict(ocr=ocr, baseline=baseline, case=case, source=source,
                transforms=transforms, detail=detail, detail_geometry=effective_detail,
                detection=detection, relations=relations, refined=refined))
