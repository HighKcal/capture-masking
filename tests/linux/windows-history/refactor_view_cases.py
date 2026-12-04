"""Displayed-text/priority fixtures over real analyzed synthetic documents.

This is a presentation contract test, not OCR, event-loop or clipboard execution.
Mutable operation flags are explicit fixtures; accepted Session/Plan data uses the
same product validation/render functions. No fixture state survives this call.
"""
import copy
from dataclasses import asdict
from types import SimpleNamespace


def run(window, core, named_document, zero_document):
    records = []
    assert not window.busy_render  # 표시 fixture가 실행 중인 요청을 덮어쓰지 않는다.
    fields = ('session', 'fresh', 'closing', 'cancel_waiting', 'last_error', 'preparing',
              'plan_pending', 'load_pending', 'analysis_stage', 'publication_state', 'receipt',
              'input_kind', 'input_basename', 'capture_copy_context', 'capture_copy_intent',
              'unresolved_review_token', 'review_token')
    saved = {name: getattr(window, name) for name in fields}
    prepare_text, retry_enabled = window.prepare_button.text(), window.retry_button.isEnabled()
    try:
        def reset(doc=named_document, *, mode='auto', selected=None, prepared=True, approved=False):
            window.clear_result()
            window.session = s = core.Session()
            window.fresh = SimpleNamespace(active=False, blocked=False, cleanup_error=None)
            window.closing = window.cancel_waiting = window.preparing = False
            window.last_error = window.plan_pending = window.load_pending = None
            window.analysis_stage, window.publication_state = None, 'idle'
            window.receipt = window.capture_copy_context = window.capture_copy_intent = None
            window.unresolved_review_token = window.review_token = None
            window.input_kind, window.input_basename = 'file', 'synthetic-view-fixture.png'
            window.prepare_button.setText('미리보기 준비')
            window.retry_button.setEnabled(False)
            s.begin_input()
            if mode == 'individual':
                s.set_mode(mode)
            s.accept_document(s.generation, doc)
            if selected is not None:
                s.select(selected)
            plan = core.build_plan(doc, s.selected, s.generation, s.revision)
            s.accept_plan(plan)
            s.bind_presentation()
            if approved:
                s.fallback_confirmed = s.incomplete_confirmed = plan.token
            if prepared:
                s.accept_result(s.output_token(), core.render(doc, plan))
            return s

        def record(name):
            records.append(dict(name=name, level='presentation fixture', state=asdict(window.flow_state())))

        reset()
        record('masked result')
        for publication in ['publishing', 'superseded', 'failed', 'unavailable', 'changed']:
            window.publication_state = publication
            record('publication ' + publication)
        window.publication_state = 'verified'
        window.receipt = object()
        record('verified copied result')

        reset(mode='individual', selected=[])
        record('individual zero selected with nonzero candidates')
        reset(zero_document)
        record('normal zero candidates')

        def altered(kind):
            doc = copy.deepcopy(named_document)
            segment = doc.candidates[0]['segment_results'][0]
            segment['detail_polygons'] = []
            segment['status'] = 'uncertain' if kind == 'fallback' else 'unavailable'
            if kind == 'unresolved':
                segment['coarse_polygons'] = []
            doc.binding = doc.fingerprint()
            return doc
        fallback = altered('fallback')
        reset(fallback, prepared=False)
        record('fallback awaiting approval')
        reset(fallback, approved=True)
        record('fallback approved result')
        unresolved = altered('unresolved')
        reset(unresolved, prepared=False)
        record('unresolved awaiting review')
        window.unresolved_review_token = window.session.plan.token
        record('unresolved review details')
        reset(unresolved, approved=True)
        record('unresolved approved incomplete result')

        reset(prepared=False)
        window.session.analysis_state = 'running'
        window.analysis_stage = 'detail'
        record('processing detail stage')
        window.session.analysis_state = 'cancelled'
        record('cancelled outranks progress')
        window.cancel_waiting = True
        record('cancel pending outranks cancelled')
        window.session.input_blocked = True
        record('blocked outranks cancellation')
        window.fresh.cleanup_error = 'cleanup_failed'
        record('global cleanup failure outranks input block')
        window.closing = True
        record('closing outranks cleanup failure')
        reset(prepared=False)
        window.session.analysis_state = 'failed'
        window.last_error = 'ocr_failed'
        record('analysis failure')
    finally:
        for name, value in saved.items():
            setattr(window, name, value)
        window.prepare_button.setText(prepare_text)
        window.retry_button.setEnabled(retry_enabled)
    return records
