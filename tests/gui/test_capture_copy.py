"""Capture publication lifecycle with synthetic inputs and fake clipboard I/O.

Run with QT_QPA_PLATFORM=offscreen. No screen acquisition, model process,
native clipboard access, or clipboard content inspection is performed.
"""
import sys
sys.dont_write_bytecode = True

import copy
import threading
import time
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtWidgets import QApplication

import app
import core
from capture_input import CapturedInput, thaw_metadata
from test_clipboard import ClipboardDouble, _SYNTHETIC_RGB
from test_core import fixture
from test_gui03_app import FakeCaptureFlow
from test_gui07_modes import choose_mode, fresh_document, proof_for
import win_clipboard as clipboard


class CaptureCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.docs = {key: core.load_document(key) for key in ('q020', 'ach001', 'ach002')}
        # Saved analyses predate the required fresh effective-geometry blob.
        # These app-level fresh doubles supply it explicitly; producer replay
        # and geometry-receipt validation are tested by fresh_consumer tests.
        cls.fresh_docs = {key: fixture(doc, lambda d: d.blobs.update(
                            detail_geometry=copy.deepcopy(d.blobs['detail'])))
                          for key, doc in cls.docs.items()}

    def setUp(self):
        self.fresh = Mock(active=False, has_snapshot=True, blocked=False,
                          cleanup_error=None, finished=threading.Event())
        self.fresh.finished.set()
        self.fresh.retry.return_value = True
        self.fresh.set_analysis_enabled.return_value = True
        self.fresh.can_copy_original.return_value = True
        self.enterContext(patch('app.CaptureFlow', FakeCaptureFlow))
        self.enterContext(patch('app.FreshController', return_value=self.fresh))
        self.notice = Mock()
        self.enterContext(patch('app.CaptureNotice', return_value=self.notice))
        self.sequence = self.enterContext(patch('app.current_sequence', return_value=41))
        self.receipt = object()
        self.publish = self.enterContext(patch('app.publish_rgb', return_value=self.receipt))
        self.enterContext(patch('app.verify_current'))
        self.alert = self.enterContext(patch('app.QApplication.alert'))
        self.window = app.Window()
        self.window.clipboard_timer.stop()
        self.window.show()
        self.enterContext(patch.object(self.window, 'isActiveWindow', return_value=True))
        self.confirm = self.enterContext(patch.object(self.window, 'confirm', return_value=True))
        self.addCleanup(self.close)
        self.serial = 0

    def wait(self, predicate):
        deadline = time.monotonic() + 10
        while not predicate() and time.monotonic() < deadline:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(predicate(), self.window.status.text())

    def close(self):
        self.fresh.active = False
        self.window.close()
        self.wait(lambda: not self.window.isVisible())

    def event(self, kind, value, call, generation=None):
        generation = self.window.session.generation if generation is None else generation
        self.window.completed(kind, generation, dict(intent=call.kwargs['intent'], value=value), None)

    def capture(self, key='q020', *, document=None):
        self.serial += 1
        doc = fresh_document(document or self.fresh_docs[key], f'{self.serial:032x}')
        payload = CapturedInput.from_rgb(doc.rgb, f'{self.serial:032x}', 'b' * 64,
                    dict(roi=[0, 0, doc.rgb.shape[1], doc.rgb.shape[0]]))
        self.window.start_capture()
        self.window.capture.finish('confirmed', payload)
        call = self.fresh.submit_capture.call_args
        metadata = dict(thaw_metadata(payload.metadata), attempt_id=payload.attempt_id,
                        screen_generation=payload.screen_generation)
        proof = proof_for(doc, 'capture', metadata)
        self.fresh.active = True
        return doc, proof, call, self.window.session.generation

    def deliver(self, captured, *, idle=True):
        doc, proof, call, generation = captured
        self.event('fresh_input_ready', proof, call, generation)
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), call, generation)
        if generation == self.window.session.generation:
            self.wait(lambda: self.window.session.plan is not None or not self.window.session.enabled
                      or self.window.session.input_blocked)
        if idle:
            self.fresh.active = False
            self.event('fresh_idle', True, call, generation)

    def ready(self):
        self.wait(lambda: self.window.session.result is not None and self.window.copy_button.isEnabled())

    def test_new_auto_capture_publishes_once_after_idle_and_verified_render(self):
        captured = self.capture()
        self.deliver(captured, idle=False)
        self.assertIsNone(self.window.session.result)
        self.publish.assert_not_called()
        self.fresh.active = False
        with patch.object(self.window, 'isActiveWindow', return_value=False):
            self.event('fresh_idle', True, captured[2])
            self.wait(lambda: self.publish.called)
        self.publish.assert_called_once_with(self.window.session.result, int(self.window.winId()), expected_sequence=41)
        self.assertIs(self.window.receipt, self.receipt)
        self.assertIsNone(self.window.capture_copy_intent)
        self.assertIn('복사 확인됨', self.window.tabs.tabText(1))
        self.assertIn('Ctrl+V', self.window.status.text())
        self.notice.show_message.assert_called_once_with(app.CAPTURE_NOTICES['masked'])
        self.window.automatic_prepare()
        self.event('fresh_idle', True, captured[2])
        for _ in range(3):
            self.qt.processEvents()
        self.assertEqual(self.publish.call_count, 1)
        np.testing.assert_array_equal(self.publish.call_args.args[0], core.render(self.window.session.doc, self.window.session.plan))

    def test_normal_file_and_saved_results_stay_preview_only(self):
        self.window.open_key('q020')
        self.ready()
        self.publish.assert_not_called()
        self.assertIn('아직 복사 안 됨', self.window.tabs.tabText(1))
        self.window.copy_action()
        self.publish.assert_called_once()
        self.publish.reset_mock()
        self.window.open_image('synthetic.png')
        call = self.fresh.submit.call_args
        doc = fresh_document(self.docs['q020'], '9' * 32)
        proof = proof_for(doc)
        self.event('fresh_input_ready', proof, call)
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), call)
        self.event('fresh_idle', True, call)
        self.ready()
        self.publish.assert_not_called()
        self.assertIsNone(self.window.receipt)

    def test_capture_off_requires_explicit_original_copy(self):
        self.window.masking_on.setChecked(False)
        captured = self.capture()
        self.event('fresh_input_ready', captured[1], captured[2])
        self.fresh.active = False
        self.event('fresh_idle', True, captured[2])
        self.ready()
        self.publish.assert_not_called()
        self.assertIn('원본 복사', self.window.copy_button.text())
        self.window.copy_action()
        self.publish.assert_called_once()
        self.assertEqual(self.publish.call_args.kwargs, {})
        np.testing.assert_array_equal(self.publish.call_args.args[0], captured[1].rgb())

    def test_auto_zero_capture_publishes_verified_original_once(self):
        captured = self.capture('ach001')
        self.deliver(captured, idle=False)
        self.assertIsNone(self.window.session.result)
        self.publish.assert_not_called()
        self.assertTrue(self.window.normal_zero_capture())
        self.fresh.active = False
        with patch.object(self.window, 'validate_zero_capture_pixels', wraps=self.window.validate_zero_capture_pixels) as checked:
            self.event('fresh_idle', True, captured[2])
            self.wait(lambda: self.publish.called)
            self.assertEqual(checked.call_count, 2)
        self.publish.assert_called_once_with(self.window.session.result, int(self.window.winId()), expected_sequence=41)
        np.testing.assert_array_equal(self.publish.call_args.args[0], captured[1].rgb())
        self.assertIn('후보 0개 · 이번 캡처 원본 복사됨', self.window.status.text())
        self.assertIsNone(self.window.capture_copy_intent)
        self.event('fresh_idle', True, captured[2])
        self.window.automatic_prepare()
        self.qt.processEvents()
        self.assertEqual(self.publish.call_count, 1)

    def test_masked_a_followed_by_zero_b_replaces_a_exactly_once(self):
        self.deliver(self.capture())
        self.wait(lambda: self.publish.call_count == 1)
        first_rgb = self.publish.call_args.args[0]
        second = self.capture('ach001')
        self.deliver(second)
        self.wait(lambda: self.publish.call_count == 2)
        self.assertIs(self.window.session.doc, second[0])
        self.assertNotEqual(first_rgb.shape, self.publish.call_args.args[0].shape)
        np.testing.assert_array_equal(self.publish.call_args.args[0], second[1].rgb())
        self.event('fresh_idle', True, second[2])
        self.qt.processEvents()
        self.assertEqual(self.publish.call_count, 2)

    def test_zero_capture_detail_failure_remains_preview_only(self):
        def fail_detail(doc):
            doc.analysis['statuses']['status'] = 'partial_failure'
            doc.analysis['statuses']['state'] = 'incomplete'
            doc.analysis['statuses']['stages']['detail'] = 'failure'
            doc.blobs['detail']['status'] = 'failure'
            doc.blobs['refined']['detail_status'] = 'failure'

        failed = fixture(self.fresh_docs['ach001'], fail_detail)
        self.deliver(self.capture(document=failed))
        self.ready()
        self.assertFalse(self.window.normal_zero_capture())
        self.publish.assert_not_called()
        self.assertIsNone(self.window.capture_copy_intent)

    def test_normal_no_text_capture_including_normal_skips_publishes_original(self):
        # Explicit in-memory no-text analysis fixture. This verifies the app's
        # accepted-state contract, not OCR accuracy or producer reconstruction.
        def no_text(doc):
            doc.rgb = np.full_like(doc.rgb, 255)
            doc.rgb.setflags(write=False)
            doc.analysis['identity']['rgb_sha256'] = core.rgb_hash(doc.rgb)
            doc.analysis['statuses']['state'] = 'normal_no_text'
            doc.analysis['execution']['ner_run'] = dict(forward_count=0, empty_input_skipped=True)
            doc.blobs['ocr']['units'] = []
            doc.blobs['detail']['units'] = []
            doc.blobs['detail_geometry']['units'] = []

        blank = fixture(self.fresh_docs['ach001'], no_text)
        captured = self.capture(document=blank)
        self.deliver(captured)
        self.wait(lambda: self.publish.called)
        self.assertTrue(self.window.normal_zero_capture())
        self.publish.assert_called_once()
        np.testing.assert_array_equal(self.publish.call_args.args[0], captured[1].rgb())
        self.assertIn('후보 0개 · 이번 캡처 원본 복사됨', self.window.status.text())

    def test_repaired_raw_detail_failure_with_verified_effective_ok_publishes_zero(self):
        # Shape of a fresh_consumer-accepted repaired result: preserve the raw
        # attempt's partial failure, use effective geometry for final statuses.
        def repaired(doc):
            doc.blobs['detail']['status'] = 'partial_failure'
            doc.blobs['detail']['reasons'] = ['raw_geometry_repaired']

        repaired_doc = fixture(self.fresh_docs['ach001'], repaired)
        captured = self.capture(document=repaired_doc)
        self.deliver(captured)
        self.wait(lambda: self.publish.called)
        self.assertEqual(self.window.session.doc.blobs['detail']['status'], 'partial_failure')
        self.assertEqual(self.window.session.doc.blobs['detail_geometry']['status'], 'ok')
        self.assertTrue(self.window.normal_zero_capture())
        self.publish.assert_called_once_with(self.window.session.result, int(self.window.winId()), expected_sequence=41)
        np.testing.assert_array_equal(self.publish.call_args.args[0], captured[1].rgb())

    def test_zero_results_in_individual_file_and_saved_stay_manual(self):
        for mode in ('individual',):
            with self.subTest(mode=mode):
                choose_mode(self.window, mode)
                self.deliver(self.capture('ach001'))
                self.ready()
                self.assertFalse(self.window.normal_zero_capture())
                self.publish.assert_not_called()
        choose_mode(self.window, 'auto')
        self.window.open_key('ach001')
        self.ready()
        self.publish.assert_not_called()
        self.window.open_image('synthetic-zero.png')
        call = self.fresh.submit.call_args
        doc = fresh_document(self.docs['ach001'], 'e' * 32)
        proof = proof_for(doc)
        self.event('fresh_input_ready', proof, call)
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), call)
        self.event('fresh_idle', True, call)
        self.ready()
        self.publish.assert_not_called()
        self.assertFalse(self.window.normal_zero_capture())

    def test_zero_with_failed_missing_or_inconsistent_status_never_auto_publishes(self):
        edits = {
            'upstream_failure': lambda d: d.analysis['statuses']['stages'].update(NER='failure'),
            'unconfirmed_stage': lambda d: d.analysis['statuses']['stages'].pop('NER'),
            'aggregate_incomplete': lambda d: d.analysis['statuses'].update(status='partial_failure', state='incomplete'),
            'detail_partial': lambda d: d.analysis['statuses']['stages'].update(detail='partial_failure'),
            'detail_missing': lambda d: d.analysis['statuses']['stages'].pop('detail'),
            'coordinate_state': lambda d: d.analysis['statuses'].update(coordinate_state='incomplete'),
            'coordinate_claim': lambda d: d.analysis['statuses'].update(coordinates={'missing': 'unavailable'}),
            'geometry_failure': lambda d: d.blobs.update(detail_geometry=dict(status='failure')),
            'geometry_unconfirmed': lambda d: d.blobs['detail_geometry'].update(status='unconfirmed'),
            'geometry_missing': lambda d: d.blobs.pop('detail_geometry'),
            'refined_failure': lambda d: d.blobs['refined'].update(source_status='failure'),
            'wrong_normal_state': lambda d: d.analysis['statuses'].update(state='normal_no_text'),
            'nonzero_detection': lambda d: d.blobs['detection']['configs'].update(FULL=[dict(id='unrefined')]),
        }
        for name, edit in edits.items():
            with self.subTest(reason=name):
                document = fixture(self.fresh_docs['ach001'], edit)
                self.deliver(self.capture(document=document))
                self.wait(lambda: self.window.auto_prepare_token is None and not self.window.busy_render)
                self.assertFalse(self.window.normal_zero_capture())
                self.assertIsNone(self.window.capture_copy_intent)
                self.publish.assert_not_called()

    def test_zero_render_with_changed_rgb_fails_before_native_publication(self):
        captured = self.capture('ach001')
        rgb = captured[0].rgb.copy()
        rgb[0, 0, 0] ^= 1
        with patch('app.core.render', return_value=rgb):
            self.deliver(captured)
            self.wait(lambda: self.window.session.input_blocked)
        self.publish.assert_not_called()
        self.assertIsNone(self.window.receipt)
        self.assertIsNone(self.window.capture_copy_intent)
        self.assertIn('OUTPUT_PIXELS_INVALID', self.window.status.text())

    def test_zero_late_render_revalidates_input_integrity_and_selection(self):
        original_submit = self.window.submit
        for corruption in ('input', 'selection', 'document'):
            held = []

            def submit(kind, tag, fn):
                if kind == 'render':
                    held.append((tag, fn()))
                else:
                    original_submit(kind, tag, fn)

            with self.subTest(corruption=corruption), patch.object(self.window, 'submit', side_effect=submit):
                self.deliver(self.capture('ach001'))
                self.wait(lambda: bool(held))
                if corruption == 'input':
                    proof = self.window.session.input
                    altered = bytes([proof._pixels[0] ^ 1]) + proof._pixels[1:]
                    self.window.session.input = replace(proof, _pixels=altered)
                elif corruption == 'selection':
                    self.window.session.selected = ['not-a-zero-selection']
                else:
                    self.window.session.doc.analysis['tampered_after_plan'] = True
                tag, rgb = held[0]
                self.window.completed('render', tag, (True, rgb), None)
                self.assertTrue(self.window.session.input_blocked)
                self.assertIsNone(self.window.receipt)
                self.assertIsNone(self.window.capture_copy_intent)
                self.publish.assert_not_called()

    def test_removed_batch_cannot_create_capture_publication_intent(self):
        self.assertEqual(self.window.mode_combo.findData('batch'), -1)
        with self.assertRaisesRegex(core.BoundaryError, 'MODE_INVALID'):
            self.window.session.set_mode('batch')
        self.assertFalse(hasattr(self.window, 'batch_decision'))
        self.publish.assert_not_called()

    def test_individual_has_preview_only_and_keeps_fast_copy(self):
        choose_mode(self.window, 'individual')
        self.deliver(self.capture())
        self.ready()
        self.assertTrue(self.window.prepare_button.isHidden())
        self.publish.assert_not_called()
        self.assertIn('아직 복사 안 됨', self.window.tabs.tabText(1))
        self.window.select_all(False)
        self.wait(lambda: self.window.session.plan is not None)
        self.assertIsNone(self.window.session.result)
        self.assertIn('원본 복사', self.window.copy_button.text())
        self.window.select_all(True)
        self.ready()
        self.window.copy_action()
        self.wait(lambda: self.publish.called)
        self.assertEqual(self.publish.call_args.kwargs, {})

    def test_retry_off_on_and_mode_toggle_do_not_rearm_auto_copy(self):
        captured = self.capture('ach001')
        self.deliver(captured, idle=False)
        self.window.retry_analysis()
        retry = self.fresh.retry.call_args
        doc, proof = captured[:2]
        self.event('fresh_input_ready', proof, retry)
        self.fresh.active = False
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), retry)
        self.event('fresh_idle', True, retry)
        self.ready()
        self.publish.assert_not_called()
        self.window.masking_on.setChecked(False)
        self.ready()
        self.window.masking_on.setChecked(True)
        self.ready()
        choose_mode(self.window, 'individual')
        self.wait(lambda: self.window.session.plan is not None)
        choose_mode(self.window, 'auto')
        self.ready()
        self.publish.assert_not_called()

    def test_option_change_during_analysis_cancels_auto_intent(self):
        captured = self.capture('ach001')
        self.window.fallback.setChecked(False)
        self.deliver(captured)
        self.ready()
        self.publish.assert_not_called()
        self.assertIsNone(self.window.capture_copy_intent)

    def test_new_capture_cancel_prevents_previous_pending_auto_publication(self):
        captured = self.capture('ach001')
        self.deliver(captured, idle=False)
        self.window.start_capture()
        self.window.capture.finish('cancelled')
        self.fresh.active = False
        self.event('fresh_idle', True, captured[2])
        self.ready()
        self.publish.assert_not_called()
        self.assertIsNone(self.window.capture_copy_intent)

    def test_file_dialog_cancel_revokes_waiting_capture_copy(self):
        captured = self.capture('ach001')
        self.deliver(captured, idle=False)
        with patch('app.QFileDialog.getOpenFileName', return_value=('', '')):
            self.window.choose_file()
        self.fresh.active = False
        self.event('fresh_idle', True, captured[2])
        self.ready()
        self.publish.assert_not_called()

    def test_stale_render_cannot_publish_after_new_capture_or_clear_new_result(self):
        original_submit = self.window.submit
        held = []

        def submit(kind, tag, fn):
            if kind == 'render':
                held.append((tag, fn()))
            else:
                original_submit(kind, tag, fn)

        with patch.object(self.window, 'submit', side_effect=submit):
            self.deliver(self.capture())
            self.wait(lambda: len(held) == 1)
            old_tag, old_rgb = held[0]
            second = self.capture('ach001')
            self.deliver(second)
            self.wait(lambda: len(held) == 2)
            current_tag, current_rgb = held[1]
            self.window.completed('render', old_tag, (True, old_rgb), None)
            self.window.completed('render', old_tag, (False, 'OLD_FAILURE'), None)
            self.publish.assert_not_called()
            self.assertTrue(self.window.busy_copy)
            self.window.completed('render', current_tag, (True, current_rgb), None)
            self.publish.assert_called_once()
            self.window.completed('render', old_tag, (True, old_rgb), None)
            self.assertIs(self.window.session.result, current_rgb)
            self.assertIs(self.window.receipt, self.receipt)
            self.assertEqual(self.publish.call_count, 1)

    def test_late_analysis_and_failure_for_previous_generation_do_not_publish(self):
        first = self.capture('ach001')
        second = self.capture()
        self.event('fresh_input_ready', first[1], first[2], first[3])
        self.event('fresh_ready', dict(document=first[0], input_info=first[1].input_info(), timing={}), first[2], first[3])
        self.event('fresh_error', 'OLD_FAILURE', first[2], first[3])
        self.assertIsNone(self.window.session.doc)
        self.publish.assert_not_called()
        self.deliver(second)
        self.wait(lambda: self.publish.called)
        self.assertIs(self.window.session.doc, second[0])
        self.publish.assert_called_once()

    def test_analysis_failure_cancel_and_cleanup_block_revoke_auto_intent(self):
        for kind in ('fresh_error', 'fresh_cancelled', 'fresh_cleanup_error'):
            with self.subTest(kind=kind):
                captured = self.capture()
                self.event('fresh_input_ready', captured[1], captured[2])
                if kind == 'fresh_cleanup_error':
                    self.fresh.cleanup_error = 'test_cleanup_failed'
                self.event(kind, 'test_failure', captured[2])
                self.assertIsNone(self.window.capture_copy_intent)
                self.assertIsNone(self.window.session.result)
                self.publish.assert_not_called()
                self.fresh.cleanup_error = None
                self.fresh.active = False

    def test_warning_cancel_consumes_auto_intent_and_preview_retry_stays_manual(self):
        self.confirm.return_value = False
        self.deliver(self.capture('ach002'))
        self.wait(lambda: self.confirm.called)
        self.assertIsNone(self.window.capture_copy_intent)
        self.assertIsNone(self.window.session.result)
        self.publish.assert_not_called()
        self.confirm.return_value = True
        self.window.prepare_button.click()
        self.ready()
        self.publish.assert_not_called()
        self.window.copy_action()
        self.publish.assert_called_once()

    def test_input_change_inside_warning_cannot_publish_old_result(self):
        def replace_input(*_):
            self.window.open_key('ach001')
            return True

        self.confirm.side_effect = replace_input
        self.deliver(self.capture('ach002'))
        self.ready()
        self.assertEqual(self.window.session.doc.key, 'ach001')
        self.publish.assert_not_called()

    def test_old_warning_cancellation_does_not_consume_a_new_capture_intent(self):
        replacement = []

        def capture_again(*_):
            replacement.append(self.capture())
            self.deliver(replacement[0])
            return False

        self.confirm.side_effect = capture_again
        self.deliver(self.capture('ach002'))
        self.wait(lambda: self.publish.called)
        self.publish.assert_called_once()
        self.assertIs(self.window.session.doc, replacement[0][0])

    def test_unresolved_capture_requires_explicit_prepare_and_copy(self):
        self.window.fallback.setChecked(False)
        self.deliver(self.capture('ach002'))
        self.wait(lambda: self.window.session.plan is not None and self.window.auto_prepare_token is None)
        self.assertTrue(self.window.session.plan.unresolved)
        self.assertIsNone(self.window.session.result)
        self.assertIsNone(self.window.capture_copy_intent)
        self.assertIn('미해결', self.window.status.text())
        self.confirm.assert_not_called()
        self.publish.assert_not_called()
        self.window.prepare_button.click()
        self.assertEqual(self.window.prepare_button.text(), '확인 후 미리보기')
        self.window.prepare_button.click()
        self.ready()
        self.confirm.assert_called_once()
        self.assertIn('미리보기', self.confirm.call_args.args[0])
        self.assertIn('클립보드는 바꾸지 않습니다', self.confirm.call_args.args[1])
        self.publish.assert_not_called()
        self.window.copy_action()
        self.publish.assert_called_once()

    def test_unresolved_capture_without_mask_pixels_does_not_open_automatic_warning(self):
        self.window.fallback.setChecked(False)
        with patch.object(self.window, 'has_applied_mask', return_value=False):
            self.deliver(self.capture('ach002'))
            self.wait(lambda: self.window.auto_prepare_token is None)
        self.assertTrue(self.window.session.plan.unresolved)
        self.assertIsNone(self.window.session.result)
        self.confirm.assert_not_called()
        self.publish.assert_not_called()

    def test_sequence_change_preserves_clipboard_and_manual_copy_is_still_possible(self):
        self.publish.side_effect = app.ClipboardError('superseded')
        self.deliver(self.capture('ach001'))
        self.ready()
        self.assertEqual(self.publish.call_count, 1)
        self.assertIsNone(self.window.receipt)
        self.assertIsNone(self.window.capture_copy_intent)
        self.assertIn('자동 복사를 중지했습니다', self.window.status.text())
        self.assertNotIn('복사 확인됨', self.window.tabs.tabText(1))
        self.publish.side_effect = None
        self.window.copy_action()
        self.assertEqual(self.publish.call_count, 2)
        self.assertEqual(self.publish.call_args.kwargs, {})
        self.assertIs(self.window.receipt, self.receipt)

    def test_unavailable_sequence_keeps_capture_preview_only(self):
        self.sequence.side_effect = app.ClipboardError('changed')
        self.deliver(self.capture('ach001'))
        self.ready()
        self.publish.assert_not_called()
        self.window.copy_action()
        self.publish.assert_called_once()

    def test_nonempty_plan_with_unchanged_pixels_is_not_automatically_published(self):
        # A deliberately injected all-identical render is accepted by a test
        # double only; the ordinary ready_to_publish pixel checks stay active
        # for every other test in this file.
        captured = self.capture()
        def accept_unchanged(token, rgb):
            self.window.session.result_token = token
            self.window.session.result = rgb

        with (patch.object(self.window.session, 'accept_result', side_effect=accept_unchanged),
              patch('app.core.render', return_value=captured[0].rgb)):
            self.deliver(captured)
            self.ready()
        self.assertFalse(np.any(self.window.session.result != self.window.session.doc.rgb))
        self.assertIn('원본 복사', self.window.copy_button.text())
        self.publish.assert_not_called()
        self.assertIsNone(self.window.capture_copy_intent)


