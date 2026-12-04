"""Additional round2 GUI contracts: OFF input, ON analysis, mode and stale output.

Uses the root's real Windows GUI/controller/workers on an existing generated
synthetic PNG. Cleanup-error and late-result events are explicitly injected.
No saved catalog, network input, product edits, or clipboard reads before our copy.
"""
import argparse
import ctypes
from ctypes import wintypes as W
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import time
import traceback


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--input', type=Path, required=True, help='Previously generated name/email/phone fixture')
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--compare', type=Path)
    args = parser.parse_args()
    root, work = args.app_root.resolve(), args.work.resolve()
    assert Path(sys.executable).resolve() == root / 'runtime/gui/python.exe'
    work.mkdir(parents=True, exist_ok=False)
    (work / 'local-appdata').mkdir()
    os.environ.update(LOCALAPPDATA=str(work / 'local-appdata'), QT_QPA_PLATFORM='windows',
                      HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    gui = root / 'experiments/gui-selection-v0'
    sys.path.insert(0, str(gui))
    import app
    import core
    import numpy as np
    from PIL import Image
    import PySide6
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from win_clipboard import current_sequence
    assert Path(app.__file__).resolve() == gui / 'app.py'
    assert Path(core.__file__).resolve() == gui / 'core.py'
    hashes = lambda: {p.relative_to(root).as_posix(): sha(p.read_bytes())
                      for p in sorted((root / 'experiments').rglob('*'))
                      if p.is_file() and '__pycache__' not in p.parts}
    report = dict(schema='round2-transitions-v1', status='running', command=sys.argv,
                  app_root=str(root), python=sys.executable, python_version=sys.version,
                  pyside=PySide6.__version__, harness_sha256=sha(Path(__file__).read_bytes()),
                  source_before=hashes(), checks=[], worker_launches=[])
    qt = QApplication([])
    assert qt.platformName() == 'windows'
    window = app.Window()
    publications = []
    original_factory, original_publish = window.fresh.process_factory, app.publish_rgb
    def observed_factory(command, directory, env):
        executable, worker = Path(command[0]).resolve(), Path(command[6]).resolve()
        assert (executable, worker) in {
            (root / 'runtime/ocr/python.exe', gui / 'fresh_worker.py'),
            (root / 'runtime/ner/python.exe', gui / 'resident_ner.py')}
        report['worker_launches'].append(dict(command=command, cwd=str(directory), worker_sha256=sha(worker.read_bytes())))
        try:
            return original_factory(command, directory, env)
        except Exception as error:
            report['worker_start_failure'] = dict(code=getattr(error, 'code', type(error).__name__),
                                                  cwd_length=len(str(directory)), win32_last_error=ctypes.get_last_error())
            raise
    def observed_publish(rgb, owner, **kwargs):
        receipt = original_publish(rgb, owner, **kwargs)
        publications.append(dict(rgb_sha256=sha(rgb.tobytes()), automatic='expected_sequence' in kwargs))
        return receipt
    window.fresh.process_factory, app.publish_rgb = observed_factory, observed_publish

    def wait(predicate, timeout=180):
        until = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() > until:
                raise TimeoutError(window.status.text())
            QApplication.processEvents()
            time.sleep(.01)

    def ready():
        s = window.session
        if s.analysis_state == 'failed':
            raise AssertionError(window.status.text())
        return (s.result is not None and not window.fresh.active and window.copy_button.isEnabled()
                and s.result_token == s.output_token())

    def assert_dib(expected):
        user, kernel = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
        user.OpenClipboard.argtypes = [W.HWND]
        user.GetClipboardData.argtypes = [W.UINT]
        user.GetClipboardData.restype = W.HANDLE
        kernel.GlobalLock.argtypes = [W.HANDLE]
        kernel.GlobalLock.restype = ctypes.c_void_p
        kernel.GlobalUnlock.argtypes = [W.HANDLE]
        assert user.OpenClipboard(int(window.winId()))
        try:
            handle = user.GetClipboardData(8)
            pointer = kernel.GlobalLock(handle)
            assert pointer
            try:
                header = ctypes.string_at(pointer, 40)
                size, width, height, planes, bits, compression = struct.unpack_from('<IiiHHI', header)
                assert (size, width, height, planes, bits, compression) == (40, expected.shape[1], expected.shape[0], 1, 24, 0)
                stride = (width * 3 + 3) & ~3
                raw = ctypes.string_at(pointer + 40, stride * height)
                actual = np.frombuffer(raw, np.uint8).reshape(height, stride)[:, :width*3].reshape(height, width, 3)[::-1, :, ::-1]
                assert np.array_equal(actual, expected)
            finally:
                kernel.GlobalUnlock(handle)
        finally:
            user.CloseClipboard()

    def stable_signature():
        s = window.session
        return (s.generation, s.revision, s.analysis_state, s.input_blocked, s.output_token(),
                None if s.result is None else sha(s.result.tobytes()), window.copy_button.isEnabled(), len(publications))

    def record(**values):
        report['checks'].append(dict(**values, displayed_state=asdict(window.flow_state())))

    def late_events(document, generation, intent, plan, token, pixels):
        before = stable_signature()
        window.fresh_completed('fresh_ready', generation, {'intent': intent, 'value': {'document': document}})
        window._completed('load', generation, (True, document), None)
        window._completed('plan', (generation, plan.revision), (True, plan), None)
        window._completed('render', (window.copy_attempt - 1, token, True), (True, pixels), None)
        failure = core.BoundaryError('OUTPUT_PIXELS_INVALID')
        window._completed('load', generation, (False, failure), None)
        window._completed('plan', (generation, plan.revision), (False, failure), None)
        window._completed('render', (window.copy_attempt - 1, token, True), (False, failure), None)
        assert before == stable_signature()

    try:
        image = work / 'synthetic-name-email-phone.png'
        shutil.copyfile(args.input.resolve(), image)
        pixels = np.asarray(Image.open(image).convert('RGB'))
        report['input_sha256'] = sha(image.read_bytes())
        window.show()
        assert QTest.qWaitForWindowExposed(window)
        QTest.mouseClick(window.compact.settings_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(window.compact.masking_toggle, Qt.MouseButton.LeftButton)
        assert not window.waiting_enabled
        window.open_image(str(image))
        wait(ready)
        s = window.session
        assert not s.enabled and s.doc is None and s.analysis_state == 'unrequested'
        assert report['worker_launches'] == [] and publications == []
        assert np.array_equal(s.result, pixels)
        record(name='OFF input validates original without analysis', level='native GUI + real controller/storage',
               state=s.analysis_state, worker_launches=0, automatic_copies=0, rgb_sha256=sha(s.result.tobytes()))
        QTest.mouseClick(window.copy_button, Qt.MouseButton.LeftButton)
        wait(lambda: window.receipt is not None)
        assert len(publications) == 1 and not publications[0]['automatic']
        assert_dib(pixels)
        sequence = current_sequence()
        record(name='OFF explicit original copy equals CF_DIB', level='native GUI + Windows CF_DIB', different_pixels=0)

        # These are the actual Qt controls and callbacks; no Session fields are assigned.
        window.masking_on.click()
        assert s.enabled and s.result is None and not window.copy_button.isEnabled()
        wait(ready)
        assert sorted(c['type'] for c in s.doc.candidates) == ['EMAIL', 'NAME', 'PHONE']
        assert len(report['worker_launches']) == 2 and len(publications) == 1
        masked = s.result.copy()
        assert not np.array_equal(masked, pixels)
        record(name='OFF to ON analyzes current verified input', level='actual Qt control + OCR/NER workers',
               state=s.analysis_state, candidates=3, rgb_sha256=sha(masked.tobytes()), automatic_copies=0)

        window.mode_combo.setCurrentIndex(window.mode_combo.findData('individual'))
        wait(ready)
        assert len(s.selected) == 3
        window.none_button.click()
        assert s.result is None and not window.copy_button.isEnabled()
        wait(ready)
        assert s.selected == [] and np.array_equal(s.result, pixels)
        window.mode_combo.setCurrentIndex(window.mode_combo.findData('auto'))
        wait(ready)
        assert len(s.selected) == 3 and np.array_equal(s.result, masked)
        window.mode_combo.setCurrentIndex(window.mode_combo.findData('individual'))
        wait(ready)
        assert s.selected == [] and np.array_equal(s.result, pixels)
        assert len(report['worker_launches']) == 2 and current_sequence() == sequence
        record(name='individual empty selection survives auto round trip', level='actual Qt controls',
               selected=0, candidates=3, rgb_sha256=sha(s.result.tobytes()), analysis_reused=True, clipboard_unchanged=True)

        window.masking_on.click()
        wait(ready)
        assert not s.enabled and np.array_equal(s.result, pixels)
        window.masking_on.click()
        wait(ready)
        assert s.enabled and s.selected == [] and np.array_equal(s.result, pixels)
        assert len(report['worker_launches']) == 2 and current_sequence() == sequence
        record(name='completed analysis and empty selection survive OFF ON', level='actual Qt controls + controller reuse',
               state=s.analysis_state, selected=0, worker_launches_added=0, clipboard_unchanged=True)

        previous = (s.doc, s.generation, window.intent, s.plan, s.output_token(), s.result.copy())
        replacement = np.full((180, 320, 3), 245, np.uint8)
        replace_path = work / 'synthetic-replacement.png'
        Image.fromarray(replacement).save(replace_path)
        window.open_image(str(replace_path))
        assert s.result is None and not window.copy_button.isEnabled()
        wait(ready)
        assert s.analysis_state == 'complete' and s.doc.candidates == [] and np.array_equal(s.result, replacement)
        late_events(*previous)
        assert current_sequence() == sequence and len(publications) == 1
        record(name='replacement result survives late previous success and failure',
               level='real replacement analysis + injected late callbacks', candidates=0,
               rgb_sha256=sha(s.result.tobytes()), clipboard_unchanged=True)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from refactor_view_cases import run as run_view_cases
        report['view_cases'] = run_view_cases(window, core, previous[0], s.doc)
        report['view_cases_harness_sha256'] = sha(Path(__file__).with_name('refactor_view_cases.py').read_bytes())

        previous = (s.doc, s.generation, window.intent, s.plan, s.output_token(), s.result.copy())
        window.open_image(str(image))
        wait(lambda: s.input is not None and window.fresh.active)
        window.cancel_analysis()
        wait(lambda: not window.fresh.active and s.analysis_state == 'cancelled')
        assert s.result is None and not window.copy_button.isEnabled()
        late_events(*previous)
        assert len(publications) == 1 and current_sequence() == sequence
        record(name='cancellation survives previous-image late callbacks',
               level='real controller cancellation + injected late callbacks', state=s.analysis_state,
               copy_enabled=False, clipboard_unchanged=True)

        window.fresh_completed('fresh_cleanup_error', 0, 'cleanup_failed')
        assert s.input_blocked and not window.copy_button.isEnabled()
        window.masking_on.click()
        wait(lambda: not window.fresh.active)
        assert not s.enabled and s.input_blocked and s.result is None and not window.copy_button.isEnabled()
        assert len(publications) == 1 and current_sequence() == sequence
        record(name='cleanup failure blocks both ON and explicit OFF output',
               level='injected cleanup-error callback + actual OFF control', copy_enabled=False,
               input_blocked=True, clipboard_unchanged=True)
        report['publications'] = publications
        report['loaded_modules'] = {name: str(Path(module.__file__).resolve()) for name, module in list(sys.modules.items())
                                    if getattr(module, '__file__', None) and Path(module.__file__).is_absolute()
                                    and Path(module.__file__).resolve().is_relative_to(root / 'experiments')}
        if args.compare:
            previous_report = json.loads(args.compare.read_text(encoding='utf-8'))
            report['comparison'] = dict(reference=str(args.compare.resolve()),
                same_harness=report['harness_sha256'] == previous_report['harness_sha256'],
                same_input=report['input_sha256'] == previous_report['input_sha256'],
                same_checks=report['checks'] == previous_report['checks'],
                same_view_cases=report['view_cases'] == previous_report['view_cases'],
                same_view_harness=report['view_cases_harness_sha256'] == previous_report['view_cases_harness_sha256'],
                same_publications=report['publications'] == previous_report['publications'])
            assert all(value for key, value in report['comparison'].items() if key != 'reference')
        report['status'] = 'pass'
    except BaseException as error:
        report.update(status='fail', error=repr(error), traceback=traceback.format_exc(),
                      failure_state=dict(status_text=window.status.text(), analysis_state=window.session.analysis_state,
                                         blocked=window.session.input_blocked, cleanup_error=window.fresh.cleanup_error))
    finally:
        window.close()
        until = time.monotonic() + 45
        while (window.isVisible() or not window.fresh.finished.is_set()) and time.monotonic() < until:
            qt.processEvents()
            time.sleep(.02)
        report['shutdown'] = dict(window_closed=not window.isVisible(), controller_finished=window.fresh.finished.is_set(),
                                  cleanup_error=window.fresh.cleanup_error)
        report['source_after'] = hashes()
        report['source_unchanged'] = report['source_before'] == report['source_after']
        if not report['source_unchanged'] or not all([report['shutdown']['window_closed'], report['shutdown']['controller_finished'],
                                                   report['shutdown']['cleanup_error'] is None]):
            report['status'] = 'fail'
        (work / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(status=report['status'], work=str(work), checks=len(report['checks'])), ensure_ascii=False))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
