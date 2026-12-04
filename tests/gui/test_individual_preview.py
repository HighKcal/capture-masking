"""Immediate final previews and background notices; offscreen and fake I/O only."""
import sys
sys.dont_write_bytecode = True

import copy
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import app
import core
from capture_input import CapturedInput, thaw_metadata
from test_core import fixture
from test_gui03_app import FakeCaptureFlow
from test_gui07_modes import choose_mode, fresh_document, proof_for


class PreviewAndNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.docs = {key: core.load_document(key) for key in ('q020', 'ach001', 'ach002', 'ach003', 'ach010')}

    def setUp(self):
        self.fresh = Mock(active=False, has_snapshot=True, blocked=False, cleanup_error=None,
                          finished=threading.Event())
        self.fresh.finished.set()
        self.notice = Mock()
        self.enterContext(patch('app.FreshController', return_value=self.fresh))
        self.enterContext(patch('app.CaptureFlow', FakeCaptureFlow))
        self.enterContext(patch('app.CaptureNotice', return_value=self.notice))
        self.enterContext(patch('app.current_sequence', return_value=41))
        self.publish = self.enterContext(patch('app.publish_rgb', return_value=object()))
        self.verify = self.enterContext(patch('app.verify_current'))
        self.w = app.Window()
        self.w.clipboard_timer.stop()
        self.w.show()
        self.active = True
        self.enterContext(patch.object(self.w, 'isActiveWindow', side_effect=lambda: self.active))
        self.confirm = self.enterContext(patch.object(self.w, 'confirm', return_value=True))
        self.addCleanup(self.close)
        self.serial = 0

    def wait(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(predicate(), self.w.status.text())

    def ready(self):
        self.wait(lambda: self.w.session.result is not None and self.w.copy_button.isEnabled())

    def close(self):
        self.fresh.active = False
        self.w.close()
        self.wait(lambda: not self.w.isVisible())

    def individual(self, key='q020'):
        choose_mode(self.w, 'individual')
        self.w.open_key(key)
        self.wait(lambda: self.w.session.plan is not None)

    def event(self, kind, value, call, generation=None):
        generation = self.w.session.generation if generation is None else generation
        self.w.completed(kind, generation, dict(intent=call.kwargs['intent'], value=value), None)

    def capture(self, key='q020'):
        self.serial += 1
        source = fixture(self.docs[key], lambda d: d.blobs.update(detail_geometry=copy.deepcopy(d.blobs['detail'])))
        doc = fresh_document(source, f'{self.serial:032x}')
        payload = CapturedInput.from_rgb(doc.rgb, f'{self.serial:032x}', 'b' * 64,
                    dict(roi=[0, 0, doc.rgb.shape[1], doc.rgb.shape[0]]))
        self.w.start_capture()
        self.w.capture.finish('confirmed', payload)
        call = self.fresh.submit_capture.call_args
        metadata = dict(thaw_metadata(payload.metadata), attempt_id=payload.attempt_id,
                        screen_generation=payload.screen_generation)
        proof = proof_for(doc, 'capture', metadata)
        self.fresh.active = True
        self.event('fresh_input_ready', proof, call)
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), call)
        self.wait(lambda: self.w.session.plan is not None)
        self.fresh.active = False
        self.event('fresh_idle', True, call)
        return call

    def test_individual_initial_and_each_check_prepare_real_pixels_without_publishing(self):
        for key in ('ach003', 'ach010'):
            with self.subTest(key=key):
                self.individual(key)
                self.ready()
                s = self.w.session
                self.assertEqual(len(s.selected), 2)
                np.testing.assert_array_equal(s.result, core.render(s.doc, s.plan))
                item = self.w.tree.topLevelItem(0)
                item.setCheckState(0, Qt.CheckState.Unchecked)
                self.assertIsNone(s.result)
                self.assertFalse(self.w.copy_button.isEnabled())
                self.ready()
                self.assertEqual(len(s.selected), 1)
                np.testing.assert_array_equal(s.result, core.render(s.doc, s.plan))
                item.setCheckState(0, Qt.CheckState.Checked)
                self.ready()
                self.assertEqual(len(s.selected), 2)
                self.publish.assert_not_called()
        expected = self.w.session.result
        self.w.copy_action()
        self.publish.assert_called_once_with(expected, int(self.w.winId()))

    def test_zoom_scroll_and_chosen_tab_survive_same_image_selection_changes(self):
        self.individual()
        self.ready()
        view = self.w.result_view
        view.resetTransform()
        view.zoom(2)
        view.centerOn(620, 420)
        self.qt.processEvents()
        scale = view.transform().m11()
        scroll = view.horizontalScrollBar().value(), view.verticalScrollBar().value()
        for i in range(10):
            self.w.select_all(i % 2 == 1)
            self.assertEqual(self.w.tabs.currentIndex(), 1)
            self.assertEqual(view.scene().items(), [])
            self.ready()
            self.assertEqual(view.transform().m11(), scale)
            self.assertEqual((view.horizontalScrollBar().value(), view.verticalScrollBar().value()), scroll)
        self.w.tabs.setCurrentIndex(0)
        self.w.select_all(False)
        self.assertEqual(self.w.tabs.currentIndex(), 0)
        self.ready()
        self.assertEqual(self.w.tabs.currentIndex(), 0)

    def test_fast_checks_coalesce_and_copy_cannot_render_or_publish_while_waiting(self):
        self.individual()
        self.ready()
        with patch('app.core.build_plan', wraps=core.build_plan) as plans, patch('app.core.render', wraps=core.render) as renders:
            for i in range(18):
                self.w.select_all(i % 2 == 1)
            self.assertFalse(self.w.copy_button.isEnabled())
            self.w.copy_action()
            self.publish.assert_not_called()
            self.ready()
            self.assertEqual(plans.call_count, 1)
            self.assertEqual(renders.call_count, 1)
        self.publish.assert_not_called()

    def test_close_before_coalesced_plan_dispatch_never_submits_after_shutdown(self):
        self.individual()
        self.ready()
        with patch.object(self.w, 'submit') as submit:
            self.w.select_all(False)
            self.assertIsNotNone(self.w.plan_request)
            self.w.close()
            self.assertFalse(self.w.plan_timer.isActive())
            self.assertIsNone(self.w.plan_request)
            self.w.dispatch_plan()  # Already-queued timeout is also harmless.
            deadline = time.monotonic() + .06
            while time.monotonic() < deadline:
                self.qt.processEvents()
                time.sleep(.005)
            submit.assert_not_called()
            self.publish.assert_not_called()
            self.notice.show_message.assert_not_called()

    def test_stale_individual_render_cannot_restore_old_preview_or_copy(self):
        self.individual()
        self.ready()
        original_submit = self.w.submit
        held = []

        def submit(kind, tag, fn):
            if kind == 'render':
                held.append((tag, fn()))
            else:
                original_submit(kind, tag, fn)

        with patch.object(self.w, 'submit', side_effect=submit):
            self.w.select_all(False)
            self.wait(lambda: len(held) == 1)
            self.w.select_all(True)
            self.wait(lambda: len(held) == 2)
            old_tag, old_rgb = held[0]
            new_tag, new_rgb = held[1]
            self.w.completed('render', old_tag, (True, old_rgb), None)
            self.w.completed('render', old_tag, (False, 'OLD_FAILURE'), None)
            self.assertIsNone(self.w.session.result)
            self.assertFalse(self.w.copy_button.isEnabled())
            self.w.copy_action()
            self.publish.assert_not_called()
            self.w.completed('render', new_tag, (True, new_rgb), None)
            self.ready()
            self.w.copy_action()
            self.publish.assert_called_once_with(new_rgb, int(self.w.winId()))

    def test_individual_warning_is_explicit_and_cancel_never_auto_reopens(self):
        self.individual('ach002')
        self.wait(lambda: self.w.auto_prepare_token is None)
        self.confirm.assert_not_called()
        self.assertIsNone(self.w.session.result)
        self.confirm.return_value = False
        self.w.prepare_button.click()
        self.confirm.assert_called_once()
        for _ in range(5):
            self.qt.processEvents()
        self.confirm.assert_called_once()
        self.w.copy_action()
        self.publish.assert_not_called()
        self.confirm.return_value = True
        self.w.prepare_button.click()
        self.ready()
        self.assertEqual(self.confirm.call_count, 2)
        self.publish.assert_not_called()

    def test_background_a_and_zero_b_notices_match_verified_publication(self):
        self.active = False
        self.capture()
        self.wait(lambda: self.publish.call_count == 1)
        self.notice.show_message.assert_called_once_with(app.CAPTURE_NOTICES['masked'])
        self.capture('ach001')
        self.wait(lambda: self.publish.call_count == 2)
        self.assertEqual(self.notice.show_message.call_count, 2)
        self.assertEqual(self.notice.show_message.call_args.args, (app.CAPTURE_NOTICES['original'],))

    def test_background_warning_is_review_notice_without_modal_or_automatic_retry(self):
        self.active = False
        self.capture('ach002')
        self.wait(lambda: self.notice.show_message.called)
        self.notice.show_message.assert_called_once_with(app.CAPTURE_NOTICES['review'])
        self.confirm.assert_not_called()
        self.publish.assert_not_called()
        self.assertIsNone(self.w.capture_copy_intent)
        self.active = True
        self.w.automatic_prepare()
        self.confirm.assert_not_called()
        self.w.prepare_button.click()
        self.ready()
        self.publish.assert_not_called()
        self.w.copy_action()
        self.publish.assert_called_once()

    def test_background_analysis_failure_and_user_cancel_have_distinct_notices(self):
        self.active = False
        self.w.start_capture()
        doc = self.docs['q020']
        payload = CapturedInput.from_rgb(doc.rgb, 'e' * 32, 'b' * 64, {})
        self.w.capture.finish('confirmed', payload)
        call = self.fresh.submit_capture.call_args
        self.event('fresh_error', 'synthetic_failure', call)
        self.notice.show_message.assert_called_once_with(app.CAPTURE_NOTICES['analysis_failed'])
        self.publish.assert_not_called()
        self.notice.show_message.reset_mock()
        self.w.start_capture()
        self.w.capture.finish('cancelled')
        self.notice.show_message.assert_not_called()

    def test_prewrite_superseded_and_postverify_failure_never_announce_success(self):
        self.active = False
        for code in ('superseded', 'busy', 'changed'):
            with self.subTest(code=code):
                self.notice.show_message.reset_mock()
                self.publish.side_effect = app.ClipboardError(code)
                self.capture()
                self.wait(lambda: self.notice.show_message.called)
                kind = 'superseded' if code == 'superseded' else 'publish_failed'
                self.notice.show_message.assert_called_once_with(app.CAPTURE_NOTICES[kind])
                self.assertIsNone(self.w.receipt)
                self.assertNotIn('복사 확인됨', self.w.tabs.tabText(1))

    def test_active_file_individual_and_stale_stamp_do_not_emit_capture_notice(self):
        self.capture()
        self.ready()
        self.notice.show_message.assert_not_called()
        old = self.w.capture_stamp()
        self.active = False
        for source in ('file', 'individual'):
            with self.subTest(source=source):
                if source == 'file':
                    self.w.open_image('synthetic-file.png')
                    call = self.fresh.submit.call_args
                    doc = fresh_document(self.docs['q020'], 'f' * 32)
                    proof = proof_for(doc)
                    self.fresh.active = True
                    self.event('fresh_input_ready', proof, call)
                    self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), call)
                    self.wait(lambda: self.w.session.plan is not None)
                    self.fresh.active = False
                    self.event('fresh_idle', True, call)
                else:
                    choose_mode(self.w, source)
                    self.capture()
                self.ready()
                self.w.copy_action()
                self.notice.show_message.assert_not_called()
        self.w.notify_capture('masked', old)
        self.notice.show_message.assert_not_called()

    def test_initial_sequence_failure_is_announced_once_when_current_preview_finishes_in_background(self):
        # The capture confirmation is foreground; the recipient gets focus
        # before the checked preview completes. No publication is attempted.
        def unavailable():
            self.assertTrue(self.active)
            self.active = False  # Recipient becomes active before completion.
            raise app.ClipboardError('changed')

        with patch('app.current_sequence', side_effect=unavailable):
            call = self.capture('ach001')
        self.ready()
        self.publish.assert_not_called()
        self.notice.show_message.assert_called_once_with(app.CAPTURE_NOTICES['publish_failed'])
        self.assertIsNone(self.w.deferred_capture_notice)
        self.event('fresh_idle', True, call)
        self.w.automatic_prepare()
        self.qt.processEvents()
        self.notice.show_message.assert_called_once()

    def test_invalidated_sequence_failure_cannot_announce_for_a_new_input(self):
        original_submit = self.w.submit
        held = []

        def submit(kind, tag, fn):
            if kind == 'render':
                held.append((tag, fn()))
            else:
                original_submit(kind, tag, fn)

        self.active = False
        with patch('app.current_sequence', side_effect=app.ClipboardError('changed')), patch.object(self.w, 'submit', side_effect=submit):
            self.capture('ach001')
            self.wait(lambda: bool(held))
            self.w.open_key('q020')
            old_tag, old_rgb = held[0]
            self.w.completed('render', old_tag, (True, old_rgb), None)
            self.assertIsNone(self.w.deferred_capture_notice)
            self.notice.show_message.assert_not_called()
            self.publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