class ClipboardSequenceTests(unittest.TestCase):
    def setUp(self):
        self.api = ClipboardDouble()
        self.enterContext(patch.object(clipboard, '_win32', return_value=(self.api, self.api)))

    def test_sequence_snapshot_reads_no_content(self):
        self.assertEqual(clipboard.current_sequence(), 7)
        self.assertEqual(self.api.reads, [])
        self.assertEqual(self.api.events, [])

    def test_change_while_acquiring_lock_does_not_empty_or_read_clipboard(self):
        sequence = clipboard.current_sequence()
        self.api.change_on_open = True
        with self.assertRaises(clipboard.ClipboardError) as raised:
            clipboard.publish_rgb(_SYNTHETIC_RGB, self.api.hwnd, expected_sequence=sequence)
        self.assertEqual(raised.exception.code, 'superseded')
        self.assertNotIn(('empty',), self.api.events)
        self.assertFalse(any(event[0] == 'set' for event in self.api.events))
        self.assertEqual(self.api.reads, [])
        self.assertEqual(self.api.owner, 22)
        self.assertEqual(self.api.handles, {})
        self.assertFalse(self.api.opened)

    def test_same_sequence_publishes_and_explicit_copy_keeps_compatibility(self):
        receipt = clipboard.publish_rgb(_SYNTHETIC_RGB, self.api.hwnd, expected_sequence=7)
        clipboard.verify_current(receipt)
        second = clipboard.publish_rgb(_SYNTHETIC_RGB, self.api.hwnd)
        clipboard.verify_current(second)
        self.assertEqual(self.api.events.count(('empty',)), 2)

    def test_unknown_or_invalid_sequence_never_mutates_clipboard(self):
        self.api.sequence = 0
        with self.assertRaises(clipboard.ClipboardError):
            clipboard.current_sequence()
        for sequence in (0, -1, True, '7', 1 << 32):
            with self.subTest(sequence=sequence), self.assertRaises(clipboard.ClipboardError):
                clipboard.publish_rgb(_SYNTHETIC_RGB, self.api.hwnd, expected_sequence=sequence)
        self.assertEqual(self.api.events, [])


if __name__ == '__main__':
    unittest.main()
