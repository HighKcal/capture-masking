"""Read-only real-root provenance checks plus source-only tamper fixtures.

Run with APP_ROOT/runtime/gui/python.exe --app-root APP_ROOT --work NEW_FOLDER.
No GUI, clipboard, model inference, downloads or changes to APP_ROOT. The owned
clone contains product source only, never runtime/model payload copies or links.
Clone controller cases use real input validation/storage and a no-worker sentinel;
they are model-free tamper rejection tests, not end-to-end inference tests.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest(root):
    return {p.relative_to(root).as_posix(): file_sha(p)
            for p in sorted((root / 'experiments').rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


def write_report(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def load_product(root):
    sys.path.insert(0, str(root / 'experiments/gui-selection-v0'))
    import core
    import fresh_engine
    import fresh_consumer
    import fresh_protocol
    import resident_protocol
    modules = dict(core=core, fresh_engine=fresh_engine, fresh_consumer=fresh_consumer,
                   fresh_protocol=fresh_protocol, resident_protocol=resident_protocol)
    for name, module in modules.items():
        assert Path(module.__file__).resolve() == root / 'experiments/gui-selection-v0' / (name + '.py')
    return modules


def loaded_paths(root):
    return {name: str(Path(module.__file__).resolve()) for name, module in list(sys.modules.items())
            if getattr(module, '__file__', None) and Path(module.__file__).is_absolute()
            and Path(module.__file__).resolve().is_relative_to(root / 'experiments')}


def expect_rejection(function, expected_codes=None):
    try:
        function()
    except Exception as error:
        code = getattr(error, 'code', None)
        assert isinstance(code, str) and code, f'Unexpected non-contract exception: {error!r}'
        if expected_codes is not None:
            assert code in expected_codes, (code, expected_codes)
        return dict(exception=type(error).__name__, code=code)
    raise AssertionError('Altered proof/source was accepted')


def actual_root(root, work):
    modules = load_product(root)
    engine, consumer, protocol, resident = [modules[x] for x in
                                            ('fresh_engine', 'fresh_consumer', 'fresh_protocol', 'resident_protocol')]
    files = engine.frozen_sources()
    producer = dict(name='gui-selection-v0/fresh_engine.py', version=protocol.ENGINE_VERSION, files=files)
    consumer.verify_producer(producer)
    for name, digest in files.items():
        relative = Path(name)
        assert not relative.is_absolute() and '..' not in relative.parts
        assert file_sha(root / relative) == digest
    session = work / ('session-' + '1' * 32)
    session.mkdir()
    epoch = resident.make_epoch(session, '2' * 32)
    resident.verify_epoch_sources(epoch)
    assert all(Path(name).resolve().is_relative_to(root) for name in epoch['pins'])
    resident.isolated_pins(protocol.digest(files))
    checks = [dict(name='real root producer accepted', pins=len(files)),
              dict(name='real root resident epoch accepted', pins=len(epoch['pins'])),
              dict(name='real root isolated producer pins accepted')]
    target = str(root / 'experiments/gui-selection-v0' / resident.GUI_SOURCES[-1])
    for label, edit in [
        ('missing GUI epoch pin', lambda pins: pins.pop(target)),
        ('changed GUI epoch pin', lambda pins: pins.update({target: '0' * 64})),
        ('extra outside epoch path', lambda pins: pins.update({str(work / 'outside.py'): '0' * 64})),
    ]:
        altered = copy.deepcopy(epoch)
        edit(altered['pins'])
        altered['pins_sha256'] = protocol.digest(altered['pins'])
        checks.append(dict(name=label, **expect_rejection(
            lambda: resident.verify_epoch_sources(altered), {'ner_epoch_pins_changed'})))
    changed_producer = copy.deepcopy(producer)
    changed_producer['files'].pop(next(iter(files)))
    checks.append(dict(name='missing producer file', **expect_rejection(
        lambda: consumer.verify_producer(changed_producer), {'PRODUCER_CHANGED'})))
    changed_producer = copy.deepcopy(producer)
    changed_producer['files'][str(work / 'outside.py')] = '0' * 64
    checks.append(dict(name='outside producer path', **expect_rejection(
        lambda: consumer.verify_producer(changed_producer), {'PRODUCER_CHANGED'})))
    checks.append(dict(name='wrong isolated producer digest', **expect_rejection(
        lambda: resident.isolated_pins('0' * 64), {'ner_isolated_sources_changed'})))
    return dict(checks=checks, producer=producer,
                epoch_pins={str(Path(k).relative_to(root)): v for k, v in epoch['pins'].items()},
                gui_sources=list(resident.GUI_SOURCES), producer_sources=list(resident.PRODUCER_SOURCES),
                loaded_modules=loaded_paths(root))


def clone_probe(root, work, output):
    """The only source changes occur here, inside this test-owned clone."""
    before = manifest(root)
    report = dict(status='running', root=str(root), level='model-free source-tamper fixtures', checks=[])
    controller = None
    try:
        modules = load_product(root)
        engine, consumer, protocol, resident = [modules[x] for x in
                                                ('fresh_engine', 'fresh_consumer', 'fresh_protocol', 'resident_protocol')]
        files = engine.frozen_sources()
        producer = dict(name='gui-selection-v0/fresh_engine.py', version=protocol.ENGINE_VERSION, files=files)
        consumer.verify_producer(producer)
        report['checks'].append(dict(name='unaltered source-only producer clone accepted', pins=len(files)))

        method = root / 'experiments/account-field-link-v1/METHOD_FREEZE.json'
        original = method.read_bytes()
        try:
            # Whitespace leaves JSON meaning intact, but the original pin must fail.
            method.write_bytes(original + b'\n ')
            report['checks'].append(dict(name='METHOD bytes changed', engine=expect_rejection(
                engine.frozen_sources, {'method_pin_mismatch'}), consumer=expect_rejection(
                lambda: consumer.verify_producer(producer), {'METHOD_PIN_CHANGED'})))
        finally:
            method.write_bytes(original)

        gui = root / 'experiments/gui-selection-v0'
        # Cover every frozen/non-GUI Python source advertised by the real producer.
        fixed_python = [root / name for name in files if name.endswith('.py') and (root / name).parent != gui]
        for path in fixed_python:
            original = path.read_bytes()
            try:
                path.write_bytes(original + b'\n# validation-only source alteration\n')
                report['checks'].append(dict(name='fixed processing source changed', path=path.relative_to(root).as_posix(),
                    engine=expect_rejection(engine.frozen_sources), consumer=expect_rejection(
                        lambda: consumer.verify_producer(producer), {'ENGINE_SOURCE_CHANGED'})))
            finally:
                path.write_bytes(original)
        assert engine.frozen_sources() == files
        consumer.verify_producer(producer)

        # Real controller input validation must reject a changed GUI source before
        # a child process can be launched. No model directory placeholders exist.
        import fresh_controller
        import numpy as np
        from PIL import Image
        assert Path(fresh_controller.__file__).resolve() == gui / 'fresh_controller.py'
        image = work / 'guard-synthetic.png'
        Image.fromarray(np.full((48, 64, 3), 255, np.uint8)).save(image)
        notifications, launches = [], []
        def no_worker(command, directory, env):
            launches.append(command)
            raise AssertionError('Tampered GUI source reached worker launch')
        controller = fresh_controller.FreshController(
            lambda kind, generation, value: notifications.append((kind, generation, value)),
            process_factory=no_worker, analysis_mode='isolated')
        for generation, name in enumerate(resident.GUI_SOURCES, 1):
            path = gui / name
            original = path.read_bytes()
            start = len(notifications)
            try:
                path.write_bytes(original + b'\n# validation-only startup source alteration\n')
                assert controller.submit(image, generation, analyze=True, intent=generation)
                until = time.monotonic() + 15
                while controller.active and time.monotonic() < until:
                    time.sleep(.01)
                assert not controller.active, 'Controller did not finish rejected input'
                events = notifications[start:]
                errors = [value['value'] for kind, gen, value in events if kind == 'fresh_error' and gen == generation]
                assert errors == ['application_sources_changed'], events
                assert not any(kind == 'fresh_ready' for kind, _, _ in events)
                assert not controller.has_snapshot and not launches
                report['checks'].append(dict(name='controller rejects changed startup source', path=name,
                                             error=errors[0], worker_launches=0))
            finally:
                path.write_bytes(original)
        report['loaded_modules'] = loaded_paths(root)
        report['status'] = 'pass'
    except BaseException as error:
        report.update(status='fail', error=repr(error), traceback=traceback.format_exc())
    finally:
        if controller is not None:
            controller.shutdown()
            controller.finished.wait(20)
            report['shutdown'] = dict(finished=controller.finished.is_set(), cleanup_error=controller.cleanup_error)
            if not controller.finished.is_set() or controller.cleanup_error is not None:
                report['status'] = 'fail'
        report['clone_source_restored'] = manifest(root) == before
        if not report['clone_source_restored']:
            report['status'] = 'fail'
        write_report(output, report)
    return 0 if report['status'] == 'pass' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--clone-probe', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    root, work = args.app_root.resolve(), args.work.resolve()
    if args.clone_probe:
        return clone_probe(root, work, work / 'clone-result.json')
    assert Path(sys.executable).resolve() == root / 'runtime/gui/python.exe'
    work.mkdir(parents=True, exist_ok=False)
    local = work / 'local-appdata'
    local.mkdir()
    os.environ.update(LOCALAPPDATA=str(local), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                      PYTHONDONTWRITEBYTECODE='1')
    before = manifest(root)
    report = dict(schema='refactor-guards-v1', app_root=str(root), command=sys.argv,
                  python=sys.executable, python_version=sys.version,
                  harness_sha256=file_sha(__file__), status='running', source_before=before)
    try:
        report['actual_root'] = actual_root(root, work)
        clone = work / 'source-clone'
        clone.mkdir()
        shutil.copytree(root / 'experiments', clone / 'experiments', ignore=shutil.ignore_patterns('__pycache__'))
        command = [sys.executable, '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                   '--app-root', str(clone), '--work', str(work), '--clone-probe']
        child = subprocess.run(command, cwd=work, capture_output=True, text=True, encoding='utf-8', timeout=120)
        report['clone_command'] = command
        report['clone_exit_code'] = child.returncode
        (work / 'clone.stdout.txt').write_text(child.stdout, encoding='utf-8')
        (work / 'clone.stderr.txt').write_text(child.stderr, encoding='utf-8')
        report['clone'] = json.loads((work / 'clone-result.json').read_text(encoding='utf-8'))
        assert child.returncode == 0 and report['clone']['status'] == 'pass'
        report['status'] = 'pass'
    except BaseException as error:
        report.update(status='fail', error=repr(error), traceback=traceback.format_exc())
    finally:
        report['source_after'] = manifest(root)
        report['app_root_unchanged'] = before == report['source_after']
        if not report['app_root_unchanged']:
            report['status'] = 'fail'
        write_report(work / 'result.json', report)
    print(json.dumps(dict(status=report['status'], work=str(work)), ensure_ascii=False))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
