"""Offscreen Window integration with injected capture, analysis and clipboard."""

from dataclasses import replace
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

import app
from capture_input import CapturedInput, thaw_metadata
import core
from test_gui07_modes import choose_mode, proof_for


class FakeCaptureFlow(QObject):
    finished = Signal(str, object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.active = False
        self.quiet = True
        self.starts = 0

    def start(self):
        self.active = True
        self.starts += 1
        self.window.hide()
        return True

    def finish(self, reason, payload=None):
        self.active = False
        self.window.show()
        self.finished.emit(reason, payload)

    def shutdown(self):
        self.active = False


class CaptureWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        # Use the verified saved pixels and candidates with a synthetic fresh
        # identity. No analysis worker or fresh consumer is run by this test.
        saved = core.load_document('q020')
        image_id = '1' * 32
        analysis = dict(saved.analysis, arm='fresh_improved',
                        identity=dict(saved.analysis['identity'], image_id=image_id))
        cls.fresh_doc = replace(saved, key=image_id, analysis=analysis)
        cls.fresh_doc.binding = cls.fresh_doc.fingerprint()

    def setUp(self):
        self.fresh = Mock(active=False, has_snapshot=False, blocked=False,
                          cleanup_error=None, finished=threading.Event())
        self.fresh.finished.set()
        self.enterContext(patch('app.CaptureFlow', FakeCaptureFlow))
        self.enterContext(patch('app.FreshController', return_value=self.fresh))
        self.receipt = object()
        self.publish = self.enterContext(patch('app.publish_rgb', return_value=self.receipt))
        self.enterContext(patch('app.verify_current'))
        self.window = app.Window()
        self.addCleanup(self.close_window)
        self.enterContext(patch.object(self.window, 'confirm', return_value=True))
        self.window.clipboard_timer.stop()
        self.window.show()
        choose_mode(self.window, 'individual')
        self.window.open_key('ach002')
        self.wait_for_plan()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(predicate(), self.window.status.text())

    def wait_for_plan(self):
        self.wait_for(lambda: self.window.session.plan is not None)

    def close_window(self):
        self.window.close()
        self.wait_for(lambda: not self.window.isVisible())

    def emit(self, kind, tag, value):
        self.window.bridge.done.emit(kind, tag, value, None)

    def emit_ready(self, generation, info, *, prepare_seconds=0.02):
        proof = proof_for(self.fresh_doc, info['kind'], info['metadata'])
        self.emit('fresh_input_ready', generation, dict(intent=self.window.intent, value=proof))
        value = dict(document=self.fresh_doc, input_info=info, timing=dict(input_prepare_seconds=prepare_seconds))
        self.emit('fresh_ready', generation, dict(intent=self.window.intent, value=value))
        self.wait_for_plan()

    def test_start_and_cancel_preserve_selection_plan_result_and_receipt(self):
        window, session = self.window, self.window.session
        window.tree.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
        self.wait_for_plan()
        self.assertEqual(len(session.selected), 1)
        window.preview_action()
        self.wait_for(lambda: session.result is not None and window.copy_button.isEnabled())
        window.copy_action()
        self.wait_for(lambda: window.receipt is self.receipt)
        doc, plan, result = session.doc, session.plan, session.result
        generation, revision, selected = session.generation, session.revision, session.selected[:]
        approval = session.fallback_confirmed
        preview_title = window.tabs.tabText(1)

        window.start_capture()
        self.assertTrue(window.capture.active)
        self.assertFalse(window.isVisible())
        self.assertFalse(window.copy_button.isEnabled())
        for stage in ('capture active', 'capture cancelled'):
            with self.subTest(stage=stage):
                self.assertEqual((session.generation, session.revision), (generation, revision))
                self.assertIs(session.doc, doc)
                self.assertIs(session.plan, plan)
                self.assertEqual(session.selected, selected)
                self.assertEqual(session.fallback_confirmed, approval)
                self.assertIs(session.result, result)
                self.assertIs(window.receipt, self.receipt)
                self.assertEqual(window.tabs.tabText(1), preview_title)
            if stage == 'capture active':
                window.capture.finish('cancelled')
        self.assertTrue(window.isVisible())
        self.assertTrue(window.copy_button.isEnabled())
        self.publish.assert_called_once()
        self.fresh.submit_capture.assert_not_called()

    def test_preview_finishing_after_capture_cancel_stays_manual_and_duplicate_is_ignored(self):
        window, session = self.window, self.window.session
        rgb = core.render(session.doc, session.plan)
        with patch.object(window, 'submit') as submit:
            window.preview_action()
            old_tag = submit.call_args.args[1]
            self.assertFalse(window.busy_copy)
            self.assertTrue(window.busy_render)
            window.start_capture()
            self.assertFalse(window.busy_copy)
            window.capture.finish('cancelled')

            self.emit('render', old_tag, (True, rgb))
            self.assertIs(session.result, rgb)
            self.publish.assert_not_called()
            self.assertTrue(window.copy_button.isEnabled())

            window.copy_action()
            self.assertFalse(window.busy_copy)
            current_status = window.status.text()
            self.emit('render', old_tag, (True, rgb))
            self.emit('render', old_tag, (False, 'OLD_RENDER_FAILED'))
            self.assertFalse(window.busy_copy)
            self.assertEqual(window.status.text(), current_status)
            self.assertIs(session.result, rgb)
            self.assertIs(window.receipt, self.receipt)
            self.publish.assert_called_once()
            np.testing.assert_array_equal(self.publish.call_args.args[0], rgb)

    def test_cancel_retains_fresh_analysis_accepted_while_hidden(self):
        window, session = self.window, self.window.session
        window.open_image('synthetic file input.png')
        generation = session.generation
        self.fresh.active = True
        window.start_capture()
        self.assertFalse(window.isVisible())
        info = dict(image_id=self.fresh_doc.key, kind='file', metadata={})
        self.emit_ready(generation, info)
        self.fresh.active = False
        self.emit('fresh_idle', generation, dict(intent=window.intent, value=True))
        self.assertFalse(window.isVisible())
        self.assertFalse(window.copy_button.isEnabled())
        self.assertIs(session.doc, self.fresh_doc)
        plan, selected = session.plan, session.selected[:]
        status, label = window.status.text(), window.input_label.text()

        window.capture.finish('cancelled')
        self.assertTrue(window.isVisible())
        self.assertEqual(session.generation, generation)
        self.assertIs(session.doc, self.fresh_doc)
        self.assertIs(session.plan, plan)
        self.assertEqual(session.selected, selected)
        self.assertEqual(window.input_info, info)
        self.assertEqual(window.input_label.text(), label)
        self.assertIn('캡처 취소', window.statusBar().currentMessage())
        self.wait_for(lambda: session.result is not None and window.copy_button.isEnabled())
        self.assertTrue(window.copy_button.isEnabled())
        self.fresh.cancel.assert_not_called()
        self.publish.assert_not_called()

    def test_confirm_advances_once_and_retry_keeps_capture_provenance(self):
        window, session = self.window, self.window.session
        initial_generation = session.generation
        width, height = self.fresh_doc.rgb.shape[1], self.fresh_doc.rgb.shape[0]
        payload = CapturedInput.from_rgb(self.fresh_doc.rgb, 'a' * 32, 'b' * 64,
                                         dict(roi=[120, 120, 120 + width, 120 + height]))
        window.start_capture()
        window.capture.finish('confirmed', payload)
        generation = session.generation
        self.assertEqual(generation, initial_generation + 1)
        self.assertEqual(window.input_kind, 'capture')
        self.assertTrue(window.fresh_image)
        self.assertIsNone(session.doc)
        self.assertIsNone(session.plan)
        self.assertIsNone(session.result)
        self.assertEqual(session.selected, [])
        self.fresh.submit_capture.assert_called_once_with(payload, generation, analyze=True, intent=window.intent)
        self.fresh.submit.assert_not_called()

        info = dict(image_id=self.fresh_doc.key, kind='capture',
                    metadata=dict(thaw_metadata(payload.metadata), attempt_id=payload.attempt_id,
                                  screen_generation=payload.screen_generation))
        self.fresh.has_snapshot = True
        self.emit_ready(generation, info)
        self.assertEqual(window.input_info, info)
        self.assertIn('새 캡처', window.input_label.text())
        old_plan = session.plan

        window.retry_analysis()
        self.assertEqual(session.generation, generation + 1)
        self.assertEqual(window.input_kind, 'capture')
        self.assertIsNone(session.doc)
        self.assertIsNone(session.plan)
        self.fresh.retry.assert_called_once_with(generation + 1, intent=window.intent)
        self.fresh.submit_capture.assert_called_once()
        self.fresh.submit.assert_not_called()
        self.assertEqual(window.capture.starts, 1)
        self.emit_ready(generation + 1, info, prepare_seconds=0)
        self.assertEqual(window.input_info, info)
        self.assertEqual(window.fresh_timing['input_prepare_seconds'], 0)
        self.assertNotEqual(session.plan.token, old_plan.token)
        self.assertIn('새 캡처', window.input_label.text())
        self.publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
