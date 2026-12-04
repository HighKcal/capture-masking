"""Authoritative GUI-FLOW02 states, real final pixels, and injected external I/O."""
import sys
sys.dont_write_bytecode = True

import unittest
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QTextEdit

import app
import core
from capture_input import CapturedInput
from test_core import fixture
from test_gui07_modes import choose_mode, fresh_document, proof_for
import test_individual_preview as preview_helpers


class FlowStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.qt = QApplication.instance() or QApplication([])
        cls.docs = {key: core.load_document(key) for key in ('q020', 'ach001', 'ach002', 'ach003', 'ach010')}

    setUp = preview_helpers.PreviewAndNoticeTests.setUp
    close = preview_helpers.PreviewAndNoticeTests.close
    wait = preview_helpers.PreviewAndNoticeTests.wait
    ready = preview_helpers.PreviewAndNoticeTests.ready
    individual = preview_helpers.PreviewAndNoticeTests.individual
    capture = preview_helpers.PreviewAndNoticeTests.capture
    event = preview_helpers.PreviewAndNoticeTests.event

    def test_row_and_checkbox_clicks_restore_visible_check_and_selected_pixels(self):
        self.individual('q020')
        self.ready()
        tree, session = self.w.tree, self.w.session
        item = tree.topLevelItem(1)
        cid = item.data(0, Qt.ItemDataRole.UserRole)
        rect = tree.visualItemRect(item)
        outer = rect.adjusted(2, 2, -3, -4)
        box = QRect(outer.left()+12, outer.center().y()-10, 20, 20)
        viewport = tree.viewport()
        initial_mark = viewport.grab(box).toImage()
        masked = session.result.copy()
        for point, checked in ((box.center(), False), (rect.center(), True),
                               (rect.center(), False), (box.center(), True)):
            QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=point)
            self.assertFalse(self.w.copy_button.isEnabled())
            self.assertIsNone(session.result)
            self.ready()
            self.assertEqual(item.checkState(0) == Qt.CheckState.Checked, checked)
            self.assertEqual(cid in session.selected, checked)
            self.assertEqual(viewport.grab(box).toImage() == initial_mark, checked)
            self.assertEqual(len(session.selected), 2 if checked else 1)
            self.assertEqual(np.array_equal(session.result, masked), checked)
        self.publish.assert_not_called()

    def test_file_progress_failure_retry_and_new_source_use_only_current_basename(self):
        self.w.open_image('C:/private-folder/synthetic-current.png')
        call = self.fresh.submit.call_args
        self.assertEqual(self.w.flow.state.page, 'progress')
        self.assertEqual(self.w.flow.state.title, '파일 분석 중')
        self.assertIn('synthetic-current.png', self.w.flow.state.metadata)
        self.assertNotIn('private-folder', self.w.flow.state.metadata)
        self.event('fresh_stage', 'ocr', call)
        self.assertIn('글자', self.w.flow.state.description)
        # Diagnostic wording cannot manufacture ready/copy success.
        self.w.status.setText('복사 완료 · 후보 0개')
        self.w.refresh_enabled()
        self.assertEqual(self.w.flow.state.page, 'progress')
        self.event('fresh_error', 'synthetic_failure', call)
        self.assertEqual((self.w.flow.state.page, self.w.flow.state.tone), ('recovery', 'error'))
        self.assertIn('synthetic-current.png', self.w.flow.state.metadata)
        self.w.retry_analysis()
        self.assertEqual(self.w.input_basename, 'synthetic-current.png')
        self.assertIn('synthetic-current.png', self.w.flow.state.metadata)
        self.w.open_key('q020')
        self.ready()
        self.assertIsNone(self.w.input_basename)
        self.assertNotIn('synthetic-current.png', self.w.flow.state.metadata)
        self.assertIn('합성 저장본', self.w.flow.state.metadata)

    def test_individual_check_updates_keep_result_page_and_expose_actual_accessible_rows(self):
        original_submit, held = self.w.submit, []

        def submit(kind, tag, fn):
            if kind == 'render':
                held.append((tag, fn()))
            else:
                original_submit(kind, tag, fn)

        with patch.object(self.w, 'submit', side_effect=submit):
            self.individual('ach003')
            self.wait(lambda: bool(held))
            state = self.w.flow.state
            self.assertEqual((state.page, state.tone, state.individual), ('result', 'working', True))
            self.assertEqual(state.title, '가림 검토')
            self.assertEqual(state.heading, '가릴 항목')
            self.assertEqual(state.description, '후보 2개 · 2개 선택')
            self.assertEqual(self.w.copy_button.text(), '이미지 준비 중')
            self.assertFalse(self.w.copy_button.isEnabled())
            row = self.w.tree.topLevelItem(0)
            raw = self.w.session.doc.candidates[0]['segments'][0]['text']
            self.assertIn(raw, row.toolTip(0))
            self.assertIn('이메일', row.data(0, Qt.ItemDataRole.AccessibleTextRole))
            self.assertIn('위치 상태:', row.data(0, Qt.ItemDataRole.AccessibleTextRole))
            tag, rgb = held[0]
            self.w.completed('render', tag, (True, rgb), None)
            self.ready()
            self.w.select_all(False)
            self.assertEqual(self.w.flow.state.page, 'result')
            self.assertEqual(self.w.flow.state.tone, 'working')
            self.assertEqual(self.w.copy_button.text(), '이미지 준비 중')
            self.publish.assert_not_called()

    def test_auto_summary_counts_and_verified_copied_state_come_from_actual_candidates(self):
        self.w.open_key('q020')
        self.ready()
        state = self.w.flow.state
        self.assertIn('전화번호 1개', state.detail_text)
        self.assertIn('계정 1개', state.detail_text)
        self.assertIn('아직 복사 안 됨', state.footer_title)
        self.w.copy_action()
        self.assertEqual(self.w.flow.state.footer_title, '가린 이미지 복사됨')
        self.assertEqual(self.w.flow.state.tone, 'success')
        self.publish.assert_called_once()

    def test_ready_mask_counts_follow_actual_all_partial_and_none_not_pending_selection(self):
        self.individual('ach003')
        self.ready()
        self.assertEqual(self.w.flow.state.footer_title, '2개 가림 · 아직 복사 안 됨')
        self.w.tree.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
        self.assertIn('복사 잠김', self.w.flow.state.footer_title)
        self.assertEqual(self.w.copy_button.text(), '이미지 준비 중')
        self.ready()
        self.assertEqual(self.w.flow.state.footer_title, '1개 가림 · 아직 복사 안 됨')
        self.w.select_all(False)
        self.ready()
        self.assertEqual(self.w.flow.state.footer_title, '가림 없음 · 아직 복사 안 됨')
        self.publish.assert_not_called()

    def test_every_adopted_input_and_retry_clear_previous_temporary_statusbar_message(self):
        self.w.statusBar().showMessage('캡처 취소 · 현재 작업 유지', 7000)
        self.w.open_key('q020')
        self.assertEqual(self.w.statusBar().currentMessage(), '')
        self.ready()
        self.w.statusBar().showMessage('이전 안내', 7000)
        self.w.open_image('current.png')
        self.assertEqual(self.w.statusBar().currentMessage(), '')
        self.w.statusBar().showMessage('이전 안내', 7000)
        self.w.retry_analysis()
        self.assertEqual(self.w.statusBar().currentMessage(), '')
        self.w.statusBar().showMessage('이전 안내', 7000)
        self.w.start_capture()
        payload = CapturedInput.from_rgb(self.docs['q020'].rgb, 'c' * 32, 'b' * 64, {})
        self.w.capture.finish('confirmed', payload)
        self.assertEqual(self.w.statusBar().currentMessage(), '')
        self.assertIsNone(self.w.input_basename)

    def test_cancel_drain_complete_retry_and_stale_failure_have_current_flow_states(self):
        self.w.open_image('cancel-current.png')
        old_call = self.fresh.submit.call_args
        self.fresh.active = True
        self.w.cancel_analysis()
        self.assertEqual(self.w.flow.state.page, 'progress')
        self.assertIn('취소', self.w.flow.state.title)
        self.fresh.active = False
        self.event('fresh_cancelled', True, self.fresh.cancel.call_args)
        self.assertEqual(self.w.flow.state.page, 'recovery')
        self.assertIn('취소', self.w.flow.state.title)
        self.assertTrue(self.w.retry_button.isEnabled())
        self.w.retry_analysis()
        self.assertEqual(self.w.flow.state.page, 'progress')
        self.event('fresh_error', 'stale_failure', old_call)
        self.assertEqual(self.w.flow.state.page, 'progress')
        self.assertIn('cancel-current.png', self.w.flow.state.metadata)
        self.publish.assert_not_called()

    def test_off_normal_zero_and_individual_empty_are_distinct(self):
        self.capture('ach001')
        self.ready()
        self.assertEqual(self.w.flow.state.title, '이번 캡처 원본')
        self.assertEqual(self.w.flow.state.detail_title, '후보 0개')
        self.assertEqual(self.w.flow.state.footer_title, '후보 0개 · 이번 캡처 원본 복사됨')
        self.w.masking_on.setChecked(False)
        self.ready()
        self.assertEqual(self.w.flow.state.title, '원본 미리보기')
        self.assertEqual(self.w.flow.state.mode, '마스킹 OFF · 원본')
        self.assertNotIn('후보 0개', self.w.flow.state.detail_title)
        self.w.masking_on.setChecked(True)
        choose_mode(self.w, 'individual')
        self.w.open_key('q020')
        self.ready()
        self.w.select_all(False)
        self.ready()
        self.assertEqual(self.w.flow.state.title, '가림 검토')
        self.assertEqual(self.w.flow.state.description, '후보 2개 · 0개 선택')
        self.assertEqual(self.w.flow.state.detail_title, '가림 없음')
        self.w.copy_action()
        self.assertEqual(self.w.flow.state.footer_title, '원본 복사됨 · 가림 없음')

    def test_unresolved_review_then_warning_then_partial_preview_and_manual_copy(self):
        self.w.fallback.setChecked(False)
        self.individual('ach002')
        self.wait(lambda: self.w.auto_prepare_token is None)
        p = self.w.session.plan
        self.assertTrue(p.unresolved)
        self.assertEqual(self.w.flow.state.title, '가림 결과 검토 필요')
        self.assertEqual(self.w.prepare_button.text(), '가리지 못한 구간 확인')
        for row in p.unresolved:
            self.assertIn(row['segment']['text'], self.w.flow.state.detail_text)
        self.confirm.assert_not_called()
        self.w.prepare_button.click()
        self.assertEqual(self.w.flow.state.title, '가리지 못한 구간')
        self.assertEqual(self.w.prepare_button.text(), '확인 후 미리보기')
        self.assertEqual(self.w.unresolved_review_token, p.token)
        self.confirm.assert_not_called()
        self.w.prepare_button.click()
        self.ready()
        self.confirm.assert_called_once()
        self.assertEqual(self.w.flow.state.title, '불완전한 가림 결과')
        self.assertIn('가리지 못한 글자', self.w.flow.state.footer_text)
        self.assertNotIn('가렸어요', self.w.flow.state.heading)
        self.publish.assert_not_called()
        self.w.copy_action()
        self.assertEqual(self.w.flow.state.footer_title, '불완전한 가림 결과 복사됨')
        self.assertIn('가리지 못한 글자', self.w.flow.state.footer_text)
        self.assertEqual(self.w.flow.state.tone, 'warning')
        self.publish.assert_called_once()

    def test_unresolved_review_token_is_invalidated_by_selection_or_input_change(self):
        self.w.fallback.setChecked(False)
        self.individual('ach002')
        self.wait(lambda: self.w.auto_prepare_token is None)
        self.w.prepare_button.click()
        token = self.w.unresolved_review_token
        self.w.select_all(False)
        self.ready()
        self.assertIsNone(self.w.unresolved_review_token)
        self.w.select_all(True)
        self.wait(lambda: self.w.session.plan is not None and self.w.auto_prepare_token is None)
        self.assertNotEqual(self.w.session.plan.token, token)
        self.assertEqual(self.w.prepare_button.text(), '가리지 못한 구간 확인')
        self.w.prepare_button.click()
        self.w.open_key('q020')
        self.ready()
        self.assertIsNone(self.w.unresolved_review_token)
        self.confirm.assert_not_called()
        self.publish.assert_not_called()

    def test_approved_broad_foreground_capture_keeps_automatic_copy_and_warning_fact(self):
        self.capture('ach002')
        self.ready()
        self.confirm.assert_called_once()
        self.assertEqual(self.w.flow.state.detail_title, '넓은 대체 영역 승인됨')
        self.assertIn('주변 글자', self.w.flow.state.detail_text)
        self.assertEqual(self.w.flow.state.tone, 'warning')
        self.assertEqual(self.w.flow.state.footer_title, '가린 이미지 복사됨')
        self.publish.assert_called_once()

    def test_superseded_postwrite_failure_and_receipt_change_have_distinct_copy_states(self):
        self.active = False
        self.publish.side_effect = app.ClipboardError('superseded')
        self.capture()
        self.ready()
        self.assertEqual(self.w.flow.state.title, '자동 복사 중지')
        self.assertEqual(self.w.flow.state.detail_title, '다른 복사물 보존')
        self.assertIn('중지', self.w.flow.state.footer_title)
        self.publish.side_effect = None
        self.w.copy_action()
        self.assertEqual(self.w.flow.state.footer_title, '가린 이미지 복사됨')
        self.verify.side_effect = app.ClipboardError('changed')
        self.w.check_clipboard()
        self.assertIn('확인이 해제', self.w.flow.state.footer_title)
        self.verify.side_effect = None
        self.publish.side_effect = app.ClipboardError('busy')
        self.w.copy_action()
        self.assertIn('확인하지 못', self.w.flow.state.footer_title)
        self.assertNotEqual(self.w.flow.state.title, '자동 복사 중지')

    def test_integrity_block_disables_retry_but_cancel_and_presentation_failure_can_retry(self):
        self.w.open_image('synthetic.png')
        self.w.reject_local_result('OUTPUT_PIXELS_INVALID')
        self.assertEqual(self.w.flow.state.page, 'recovery')
        self.assertFalse(self.w.retry_button.isEnabled())
        generation = self.w.session.generation
        self.w.retry_analysis()
        self.assertEqual(self.w.session.generation, generation)
        self.fresh.retry.assert_not_called()
        self.w.open_image('second.png')
        self.w.reject_presentation(core.type_labels.LabelError('LABEL_SETTINGS_INVALID'))
        self.assertTrue(self.w.retry_button.isEnabled())
        self.w.retry_analysis()
        self.fresh.retry.assert_called_once()

    def test_actual_zoom_signal_smooth_base_and_deferred_initial_fit(self):
        self.individual()
        self.ready()
        self.wait(lambda: self.w.result_view not in self.w.initial_fit_pending)
        view = self.w.result_view
        self.assertEqual(view.scene().items()[0].transformationMode(), Qt.TransformationMode.SmoothTransformation)
        drawn = view.mapFromScene(view.sceneRect()).boundingRect()
        self.assertLessEqual(drawn.width(), view.viewport().width())
        self.assertLessEqual(drawn.height(), view.viewport().height())
        emitted = Mock()
        view.scale_changed.connect(emitted)
        view.zoom(1.5)
        self.assertEqual(emitted.call_args.args, (view.transform().m11(),))
        self.w.actual_size()
        self.assertEqual(emitted.call_args.args, (1.0,))

    def test_small_input_initial_view_caps_at_100_percent_and_manual_fit_remains_available(self):
        def small(doc):
            doc.rgb = np.full((24, 32, 3), 245, np.uint8)
            doc.rgb.setflags(write=False)
            doc.analysis['identity'].update(width=32, height=24, rgb_sha256=core.rgb_hash(doc.rgb))

        doc = fixture(self.docs['ach001'], small)
        with patch('app.core.load_document', return_value=doc):
            self.w.open_key('ach001')
            self.ready()
            self.wait(lambda: self.w.result_view not in self.w.initial_fit_pending)
        self.assertEqual(self.w.result_view.transform().m11(), 1.0)
        self.w.result_view.fit()
        self.assertGreater(self.w.result_view.transform().m11(), 1)

    def test_long_warning_text_scrolls_in_order_with_always_visible_default_cancel_and_actions(self):
        sizes = []
        for count, outcome in ((40, 'ok'), (200, 'escape'), (200, 'close'), (200, 'enter')):
            text = '\n'.join(f'{i:03d} · ' + '가' * 244 for i in range(count))
            errors = []

            def inspect_and_finish():
                dialog = QApplication.activeModalWidget()
                try:
                    self.assertIsInstance(dialog, QDialog)
                    body = dialog.findChild(QTextEdit, 'warningDetails')
                    actions = dialog.findChild(QDialogButtonBox, 'warningActions')
                    self.assertEqual(body.toPlainText(), text)
                    sizes.append((dialog.width(), dialog.height()))
                    self.assertTrue(dialog.screen().availableGeometry().contains(dialog.frameGeometry()))
                    self.assertTrue(actions.button(QDialogButtonBox.StandardButton.Cancel).isDefault())
                    for button in actions.buttons():
                        self.assertTrue(button.isVisible())
                        self.assertTrue(dialog.rect().contains(QRect(button.mapTo(dialog, QPoint()), button.size())))
                    body.setFocus()
                    # Read-only QTextEdit supports page scrolling without
                    # moving its text cursor. Ctrl+End is not promised here.
                    for _ in range(1000):
                        before = body.verticalScrollBar().value()
                        QTest.keyClick(body, Qt.Key.Key_PageDown)
                        if body.verticalScrollBar().value() == before:
                            break
                    self.assertEqual(body.verticalScrollBar().value(), body.verticalScrollBar().maximum())
                    last = body.cursorForPosition(QPoint(8, body.viewport().height() - 8))
                    self.assertEqual(last.block().text(), text.splitlines()[-1])
                    if outcome == 'ok':
                        actions.button(QDialogButtonBox.StandardButton.Ok).click()
                    elif outcome == 'escape':
                        QTest.keyClick(dialog, Qt.Key.Key_Escape)
                    elif outcome == 'enter':
                        QTest.keyClick(dialog, Qt.Key.Key_Return)
                        self.assertFalse(dialog.isVisible())
                    else:
                        dialog.close()
                except BaseException as ex:
                    errors.append(ex)
                finally:
                    if dialog is not None and dialog.isVisible():
                        dialog.reject()

            # Let the dialog's own first-turn geometry clamp run before reading
            # native offscreen frame/button coordinates.
            QTimer.singleShot(0, lambda: QTimer.singleShot(0, inspect_and_finish))
            accepted = app.Window.confirm(self.w, '긴 구간 검토', text)
            if errors:
                raise errors[0]
            self.assertEqual(accepted, outcome == 'ok')
        self.assertEqual(len(set(sizes)), 1)
        self.assertLessEqual(sizes[0][1], 520)
        self.publish.assert_not_called()

    def test_long_filename_stays_within_metadata_and_fact_preserves_full_tooltip_and_controls(self):
        basename = 'a' * 240 + '.png'
        screen = Mock(availableGeometry=Mock(return_value=QRect(0, 0, 1920, 1040)))
        with patch.object(self.w, 'screen', return_value=screen):
            self.w.open_image('C:/private-folder/' + basename)
        self.qt.processEvents()
        fact = self.w.flow.facts[0]
        self.assertIn(basename, fact.toolTip())
        self.assertNotIn('private-folder', fact.toolTip())
        self.assertLessEqual(fact.mapTo(self.w.root, QPoint()).x() + fact.width(), self.w.root.width())
        self.assertLessEqual(fact.fontMetrics().horizontalAdvance(fact.text()), fact.contentsRect().width() + 1)
        call = self.fresh.submit.call_args
        source = fixture(self.docs['q020'], lambda d: d.blobs.update(detail_geometry=d.blobs['detail']))
        doc = fresh_document(source, 'd' * 32)
        proof = proof_for(doc)
        self.fresh.active = True
        self.event('fresh_input_ready', proof, call)
        self.event('fresh_ready', dict(document=doc, input_info=proof.input_info(), timing={}), call)
        self.wait(lambda: self.w.session.plan is not None)
        self.fresh.active = False
        self.event('fresh_idle', True, call)
        self.ready()
        for mode in ('individual', 'auto', 'individual'):
            choose_mode(self.w, mode)
            self.ready()
            if mode == 'individual':
                self.w.select_all(False)
                self.ready()
            self.qt.processEvents()
            metadata = self.w.flow.metadata
            self.assertIn(basename, metadata.toolTip())
            self.assertNotIn('private-folder', metadata.toolTip())
            self.assertLessEqual(metadata.mapTo(self.w.root, QPoint()).x() + metadata.width(), self.w.root.width())
            self.assertLessEqual(metadata.fontMetrics().horizontalAdvance(metadata.text()), metadata.contentsRect().width() + 1)
            for button in (self.w.capture_button, self.w.file_button):
                self.assertTrue(button.isVisible())
                self.assertTrue(button.isEnabled())
        self.publish.assert_not_called()

    def test_real_scroll_confirmation_cannot_approve_a_token_invalidated_during_modal_events(self):
        self.individual('ach002')
        self.wait(lambda: self.w.auto_prepare_token is None)
        old_plan = self.w.session.plan
        errors = []

        def change_settings_then_accept_old_dialog():
            dialog = QApplication.activeModalWidget()
            try:
                self.assertEqual(dialog.objectName(), 'warningConfirmation')
                self.w.masking_on.setChecked(False)
                dialog.findChild(QDialogButtonBox, 'warningActions').button(QDialogButtonBox.StandardButton.Ok).click()
            except BaseException as ex:
                errors.append(ex)
                if dialog is not None:
                    dialog.reject()

        QTimer.singleShot(0, change_settings_then_accept_old_dialog)
        with patch.object(self.w, 'confirm', side_effect=lambda title, text: app.Window.confirm(self.w, title, text)) as real_confirm:
            self.w.preview_action()
            real_confirm.assert_called_once()
        if errors:
            raise errors[0]
        self.ready()
        self.assertFalse(self.w.session.enabled)
        self.assertIsNone(self.w.session.fallback_confirmed)
        self.assertFalse(self.w.session.current(old_plan.token))
        self.publish.assert_not_called()

    def test_all_foreground_unresolved_sources_require_both_explicit_review_steps(self):
        self.w.fallback.setChecked(False)
        file_doc = fresh_document(fixture(self.docs['ach002'],
                    lambda d: d.blobs.update(detail_geometry=d.blobs['detail'])), 'e' * 32)
        proof = proof_for(file_doc)
        for source in ('saved', 'file', 'retry'):
            with self.subTest(source=source):
                before = self.confirm.call_count
                if source == 'saved':
                    self.w.open_key('ach002')
                    self.wait(lambda: self.w.session.plan is not None)
                else:
                    if source == 'file':
                        self.w.open_image('current-unresolved.png')
                        call = self.fresh.submit.call_args
                    else:
                        self.w.retry_analysis()
                        call = self.fresh.retry.call_args
                    self.fresh.active = True
                    self.event('fresh_input_ready', proof, call)
                    self.event('fresh_ready', dict(document=file_doc, input_info=proof.input_info(), timing={}), call)
                    self.wait(lambda: self.w.session.plan is not None)
                    self.fresh.active = False
                    self.event('fresh_idle', True, call)
                self.wait(lambda: self.w.auto_prepare_token is None)
                self.assertTrue(self.w.session.plan.unresolved)
                self.assertIsNone(self.w.session.result)
                self.assertEqual(self.confirm.call_count, before)
                self.assertEqual(self.w.prepare_button.text(), '가리지 못한 구간 확인')
                self.w.prepare_button.click()
                self.assertEqual(self.w.flow.state.title, '가리지 못한 구간')
                self.assertEqual(self.w.prepare_button.text(), '확인 후 미리보기')
                self.assertEqual(self.confirm.call_count, before)
                self.w.prepare_button.click()
                self.ready()
                self.assertEqual(self.confirm.call_count, before + 1)
                self.assertEqual(self.w.flow.state.title, '불완전한 가림 결과')
                self.publish.assert_not_called()

    def test_known_png_rejection_explains_cause_without_overriding_integrity_or_cleanup_errors(self):
        self.w.open_image('palette.png')
        self.fresh.has_snapshot = False
        self.event('fresh_error', 'unsupported_format', self.fresh.submit.call_args)
        self.assertEqual(self.w.flow.state.description, app.PNG_INPUT_ERRORS['unsupported_format'])
        self.assertIn('palette.png', self.w.flow.state.metadata)
        self.assertFalse(self.w.retry_button.isEnabled())
        self.w.open_image('bad-pixels.png')
        self.w.reject_local_result('INPUT_PROOF_INVALID')
        self.assertEqual(self.w.flow.state.description, '현재 입력의 표시나 검증을 마치지 못해 복사를 잠갔어요.')
        self.fresh.cleanup_error = 'synthetic_cleanup_failure'
        self.w.refresh_enabled()
        self.assertEqual(self.w.flow.state.title, '작업 정리를 확인하지 못했어요')
        self.assertIn('종료', self.w.flow.state.detail_text)
        self.fresh.cleanup_error = None
        self.publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
