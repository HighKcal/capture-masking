"""worker 산출물을 부모의 불변 Snapshot과 대조해 core.Document로 채택한다.

controller가 OCR Job 종료와 상주 NER 쓰기권 반납을 확인한 뒤 호출한다. 파일 크기/
해시/요청 소속/소스 핀을 확인하고, 저장 OCR·NER 결과로 후처리와 좌표를 재계산한다.
모델 추론을 다시 하지는 않는다. 최종 RGB와 중첩 dict는 복사해 임시 요청 파일의
수명과 분리한다. 실패는 후보 0개가 아니라 BoundaryError/ProtocolError로 전달한다.
"""
import copy
from pathlib import Path
import time
import sys

from PIL import Image

import core
from fresh_engine import (apply_spaced_email, apply_real_fix, apply_name_account, build_postprocess_baseline, contact_candidate_receipt, load_account_joint,
                          repair_detail_geometry, strip_exception_text)
import fresh_protocol as protocol
from resident_broker import verify_release_receipt
from resident_protocol import (ACCOUNT_JOINT_SHA, ACCOUNT_JOINT_SOURCE, ACCOUNT_JOINT_VERSION,
                               SPACED_EMAIL_SOURCE, SPACED_EMAIL_SHA, read_spaced_email_source,
                               EMAIL_TAIL_SHA, EMAIL_TAIL_SOURCE,
                               NAME_ACCOUNT_SHA, NAME_ACCOUNT_SOURCE, PRODUCER_SOURCES,
                               real_fix_pins, contact_coordinate_pins, read_account_joint_source, read_email_tail_source, read_name_account_source,
                               valid_model_result)

HERE = Path(__file__).resolve().parent
METHOD_SHA = '40073628b6e319ccad8143c407167bc8532efe1995fc9f66ac2679cb52b73834'
BLOBS = {'ocr', 'baseline', 'case', 'source', 'transforms', 'detail', 'detail_geometry',
         'detection', 'relations', 'refined'}


def verify_producer(producer):
    method = HERE.parent / 'account-field-link-v1/METHOD_FREEZE.json'
    try:
        frozen = protocol.rc1_frozen_files(method, METHOD_SHA)
    except protocol.ProtocolError:
        raise core.BoundaryError('METHOD_PIN_CHANGED')
    sources = {Path(path) for path in frozen if Path(path).suffix == '.py'}
    sources.update({core.api.LINK / 'ocr-settings.json',
                    HERE.parent / 'text-detection-ab-v0/models.json'})
    expected = {}
    for path in sources:
        value = protocol.sha(path)
        if path.resolve() != path or frozen.get(str(path)) != value:
            raise core.BoundaryError('ENGINE_SOURCE_CHANGED')
        expected[path.relative_to(HERE.parent.parent).as_posix()] = value
    expected[method.relative_to(HERE.parent.parent).as_posix()] = METHOD_SHA
    try:
        read_account_joint_source()
        read_name_account_source()
        read_email_tail_source()
        extra = contact_coordinate_pins(verify=True)
        extra.update(real_fix_pins(verify=True))
        read_spaced_email_source()
    except protocol.ProtocolError:
        raise core.BoundaryError('ENGINE_SOURCE_CHANGED') from None
    expected[ACCOUNT_JOINT_SOURCE.relative_to(HERE.parent.parent).as_posix()] = ACCOUNT_JOINT_SHA
    expected[NAME_ACCOUNT_SOURCE.relative_to(HERE.parent.parent).as_posix()] = NAME_ACCOUNT_SHA
    expected[EMAIL_TAIL_SOURCE.relative_to(HERE.parent.parent).as_posix()] = EMAIL_TAIL_SHA
    expected[SPACED_EMAIL_SOURCE.relative_to(HERE.parent.parent).as_posix()] = SPACED_EMAIL_SHA
    expected.update({path.relative_to(HERE.parent.parent).as_posix(): value for path, value in extra.items()})
    for name in PRODUCER_SOURCES:
        path = HERE / name
        expected[path.relative_to(HERE.parent.parent).as_posix()] = protocol.sha(path)
    if producer != dict(name='gui-selection-v0/fresh_engine.py', version=protocol.ENGINE_VERSION, files=expected):
        raise core.BoundaryError('PRODUCER_CHANGED')


