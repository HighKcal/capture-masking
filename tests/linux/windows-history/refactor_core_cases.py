"""Contract tests using a real synthetic document plus explicit failure doubles.

No imports of development test helpers and no saved catalog dependencies.
The caller passes the app-root's already verified core module and Document.
"""
import copy
import hashlib
from unittest.mock import patch

import numpy as np


def run(core, original):
    records = []

    def fixture(edit):
        doc = copy.deepcopy(original)
        edit(doc)
        doc.binding = doc.fingerprint()
        return doc

    def digest(rgb):
        return hashlib.sha256(rgb.tobytes()).hexdigest()

    def snapshot(name, doc, selected, fallback=True):
        plan = core.build_plan(doc, selected, 1, 0, fallback)
        result = core.render(doc, plan)
        core.validate_pixels(doc, plan, result)
        assert np.array_equal(result[~plan.union], doc.rgb[~plan.union])
        records.append(dict(name=name, selected=selected, fallback=fallback,
                            mask_sha256={key: digest(value) for key, value in plan.masks.items()},
                            union_sha256=digest(plan.union), result_sha256=digest(result),
                            segments=plan.segments, unresolved=plan.unresolved,
                            fallback_segments=plan.fallback_segments, overlaps=plan.overlaps,
                            equivalence_unavailable=plan.equivalence_unavailable))
        return plan, result

    ids = [c['id'] for c in original.candidates]
    for selected in [ids, ids[:1], [], ids[1:]]:
        for fallback in [False, True]:
            plan, result = snapshot('actual synthetic all/partial/none', original, selected, fallback)
            expected = np.zeros(original.rgb.shape[:2], bool)
            for cid in selected:
                expected |= plan.masks[cid]
            assert np.array_equal(plan.union, expected)
            if not selected:
                assert np.array_equal(result, original.rgb)

    def account(doc):
        doc.candidates[0]['type'] = 'ACCOUNT_ID'
        doc.candidates[0]['original_candidate']['type'] = 'ACCOUNT_ID'
    doc = fixture(account)
    snapshot('ACCOUNT_ID label/geometry double', doc, ids[:1])

    def overlap(doc):
        extra = copy.deepcopy(doc.candidates[0])
        extra['id'] = 'overlap-double'
        doc.candidates.append(extra)
    doc = fixture(overlap)
    plan, _ = snapshot('selected/unselected complete overlap', doc, ids[:1])
    assert np.array_equal(plan.union, plan.masks['overlap-double'])
    assert plan.overlaps == [dict(candidate_id='overlap-double', pixels=int(plan.union.sum()))]

    for state in ['uncertain', 'unavailable', 'known_geometry_failure', 'partially_empty']:
        def edit(doc):
            candidate = doc.candidates[0]
            segment = candidate['segment_results'][0]
            if state == 'partially_empty':
                segment = copy.deepcopy(segment)
                segment['segment_index'] = 1
                candidate['segment_results'].append(segment)
                candidate['segments'].append(copy.deepcopy(candidate['segments'][0]))
            segment['detail_polygons'] = []
            if state != 'known_geometry_failure':
                segment['status'] = 'unavailable' if state == 'unavailable' else 'uncertain'
            if state in {'unavailable', 'partially_empty'}:
                segment['coarse_polygons'] = []
        doc = fixture(edit)
        for fallback in [False, True]:
            plan, _ = snapshot(state, doc, ids[:1], fallback)
            if state == 'known_geometry_failure':
                assert plan.unresolved[0]['state'] == 'geometry_failure'
                assert plan.equivalence_unavailable == ids[:1]
            elif state == 'partially_empty':
                assert plan.union.any() and len(plan.unresolved) == 1
                assert plan.unresolved[0]['segment_index'] == 1
            elif state == 'unavailable':
                assert not plan.union.any() and len(plan.unresolved) == 1
            elif state == 'uncertain' and fallback:
                assert plan.fallback_segments and plan.union.any()

    for message, code in [('unexpected geometry failure', 'UNEXPECTED_MASK_ERROR')]:
        with patch.object(core.mm, 'candidate_mask', side_effect=ValueError(message)):
            try:
                core.build_plan(original, ids, 1, 0)
            except core.BoundaryError as error:
                assert error.code == code
            else:
                raise AssertionError('unexpected geometry error accepted')
        records.append(dict(name='unexpected geometry ValueError is hard failure', code=code))

    with patch.object(core.mm, 'candidate_mask', return_value=(np.zeros((1, 1), bool), [])):
        try:
            core.build_plan(original, ids, 1, 0)
        except core.BoundaryError as error:
            assert error.code == 'MASK_SHAPE_DTYPE_INVALID'
        else:
            raise AssertionError('invalid mask shape accepted')
    records.append(dict(name='mask shape failure', code='MASK_SHAPE_DTYPE_INVALID'))

    for enabled in [False, True]:
        s = core.Session()
        s.begin_input()
        s.accept_document(s.generation, original)
        plan = core.build_plan(original, s.selected, s.generation, s.revision)
        s.accept_plan(plan)
        s.bind_presentation()
        token, result = s.output_token(), core.render(original, plan)
        s.accept_result(token, result)
        if enabled:
            s.set_mode('individual')
        else:
            s.set_enabled(False)
        assert s.result is None and not s.accept_plan(plan)
        try:
            s.accept_result(token, result)
        except core.BoundaryError as error:
            assert error.code == 'STALE_RENDER'
        else:
            raise AssertionError('old mode/enabled render accepted')
        records.append(dict(name='mode invalidation' if enabled else 'ON/OFF invalidation', code='STALE_RENDER'))
    return records


