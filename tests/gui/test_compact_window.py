"""Compact/review navigation and next-input settings with fake external I/O."""
import sys
sys.dont_write_bytecode = True

import copy
import threading
import time
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app
import core
from capture_input import CapturedInput, thaw_metadata
from test_core import fixture
from test_gui03_app import FakeCaptureFlow
from test_gui07_modes import choose_mode, fresh_document, proof_for


class CompactWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.doc = core.load_document('q020')

    def setUp(self):
        self.fresh = Mock(active=False, has_snapshot=True, blocked=False, cleanup_error=None,
                          finished=threading.Event())
        self.fresh.finished.set()
        self.fresh.can_copy_original.return_value = True
        self.enterContext(patch('app.FreshController', return_value=self.fresh))
        self.enterContext(patch('app.CaptureFlow', FakeCaptureFlow))
        self.enterContext(patch('app.CaptureNotice', return_value=Mock()))
        self.enterContext(patch('app.current_sequence', return_value=41))
        self.publish = self.enterContext(patch('app.publish_rgb', return_value=object()))
        self.enterContext(patch('app.verify_current'))
        self.w = app.Window()
        self.w.clipboard_timer.stop()
        self.w.show()
        self.enterContext(patch.object(self.w, 'isActiveWindow', return_value=True))
        self.addCleanup(self.close)

    def wait(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(predicate(), self.w.status.text())

    def close(self):
        self.fresh.active = False
        self.w.close()
        self.wait(lambda: not self.w.isVisible())

    def ready(self):
        self.wait(lambda: self.w.session.result is not None and self.w.copy_button.isEnabled())

    def load(self):
        self.w.open_key('q020')
        self.ready()

    def test_initial_client_size_inline_settings_and_icon(self):
        self.qt.processEvents()
        self.assertTrue(self.w.is_waiting)
        self.assertEqual((self.w.width(), self.w.height()), (448, 182))
        self.assertEqual(self.w.windowTitle(), '가림캡처')
        self.assertFalse(self.w.windowIcon().isNull())
        self.assertTrue(self.w.compact.settings_panel.isHidden())
        self.w.compact.settings_button.click()
        self.qt.processEvents()
        self.assertEqual((self.w.width(), self.w.height()), (448, 308))
        self.assertFalse(self.w.compact.settings_panel.isHidden())
        self.w.compact.settings_button.click()
        self.qt.processEvents()
        self.assertEqual((self.w.width(), self.w.height()), (448, 182))
        self.publish.assert_not_called()
        self.fresh.submit.assert_not_called()

    def test_alt_c_is_available_on_both_pages_and_cancel_preserves_origin(self):
        self.w.compact.capture_button.setFocus()
        self.qt.processEvents()
        QTest.keyClick(self.w, Qt.Key.Key_C, Qt.KeyboardModifier.AltModifier)
        self.assertTrue(self.w.capture.active)
        self.w.capture.finish('cancelled')
        self.assertTrue(self.w.is_waiting)
        self.load()
        result, token = self.w.session.result, self.w.session.result_token
        self.w.copy_button.setFocus()
        self.qt.processEvents()
        QTest.keyClick(self.w, Qt.Key.Key_C, Qt.KeyboardModifier.AltModifier)
        self.assertTrue(self.w.capture.active)
        self.assertEqual(self.w.capture.starts, 2)
        self.w.capture.finish('cancelled')
        self.assertFalse(self.w.is_waiting)
        self.assertIs(self.w.session.result, result)
        self.assertEqual(self.w.session.result_token, token)
        self.publish.assert_not_called()

    def test_return_to_input_and_cancel_leave_result_selection_and_receipt_unchanged(self):
        choose_mode(self.w, 'individual')
        self.load()
        self.w.select_all(False)
        self.ready()
        self.w.copy_action()
        before = (self.w.session.generation, self.w.session.revision, self.w.session.doc,
                  self.w.session.plan, self.w.session.result, self.w.session.result_token,
                  self.w.receipt, list(self.w.session.selected))
        self.w.input_button.click()
        self.qt.processEvents()
        self.assertTrue(self.w.is_waiting)
        self.assertEqual((self.w.width(), self.w.height()), (448, 182))
        self.w.compact.set_expanded(True)
        self.w.compact.masking_toggle.click()
        self.w.compact.masking_toggle.click()
        self.assertTrue(self.w.waiting_enabled)
        with patch('app.QFileDialog.getOpenFileName', return_value=('', '')):
            self.w.compact.file_button.click()
        self.w.compact.capture_button.click()
        self.w.capture.finish('cancelled')
        after = (self.w.session.generation, self.w.session.revision, self.w.session.doc,
                 self.w.session.plan, self.w.session.result, self.w.session.result_token,
                 self.w.receipt, list(self.w.session.selected))
        for original, current in zip(before[:-1], after[:-1]):
            self.assertIs(current, original) if not isinstance(original, (str, int)) else self.assertEqual(current, original)
        self.assertEqual(after[-1], [])
        self.assertTrue(self.w.is_waiting)
        self.publish.assert_called_once()
        self.fresh.submit.assert_not_called()
        self.fresh.set_analysis_enabled.assert_not_called()

    def test_next_input_acceptance_applies_waiting_off_and_individual_only_then_expands(self):
        self.w.compact.set_expanded(True)
        self.w.compact.individual_button.click()
        self.w.compact.masking_toggle.click()
        self.assertEqual((self.w.waiting_enabled, self.w.waiting_mode), (False, 'individual'))
        self.assertEqual((self.w.session.enabled, self.w.session.mode), (True, 'auto'))
        self.w.compact.capture_button.click()
        payload = CapturedInput.from_rgb(self.doc.rgb, 'a' * 32, 'b' * 64, {})
        self.w.capture.finish('confirmed', payload)
        self.assertFalse(self.w.is_waiting)
        self.assertTrue(self.w.compact.settings_panel.isHidden())
        self.assertEqual((self.w.session.enabled, self.w.session.mode), (False, 'individual'))
        self.fresh.submit_capture.assert_called_once_with(payload, self.w.session.generation, analyze=False, intent=self.w.intent)
        self.publish.assert_not_called()

    def test_file_cancel_does_not_expand_but_selected_file_does(self):
        with patch('app.QFileDialog.getOpenFileName', return_value=('', '')):
            self.w.compact.file_button.click()
        self.assertTrue(self.w.is_waiting)
        self.assertEqual(self.w.session.generation, 0)
        with patch('app.QFileDialog.getOpenFileName', return_value=('synthetic.png', 'PNG')):
            self.w.compact.file_button.click()
        self.assertFalse(self.w.is_waiting)
        self.fresh.submit.assert_called_once_with('synthetic.png', self.w.session.generation, analyze=True, intent=self.w.intent)
        self.publish.assert_not_called()

    def test_waiting_settings_and_review_frames_are_clamped_at_workarea_edges(self):
        area = QRect(0, 0, 1920, 1040)
        screen = Mock(availableGeometry=Mock(return_value=area))
        with patch.object(self.w, 'screen', return_value=screen):
            for left, top in ((0, 0), (1472, 858)):
                with self.subTest(corner=(left, top)):
                    self.w.show_waiting()
                    self.w.review_geometry = None
                    self.w.move(left, top)
                    self.w.show_review()
                    self.qt.processEvents()
                    self.assertTrue(area.contains(self.w.frameGeometry()), repr(self.w.frameGeometry()))
                    self.w.show_waiting()
                    self.w.move(1472, 858)
                    self.w.compact.set_expanded(True)
                    self.qt.processEvents()
                    self.assertEqual((self.w.width(), self.w.height()), (448, 308))
                    self.assertTrue(area.contains(self.w.frameGeometry()))
                    self.w.compact.set_expanded(False)
                    self.qt.processEvents()
                    self.assertTrue(area.contains(self.w.frameGeometry()))
            for previous in (QRect(-500, -400, 1200, 780), QRect(1700, 900, 1200, 780)):
                self.w.review_geometry = previous
                self.w.show_review()
                self.qt.processEvents()
                self.assertTrue(area.contains(self.w.frameGeometry()), repr(self.w.frameGeometry()))
                self.w.show_waiting()

    def test_maximized_review_returns_to_exact_compact_and_restores_user_window_state(self):
        self.load()
        self.w.showMaximized()
        self.qt.processEvents()
        self.assertTrue(self.w.isMaximized())
        self.w.input_button.click()
        self.qt.processEvents()
        self.assertFalse(self.w.isMaximized())
        self.assertTrue(self.w.is_waiting)
        self.assertEqual((self.w.width(), self.w.height()), (448, 182))
        self.w.show_review()
        self.qt.processEvents()
        self.assertTrue(self.w.isMaximized())
        self.assertFalse(self.w.is_waiting)
        self.publish.assert_not_called()

    def test_return_to_waiting_revokes_late_automatic_publication(self):
        source = fixture(self.doc, lambda d: d.blobs.update(detail_geometry=copy.deepcopy(d.blobs['detail'])))
        doc = fresh_document(source, '1' * 32)
        payload = CapturedInput.from_rgb(doc.rgb, 'a' * 32, 'b' * 64, {})
        self.w.start_capture()
        self.w.capture.finish('confirmed', payload)
        call = self.fresh.submit_capture.call_args
        metadata = dict(thaw_metadata(payload.metadata), attempt_id=payload.attempt_id, screen_generation=payload.screen_generation)
        proof = proof_for(doc, 'capture', metadata)
        original_submit, held = self.w.submit, []

        def submit(kind, tag, fn):
            if kind == 'render':
                held.append((tag, fn()))
            else:
                original_submit(kind, tag, fn)

        with patch.object(self.w, 'submit', side_effect=submit):
            self.w.completed('fresh_input_ready', self.w.session.generation, dict(intent=call.kwargs['intent'], value=proof), None)
            self.w.completed('fresh_ready', self.w.session.generation,
                dict(intent=call.kwargs['intent'], value=dict(document=doc, input_info=proof.input_info(), timing={})), None)
            self.wait(lambda: bool(held))
            self.w.show_waiting()
            tag, rgb = held[0]
            self.w.completed('render', tag, (True, rgb), None)
            self.assertIs(self.w.session.result, rgb)
            self.assertIsNone(self.w.capture_copy_intent)
            self.assertTrue(self.w.is_waiting)
            self.publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