def semantic(value):
    # 독립 좌표 재계산은 시간이 달라진다. 의미 비교에서 측정 필드만 제외한다.
    if isinstance(value, dict):
        return {key: semantic(val) for key, val in value.items() if key not in {'seconds', 'timing', 'mapping_seconds'}}
    if isinstance(value, list):
        return [semantic(val) for val in value]
    return value


def _relations_without_replay_times(relations):
    value = {key: item for key, item in relations.items() if key != 'seconds'}
    for key in ('account_stage', 'account_joint'):
        if key in value:
            value[key] = {field: item for field, item in value[key].items() if field != 'seconds'}
    return value


def verify_email_tail(run, item, recall, account, detection, execution):
    previous, relations, expected = build_postprocess_baseline(run, item, recall, account)
    if (protocol.digest(execution.get('email_tail')) != protocol.digest(expected)
            or protocol.digest(detection.get('email_tail_audit')) != expected['audit_sha256']):
        raise core.BoundaryError('EMAIL_TAIL_RESULT_INVALID')
    return previous, relations


def verify_contact_candidates(previous, detection, execution):
    expected = contact_candidate_receipt(previous)
    if (protocol.digest(execution.get('contact_candidates')) != protocol.digest(expected)
            or protocol.digest(detection.get('contact_candidates_audit')) != expected['audit_sha256']):
        raise core.BoundaryError('CONTACT_CANDIDATE_RESULT_INVALID')


def verify_detail_geometry(rgb, ocr, identity, raw, effective, receipt):
    core.api.refine.validate_binding(rgb, ocr, identity, raw)
    expected, proof = repair_detail_geometry(rgb, ocr, identity, raw)
    if protocol.digest(effective) != protocol.digest(expected) or protocol.digest(receipt) != protocol.digest(proof):
        raise core.BoundaryError('DETAIL_GEOMETRY_RESULT_INVALID')
    return expected


def verify_name_account(run, item, before_account2, before_relations, detection, relations, stage, real_stage,
                        spaced_stage):
    # ACCOUNT2는 계정만 바꿀 수 있다. 뒤 단계는 계정을 이름으로 바꿀 수 있으므로
    # 그 재실행 전에 ACCOUNT2 자체의 변경 경계를 먼저 검사한다.
    previous, prior_relations = run.apply_joint(item, before_account2, before_relations, load_account_joint())
    run.validate_joint(item, before_account2, before_relations, previous, prior_relations)
    joint_audit = prior_relations['account_joint']
    if 'account_joint' in previous or 'version' in joint_audit or joint_audit['status'] == 'ok':
        if (previous.get('account_joint', {}).get('version') != ACCOUNT_JOINT_VERSION
                or joint_audit.get('version') != ACCOUNT_JOINT_VERSION):
            raise core.BoundaryError('ACCOUNT2_VERSION_CHANGED')
    expected_detection, expected_relations, expected_stage = apply_name_account(
        item['ocr'], item['case'], item['baseline'], strip_exception_text(previous),
        strip_exception_text(prior_relations),
    )
    expected_detection, expected_relations, expected_real = apply_real_fix(
        item['ocr'], item['case'], item['baseline'], expected_detection, expected_relations, item['rgb'])
    expected_detection, expected_relations, expected_spaced = apply_spaced_email(
        item['ocr'], item['case'], item['baseline'], expected_detection, expected_relations, item['rgb'],
        run.api.field.improved_contacts)
    if (protocol.digest(spaced_stage) != protocol.digest(expected_spaced)
            or protocol.digest(real_stage) != protocol.digest(expected_real)
            or protocol.digest(stage) != protocol.digest(expected_stage)
            or protocol.digest(detection) != protocol.digest(expected_detection)
            or protocol.digest(_relations_without_replay_times(relations))
            != protocol.digest(_relations_without_replay_times(expected_relations))):
        raise core.BoundaryError('NAME_ACCOUNT_RESULT_INVALID')