def run_gui_completions(w, core, doc):
    """Inject completion messages; this is a dispatch test, not worker execution."""
    from unittest.mock import patch
    previous_session, previous_fresh = w.session, w.fresh_image
    records = []
    try:
        def prepared():
            w.clear_result()
            w.fresh_image = False
            w.session = s = core.Session()
            generation = s.begin_input()
            w.load_pending = generation
            w._completed('load', generation, (True, doc), None)
            assert w.load_pending is None and s.doc is doc
            assert w.tree.topLevelItemCount() == len(doc.candidates)
            w.plan_timer.stop()
            plan = core.build_plan(doc, s.selected, generation, s.revision)
            w.plan_pending = (generation, s.revision)
            w._completed('plan', w.plan_pending, (True, plan), None)
            assert w.plan_pending is None and s.plan is plan
            s.bind_presentation()
            # 실제 요청 시작으로 태그/진행 상태를 만들고 계산 제출만 가로챈다.
            # 결과는 아래에서 주입하므로 실제 스레드나 클립보드는 실행하지 않는다.
            with patch.object(w, 'submit') as submit:
                w.start_render(s.output_token(), lambda: None, False)
            tag = submit.call_args.args[1]
            assert w.busy_render
            return s, plan, tag

        s, plan, tag = prepared()
        pixels = core.render(doc, plan)
        w._completed('render', tag, (True, pixels), None)
        assert not w.busy_render
        assert s.result_token == tag[1] and np.array_equal(s.result, pixels)
        assert w.copy_button.isEnabled()
        records.append(dict(name='current load/plan/render accepted and pending released', level='injected dispatch'))

        for label_error in [True, False]:
            s, plan, tag = prepared()
            error = core.type_labels.LabelError('LABEL_SETTINGS_INVALID') if label_error else core.BoundaryError('OUTPUT_PIXELS_INVALID')
            w._completed('render', tag, (False, error), None)
            assert s.result is None and not w.busy_render
            assert not w.copy_button.isEnabled()
            assert bool(s.presentation_error) == label_error
            assert s.input_blocked == (not label_error)
            records.append(dict(name='render presentation failure' if label_error else 'render ordinary failure',
                                presentation_error=s.presentation_error, input_blocked=s.input_blocked,
                                copy_enabled=w.copy_button.isEnabled(), level='injected dispatch'))

        s, plan, tag = prepared()
        prior = (s.generation, s.revision, s.plan, s.input_blocked, s.presentation_error,
                 w.busy_render, w.last_error)
        failure = core.BoundaryError('OUTPUT_PIXELS_INVALID')
        w._completed('load', s.generation - 1, (False, failure), None)
        w._completed('plan', (s.generation, s.revision - 1), (False, failure), None)
        w._completed('render', (tag[0] - 1, tag[1], True), (False, failure), None)
        assert prior == (s.generation, s.revision, s.plan, s.input_blocked, s.presentation_error,
                         w.busy_render, w.last_error)
        assert w._local_completion_current('render', tag)
        records.append(dict(name='stale failures do not block current result', level='injected dispatch'))

        s, plan, tag = prepared()
        w.fresh_image = True
        s.analysis_state = 'running'
        w.fresh_completed('fresh_error', s.generation, {'intent': w.intent, 'value': 'ocr_failed'})
        w.automatic_prepare()
        assert s.analysis_state == 'failed' and s.doc is None and s.result is None
        assert not w.copy_button.isEnabled() and not w.normal_zero_capture()
        records.append(dict(name='OCR failure never becomes normal zero', level='injected worker error callback',
                            analysis_state=s.analysis_state, copy_enabled=w.copy_button.isEnabled()))
    finally:
        w.clear_result()
        w.session, w.fresh_image = previous_session, previous_fresh
    return records
