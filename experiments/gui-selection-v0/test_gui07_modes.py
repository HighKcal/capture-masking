"""Exercise GUI-07 controls and delayed completions with no model or clipboard I/O."""

from dataclasses import replace
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app
import core
from capture_input import CapturedInput, thaw_metadata
from verified_input import ValidatedInput


def choose_mode(window, mode):
    index = window.mode_combo.findData(mode)
    if index < 0:
        raise AssertionError(f'Approval mode missing from the control: {mode}')
    window.mode_combo.setCurrentIndex(index)


def fresh_document(doc, image_id):
    analysis = dict(doc.analysis, arm='fresh_improved', image_id=image_id,
                    identity=dict(doc.analysis['identity'], image_id=image_id))
    result = replace(doc, key=image_id, analysis=analysis)
    result.binding = result.fingerprint()
    return result


def proof_for(doc, kind='file', metadata=None):
    from fresh_protocol import canonical

    identity = doc.analysis['identity']
    return ValidatedInput(doc.key, identity['file_sha256'], identity['rgb_sha256'],
                          identity['width'], identity['height'], kind, doc.rgb.tobytes(),
                          canonical(metadata or {})).validate()


class ModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.q020 = core.load_document('q020')
        cls.blank = core.load_document('ach001')

    def setUp(self):
        self.fresh = Mock(active=False, has_snapshot=False, blocked=False,
                          cleanup_error=None, finished=threading.Event())
        self.fresh.finished.set()
        self.fresh.retry.return_value = True
        self.fresh.set_analysis_enabled.return_value = True
        self.fresh.can_copy_original.return_value = True
        self.enterContext(patch('app.FreshController', return_value=self.fresh))
        self.publish = self.enterContext(patch('app.publish_rgb', return_value=object()))
        self.enterContext(patch('app.verify_current'))
        self.window = app.Window()
        self.addCleanup(self.close)
        self.window.clipboard_timer.stop()
        self.window.show()
        self.enterContext(patch.object(self.window, 'isActiveWindow', return_value=True))

    def wait(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(predicate(), self.window.status.text())

    def close(self):
        if self.window.isVisible():
            self.window.close()
            self.wait(lambda: not self.window.isVisible())

    def mode(self, name):
        choose_mode(self.window, name)

    def load(self, key='q020'):
        self.window.open_key(key)
        self.wait(lambda: self.window.session.plan is not None)

    def ready(self):
        self.wait(lambda: self.window.session.result is not None and self.window.copy_button.isEnabled())

    def event(self, kind, value, call=None, *, generation=None):
        current = self.window.session.generation if generation is None else generation
        payload = value if call is None else dict(intent=call.kwargs['intent'], value=value)
        self.window.completed(kind, current, payload, None)

    def test_default_auto_preview_does_not_publish_and_settings_reset_on_restart(self):
        window, session = self.window, self.window.session
        self.assertTrue(window.masking_on.isChecked())
        self.assertEqual(window.mode_combo.currentData(), 'auto')
        self.load()
        self.ready()
        np.testing.assert_array_equal(session.result, core.render(session.doc, session.plan))
        self.assertFalse(window.tree.topLevelItem(0).flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertFalse(window.all_button.isEnabled())
        self.assertFalse(window.none_button.isEnabled())
        self.publish.assert_not_called()
        QTest.mouseClick(window.copy_button, Qt.MouseButton.LeftButton)
        self.publish.assert_called_once()
        np.testing.assert_array_equal(self.publish.call_args.args[0], session.result)
        self.mode('individual')
        window.masking_on.setChecked(False)
        self.assertFalse(window.mode_combo.isEnabled())
        replacement = app.Window()
        try:
            self.assertTrue(replacement.masking_on.isChecked())
            self.assertEqual(replacement.mode_combo.currentData(), 'auto')
        finally:
            replacement.close()

    def test_only_auto_and_individual_modes_exist_and_removed_mode_is_rejected(self):
        window, session = self.window, self.window.session
        self.assertEqual([window.mode_combo.itemData(i) for i in range(window.mode_combo.count())], ['auto', 'individual'])
        self.assertFalse(hasattr(session, 'batch_choice'))
        self.assertFalse(hasattr(session, 'batch_pending'))
        self.assertFalse(hasattr(session, 'choose_batch'))
        self.assertFalse(hasattr(window, 'batch_decision'))
        self.assertFalse(hasattr(window, 'batch_yes'))
        with self.assertRaisesRegex(core.BoundaryError, 'MODE_INVALID'):
            session.set_mode('batch')
        self.load()
        self.ready()
        self.assertEqual(session.mode, 'auto')
        self.publish.assert_not_called()

    def test_individual_empty_is_restored_without_new_analysis(self):
        window, session = self.window, self.window.session
        self.load()
        self.ready()
        doc = session.doc
        self.mode('individual')
        self.wait(lambda: session.plan is not None)
        self.assertEqual(session.selected, [candidate['id'] for candidate in doc.candidates])
        QTest.mouseClick(window.none_button, Qt.MouseButton.LeftButton)
        self.wait(lambda: session.plan is not None and not session.selected)
        self.mode('auto')
        self.ready()
        self.assertTrue(session.selected)
        window.masking_on.setChecked(False)
        self.wait(lambda: window.copy_button.isEnabled())
        self.assertFalse(window.mode_combo.isEnabled())
        self.assertIn('분석 이력이 있습니다', window.status.text())
        window.masking_on.setChecked(True)
        self.assertEqual(window.mode_combo.currentData(), 'auto')
        self.mode('individual')
        self.wait(lambda: session.plan is not None)
        self.assertIs(session.doc, doc)
        self.assertEqual(session.selected, [])
        self.assertEqual(session.individual_selection, [])
        self.fresh.submit.assert_not_called()
        self.fresh.retry.assert_not_called()
        self.publish.assert_not_called()
        self.load()
        self.assertEqual(window.mode_combo.currentData(), 'individual')
        self.assertEqual(session.selected, [candidate['id'] for candidate in session.doc.candidates])

    def test_cancelled_auto_warning_requires_an_explicit_retry_and_does_not_copy(self):
        window, session = self.window, self.window.session
        with patch.object(window, 'confirm', side_effect=(False, True)) as confirm:
            self.load('ach002')
            self.wait(lambda: window.prepare_button.isEnabled() and confirm.call_count == 1)
            self.assertFalse(window.copy_button.isEnabled())
            self.assertIsNone(session.result)
            for _ in range(5):
                self.qt.processEvents()
            self.assertEqual(confirm.call_count, 1)
            QTest.mouseClick(window.prepare_button, Qt.MouseButton.LeftButton)
            self.ready()
            self.assertEqual(confirm.call_count, 2)
            self.publish.assert_not_called()
            window.copy_action()
            self.publish.assert_called_once()
            self.assertEqual(confirm.call_count, 2)

    def test_mode_change_in_confirmation_rejects_the_previous_result(self):
        window, session = self.window, self.window.session
        self.mode('individual')
        self.load('ach002')

        def switch_mode(*_):
            self.mode('auto')
            return True

        with patch.object(window, 'isActiveWindow', return_value=False), patch.object(window, 'confirm', side_effect=switch_mode):
            window.preview_action()
            self.wait(lambda: session.plan is not None)
        self.assertEqual(session.mode, 'auto')
        self.assertIsNone(session.result)
        self.assertFalse(window.copy_button.isEnabled())
        self.publish.assert_not_called()

    def test_late_preview_render_cannot_publish_after_mode_input_or_close(self):
        window, session = self.window, self.window.session
        self.mode('individual')
        for change in ('mode', 'input', 'close'):
            with self.subTest(change=change):
                self.mode('individual')
                self.load()
                self.ready()
                original = window.submit
                with patch.object(window, 'submit') as submit:

                    def hold_render(kind, tag, fn):
                        if kind != 'render':
                            original(kind, tag, fn)

                    submit.side_effect = hold_render
                    window.select_all(False)
                    self.wait(lambda: any(call.args[0] == 'render' for call in submit.call_args_list))
                    tag = next(call.args[1] for call in submit.call_args_list if call.args[0] == 'render')
                    rgb = core.render(session.doc, session.plan)
                    if change == 'mode':
                        self.mode('auto')
                    elif change == 'input':
                        window.open_key('ach001')
                    else:
                        window.close()
                    window.completed('render', tag, (True, rgb), None)
                    self.publish.assert_not_called()
                if change == 'input':
                    self.wait(lambda: session.doc is not None and session.doc.key == 'ach001')

    def test_off_png_and_capture_copy_validated_original_and_keep_mode(self):
        window, session = self.window, self.window.session
        self.mode('individual')
        window.masking_on.setChecked(False)
        window.open_image('synthetic-verified.png')
        submitted = self.fresh.submit.call_args
        self.assertEqual(submitted.args, ('synthetic-verified.png', session.generation))
        self.assertIs(submitted.kwargs['analyze'], False)
        proof = proof_for(fresh_document(self.q020, '1' * 32))
        self.fresh.has_snapshot = True
        self.event('fresh_input_ready', proof, submitted)
        self.event('fresh_idle', True, submitted)
        self.wait(window.copy_button.isEnabled)
        self.assertIsNone(session.doc)
        self.assertIn('마스킹 OFF', window.status.text())
        self.assertIn('분석을 실행하지 않았습니다', window.status.text())
        self.publish.assert_not_called()

        window.copy_action()
        np.testing.assert_array_equal(self.publish.call_args.args[0], proof.rgb())
        self.publish.reset_mock()

        payload = CapturedInput.from_rgb(self.q020.rgb, 'a' * 32, 'b' * 64, dict(roi=[0, 0, 980, 740]))
        window.capture_finished('confirmed', payload)
        submitted = self.fresh.submit_capture.call_args
        self.assertEqual(submitted.args, (payload, session.generation))
        self.assertIs(submitted.kwargs['analyze'], False)
        metadata = dict(thaw_metadata(payload.metadata), attempt_id=payload.attempt_id,
                        screen_generation=payload.screen_generation)
        captured = proof_for(fresh_document(self.q020, '2' * 32), 'capture', metadata)
        self.event('fresh_input_ready', captured, submitted)
        self.event('fresh_idle', True, submitted)
        self.wait(window.copy_button.isEnabled)
        self.assertEqual(window.mode_combo.currentData(), 'individual')
        self.assertFalse(window.mode_combo.isEnabled())
        self.assertEqual(window.input_info, captured.input_info())
        self.publish.assert_not_called()
        window.copy_action()
        np.testing.assert_array_equal(self.publish.call_args.args[0], captured.rgb())

    def test_auto_preview_retains_partial_detail_status(self):
        self.load('acf004')
        self.ready()
        session = self.window.session
        self.assertEqual(session.doc.analysis['statuses']['stages']['detail'], 'partial_failure')
        self.assertIn('상세좌표 처리 실패 있음', self.window.status.text())
        self.publish.assert_not_called()

    def test_off_during_analysis_then_on_rejects_late_old_ready(self):
        window, session = self.window, self.window.session
        window.open_image('synthetic-verified.png')
        submitted = self.fresh.submit.call_args
        original_generation = session.generation
        doc = fresh_document(self.q020, '1' * 32)
        proof = proof_for(doc)
        self.fresh.has_snapshot = True
        self.fresh.active = True
        self.event('fresh_input_ready', proof, submitted)
        window.masking_on.setChecked(False)
        self.assertFalse(window.copy_button.isEnabled())
        off = self.fresh.set_analysis_enabled.call_args
        self.assertFalse(off.args[0])
        window.masking_on.setChecked(True)
        on = self.fresh.set_analysis_enabled.call_args
        self.assertTrue(on.args[0])
        self.assertNotEqual(off.kwargs['intent'], on.kwargs['intent'])
        value = dict(document=doc, input_info=proof.input_info(), timing={})
        self.event('fresh_ready', value, submitted, generation=original_generation)
        self.assertIsNone(session.doc)
        self.assertFalse(window.copy_button.isEnabled())
        self.event('fresh_input_ready', proof, on)
        self.fresh.active = False
        self.event('fresh_ready', value, on)
        self.event('fresh_idle', True, on)
        self.ready()
        self.assertIs(session.doc, doc)
        self.publish.assert_not_called()

    def test_mode_change_while_analyzing_keeps_request_and_uses_latest_mode(self):
        window, session = self.window, self.window.session
        window.open_image('synthetic-verified.png')
        submitted = self.fresh.submit.call_args
        self.fresh.active = True
        self.fresh.has_snapshot = True
        doc = fresh_document(self.q020, '1' * 32)
        proof = proof_for(doc)
        self.event('fresh_input_ready', proof, submitted)
        self.mode('individual')
        self.fresh.submit.assert_called_once()
        self.fresh.retry.assert_not_called()
        self.fresh.set_analysis_enabled.assert_not_called()
        self.fresh.active = False
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), submitted)
        self.event('fresh_idle', True, submitted)
        self.wait(lambda: session.plan is not None)
        self.assertIs(session.doc, doc)
        self.assertEqual(session.mode, 'individual')
        self.ready()
        self.assertEqual(session.selected, [c['id'] for c in session.doc.candidates])
        self.publish.assert_not_called()

    def test_same_input_retry_resets_individual_approval_and_output(self):
        window, session = self.window, self.window.session
        self.mode('individual')
        window.open_image('synthetic-verified.png')
        submitted = self.fresh.submit.call_args
        doc = fresh_document(self.q020, '1' * 32)
        proof = proof_for(doc)
        value = dict(document=doc, input_info=proof.input_info(), timing={})
        self.fresh.has_snapshot = True
        self.event('fresh_input_ready', proof, submitted)
        self.event('fresh_ready', value, submitted)
        self.wait(lambda: session.plan is not None)
        window.none_button.click()
        self.ready()
        self.assertEqual(session.selected, [])
        window.copy_action()
        self.wait(lambda: self.publish.called)
        old_token, generation = session.result_token, session.generation
        self.publish.reset_mock()
        window.retry_button.click()
        retry = self.fresh.retry.call_args
        self.assertEqual(retry.args, (generation + 1,))
        self.assertIsNone(session.doc)
        self.assertIsNone(session.individual_selection)
        self.assertIsNone(session.result)
        self.assertFalse(window.copy_button.isEnabled())
        self.event('fresh_ready', value, submitted, generation=generation)
        self.assertIsNone(session.doc)
        self.event('fresh_input_ready', proof, retry)
        self.event('fresh_ready', value, retry)
        self.event('fresh_idle', True, retry)
        self.wait(lambda: session.plan is not None)
        self.assertEqual(session.selected, [candidate['id'] for candidate in doc.candidates])
        self.assertFalse(session.current(old_token))
        self.publish.assert_not_called()

    def test_analysis_failure_requires_explicit_off_and_invalid_input_is_blocked(self):
        window, session = self.window, self.window.session
        window.open_image('synthetic-verified.png')
        submitted = self.fresh.submit.call_args
        doc = fresh_document(self.q020, '1' * 32)
        proof = proof_for(doc)
        self.fresh.has_snapshot = True
        self.event('fresh_input_ready', proof, submitted)
        self.event('fresh_error', 'ner_model_inference_failed', submitted)
        self.event('fresh_idle', True, submitted)
        self.assertTrue(window.masking_on.isChecked())
        self.assertFalse(window.copy_button.isEnabled())
        self.assertIn('ner_model_inference_failed', window.status.text())
        window.masking_on.setChecked(False)
        off = self.fresh.set_analysis_enabled.call_args
        self.event('fresh_input_ready', proof, off)
        self.event('fresh_idle', True, off)
        self.wait(window.copy_button.isEnabled)
        window.copy_action()
        self.publish.assert_called_once()
        np.testing.assert_array_equal(self.publish.call_args.args[0], proof.rgb())
        self.publish.reset_mock()
        self.fresh.has_snapshot = False
        window.open_image('synthetic-invalid.png')
        submitted = self.fresh.submit.call_args
        self.event('fresh_error', 'invalid_png', submitted)
        self.event('fresh_idle', False, submitted)
        self.assertFalse(window.copy_button.isEnabled())
        self.assertIsNone(session.input)
        window.copy_action()
        self.publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