def adopt(request_dir, request, snapshot, event):
    started = time.perf_counter()
    try:
        result = _adopt(Path(request_dir), request, snapshot, event)
        return result, time.perf_counter() - started
    except (core.BoundaryError, protocol.ProtocolError):
        raise
    except Exception:
        raise core.BoundaryError('FRESH_VALIDATION_FAILED') from None


def _read_bound_result(directory, request, snapshot, event):
    """완료 알림→결과 바이트→요청/부모 원본→producer 소속을 차례로 검증한다.

    worker가 적은 파일명/해시만 믿지 않고 부모가 계속 소유한 Snapshot과 비교한다.
    크기 제한을 통과하기 전에는 OCR/후보 배열을 재생하지 않는다.
    """
    protocol.validate_request(request)
    protocol.validate_event(event, request)
    snapshot_path = protocol.validate_snapshot(directory, request)
    expected_snapshot = dict(file='../input.png', file_sha256=snapshot.file_sha256,
                             rgb_sha256=snapshot.rgb_sha256, width=snapshot.width, height=snapshot.height)
    if (request['snapshot'] != expected_snapshot or request['image_id'] != snapshot.image_id
            or snapshot_path != snapshot.path.resolve()
            or snapshot.rgb.shape != (snapshot.height, snapshot.width, 3)
            or core.rgb_hash(snapshot.rgb) != snapshot.rgb_sha256):
        raise core.BoundaryError('PARENT_SNAPSHOT_CHANGED')
    path = directory / 'result.json'
    if (event['status'] != 'complete' or path.resolve(strict=True) != path
            or path.stat().st_size != event['result_bytes'] or protocol.sha(path) != event['result_sha256']):
        raise core.BoundaryError('RESULT_FILE_CHANGED')
    result = protocol.read_bound_json(path, event['result_sha256'], event['result_bytes'])
    if set(result) != {'schema', 'request_id', 'image_id', 'generation', 'engine_version', 'snapshot', 'analysis', 'blobs'}:
        raise core.BoundaryError('RESULT_SCHEMA')
    if result['schema'] != protocol.RESULT_SCHEMA or any(result[k] != request[k] for k in
            ('request_id', 'image_id', 'generation', 'engine_version', 'snapshot')):
        raise core.BoundaryError('RESULT_IDENTITY')
    analysis, blobs = result['analysis'], result['blobs']
    if (set(blobs) != BLOBS or analysis['schema'] != protocol.ANALYSIS_SCHEMA
            or analysis['analysis_version'] != 1 or analysis['arm'] != 'fresh_improved'
            or analysis['analysis_id'] != 'fresh-' + request['request_id']
            or any(analysis[k] != request[k] for k in ('request_id', 'image_id', 'generation', 'engine_version'))
            or protocol.digest({k: v for k, v in analysis.items() if k != 'analysis_digest'}) != analysis['analysis_digest']):
        raise core.BoundaryError('ANALYSIS_IDENTITY')
    verify_producer(analysis['producer'])
    protocol.enforce_limits(blobs, snapshot.width, snapshot.height)
    return snapshot_path, analysis, blobs


def _verify_ocr_binding(request, snapshot, snapshot_path, analysis, blobs):
    """부모 원본 RGB와 OCR 변환표로 case/identity를 다시 만들고 탐지 입력을 묶는다."""
    ocr, baseline, detection = blobs['ocr'], blobs['baseline'], blobs['detection']
    rgb = Image.fromarray(snapshot.rgb)
    row = dict(image_id=request['image_id'], image_path=str(snapshot_path),
               width=snapshot.width, height=snapshot.height, sha256=snapshot.file_sha256,
               split='local', family_id='gui02-snapshot', _path=snapshot_path, _manifest=None)
    identity, case = core.api.link.bind_ocr(ocr, row, blobs['transforms'], rgb,
                                           'rapid-gui02-' + request['request_id'])
    source = dict(input_path=str(snapshot_path), identity=identity, input_manifest=None)
    if (identity != analysis['identity'] or case != blobs['case']
            or source != blobs['source'] or source != analysis['source']
            or ocr['engine'] != protocol.rc1_ocr_metadata(core.api.LINK / 'ocr-settings.json')):
        raise core.BoundaryError('OCR_BINDING_INVALID')
    if ocr['input'].get('image_path') != str(snapshot_path) or ocr.get('input_manifest') is not None:
        raise core.BoundaryError('OCR_INPUT_PATH_INVALID')
    for detected in (baseline, detection):
        core.api.verify_detection(case, detected)
    core.output.old.verify_relation_binding(identity, blobs['relations'])
    return rgb, identity, case


