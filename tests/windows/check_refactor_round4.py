"""4차의 좁은 경계 회귀. Qt는 offscreen, controller/게시/추론은 명시적 대역.

--stage마다 새 --work를 사용한다. 실제 OCR/NER, OS 캡처, 클립보드는 실행하지
않으며 소스 해시와 실제 로드 경로를 결과에 남긴다. all은 최종 통합 재검사용이다.
"""
import argparse
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import threading
import traceback
from types import SimpleNamespace
from unittest.mock import patch


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes(root):
    return {p.relative_to(root).as_posix(): sha(p)
            for folder in ('experiments', 'validation', 'release')
            for p in sorted((root / folder).rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


class Controller:
    """Window가 쓰는 controller 계약만 제공; 작업·모델·클립보드를 시작하지 않는다."""
    def __init__(self, notify, **kwargs):
        self.active = self.blocked = False
        self.has_snapshot = True
        self.cleanup_error = None
        self.finished = threading.Event()
        self.retired = 0

    def retire(self):
        self.retired += 1

    def shutdown(self):
        self.finished.set()


def make_document(core):
    import numpy as np
    rgb = np.full((16, 24, 3), 255, dtype=np.uint8)
    rgb.setflags(write=False)
    identity = dict(image_id='ach001', width=24, height=16,
                    rgb_sha256=core.rgb_hash(rgb), file_sha256='f' * 64)
    analysis = dict(identity=identity, analysis_id='round4-synthetic', analysis_digest='a' * 64,
                    candidate_version=core.api.digest([]),
                    statuses=dict(status='ok', stages={key: 'ok' for key in core.UPSTREAM | {'detail'}},
                                  coordinates={}))
    blobs = dict(refined=dict(candidates=[]), detail=dict(units=[]))
    doc = core.Document('ach001', analysis, blobs, rgb, '')
    doc.binding = doc.fingerprint()
    doc.validate()
    return doc


def test_a1(root, work, records):
    import app
    import core
    from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox
    qt = QApplication.instance() or QApplication([])
    assert qt.platformName() == 'offscreen'
    with patch.object(app, 'FreshController', Controller):
        w = app.Window()
    w.clipboard_timer.stop()
    submitted = []
    w.submit = lambda *args: submitted.append(args)
    doc = make_document(core)
    generation = w.session.begin_input()
    w._completed('load', generation, (True, doc), None)
    w.plan_timer.stop()
    w.plan_request = None
    plan = core.build_plan(doc, w.session.selected, generation, w.session.revision)
    w.session.accept_plan(plan)
    w.session.bind_presentation()
    w.session.accept_result(w.session.output_token(), core.render(doc, plan))
    submitted.clear()

    def state():
        s = w.session
        return (s.generation, s.revision, s.doc, s.input, s.selected, s.plan, s.result,
                s.result_token, w.fresh.retired, w.input_kind, w.load_pending,
                w.plan_pending, w.plan_request, w.copy_attempt)

    try:
        for catalog, key in (([], None), ([], 'ach001'), ([dict(key='ach001')], 'missing'),
                             ([dict(key='ach001')], []),
                             ([dict(key='ach001'), dict(key='ach001')], 'ach001')):
            before = state()
            with patch.object(core, 'catalog', return_value=catalog):
                assert w.open_key(key) is False
            assert all(left is right or left == right for left, right in zip(before, state()))
            assert not submitted
        records.append(dict(name='A1 invalid/empty/duplicate key leaves active state untouched', cases=5,
                            intentional_change=True))

        def reject(dialog):
            buttons = dialog.findChild(QDialogButtonBox)
            assert not buttons.button(QDialogButtonBox.StandardButton.Open).isEnabled()
            return QDialog.DialogCode.Rejected

        before = state()
        with patch.object(core, 'catalog', return_value=[]), patch.object(QDialog, 'exec', reject), \
                patch.object(w, 'automatic_prepare'):
            w.choose_input()
        # 다이얼로그 진입 시 복사 의도 철회는 기존 정책이며 상태 보존과 별개다.
        assert state()[:-1] == before[:-1] and w.copy_attempt == before[-1] + 1
        assert not w.input_dialog_open and not submitted
        records.append(dict(name='A1 empty catalog disables Open; Cancel preserves input/output',
                            copy_intent_revoked=True))

        def accept(dialog):
            assert dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Open).isEnabled()
            return QDialog.DialogCode.Accepted

        with patch.object(core, 'catalog', return_value=[dict(key='ach001')]), \
                patch.object(QDialog, 'exec', accept), patch.object(w, 'automatic_prepare'):
            w.choose_input()
        assert w.fresh.retired == 1 and w.session.generation == generation + 1
        assert w.input_kind == 'saved' and w.session.result is None
        kind, tag, operation = submitted.pop()
        assert kind == 'load' and tag == w.session.generation
        assert operation.func is core.load_document and operation.args == ('ach001',)
        # 저장 파일 검증은 R4 별도 fixture로 검사. 여기서는 정상 로드 완료 채택을 확인.
        w._completed(kind, tag, (True, doc), None)
        w.plan_timer.stop()
        assert w.session.doc is doc and w.load_pending is None
        records.append(dict(name='A1 valid catalog dispatch and load adoption preserved',
                            level='actual Qt/dialog/Window; controller and saved loader completion doubles'))
    finally:
        w.plan_timer.stop()
        w.close()
        w.pool.shutdown(wait=True, cancel_futures=True)


def test_r2(root, work, records):
    import fresh_engine as engine
    import fresh_consumer as consumer
    import numpy as np
    relations = dict(status='ok', seconds=1, account_stage=dict(seconds=2, state='ok'),
                     account_joint=dict(seconds=3, status='pending'), relations=[],
                     retained=dict(seconds=4), timing=dict(seconds=5))
    original = copy.deepcopy(relations)
    expected = dict(status='ok', account_stage=dict(state='ok'), account_joint=dict(status='pending'),
                    relations=[], retained=dict(seconds=4), timing=dict(seconds=5))
    project = engine.relations_without_replay_times
    assert project(relations) == expected and relations == original
    assert consumer.relations_without_replay_times is project
    changed_times = copy.deepcopy(relations)
    changed_times['seconds'] = changed_times['account_stage']['seconds'] = changed_times['account_joint']['seconds'] = 99
    assert project(changed_times) == expected
    for route in (('status',), ('account_stage', 'state'), ('retained', 'seconds'), ('timing', 'seconds')):
        altered = copy.deepcopy(relations)
        target = altered
        for key in route[:-1]:
            target = target[key]
        target[route[-1]] = 'different'
        assert project(altered) != expected
    assert project({}) == {}
    records.append(dict(name='R2 exact timing projection/input unchanged/meaning-sensitive', sensitive_routes=4))

    ocr = dict(status='ok', input=dict(width=24, height=16))
    baseline = dict(raw_names_status='ok')
    detection = dict(status='ok', config_statuses=dict(FULL='ok'), configs=dict(FULL=[]))
    case, rgb = dict(id='synthetic-r2'), np.full((16, 24, 3), 255, dtype=np.uint8)
    before = copy.deepcopy((ocr, case, baseline, detection, relations))

    def stage(name, *args):
        if name.endswith('phone'):
            return SimpleNamespace(apply=lambda o, d, r, rgb, **kw: (copy.deepcopy(d), copy.deepcopy(r), []))
        if name.endswith('names'):
            return SimpleNamespace(apply=lambda o, b, d, r, rgb, **kw: (copy.deepcopy(d), copy.deepcopy(r), []))
        if name == '_gui_spaced_email':
            return SimpleNamespace(VERSION=engine.SPACED_EMAIL_VERSION,
                apply=lambda o, c, d, r, rgb, legacy, **kw: (copy.deepcopy(d), copy.deepcopy(r), []))
        return SimpleNamespace()

    expected_digest = engine.digest((ocr, case, baseline, detection, expected))
    with patch.object(engine, '_load_stage', side_effect=stage):
        real, real_rel, real_receipt = engine.apply_real_fix(ocr, case, baseline, detection, relations, rgb)
        spaced, spaced_rel, spaced_receipt = engine.apply_spaced_email(ocr, case, baseline, detection, relations, rgb, None)
    for value, updated, receipt, key in ((real, real_rel, real_receipt, 'real_fix'),
                                          (spaced, spaced_rel, spaced_receipt, 'spaced_email')):
        assert value[key + '_audit']['input_sha256'] == expected_digest
        assert updated[key + '_stage'] == value[key + '_audit']
        assert receipt['audit_sha256'] == engine.digest(value[key + '_audit'])
    assert (ocr, case, baseline, detection, relations) == before
    records.append(dict(name='R2 both producer receipts retain legacy projected input digest',
                        level='actual audit assembly; algorithm execution doubles'))

    run = SimpleNamespace(apply_joint=lambda *a: (detection, relations), validate_joint=lambda *a: None,
                          api=SimpleNamespace(field=SimpleNamespace(improved_contacts=None)))
    item = dict(ocr=ocr, case=case, baseline=baseline, rgb=rgb)
    stages = dict(name='stage'), dict(real='stage'), dict(spaced='stage')
    with patch.object(consumer, 'load_account_joint', return_value=None), \
         patch.object(consumer, 'apply_name_account', return_value=(detection, relations, stages[0])), \
         patch.object(consumer, 'apply_real_fix', return_value=(detection, relations, stages[1])), \
         patch.object(consumer, 'apply_spaced_email', return_value=(detection, relations, stages[2])):
        consumer.verify_name_account(run, item, detection, relations, detection, changed_times, *stages)
        changed_meaning = copy.deepcopy(changed_times)
        changed_meaning['retained']['seconds'] += 1
        try:
            consumer.verify_name_account(run, item, detection, relations, detection, changed_meaning, *stages)
        except consumer.core.BoundaryError as error:
            assert error.code == 'NAME_ACCOUNT_RESULT_INVALID'
        else:
            raise AssertionError('Meaningful relation change accepted')
    records.append(dict(name='R2 consumer replay accepts time drift/rejects meaningful change',
                        level='actual replay comparison; upstream algorithms doubles'))


def test_r1(root, work, records):
    import app
    import core
    from PySide6.QtWidgets import QApplication
    qt = QApplication.instance() or QApplication([])
    assert qt.platformName() == 'offscreen'
    with patch.object(app, 'FreshController', Controller):
        w = app.Window()
    w.clipboard_timer.stop()
    jobs, published = [], []
    w.submit = lambda *args: jobs.append(args)
    w.publish_result = lambda token, rgb, **kw: published.append((token, rgb, kw))
    doc = make_document(core)

    def prepared():
        w.clear_result()
        w.session = s = core.Session()
        generation = s.begin_input()
        w._completed('load', generation, (True, doc), None)
        w.plan_timer.stop()
        w.plan_request = None
        p = core.build_plan(doc, s.selected, generation, s.revision)
        s.accept_plan(p)
        s.bind_presentation()
        return s, core.render(doc, p)

    class Unreadable:
        def __iter__(self):
            raise AssertionError('Stale completion payload was read')

    try:
        s, pixels = prepared()
        w.start_render(s.output_token(), lambda: pixels, False)
        _, preview_tag, _ = jobs.pop()
        assert w.busy_render and w._local_completion_current('render', preview_tag)
        w.revoke_copy()
        assert w.busy_render and w._local_completion_current('render', preview_tag)
        w._completed('render', preview_tag, (True, pixels), None)
        assert s.result is pixels and not w.busy_render and not published
        records.append(dict(name='R1 copy revocation preserves preview-only render'))

        s, pixels = prepared()
        first, second = object(), object()
        w.start_render(s.output_token(), lambda: pixels, True, capture_intent=first)
        _, old_tag, _ = jobs.pop()
        w.revoke_copy()
        assert not w.busy_render
        w.start_render(s.output_token(), lambda: pixels, True, capture_intent=second)
        _, current_tag, _ = jobs.pop()
        w._completed('render', old_tag, Unreadable(), None)
        w._completed('render', old_tag, (False, 'STALE_FAILURE'), None)
        assert w.busy_render and w._local_completion_current('render', current_tag)
        assert s.result is None and not s.input_blocked and not published
        w._completed('render', current_tag, (True, pixels), None)
        assert len(published) == 1 and published[0][2]['capture_intent'] is second
        w._completed('render', current_tag, Unreadable(), None)
        assert len(published) == 1 and not w.busy_render
        records.append(dict(name='R1 old result/error cannot read payload or consume new capture intent; accepted copy once',
                            level='actual request/complete; publication boundary double'))

        for change in ('image', 'mode', 'cancel'):
            s, pixels = prepared()
            w.start_render(s.output_token(), lambda: pixels, False)
            _, tag, _ = jobs.pop()
            if change == 'image':
                s.begin_input()
            elif change == 'mode':
                s.set_mode('individual')
            else:
                s.cancel_analysis()
            w.clear_result()
            w._completed('render', tag, Unreadable(), None)
            assert s.result is None and not w.busy_render
        records.append(dict(name='R1 input/mode/cancel invalidation discards render before reading payload', cases=3))
    finally:
        w.plan_timer.stop()
        w.close()
        w.pool.shutdown(wait=True, cancel_futures=True)


def expect_error(operation, exception, code=None):
    try:
        operation()
    except exception as error:
        if code is not None:
            assert getattr(error, 'code', None) == code, repr(error)
        return
    raise AssertionError('Expected ' + exception.__name__)


def test_r3(root, work, records):
    import fresh_engine as engine
    import fresh_consumer as consumer
    import fresh_protocol as protocol
    import resident_protocol as resident
    import resident_ner
    import core
    baseline = root.parent / 'evidence/round3/test-gc/result.json'
    prior = json.loads(baseline.read_text(encoding='utf-8'))['actual_root']
    files = engine.frozen_sources()
    producer = dict(name='gui-selection-v0/fresh_engine.py', version=protocol.ENGINE_VERSION, files=files)
    consumer.verify_producer(producer)
    # 이전 증거의 실제 구성원과 비교한다. 새 helper끼리만 맞춰 보는 검사가 아니다.
    assert set(files) == set(prior['producer']['files'])
    assert resident.METHOD_SHA == engine.METHOD_SHA == consumer.METHOD_SHA == sha(resident.METHOD)
    session = work / ('session-' + '1' * 32)
    session.mkdir()
    epoch = resident.make_epoch(session, '2' * 32)
    resident.verify_epoch_sources(epoch)
    assert {Path(p).relative_to(root).as_posix() for p in epoch['pins']} == \
           {Path(p).as_posix() for p in prior['epoch_pins']}
    resident.isolated_pins(protocol.digest(files))
    for name in resident.additional_source_pins():
        relative = name.relative_to(root).as_posix()
        altered = copy.deepcopy(producer)
        altered['files'].pop(relative)
        expect_error(lambda: consumer.verify_producer(altered), core.BoundaryError, 'PRODUCER_CHANGED')
        changed = copy.deepcopy(epoch)
        changed['pins'].pop(str(name))
        changed['pins_sha256'] = protocol.digest(changed['pins'])
        expect_error(lambda: resident.verify_epoch_sources(changed), protocol.ProtocolError, 'ner_epoch_pins_changed')
    records.append(dict(name='R3 producer/epoch members equal round3; every additional missing member rejected',
                        reference=str(baseline), reference_sha256=sha(baseline), producer_count=len(files),
                        additional_count=len(resident.additional_source_pins())))

    # 같은 읽기 경계에 '첫 해시 불일치 + 둘째 읽기 실패'를 주입한다.
    # engine은 전체를 읽은 뒤 판정, consumer는 파일별 판정이므로 예외가 달라야 한다.
    base = {str(root / name): value for name, value in files.items()
            if name.endswith('.py') and not name.startswith('experiments/gui-selection-v0/')}
    for mixed in (True, False):
        calls = []
        def bad_sha(path):
            calls.append(str(path))
            if mixed and len(calls) == 2:
                raise OSError('injected read failure')
            return '0' * 64
        with patch.object(engine, 'rc1_frozen_files', return_value=base), patch.object(engine, 'sha', side_effect=bad_sha):
            expect_error(engine.frozen_sources, OSError if mixed else engine.EngineFailure,
                         None if mixed else 'method_source_mismatch')
        assert len(calls) == (2 if mixed else len(base) + 2)
        calls.clear()
        with patch.object(protocol, 'rc1_frozen_files', return_value=base), patch.object(protocol, 'sha', side_effect=bad_sha):
            expect_error(lambda: consumer.verify_producer(producer), core.BoundaryError, 'ENGINE_SOURCE_CHANGED')
        assert len(calls) == 1
    for target, operation, error_type, code in ((engine, engine.frozen_sources, protocol.ProtocolError, 'fixture'),
             (consumer, lambda: consumer.verify_producer(producer), core.BoundaryError, 'ENGINE_SOURCE_CHANGED')):
        with patch.object(target, 'read_account_joint_source', side_effect=protocol.ProtocolError('fixture')):
            expect_error(operation, error_type, code)
    missing = work / 'missing-source.py'
    expect_error(lambda: resident._read_pinned_source(missing, '0' * 64, 'fixture_read'),
                 protocol.ProtocolError, 'fixture_read')
    tampered = work / 'tampered-source.py'
    tampered.write_bytes(b'# synthetic mismatched bytes\n')
    expect_error(lambda: resident._read_pinned_source(tampered, '0' * 64, 'fixture_hash'),
                 protocol.ProtocolError, 'fixture_hash')
    records.append(dict(name='R3 whole-read vs per-file failure ordering and extra-source error contracts preserved',
                        level='actual pin verification; targeted sha/read error injection'))

    pipeline = core.load('round4_pipeline', root / 'experiments/text-detection-ab-v0/pipeline.py')
    def failed(blocks):
        raise RuntimeError('synthetic model failure')
    raw = dict(raw_names=[], raw_model={}, raw_windows={}, token_boundaries={}, model_issues=[],
               block_diagnostics={}, tokenization_evidence={}, block_statuses={}, status='ok', errors=[], timing={})
    case = dict(id='empty-model-contract', blocks=[], links=[])
    success = pipeline.single_path(SimpleNamespace(sync=lambda: None, infer=lambda blocks: copy.deepcopy(raw)), case)
    failure = pipeline.single_path(SimpleNamespace(sync=lambda: None, infer=failed), case)
    assert success['status'] == failure['status'] == 'ok'
    assert not success['errors'] and failure['errors'][0]['stage'] == 'model_case'
    resident_ner.require_model_success(success)
    expect_error(lambda: resident_ner.require_model_success(failure), protocol.ProtocolError, 'ner_model_inference_failed')
    records.append(dict(name='B2 empty normal success vs status-ok model failure rejection',
                        level='actual pipeline/adoption guard with model double; policy unchanged'))


def r4_probe(root, work, order):
    """각 기준을 독립 프로세스에서 로드; 저장 provenance loader는 명시적 대역이다."""
    from PIL import Image
    sys.path.insert(0, str(root / 'experiments/ocr-integration-v0'))
    sys.path.insert(0, str(root / 'experiments/gui-selection-v0'))
    from dependencies import load
    output_path = root / 'experiments/account-field-link-v1/runtime/account2_output.py'
    if order == 'saved-first':
        load('gui_account2_output', output_path)
    import core
    before = 'gui_account2_output' in sys.modules
    output = load('gui_account2_output', output_path)
    assert output.api is core.api and output.mm is core.mm
    assert output.old.api is core.api and output.old.mask_method is core.mm
    assert load('gui_account2_output', output_path) is output
    assert sys.modules['integration'] is core.api and sys.modules['mask_method'] is core.mm
    for name, path in (('integration', root / 'experiments/ocr-integration-v0/integration.py'),
                       ('mask_method', root / 'experiments/ocr-coordinate-refinement-v1/mask_method.py')):
        assert Path(sys.modules[name].__file__).resolve() == path
        expect_error(lambda: load(name, work / 'conflicting.py'), ImportError)
    verify = getattr(core.api, 'verify_relation_binding', output.old.verify_relation_binding)
    assert verify is output.old.verify_relation_binding
    identity = dict(image_id='i', ocr_run_id='r', ocr_sha256='s')
    outcomes = []
    for label, source, relations in (
            ('same', identity, dict(identity)),
            ('mismatch', identity, dict(identity, image_id='other')),
            ('missing relation', identity, {}),
            ('missing identity', {}, dict(identity)),
            ('mismatch before missing', identity, dict(image_id='other'))):
        try:
            verify(source, relations)
            outcome = 'accepted'
        except Exception as error:
            outcome = [type(error).__name__, str(error)]
        outcomes.append(dict(name=label, result=outcome))

    work.mkdir(parents=True)
    image_path = work / 'input.png'
    directory = work / 'analysis'
    directory.mkdir()
    doc = make_document(core)
    Image.fromarray(doc.rgb).save(image_path)
    analysis = copy.deepcopy(doc.analysis)
    analysis.update(arm='improved', source=dict(input_path=str(image_path)))
    analysis['identity']['file_sha256'] = sha(image_path)
    (directory / 'analysis.json').write_text(json.dumps(analysis), encoding='utf-8')
    run = dict(records=[dict(image_id=doc.key, image_path=str(image_path),
                            arms=dict(improved=dict(analysis_directory='analysis',
                                                    analysis_digest=analysis['analysis_digest'])))])
    run_path = work / 'run.json'
    run_path.write_text(json.dumps(run), encoding='utf-8')
    entry = dict(key=doc.key, run=str(run_path), analysis_directory=str(directory), image_path=str(image_path),
                 run_sha256=sha(run_path), file_sha256=sha(image_path), analysis_sha256=sha(directory / 'analysis.json'))
    # 실제 저장 loader는 작업 밖 경로를 거부한다. missing historical freeze 자료를
    # 만들어 통과시키지 않는다. 아래 정상경로는 이 loader만 명시적 대역이다.
    try:
        output.load_analysis(directory)
    except ValueError as error:
        outcomes.append(dict(name='actual saved loader rejects unconfined directory', result=str(error)))
    else:
        raise AssertionError('Saved loader accepted outside directory')
    with patch.object(core, 'catalog', return_value=[entry]), \
            patch.object(output, 'load_analysis', return_value=(analysis, doc.blobs, Image.fromarray(doc.rgb))) as loader:
        loaded = core.load_document(doc.key)
        loaded.validate()
        assert loader.call_count == 1 and loaded.key == doc.key
        outcomes.append(dict(name='core saved catalog/file/run/document boundary', result=dict(
            key=loaded.key, candidates=loaded.candidates, rgb_sha256=core.rgb_hash(loaded.rgb),
            read_only=not loaded.rgb.flags.writeable)))
        with patch.object(core, 'catalog', return_value=[]):
            expect_error(lambda: core.load_document(doc.key), core.BoundaryError, 'CATALOG_ENTRY_INVALID')
        run_path.write_text('{}', encoding='utf-8')
        expect_error(lambda: core.load_document(doc.key), core.BoundaryError, 'CATALOG_SOURCE_CHANGED')
        assert loader.call_count == 1
        outcomes.append(dict(name='invalid catalog/source rejected before saved loader', result=True))
    return dict(outcomes=outcomes, source_root=str(root), order=order,
                saved_loaded_on_core_import=before, core_exposes_saved_output=hasattr(core, 'output'),
                calculation_owners={name: dict(path=str(Path(module.__file__).resolve()), sha256=sha(module.__file__))
                                    for name, module in [('integration', core.api), ('mask_method', core.mm)]},
                load_analysis_sha256=sha(output.__file__), same_calculation_instances=True)


def test_r4(root, work, records):
    roots = [root.parent.parent / 'PRIVATE-EVAL-20261123/publish-source',
             root.parent / 'snapshots/round3-source', root]
    reports = []
    for index, target in enumerate(roots):
        for order in ('core-first', 'saved-first'):
            script = ('import runpy,sys,json;from pathlib import Path;'
                      'ns=runpy.run_path(sys.argv[1]);'
                      'print(json.dumps(ns["r4_probe"](Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])))')
            command = [sys.executable, '-B', '-X', 'utf8', '-c', script, str(Path(__file__).resolve()),
                       str(target), str(work / f'probe-{index}-{order}'), order]
            result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8')
            assert result.returncode == 0, result.stderr + result.stdout
            report = json.loads(result.stdout)
            report['command'] = command
            reports.append(report)
    assert all(value['outcomes'] == reports[0]['outcomes'] for value in reports)
    current = reports[-2:]
    assert current[0]['saved_loaded_on_core_import'] is False
    assert current[1]['saved_loaded_on_core_import'] is True
    assert all(not value['core_exposes_saved_output'] for value in current)

    def function(path, name):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
        if isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) \
                and isinstance(node.body[0].value.value, str):
            node.body.pop(0)
        return ast.dump(node, include_attributes=False)

    for baseline in roots[:2]:
        assert function(baseline / 'experiments/account-field-link-v0/runtime/artifacts.py', 'verify_relation_binding') == \
               function(root / 'experiments/ocr-integration-v0/integration.py', 'verify_relation_binding')
        assert function(baseline / 'experiments/account-field-link-v1/runtime/account2_output.py', 'load_analysis') == \
               function(root / 'experiments/account-field-link-v1/runtime/account2_output.py', 'load_analysis')
    (work / 'loading-probes.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding='utf-8')
    records.append(dict(name='R4 actual owners/module identity both import orders; stored boundary matches original and round3',
                        probes=6, evidence='loading-probes.json',
                        level='actual module loads/core stored boundary; full saved provenance loader doubled only for valid case',
                        saved_provenance_limit='catalog empty; historical producer files absent; full saved success not claimed'))
    records.append(dict(name='R4 relation binding executable AST and stored loader AST unchanged across original/round3',
                        verification='runtime relation exceptions/order plus AST and current invalid-source rejection'))
    import fresh_engine as engine
    import fresh_consumer as consumer
    import fresh_protocol as protocol
    import resident_protocol as resident
    files = engine.frozen_sources()
    producer = dict(name='gui-selection-v0/fresh_engine.py', version=protocol.ENGINE_VERSION, files=files)
    consumer.verify_producer(producer)
    resident.isolated_pins(protocol.digest(files))
    producer['files'] = dict(files, **{'experiments/ocr-integration-v0/integration.py': '0' * 64})
    expect_error(lambda: consumer.verify_producer(producer), consumer.core.BoundaryError, 'PRODUCER_CHANGED')
    records.append(dict(name='R4 updated METHOD/producer/isolated pins accepted; changed integration receipt rejected'))


STAGES = {'a1': test_a1, 'r2': test_r2, 'r1': test_r1, 'r3': test_r3, 'r4': test_r4}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--stage', choices=[*STAGES, 'all'], required=True)
    args = parser.parse_args()
    root = args.app_root.resolve(strict=True)
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    os.environ.update(QT_QPA_PLATFORM='offscreen', LOCALAPPDATA=str(work / 'local-appdata'),
                      HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    sys.path.insert(0, str(root / 'experiments/gui-selection-v0'))
    report = dict(schema='round4-boundaries-v1', status='running', stage=args.stage,
                  command=sys.argv, python=sys.executable, python_version=sys.version,
                  app_root=str(root), harness_sha256=sha(__file__), source_before=source_hashes(root),
                  cases=[], level='model-free; offscreen Qt; no clipboard publication')
    try:
        for stage in (STAGES if args.stage == 'all' else [args.stage]):
            STAGES[stage](root, work, report['cases'])
        report['status'] = 'PASS'
    except BaseException:
        report['status'] = 'FAIL'
        report['error'] = traceback.format_exc()
    finally:
        report['source_after'] = source_hashes(root)
        report['source_unchanged'] = report['source_before'] == report['source_after']
        report['modules'] = {name: dict(path=str(Path(module.__file__).resolve()), sha256=sha(module.__file__))
                             for name, module in sorted(sys.modules.items())
                             if getattr(module, '__file__', None) and Path(module.__file__).is_file()
                             and Path(module.__file__).resolve().is_relative_to(root / 'experiments')}
        (work / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({key: report.get(key) for key in ('status', 'stage', 'cases', 'error')}, ensure_ascii=False))
    return 0 if report['status'] == 'PASS' and report['source_unchanged'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
