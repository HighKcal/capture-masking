"""Stored-output regressions and explicitly constructed failure doubles. No inference."""
import sys
sys.dont_write_bytecode = True
import copy
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import core


def fixture(doc, edit):
    """In-memory failure double only; never a replacement loader or saved analysis."""
    result = copy.deepcopy(doc)
    edit(result)
    result.binding = result.fingerprint()
    return result


class StoredTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = {e['key']: core.load_document(e['key']) for e in core.catalog()}

    def test_all_partial_none_and_existing_pngs(self):
        for entry in core.catalog():
            doc = self.docs[entry['key']]
            original = doc.rgb.copy()
            ids = [c['id'] for c in doc.candidates]
            for fallback in (False, True):
                for chosen in (ids, ids[:1], []):
                    with self.subTest(key=doc.key, fallback=fallback, selected=chosen):
                        p = core.build_plan(doc, chosen, 1, 1, fallback)
                        rgb = core.render(doc, p)
                        expected = np.zeros(doc.rgb.shape[:2], bool)
                        for candidate in doc.candidates:
                            if candidate['id'] in chosen:
                                expected |= core.mm.candidate_mask(candidate, (doc.rgb.shape[1], doc.rgb.shape[0]),
                                                                  method=core.METHOD, fallback=fallback)[0]
                        np.testing.assert_array_equal(p.union, expected)
                        core.validate_pixels(doc, p, rgb)
                        np.testing.assert_array_equal(rgb[~p.union], doc.rgb[~p.union])
                        if chosen == ids:
                            folder = Path(entry['analysis_directory']) / 'renders' / ('yes' if fallback else 'no')
                            # Frozen GUI-01 output used black-only masks. Keep
                            # that evidence intact and compare its erased base;
                            # current type-label RGB is validated above.
                            black_base = doc.rgb.copy()
                            black_base[p.union] = 0
                            np.testing.assert_array_equal(black_base, np.asarray(Image.open(folder / 'masked.png').convert('RGB')))
                            np.testing.assert_array_equal(p.union, np.asarray(Image.open(folder / 'mask.png').convert('L')) != 0)
            np.testing.assert_array_equal(original, doc.rgb)

    def test_unknown_and_removed_ids(self):
        doc = self.docs['acf004']
        with self.assertRaises(ValueError):
            core.build_plan(doc, ['p1'], 1, 0, True)
        with self.assertRaises(ValueError):
            core.build_plan(doc, ['nonexistent-id'], 1, 0, True)
        with self.assertRaises(ValueError):
            core.api.make_selection(doc.analysis, doc.candidates, [doc.candidates[0]['id']] * 2)

    def test_normal_zero_and_detail_failure_zero(self):
        doc = self.docs['ach001']
        self.assertEqual(doc.candidates, [])
        np.testing.assert_array_equal(core.render(doc, core.build_plan(doc, [], 1, 0)), doc.rgb)
        def edit(d):
            d.analysis['statuses']['status'] = 'partial_failure'
            d.analysis['statuses']['stages']['detail'] = 'failure'
        double = fixture(doc, edit)
        self.assertEqual(core.upstream_issues(double.analysis), [])
        np.testing.assert_array_equal(core.render(double, core.build_plan(double, [], 1, 0)), double.rgb)

    def test_upstream_gate_all_stages_and_unknown_cause(self):
        doc = self.docs['ach002']
        for stage in core.UPSTREAM | {'new_component'}:
            double = fixture(doc, lambda d: d.analysis['statuses']['stages'].update({stage: 'failure'}))
            with self.assertRaisesRegex(core.BoundaryError, 'UPSTREAM_BLOCKED'):
                core.render(double, core.build_plan(double, [], 1, 0))
        double = fixture(doc, lambda d: d.analysis['statuses']['stages'].pop('ACCOUNT2'))
        self.assertTrue(core.upstream_issues(double.analysis))
        double = fixture(self.docs['ach001'], lambda d: d.analysis['statuses'].update(status='partial_failure'))
        self.assertTrue(core.upstream_issues(double.analysis))

    def test_two_segments_one_empty_one_failure(self):
        doc = self.docs['q020']
        for failure in (False, True):
            def edit(d):
                segment = d.candidates[0]['segment_results'][1]
                segment['detail_polygons'] = []
                if not failure:
                    segment['status'] = 'uncertain'
                    segment['coarse_polygons'] = []
            double = fixture(doc, edit)
            p = core.build_plan(double, [double.candidates[0]['id']], 1, 0, True)
            self.assertTrue(p.union.any())
            self.assertEqual(len(p.unresolved), 1)
            self.assertEqual(p.unresolved[0]['segment_index'], 1)
            self.assertEqual(p.unresolved[0]['state'], 'geometry_failure' if failure else 'empty')
            self.assertEqual(bool(p.equivalence_unavailable), failure)
            if failure:
                self.assertFalse(p.unresolved[0]['used_fallback'])
            s = core.Session()
            s.set_mode('individual')
            s.begin_input()
            s.accept_document(1, double)
            s.select([double.candidates[0]['id']])
            p = core.build_plan(double, s.selected, s.generation, s.revision, True)
            s.accept_plan(p)
            s.bind_presentation()
            token = s.output_token()
            rgb = core.render(double, p)
            with self.assertRaisesRegex(core.BoundaryError, 'INCOMPLETE_CONFIRMATION_REQUIRED'):
                s.ready_to_publish(token, rgb)
            s.incomplete_confirmed = p.token
            s.ready_to_publish(token, rgb)
            self.assertEqual(s.selected, [double.candidates[0]['id']])

    def test_generations_revision_confirmations_and_cancel(self):
        s = core.Session()
        s.set_mode('individual')
        doc = self.docs['ach002']
        s.begin_input()
        s.accept_document(1, doc)
        p = core.build_plan(doc, s.selected, 1, 0, True)
        s.accept_plan(p)
        s.bind_presentation()
        token = s.output_token()
        rgb = core.render(doc, p)
        with self.assertRaisesRegex(core.BoundaryError, 'FALLBACK_CONFIRMATION_REQUIRED'):
            s.ready_to_publish(token, rgb)
        s.fallback_confirmed = p.token
        s.ready_to_publish(token, rgb)
        s.ready_to_publish(token, rgb)  # unchanged-result confirmation reuse
        s.select(s.selected[:1])
        self.assertIsNone(s.fallback_confirmed)
        self.assertFalse(s.accept_plan(p))
        with self.assertRaisesRegex(core.BoundaryError, 'STALE_RENDER'):
            s.ready_to_publish(token, rgb)
        s.begin_input()  # same file re-open still has a fresh UI generation
        self.assertFalse(s.accept_document(1, doc))
        s.accept_document(2, doc)
        self.assertFalse(s.accept_plan(p))
        p2 = core.build_plan(doc, s.selected, 2, 0, True)
        self.assertNotEqual(p.token, p2.token)

    def test_two_mode_session_rejects_removed_mode_and_restores_individual_empty(self):
        s = core.Session()
        with self.assertRaisesRegex(core.BoundaryError, 'MODE_INVALID'):
            s.set_mode('batch')
        for obsolete in ('batch_choice', 'batch_pending', 'choose_batch'):
            self.assertFalse(hasattr(s, obsolete))
        s.set_mode('individual')
        generation = s.begin_input()
        doc = self.docs['q020']
        s.accept_document(generation, doc)
        self.assertEqual(s.selected, [c['id'] for c in doc.candidates])
        s.select([])
        s.set_mode('auto')
        self.assertEqual(s.selected, [c['id'] for c in doc.candidates])
        s.set_enabled(False)
        s.set_enabled(True)
        s.set_mode('individual')
        self.assertEqual(s.selected, [])
        self.assertIs(s.doc, doc)
        self.assertEqual(s.generation, generation)

    def test_overlap_does_not_subtract_unselected_pixels(self):
        def edit(d):
            other = copy.deepcopy(d.candidates[0])
            other['id'] = 'overlap-double'
            d.candidates.append(other)
        doc = fixture(self.docs['ach012'], edit)
        p = core.build_plan(doc, [doc.candidates[0]['id']], 1, 0)
        self.assertTrue(any(x['candidate_id'] == 'overlap-double' for x in p.overlaps))
        np.testing.assert_array_equal(p.union, p.masks['overlap-double'])

    def test_hard_errors_cannot_be_confirmed_away(self):
        doc = copy.deepcopy(self.docs['ach002'])
        p = core.build_plan(doc, [c['id'] for c in doc.candidates], 1, 0)
        bad = core.render(doc, p).copy()
        bad[0, 0] ^= 1
        with self.assertRaisesRegex(core.BoundaryError, 'OUTPUT_PIXELS_INVALID'):
            core.validate_pixels(doc, p, bad)
        with self.assertRaisesRegex(core.BoundaryError, 'OUTPUT_RGB_INVALID'):
            core.validate_pixels(doc, p, bad.astype(float))
        changed = replace(p, union=np.zeros_like(p.union))
        with self.assertRaisesRegex(core.BoundaryError, 'PLAN_CHANGED'):
            core.render(doc, changed)
        doc.candidates[0]['status'] = 'unavailable'
        with self.assertRaisesRegex(core.BoundaryError, 'DOCUMENT_CHANGED'):
            core.render(doc, p)
        doc = self.docs['ach002']
        original = core.mm.candidate_mask
        def wrong_shape(*args, **kwargs):
            return np.zeros((1, 1), bool), []
        with patch.object(core.mm, 'candidate_mask', wrong_shape):
            with self.assertRaisesRegex(core.BoundaryError, 'MASK_SHAPE_DTYPE_INVALID'):
                core.build_plan(doc, [], 1, 0)
        def wrong_union(candidate, size, **kwargs):
            mask, sub = original(candidate, size, **kwargs)
            if len(candidate['segment_results']) > 1:
                mask = ~mask
            return mask, sub
        with patch.object(core.mm, 'candidate_mask', wrong_union):
            with self.assertRaisesRegex(core.BoundaryError, 'SEGMENT_UNION_MISMATCH'):
                core.build_plan(self.docs['q020'], ['p1'], 1, 0)
        with patch.object(core.mm, 'candidate_mask', side_effect=RuntimeError('unexpected')):
            with self.assertRaises(RuntimeError):
                core.build_plan(doc, [], 1, 0)


if __name__ == '__main__':
    unittest.main()