def _verify_postprocessing(rgb, identity, case, analysis, blobs):
    """저장 OCR/NER에서 규칙→후보 구간→상세좌표→종합 상태를 독립 재계산한다."""
    ocr, baseline, detection = blobs['ocr'], blobs['baseline'], blobs['detection']
    # OCR/NER 모델을 다시 호출하지 않고 저장된 결과로 후처리를 재구성한다.
    runtime = HERE.parent / 'account-field-link-v1/runtime'
    sys.path.insert(0, str(runtime))
    run = core.load('gui02_consumer_account_run', runtime / 'run.py')
    recall = run.load('_account02_previous_recall', run.RECALL / 'improvement.py').improve
    account = run.load('_account02_previous_account', run.ACCOUNT01 / 'account_stage.py').supplement
    item = dict(ocr=ocr, baseline=baseline, identity=identity, case=case, rgb=rgb, timing={})
    execution = analysis['execution']
    previous, prior_relations = verify_email_tail(run, item, recall, account, detection, execution)
    verify_contact_candidates(previous, detection, execution)
    verify_name_account(run, item, previous, prior_relations, detection, blobs['relations'],
                        execution['name_account'], execution.get('real_fix'), execution.get('spaced_email'))
    final = detection['configs']['FULL']
    refined = blobs['refined']
    if (protocol.digest(final) != analysis['candidate_version'] or refined['identity'] != identity
            or [c['original_candidate'] for c in refined['candidates']] != final):
        raise core.BoundaryError('CANDIDATE_VERSION_INVALID')
    ids = [c['id'] for c in final]
    if len(ids) != len(set(ids)) or any(not isinstance(cid, str) or not cid for cid in ids):
        raise core.BoundaryError('CANDIDATE_ID_INVALID')
    units = {unit['id']: unit for unit in ocr['units']}
    for candidate in final:
        if not candidate['segments']:
            raise core.BoundaryError('CANDIDATE_SEGMENT_INVALID')
        for segment in candidate['segments']:
            # 정규화/규칙을 거친 후보도 반드시 원래 OCR unit의 정확한 문자열
            # 구간으로 돌아와야 한다. end는 포함하지 않는 Python 슬라이스 끝점이다.
            text = units[segment['block_id']]['text']
            start, end = segment['start'], segment['end']
            if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text)
                    or text[start:end] != segment['text']):
                raise core.BoundaryError('CANDIDATE_SLICE_INVALID')
    effective = verify_detail_geometry(rgb, ocr, identity, blobs['detail'], blobs['detail_geometry'],
                                       execution.get('detail_geometry'))
    expected_refined = core.api.refine.refine_candidates(rgb, ocr, identity, final, effective)
    if semantic(expected_refined) != semantic(refined):
        raise core.BoundaryError('REFINEMENT_INVALID')
    if analysis['statuses'] != core.api.aggregate_status(ocr, baseline, detection, blobs['relations'], effective, refined):
        raise core.BoundaryError('ANALYSIS_STATUS_INVALID')
    if (any(execution.get(k) != 'fresh' for k in ('OCR', 'NER', 'detail'))
            or execution.get('reused_analysis') is not None):
        raise core.BoundaryError('EXECUTION_IDENTITY')


