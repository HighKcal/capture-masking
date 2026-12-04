"""Window/Session state contracts with an explicit controller boundary double.

Uses actual Qt widgets and public input/setting/completion actions. It does not
start OCR/NER, acquire screen pixels or read/write clipboard images. A synthetic
Document envelope reuses only saved synthetic candidates/RGB, not a verified
worker receipt. Run each app-root in a separate bundled-Python process.
"""
import argparse
import copy
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import threading
import time
import traceback


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--runtime-root', type=Path, required=True)
    parser.add_argument('--observed-result', type=Path, required=True)
    parser.add_argument('--observed-image', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--compare', type=Path, action='append', default=[])
    args = parser.parse_args()
    root, runtime = args.app_root.resolve(strict=True), args.runtime_root.resolve(strict=True)
    assert Path(sys.executable).resolve() == runtime / 'runtime/gui/python.exe'
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    os.environ['LOCALAPPDATA'] = str(work / 'local-appdata')
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    sys.path.insert(0, str(root / 'experiments/gui-selection-v0'))
    import app
    import core
    import numpy as np
    import PySide6
    from PIL import Image
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QAction
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialogButtonBox
    assert Path(app.__file__).resolve() == root / 'experiments/gui-selection-v0/app.py'
    assert Path(core.__file__).resolve() == root / 'experiments/gui-selection-v0/core.py'
    files = lambda: {p.relative_to(root).as_posix(): sha(p.read_bytes())
                     for p in sorted((root / 'experiments').rglob('*'))
                     if p.is_file() and '__pycache__' not in p.parts}
    report = dict(schema='round3-state-contracts-v1', status='running', command=sys.argv,
                  app_root=str(root), runtime_root=str(runtime), python=sys.executable,
                  python_version=sys.version, os=platform.platform(), pyside=PySide6.__version__,
                  harness_sha256=sha(Path(__file__).read_bytes()), source_before=files(),
                  observed_result_sha256=sha(args.observed_result.read_bytes()),
                  input_sha256=sha(args.observed_image.read_bytes()), cases=[])
    observed = json.loads(args.observed_result.read_text(encoding='utf-8'))
    rgb = np.asarray(Image.open(args.observed_image).convert('RGB')).copy()
    rgb.setflags(write=False)
    candidates = copy.deepcopy(observed['analysis']['candidates'])
    identity = dict(image_id='synthetic-state-contract', width=rgb.shape[1], height=rgb.shape[0],
                    rgb_sha256=core.rgb_hash(rgb), file_sha256=report['input_sha256'])
    analysis = dict(identity=identity, analysis_id='synthetic-state-contract',
                    analysis_digest='a' * 64, candidate_version=core.api.digest(candidates),
                    statuses=copy.deepcopy(observed['analysis']['statuses']))
    blobs = dict(refined=dict(candidates=candidates), detail=dict(units=[]))
    doc = core.Document(identity['image_id'], analysis, blobs, rgb, '')
    doc.binding = doc.fingerprint()
    doc.validate()
    report['fixture_binding'] = doc.binding
    report['fixture_level'] = 'synthetic Document envelope with saved candidates/RGB; no worker receipt adoption'

    class BoundaryFault(Exception):
        pass

    class Controller:
        """Only the controller-facing protocol, not Window/Session internals."""
        def __init__(self, notify, **kwargs):
            self.notify = notify
            self.active = self.blocked = False
            self.has_snapshot = True
            self.cleanup_error = None
            self.finished = threading.Event()
            self.accepted, self.raise_at, self.calls = True, None, []
            self.observe = lambda: None

        def call(self, action, **values):
            self.calls.append(dict(action=action, values=values, state=self.observe()))
            if action == self.raise_at:
                raise BoundaryFault(action)
            return self.accepted

        def set_analysis_enabled(self, enabled, generation, *, intent, reuse_analysis):
            return self.call('toggle', enabled=enabled, generation=generation,
                             intent=intent, reuse_analysis=reuse_analysis)

        def retry(self, generation, *, intent):
            return self.call('retry', generation=generation, intent=intent)

        def cancel(self, *, intent):
            return self.call('cancel', intent=intent)

        def can_copy_original(self, proof, generation, intent):
            return not self.active and self.has_snapshot and not self.blocked and not self.cleanup_error

        def shutdown(self):
            self.active = False
            self.finished.set()

    app.FreshController = Controller
    def forbidden_publish(*args, **kwargs):
        raise AssertionError('Clipboard publication outside this test scope')
    app.publish_rgb = forbidden_publish
    qt = QApplication([])
    assert qt.platformName() == 'windows'
    windows = []

    def snapshot(w):
        s = w.session
        return dict(generation=s.generation, revision=s.revision, enabled=s.enabled, mode=s.mode,
                    has_input=s.input is not None, input_hash=None if s.input is None else s.input.rgb_sha256,
                    has_document=s.doc is not None, selected=list(s.selected),
                    individual=None if s.individual_selection is None else list(s.individual_selection),
                    analysis_state=s.analysis_state, input_blocked=s.input_blocked,
                    has_plan=s.plan is not None, has_result=s.result is not None,
                    has_output_token=s.output_token() is not None, copy_enabled=w.copy_button.isEnabled(),
                    cancel_waiting=w.cancel_waiting, last_error=w.last_error)

    def stop_plan(w):
        w.plan_timer.stop()
        w.plan_request = None

    def prepared(*, input_blocked=False):
        w = app.Window()
        windows.append(w)
        w.clipboard_timer.stop()
        w.show_review()
        s = w.session
        # Generation zero is the controller's global-cleanup sentinel. Start at
        # two so a previous-generation fixture remains an ordinary input event.
        s.begin_input()
        s.begin_input()
        w.load_pending = s.generation
        w.completed('load', s.generation, (True, doc), None)
        stop_plan(w)
        assert s.doc is doc
        s.set_mode('individual')
        s.select([])
        w.mode_combo.blockSignals(True)
        w.mode_combo.setCurrentIndex(w.mode_combo.findData('individual'))
        w.mode_combo.blockSignals(False)
        plan = core.build_plan(doc, s.selected, s.generation, s.revision)
        assert s.accept_plan(plan)
        s.bind_presentation()
        pixels = core.render(doc, plan)
        s.accept_result(s.output_token(), pixels)
        w.fresh_image = True
        w.input_kind = 'file'
        w.input_info = s.input.input_info()
        w.fresh.observe = lambda: snapshot(w)
        if input_blocked:
            w.reject_local_result('synthetic_prior_failure')
        else:
            w.refresh_enabled()
            assert w.copy_button.isEnabled()
        return w

    def record(name, w, **extra):
        stop_plan(w)
        report['cases'].append(dict(name=name, state=snapshot(w), displayed=asdict(w.flow_state()),
                                    controller_calls=copy.deepcopy(w.fresh.calls), **extra))

    def event(w, kind, value):
        w.completed(kind, w.session.generation, dict(intent=w.intent, value=value), None)

    def old_output_rejected(s, plan, token, pixels):
        assert not s.accept_plan(plan)
        try:
            s.accept_result(token, pixels)
        except core.BoundaryError as exc:
            assert exc.code == 'STALE_RENDER'
        else:
            raise AssertionError('Old output was accepted')

    def raise_call(w, action):
        try:
            action()
        except BoundaryFault as exc:
            return str(exc)
        raise AssertionError('Expected explicit controller fault')

    try:
        for has_snapshot, blocked in [(True, False), (False, False), (True, True)]:
            w = prepared(input_blocked=blocked)
            s, proof = w.session, w.session.input
            revision = s.revision
            w.fresh.has_snapshot = has_snapshot
            event(w, 'fresh_error', 'ocr_failed')
            assert s.input is proof and s.doc is None and s.individual_selection == []
            assert s.analysis_state == 'failed' and s.revision == revision + 1
            assert s.input_blocked == (blocked or not has_snapshot)
            assert s.result is None and not w.copy_button.isEnabled()
            record(f'failure retains input and empty selection memory snapshot={has_snapshot} blocked={blocked}', w)

        for accepted in [True, False]:
            w = prepared()
            s, proof = w.session, w.session.input
            old = (s.plan, s.output_token(), s.result)
            revision = s.revision
            w.fresh.active = True
            w.fresh.accepted = accepted
            w.cancel_analysis()
            assert s.input is proof and s.doc is None and s.individual_selection is None
            assert s.analysis_state == 'cancelled' and s.revision == revision + 1
            assert s.input_blocked == (not accepted)
            old_output_rejected(s, *old)
            record('cancel forgets individual memory accepted=' + str(accepted), w)

        w = prepared()
        revision = w.session.revision
        event(w, 'fresh_cancelled', None)
        assert w.session.doc is doc and w.session.analysis_state == 'complete'
        assert w.session.individual_selection == [] and w.session.revision == revision
        record('late cancellation acknowledgement keeps completed analysis', w)

        for reusable, accepted in [(True, True), (False, True), (False, False)]:
            w = prepared()
            s, proof = w.session, w.session.input
            if not reusable:
                event(w, 'fresh_error', 'ocr_failed')
            w.masking_on.click()
            stop_plan(w)
            assert not s.enabled
            revision = s.revision
            w.fresh.calls.clear()
            w.fresh.accepted = accepted
            w.masking_on.click()
            assert s.enabled and s.revision == revision + 1 and s.input is proof
            assert (s.doc is not None) == reusable
            assert s.individual_selection == ([] if reusable else None)
            assert s.analysis_state == ('failed' if not accepted else 'complete' if reusable else 'running')
            assert s.input_blocked == (not accepted)
            assert not w.copy_button.isEnabled() and s.result is None
            assert w.fresh.calls[0]['state']['revision'] == s.revision
            record(f'ON transition invalidates once reuse={reusable} accepted={accepted}', w)

        w = prepared()
        event(w, 'fresh_error', 'ocr_failed')
        w.masking_on.click()
        w.fresh.calls.clear()
        w.fresh.raise_at = 'toggle'
        revision = w.session.revision
        fault = raise_call(w, lambda: w.masking_changed(True))
        assert w.session.revision == revision + 1 and w.session.enabled
        assert w.session.doc is None and w.session.individual_selection is None
        assert w.session.analysis_state == 'failed' and not w.session.input_blocked
        assert w.session.result is None
        record('ON controller exception retains pre-request partial state', w, injected_exception=fault)

        for raises in [False, True]:
            w = prepared()
            s, proof = w.session, w.session.input
            generation = s.generation
            w.fresh.accepted = False
            w.fresh.raise_at = 'retry' if raises else None
            fault = raise_call(w, w.retry_analysis) if raises else None
            if not raises:
                w.retry_analysis()
            assert s.input is proof and s.generation == generation + 1 and s.revision == 0
            assert s.doc is None and s.individual_selection is None and s.result is None
            assert s.analysis_state == ('running' if raises else 'failed')
            assert s.input_blocked == (not raises)
            record('retry request failure preserves input raises=' + str(raises), w, injected_exception=fault)

        w = prepared()
        w.fresh.active, w.fresh.raise_at = True, 'cancel'
        fault = raise_call(w, w.cancel_analysis)
        assert w.session.analysis_state == 'cancelled' and w.session.individual_selection is None
        assert w.cancel_waiting and not w.session.input_blocked and w.session.result is None
        record('cancel controller exception occurs after output invalidation', w, injected_exception=fault)

        w = prepared()
        revision, proof = w.session.revision, w.session.input
        w.reject_local_result('OUTPUT_PIXELS_INVALID')
        assert w.session.input is proof and w.session.doc is doc and w.session.analysis_state == 'complete'
        assert w.session.revision == revision and w.session.input_blocked and w.session.result is None
        record('local validation failure blocks input without discarding analysis', w)

        w = prepared()
        before = snapshot(w)
        for generation, intent in [(w.session.generation - 1, w.intent), (w.session.generation, w.intent - 1)]:
            for kind, value in [('fresh_ready', {}), ('fresh_error', 'ocr_failed'), ('fresh_stage', 'detail')]:
                w.completed(kind, generation, dict(intent=intent, value=value), None)
                assert snapshot(w) == before
        record('old generation and old intent reject malformed success and failure', w)

        w = prepared()
        revision, proof = w.session.revision, w.session.input
        event(w, 'fresh_ready', dict(timing={'synthetic': 1}, input_info={'image_id': 'wrong'}, document=doc))
        assert w.last_error == 'INPUT_PROVENANCE_MISMATCH' and w.fresh_timing == {'synthetic': 1}
        assert w.session.input is proof and w.session.doc is doc and w.session.revision == revision
        assert w.session.input_blocked and w.session.result is None
        record('completion provenance failure is blocked after timing update', w)

        w = prepared()
        revision = w.session.revision
        event(w, 'fresh_cleanup_error', 'cleanup_failed')
        # Global cleanup failure is explicitly generation zero, independent of envelope.
        w.completed('fresh_cleanup_error', 0, 'cleanup_failed', None)
        assert w.session.input_blocked and w.session.revision == revision + 1
        w.masking_on.click()
        assert not w.session.enabled and w.session.input_blocked and not w.copy_button.isEnabled()
        record('global cleanup failure blocks OFF original output', w)

        # Narrow native widget regression at a fixed window size. Widget parents
        # may intentionally change; observable top-level positions/signals may not.
        for prior_window in windows:
            prior_window.fresh.active = False
            prior_window.close()
        layout = app.Window()
        windows.append(layout)
        layout.clipboard_timer.stop()
        layout.show()
        qt.processEvents()
        assert layout.is_waiting
        assert layout.capture_shortcut.key().toString() == 'Alt+C'
        layout.compact.settings_button.click()
        layout.compact.masking_toggle.click()
        assert not layout.waiting_enabled
        layout.compact.masking_toggle.click()
        assert layout.waiting_enabled
        layout.show_review()
        layout.resize(1240, 900)
        for _ in range(3):
            qt.processEvents()
        names = ['capture_button', 'file_button', 'retry_button', 'cancel_button', 'masking_on',
                 'mode_combo', 'tree', 'tabs', 'prepare_button', 'copy_button']
        def visible_bounds(window):
            result = {}
            for name in names:
                widget = getattr(window.flow, name, None)
                if widget is None:
                    widget = getattr(window, name)
                item = dict(visible=widget.isVisible(), enabled=widget.isEnabled())
                if widget.isVisible():
                    point, size = widget.mapTo(window, QPoint(0, 0)), widget.size()
                    item.update(x=point.x(), y=point.y(), width=size.width(), height=size.height())
                result[name] = item
            return result
        bounds = visible_bounds(layout)
        assert layout.tabs.count() == 2 and layout.tree.columnCount() == 3
        layout.close()
        layout = prepared()
        layout.show()
        layout.resize(1240, 900)
        for _ in range(3):
            qt.processEvents()
        assert layout.tree.isVisible() and layout.tabs.isVisible() and layout.copy_button.isVisible()
        report['layout'] = dict(level='native Qt window/widget layout and waiting toggle signal; controller double',
                               window=[layout.width(), layout.height()], bounds=bounds,
                               review_bounds=visible_bounds(layout),
                               tabs=[layout.tabs.tabText(i) for i in range(layout.tabs.count())],
                               shortcut=layout.capture_shortcut.key().toString(), waiting_toggle_signal=True)
        s = layout.session
        layout.refresh_enabled()
        layout.activateWindow()
        layout.raise_()
        layout.tree.setFocus()
        assert QTest.qWaitForWindowActive(layout)
        revision = s.revision
        QTest.keyClick(layout.tree, Qt.Key.Key_S, Qt.KeyboardModifier.AltModifier)
        assert not s.enabled
        QTest.keyClick(layout.tree, Qt.Key.Key_S, Qt.KeyboardModifier.AltModifier)
        assert s.enabled and s.revision == revision + 2
        stop_plan(layout)
        fallback = getattr(layout.flow, 'fallback', None)
        if fallback is None:
            fallback = layout.fallback
        before_fallback = fallback.isChecked()
        QTest.keyClick(layout.tree, Qt.Key.Key_F, Qt.KeyboardModifier.AltModifier)
        assert fallback.isChecked() != before_fallback
        stop_plan(layout)
        actions = [action for action in layout.findChildren(QAction)
                   if action.text() == '처리 상세 및 위치 설정']
        assert len(actions) == 1
        actions[0].trigger()
        qt.processEvents()
        dialog = layout.flow.diagnostics
        assert dialog.isVisible() and dialog.windowTitle() == '처리 상세 및 위치 설정'
        close_box = dialog.findChild(QDialogButtonBox)
        close_box.button(QDialogButtonBox.StandardButton.Close).click()
        qt.processEvents()
        assert not dialog.isVisible()
        report['layout']['review_actions'] = dict(alt_s_roundtrip=True, revision_delta=2,
                                                  alt_f_toggles=True, diagnostic_menu_opens=True,
                                                  diagnostic_close_button_closes=True)
        report['loaded_modules'] = {name: str(Path(module.__file__).resolve()) for name, module in list(sys.modules.items())
                                    if getattr(module, '__file__', None) and Path(module.__file__).is_absolute()
                                    and Path(module.__file__).resolve().is_relative_to(root / 'experiments')}
        report['comparisons'] = []
        for reference in args.compare:
            prior = json.loads(reference.read_text(encoding='utf-8'))
            matches = {key: report[key] == prior[key] for key in
                       ['harness_sha256', 'observed_result_sha256', 'input_sha256', 'fixture_binding', 'cases', 'layout']}
            report['comparisons'].append(dict(reference=str(reference.resolve()), matches=matches))
            assert all(matches.values()), report['comparisons'][-1]
        report['status'] = 'pass'
    except BaseException as exc:
        report.update(status='fail', error=repr(exc), traceback=traceback.format_exc())
    finally:
        for w in windows:
            w.fresh.active = False
            w.fresh.cleanup_error = None
            w.close()
        until = time.monotonic() + 10
        while any(w.isVisible() or not w.fresh.finished.is_set() for w in windows) and time.monotonic() < until:
            qt.processEvents()
            time.sleep(.01)
        report['shutdown'] = dict(all_windows_closed=all(not w.isVisible() for w in windows),
                                  all_controllers_finished=all(w.fresh.finished.is_set() for w in windows))
        report['source_after'] = files()
        report['source_unchanged'] = report['source_before'] == report['source_after']
        if not report['source_unchanged'] or not all(report['shutdown'].values()):
            report['status'] = 'fail'
        (work / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(status=report['status'], work=str(work), cases=len(report['cases'])), ensure_ascii=False))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
