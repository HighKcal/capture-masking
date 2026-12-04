"""Synthetic Windows regression of an independently selected prepared app root.

Run with that root's runtime/gui/python.exe -B -X utf8, --app-root ROOT
--work NEW_DIRECTORY. No saved development catalog, downloads or source edits.
The native window/clipboard checks and injected stale events are labelled apart.
"""
import argparse
import copy
import ctypes
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import time
import traceback


def sha(data):
    return hashlib.sha256(data).hexdigest()


def product_hashes(root):
    paths = [root / 'start.py'] + sorted((root / 'experiments').rglob('*.py'))
    paths += sorted((root / 'experiments').rglob('*.json'))
    paths += sorted((root / 'experiments').rglob('*.qss'))
    paths += sorted((root / 'experiments').rglob('*.svg'))
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in paths}


def semantic(value):
    """Exclude only measured durations; retain types, spans, tokens and geometry."""
    if isinstance(value, dict):
        return {k: semantic(v) for k, v in value.items()
                if k not in {'seconds', 'timing', 'mapping_seconds'}}
    if isinstance(value, list):
        return [semantic(v) for v in value]
    return value


def startup(root, work):
    """Launch the exact documented command and close its owned top-level window."""
    command = [str(root / 'runtime/gui/python.exe'), '-B', '-X', 'utf8', str(root / 'start.py')]
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    user.IsWindowVisible.argtypes = [W.HWND]
    user.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    windows = []
    callback_type = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    with (work / 'startup.stdout.txt').open('w', encoding='utf-8') as out, (work / 'startup.stderr.txt').open('w', encoding='utf-8') as err:
        process = subprocess.Popen(command, cwd=root, stdout=out, stderr=err,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        @callback_type
        def collect(hwnd, _):
            pid = W.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == process.pid and user.IsWindowVisible(hwnd):
                windows.append(int(hwnd))
            return True
        try:
            until = time.monotonic() + 45
            while not windows and time.monotonic() < until and process.poll() is None:
                user.EnumWindows(collect, 0)
                time.sleep(.05)
            assert windows, 'start.py did not expose an owned Windows window'
            user.PostMessageW(windows[0], 0x10, 0, 0)  # WM_CLOSE, normal shutdown
            exit_code = process.wait(timeout=30)
            assert exit_code == 0, f'start.py exit {exit_code}'
            return dict(command=command, cwd=str(root), visible_owned_window=True,
                        close='WM_CLOSE', exit_code=exit_code)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    root, work = args.app_root.resolve(), args.work.resolve()
    assert Path(sys.executable).resolve() == root / 'runtime/gui/python.exe'
    work.mkdir(parents=True, exist_ok=False)
    # Isolate all app-created sessions and caches before importing product code.
    local = work / 'local-appdata'
    local.mkdir()
    os.environ.update(LOCALAPPDATA=str(local), QT_QPA_PLATFORM='windows',
                      HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    report = dict(schema='refactor-behavior-v1', command=sys.argv, app_root=str(root),
                  python_executable=sys.executable, python=sys.version, os=platform.platform(),
                  local_appdata=str(local), harness_sha256=sha(Path(__file__).read_bytes()),
                  product_hashes_before=product_hashes(root), checks=[], worker_launches=[], status='running')
    w = qt = None
    try:
        report['startup'] = startup(root, work)
        gui = root / 'experiments/gui-selection-v0'
        sys.path.insert(0, str(gui))
        import numpy as np
        import PySide6
        from PIL import Image, ImageDraw, ImageFont
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtGui import QCursor, QImage
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        import app
        import core
        from capture_input import CapturedInput
        from win_clipboard import current_sequence
        assert Path(app.__file__).resolve() == gui / 'app.py'
        assert Path(core.__file__).resolve() == gui / 'core.py'
        qt = QApplication([])
        assert qt.platformName() == 'windows'
        report.update(pyside=PySide6.__version__, qt_platform=qt.platformName())
        w = app.Window()
        w.show()
        assert QTest.qWaitForWindowExposed(w)
        assert w.session.enabled is True and w.session.mode == 'auto'
        report['checks'].append(dict(name='new defaults', level='native Windows GUI', enabled=True, mode='auto'))
        original_factory = w.fresh.process_factory
        def observed_factory(command, directory, env):
            executable, worker = Path(command[0]).resolve(), Path(command[6]).resolve()
            assert (executable, worker) in {
                (root / 'runtime/ocr/python.exe', gui / 'fresh_worker.py'),
                (root / 'runtime/ner/python.exe', gui / 'resident_ner.py'),
            }, command
            report['worker_launches'].append(dict(command=command, cwd=str(directory),
                                                  offline={k: env[k] for k in ('HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE')},
                                                  worker_sha256=sha(Path(command[6]).read_bytes())))
            return original_factory(command, directory, env)
        w.fresh.process_factory = observed_factory
        real_publish = app.publish_rgb
        publications = []
        def observed_publish(rgb, owner, **kwargs):
            receipt = real_publish(rgb, owner, **kwargs)
            publications.append(dict(rgb_sha256=sha(rgb.tobytes()), shape=list(rgb.shape),
                                     automatic='expected_sequence' in kwargs))
            return receipt
        app.publish_rgb = observed_publish

        def wait(predicate, timeout=180):
            until = time.monotonic() + timeout
            while not predicate():
                if time.monotonic() > until:
                    raise TimeoutError(w.status.text())
                QApplication.processEvents()
                time.sleep(.01)

        def ready():
            if w.session.analysis_state == 'failed':
                raise AssertionError(w.status.text())
            return (w.session.result is not None and not w.fresh.active and w.copy_button.isEnabled()
                    and w.session.result_token == w.session.output_token())

        def qrgb(image):
            image = image.convertToFormat(QImage.Format.Format_RGB888)
            return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())[:, :image.width()*3].reshape(image.height(), image.width(), 3).copy()

        def verify_preview():
            pixmap = next(x for x in w.result_view.scene().items() if hasattr(x, 'pixmap')).pixmap()
            assert np.array_equal(qrgb(pixmap.toImage()), w.session.result)

        def verify_dib(expected, require_owner=True):
            user, kernel = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
            user.OpenClipboard.argtypes = [W.HWND]
            user.GetClipboardData.argtypes = [W.UINT]
            user.GetClipboardData.restype = W.HANDLE
            user.GetClipboardOwner.restype = W.HWND
            kernel.GlobalLock.argtypes = [W.HANDLE]
            kernel.GlobalLock.restype = ctypes.c_void_p
            kernel.GlobalUnlock.argtypes = [W.HANDLE]
            if require_owner:
                assert user.GetClipboardOwner() == int(w.winId())
            assert user.OpenClipboard(int(w.winId()) if require_owner else None)
            try:
                handle = user.GetClipboardData(8)
                pointer = kernel.GlobalLock(handle)
                assert pointer
                try:
                    header = ctypes.string_at(pointer, 40)
                    size, width, height, planes, bits, compression = struct.unpack_from('<IiiHHI', header)
                    assert (size, width, height, planes, bits, compression) == (40, expected.shape[1], expected.shape[0], 1, 24, 0)
                    stride = (width*3+3)&~3
                    raw = ctypes.string_at(pointer+40, stride*height)
                    actual = np.frombuffer(raw, np.uint8).reshape(height, stride)[:, :width*3].reshape(height, width, 3)[::-1, :, ::-1]
                    assert np.array_equal(actual, expected)
                    return dict(format='CF_DIB', shape=list(actual.shape), different_pixels=0, rgb_sha256=sha(actual.tobytes()))
                finally:
                    kernel.GlobalUnlock(handle)
            finally:
                user.CloseClipboard()

        # Real captured-input controller, workers, validation, render and CF_DIB.
        # Pixel acquisition is generated, not OS ROI acquisition.
        blank = np.full((300, 640, 3), 255, dtype=np.uint8)
        Image.fromarray(blank).save(work / 'synthetic-blank.png')
        report['blank_input_sha256'] = sha((work / 'synthetic-blank.png').read_bytes())
        report['capture_start_clipboard_sequence'] = current_sequence()
        w.capture_finished('confirmed', CapturedInput.from_rgb(blank, '1'*32, '2'*64, {'source': 'synthetic-validation'}))
        wait(ready)
        def automatic_receipt():
            if w.publication_error:
                raise AssertionError('automatic capture publication: ' + w.publication_error + ' / ' + w.status.text())
            return w.receipt is not None
        wait(automatic_receipt)
        assert w.session.analysis_state == 'complete' and w.session.doc.candidates == []
        assert np.array_equal(w.session.result, blank)
        assert len(publications) == 1 and publications[0]['automatic']
        verify_preview()
        blank_dib = verify_dib(blank)
        for _ in range(3):
            w.automatic_prepare()
            QApplication.processEvents()
        QTest.qWait(250)
        assert len(publications) == 1
        report['checks'].append(dict(name='capture normal zero copies current original exactly once',
            level='native GUI + real controller/OCR/NER; generated capture pixels', candidates=0,
            analysis_state=w.session.analysis_state, publications=1, clipboard=blank_dib))
        report['blank_statuses'] = w.session.doc.analysis['statuses']

        # Native interaction with synthetic PNG and real bundled analysis.
        image = Image.new('RGB', (1280, 660), 'white')
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts/malgun.ttf'), 42)
        for y, text in [(100, '이름: 김민준'), (220, '이메일: sample.notice@example.net'), (340, '전화번호: 010-0000-1234')]:
            draw.text((70, y), text, fill='black', font=font)
        synthetic = work / 'synthetic-name-email-phone.png'
        image.save(synthetic)
        report['input_sha256'] = sha(synthetic.read_bytes())
        w.show_waiting()
        QTest.mouseClick(w.compact.settings_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(w.compact.individual_button, Qt.MouseButton.LeftButton)
        sequence, prior_publications = current_sequence(), len(publications)
        w.open_image(str(synthetic))
        wait(ready)
        s, tree = w.session, w.tree
        assert sorted(c['type'] for c in s.doc.candidates) == ['EMAIL', 'NAME', 'PHONE']
        assert len(s.selected) == 3 and len(publications) == prior_publications
        report['analysis'] = dict(candidates=semantic(s.doc.candidates), ocr_units=semantic(s.doc.blobs['ocr']['units']),
                                  statuses=s.doc.analysis['statuses'], producer=s.doc.analysis['producer'],
                                  execution=s.doc.analysis['execution'])
        report['all_masked_rgb_sha256'] = sha(s.result.tobytes())
        report['mask_sha256'] = {key: sha(value.tobytes()) for key, value in s.plan.masks.items()}
        Image.fromarray(s.result).save(work / 'all-masked.png')
        rows = {tree.topLevelItem(i).text(0): tree.topLevelItem(i) for i in range(tree.topLevelItemCount())}
        # Exercise moved image helpers and scene-coordinate navigation through
        # the public compatibility names and an actual native mouse click.
        probe = np.full((2, 3, 3), 91, np.uint8)
        detached = app.qimage(probe)
        probe[:] = 0
        assert np.all(qrgb(detached) == 91)
        w.tabs.setCurrentIndex(0)
        QTest.qWait(70)
        view = w.source_view
        name_id = rows['NAME'].data(0, Qt.ItemDataRole.UserRole)
        point = view.paths[name_id].boundingRect().center()
        assert view.ids_at(point) == [name_id]
        scale = view.transform().m11()
        revision = view.navigation_revision
        view.zoom(1.2)
        assert abs(view.transform().m11() - scale * 1.2) < 1e-8
        assert view.navigation_revision == revision + 1
        view.fit()
        assert view.transform().m11() > 0
        view.locate(name_id)
        clicked = view.mapFromScene(point)
        assert view.viewport().rect().contains(clicked)
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=clicked)
        assert tree.currentItem().data(0, Qt.ItemDataRole.UserRole) == name_id
        assert len(s.selected) == 3 and sha(s.result.tobytes()) == report['all_masked_rgb_sha256']
        report['image_view_checks'] = dict(detached_qimage=True, native_candidate_hit=name_id,
                                          zoom=True, fit=True, original_coordinate_hit=True,
                                          scene_size=[int(view.sceneRect().width()), int(view.sceneRect().height())])
        w.tabs.setCurrentIndex(1)
        QTest.qWait(70)
        item, vp = rows['EMAIL'], tree.viewport()
        cid = item.data(0, Qt.ItemDataRole.UserRole)
        rect = tree.visualItemRect(item)
        outer = rect.adjusted(2, 2, -3, -4)
        box = QRect(outer.left()+12, outer.center().y()-10, 20, 20)
        QCursor.setPos(w.flow.title.mapToGlobal(w.flow.title.rect().center()))
        QTest.qWait(90)
        checked_mark = vp.grab(box).toImage()
        all_result, email_mask = s.result.copy(), s.plan.masks[cid].copy()
        doc, generation = s.doc, s.generation
        report['selection_steps'] = []
        for label, point, checked in [('checkbox-off', box.center(), False), ('row-on', rect.center(), True),
                                      ('row-off', rect.center(), False), ('checkbox-on', box.center(), True)]:
            QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=point)
            assert s.result is None and not w.copy_button.isEnabled()
            wait(ready)
            QCursor.setPos(w.flow.title.mapToGlobal(w.flow.title.rect().center()))
            QTest.qWait(90)
            assert item.checkState(0) == (Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            assert (cid in s.selected) == checked
            assert len(s.selected) == (3 if checked else 2)
            assert f'후보 3개 · {len(s.selected)}개 선택' in (w.flow.side_heading.text() + w.flow.side_text.toPlainText())
            assert (vp.grab(box).toImage() == checked_mark) == checked
            assert s.doc is doc and s.generation == generation
            assert current_sequence() == sequence and len(publications) == prior_publications
            expected = all_result if checked else doc.rgb
            assert np.array_equal(s.result[email_mask], expected[email_mask])
            verify_preview()
            report['selection_steps'].append(dict(action=label, checked=checked, selected=len(s.selected),
                summary=w.flow.side_text.toPlainText(), preview_pixel_match=True, clipboard_unchanged=True,
                result_rgb_sha256=sha(s.result.tobytes())))
        QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=box.center())
        wait(ready)
        w.grab().save(str(work / 'individual-preview.png'))
        w.copy_action()
        wait(lambda: w.receipt is not None)
        assert len(publications) == prior_publications + 1 and not publications[-1]['automatic']
        report['copy'] = verify_dib(s.result)
        copied_preview = s.result.copy()
        Image.fromarray(s.result).save(work / 'selected-masked.png')
        report['checks'].append(dict(name='PNG individual selection and copy', level='native GUI QTest + real OCR/NER + Windows CF_DIB'))

        # Pure Session boundary, reusing actual verified synthetic analysis.
        old_doc, old_generation, old_intent = s.doc, s.generation, w.intent
        old_result, old_token, old_plan = s.result.copy(), s.output_token(), s.plan
        pure = core.Session()
        pure.begin_input()
        assert pure.accept_document(pure.generation, old_doc)
        pure.set_mode('individual')
        pure_plan = core.build_plan(old_doc, pure.selected, pure.generation, pure.revision)
        assert pure.accept_plan(pure_plan)
        pure.bind_presentation()
        pure_result = core.render(old_doc, pure_plan)
        token = pure.output_token()
        pure.accept_result(token, pure_result)
        pure.select([])
        assert pure.result is None and pure.output_token() is None and not pure.accept_plan(pure_plan)
        try:
            pure.accept_result(token, pure_result)
        except core.BoundaryError as error:
            assert error.code == 'STALE_RENDER'
        else:
            raise AssertionError('stale selection result accepted')
        pure.begin_input()
        assert not pure.accept_document(pure.generation - 1, old_doc)
        report['checks'].append(dict(name='selection/input invalidates old plan and render', level='pure Session with real verified synthetic document'))
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from refactor_core_cases import run as run_core_cases, run_gui_completions
        report['core_cases'] = run_core_cases(core, old_doc)
        report['core_cases_harness_sha256'] = sha(Path(__file__).with_name('refactor_core_cases.py').read_bytes())

        # Actual invalid PNG is a failed input, never a successful zero result.
        bad = work / 'invalid.png'
        bad.write_bytes(b'validation: deliberately invalid PNG')
        before_failure = len(publications)
        w.open_image(str(bad))
        wait(lambda: s.analysis_state == 'failed' and not w.fresh.active)
        assert s.doc is None and s.result is None and not w.copy_button.isEnabled()
        assert len(publications) == before_failure
        report['checks'].append(dict(name='invalid input remains failure', level='native GUI + real controller',
                                    state=s.analysis_state, error=w.last_error, automatic_copies=0))

        # Cancel a real fresh analysis request after validated input is available.
        w.open_image(str(synthetic))
        wait(lambda: s.input is not None and w.fresh.active)
        w.cancel_analysis()
        wait(lambda: not w.fresh.active and s.analysis_state == 'cancelled')
        assert s.result is None and not w.copy_button.isEnabled() and len(publications) == before_failure
        report['checks'].append(dict(name='analysis cancellation is distinct', level='native GUI + actual controller cancellation',
                                    state=s.analysis_state, automatic_copies=0))

        # Deliberately deliver late callbacks; no worker bypass or source rewrite.
        signature = (s.generation, s.revision, s.doc, s.result, s.analysis_state, len(publications))
        w.fresh_completed('fresh_ready', old_generation, {'intent': old_intent, 'value': {'document': old_doc}})
        w._completed('load', old_generation, (True, old_doc), None)
        w._completed('plan', (old_generation, old_plan.revision), (True, old_plan), None)
        w._completed('render', (w.copy_attempt - 1, old_token, True), (True, old_result), None)
        assert signature == (s.generation, s.revision, s.doc, s.result, s.analysis_state, len(publications))
        report['checks'].append(dict(name='stale generation/intent/plan/render ignored', level='injected callbacks into actual GUI'))
        report['gui_completion_cases'] = run_gui_completions(w, core, old_doc)
        assert len(publications) == before_failure
        report['publications'] = publications
        report['controller_source_hashes'] = w.fresh._startup_sources
        report['loaded_modules'] = {name: str(Path(module.__file__).resolve()) for name, module in list(sys.modules.items())
                                    if getattr(module, '__file__', None) and Path(module.__file__).is_absolute()
                                    and Path(module.__file__).resolve().is_relative_to(root / 'experiments')}
        assert report['loaded_modules']['app'] == str(gui / 'app.py')
        assert report['loaded_modules']['core'] == str(gui / 'core.py')
        for rel, expected in report['analysis']['producer']['files'].items():
            assert sha((root / rel).read_bytes()) == expected, f'producer source mismatch {rel}'
        report['status'] = 'pass'
    except BaseException as error:
        report.update(status='fail', error=repr(error), traceback=traceback.format_exc())
        if w is not None:
            report['failure_state'] = dict(status_text=w.status.text(), analysis_state=w.session.analysis_state,
                analysis_stage=w.analysis_stage, publication_state=w.publication_state,
                publication_error=w.publication_error, fresh_active=w.fresh.active,
                fresh_blocked=w.fresh.blocked, cleanup_error=w.fresh.cleanup_error,
                has_document=w.session.doc is not None, has_result=w.session.result is not None,
                copy_enabled=w.copy_button.isEnabled(), clipboard_sequence=current_sequence())
        raise
    finally:
        if w is not None:
            w.close()
            until = time.monotonic() + 45
            while (w.isVisible() or not w.fresh.finished.is_set()) and time.monotonic() < until:
                qt.processEvents()
                time.sleep(.02)
            report['shutdown'] = dict(window_closed=not w.isVisible(), controller_finished=w.fresh.finished.is_set(), cleanup_error=w.fresh.cleanup_error)
            if (not report['shutdown']['controller_finished'] or not report['shutdown']['window_closed']
                    or report['shutdown']['cleanup_error'] is not None):
                report['status'] = 'fail'
            if report['status'] == 'pass':
                try:
                    report['clipboard_after_window_close'] = verify_dib(copied_preview, require_owner=False)
                except Exception as error:
                    report.update(status='fail', clipboard_after_window_close_error=repr(error))
        report['product_hashes_after'] = product_hashes(root)
        report['product_unchanged_during_run'] = report['product_hashes_before'] == report['product_hashes_after']
        if not report['product_unchanged_during_run']:
            report['status'] = 'fail'
        (work / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(dict(status=report['status'], work=str(work), checks=len(report['checks'])), ensure_ascii=False))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