def _verify_ner_result(directory, request, case, baseline, execution):
    """NER 바이트/모델 핀/측정값과 상주 ticket 쓰기권 반납 영수증을 연결한다."""
    # isolated NER는 OCR Job과 함께 종료돼 있다. 상주 NER는 살아 있어도 이번
    # ticket의 쓰기권을 반납했다는 영수증이 있어야 결과 파일을 채택할 수 있다.
    receipt = verify_release_receipt(directory, request) if request['ner_session'] is not None else None
    ner_input = directory / 'ner-input.json'
    ner_run_path = directory / 'ner/run.json'
    ner_result_path = directory / 'ner/000.json'
    for checked in (ner_input, ner_run_path, ner_result_path):
        if checked.resolve(strict=True) != checked or not checked.is_file():
            raise core.BoundaryError('NER_ARTIFACT_PATH_INVALID')
    if receipt is None:
        ner_run = protocol.read_json(ner_run_path)
        result_size = None
        if 'resident' in ner_run or (directory / 'ner-release.json').exists():
            raise core.BoundaryError('UNEXPECTED_NER_RELEASE')
    else:
        artifacts = receipt['released']['artifacts']
        run_artifact = artifacts['ner/run.json']
        ner_run = protocol.read_bound_json(ner_run_path, run_artifact['sha256'], run_artifact['bytes'])
        result_size = artifacts['ner/000.json']['bytes']
    if (protocol.read_bound_json(ner_input, ner_run['input_sha256'])
            != dict(schema='ocr-link-ner-input-v1', cases=[case]) or len(ner_run['records']) != 1):
        raise core.BoundaryError('NER_JOB_INVALID')
    record = ner_run['records'][0]
    if receipt is not None and record['sha256'] != artifacts['ner/000.json']['sha256']:
        raise core.BoundaryError('NER_RESULT_INVALID')
    ner_result = protocol.read_bound_json(ner_result_path, record['sha256'], result_size)
    if (record['id'] != case['id'] or record['output'] != '000.json'
            or ner_result['id'] != case['id'] or ner_result['input_case_sha256'] != protocol.digest(case)
            or record['status'] != baseline['status'] or record['candidates'] != len(baseline['configs']['FULL'])
            or protocol.digest(strip_exception_text(ner_result)) != protocol.digest(baseline)
            or protocol.digest(execution['ner_run']) != protocol.digest(strip_exception_text(ner_run))):
        raise core.BoundaryError('NER_RESULT_INVALID')
    if not valid_model_result(ner_result, ner_run, receipt['complete'] if receipt is not None else None):
        raise core.BoundaryError('NER_PIN_INVALID')
    if receipt is not None:
        timing = receipt['complete']['timing']
        idle_memory = receipt['released']['memory_idle']
    else:
        timing = {key: ner_run[key] for key in ('library_import_seconds', 'constructor_seconds')}
        timing.update({key: ner_result['timing'][key]
                       for key in ('single_path_ms', 'forward_wall_ms', 'forward_cuda_event_ms')})
        timing['inference_seconds'] = ner_run['isolated']['inference_seconds']
        idle_memory = None
    if (any('NER_' + key not in execution['timing'] or execution['timing']['NER_' + key] != value
            for key, value in timing.items())
            or record['detection_ms'] != timing['single_path_ms']
            or 'ner_release_memory_idle' not in execution or execution['ner_release_memory_idle'] != idle_memory):
        raise core.BoundaryError('NER_RELEASE_RESULT_INVALID')


def _adopt(directory, request, snapshot, event):
    # 순서도 계약이다. 소속/바이트 검증 전 재생하거나, NER 반납 검증 전에
    # Document를 노출하면 이전 요청/아직 쓰이는 파일을 현재 결과로 채택할 수 있다.
    snapshot_path, analysis, blobs = _read_bound_result(directory, request, snapshot, event)
    rgb, identity, case = _verify_ocr_binding(request, snapshot, snapshot_path, analysis, blobs)
    _verify_postprocessing(rgb, identity, case, analysis, blobs)
    _verify_ner_result(directory, request, case, blobs['baseline'], analysis['execution'])
    pixels = snapshot.rgb.copy()
    pixels.setflags(write=False)
    doc = core.Document(request['image_id'], copy.deepcopy(analysis), copy.deepcopy(blobs), pixels, '')
    doc.binding = doc.fingerprint()
    doc.validate()
    return doc
