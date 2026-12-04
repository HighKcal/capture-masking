"""Build DIST-01 strictly from a pinned development tree and an allowlisted runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1] / 'src'
GUI = Path('experiments/gui-selection-v0')
FREEZE = 'account-field-link-v1/METHOD_FREEZE.json'
SPEC = 'text-detection-ab-v0/models.json'
OCR = 'ocr-ner-link-v0/results/evaluation/ocr-run.json'
OCR_SETTINGS = 'ocr-ner-link-v0/ocr-settings.json'
RAPID = 'ocr-adapters-v0/preparation/rapid-assets.json'
METHOD_SHA = 'e344179f05c398e289310627b5ea5290a046560b0361e79ac781277c1f708d11'


def source_path(name):
    """Map original RC1 lock keys to the reorganized checkout, not archive paths."""
    relative = Path(name)
    if relative.is_absolute() or relative.drive or '..' in relative.parts:
        raise ValueError('Invalid source-lock path')
    if relative.parts and relative.parts[0] == 'gui-selection-v0':
        relative = Path('gui', *relative.parts[1:])
    return EXP / relative


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode())


def copy(source, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    if sha(target) != expected:
        raise ValueError(f'Source digest differs: {source.name}')


def edit(path, old, new):
    # The lock fixes each original. Restrict the overlay to the named expression.
    original = path.read_bytes()
    before, after = old.encode(), new.encode()
    if before not in original:
        raise ValueError(f'Missing relocation in {path.name}: {old}')
    path.write_bytes(original.replace(before, after))


def relocate(package, method_sha):
    gui = package / GUI
    for name, interpreter, dev in [
        ('fresh_controller', 'ocr', 'ocr-adapters-v0/env-rapid'),
        ('resident_broker', 'ner', 'TXT-01/venv'),
    ]:
        edit(gui / (name + '.py'), f"Path(os.environ['LOCALAPPDATA']) / 'capture-masking/{dev}/Scripts/python.exe'",
             f"HERE.parents[1] / 'runtime/{interpreter}/python.exe'")
    engine, consumer, resident = [gui / (name + '.py') for name in ('fresh_engine', 'fresh_consumer', 'resident_protocol')]
    for path in (engine, consumer, resident):
        edit(path, METHOD_SHA, method_sha)
        edit(path, 'results/evaluation/ocr-run.json', 'ocr-settings.json')
    for path in (engine, resident):
        edit(path, 'from fresh_protocol import (', 'from fresh_protocol import (rc1_frozen_files, rc1_ocr_metadata,')
    edit(engine, "read_bound_json(method, METHOD_SHA)['files']", 'rc1_frozen_files(method, METHOD_SHA)')
    edit(consumer, "protocol.read_bound_json(method, METHOD_SHA)['files']", 'protocol.rc1_frozen_files(method, METHOD_SHA)')
    edit(resident, "read_bound_json(plain_path(METHOD), METHOD_SHA)['files']", 'rc1_frozen_files(plain_path(METHOD), METHOD_SHA)')
    edit(engine, "read_json(run.inputs.OCR_CONFIGURATION)['metadata']", 'rc1_ocr_metadata(run.inputs.OCR_CONFIGURATION)')
    edit(consumer, "protocol.read_json(core.api.LINK / 'ocr-settings.json')['metadata']",
         "protocol.rc1_ocr_metadata(core.api.LINK / 'ocr-settings.json')")
    edit(resident, "'ocr-run.json'", "'ocr-settings.json'")
    edit(resident, "plain_path(spec['path'], directory=True)", "plain_path(EXPERIMENTS.parent / spec['path'], directory=True)")
    edit(resident, 'pins.update(model_files)', """pins.update(model_files)
    pins.update({name: value for name, value in frozen.items()
                 if Path(name).parent == EXPERIMENTS.parent / 'assets/rapid'})""")
    edit(gui / 'cpu_model_adapter.py', "dict(SPECS['A'], name_entity='PERSON_NAME')",
         "dict(SPECS['A'], name_entity='PERSON_NAME', path=str(Path(__file__).resolve().parents[2] / SPECS['A']['path']))")
    with (gui / 'fresh_protocol.py').open('ab') as stream:
        stream.write(b'\n\n' + (HERE / 'bindings.py').read_bytes())


def model_assets(package, cache):
    spec = read(EXP / SPEC)['A']
    portable = dict(spec, path='models/name')
    portable.pop('source_manifest')
    write(package / 'experiments' / SPEC, {'A': portable})
    files = {}
    for entry in spec['files']:
        target = package / portable['path'] / entry['name']
        copy(cache / 'TXT-01/model' / entry['name'], target, entry['sha256'])
        files[target.relative_to(package).as_posix()] = entry['sha256']
    meta = read(EXP / OCR)['metadata']
    old_assets = Path(meta['models'][0]['path']).parent
    font = Path(meta['settings']['Global']['font_path'])
    for entry in read(EXP / RAPID)['assets']:
        if entry.get('task') not in ('det', 'rec') and entry.get('kind') != 'dictionary':
            continue
        name = Path(entry['path']).name
        target = package / 'assets/rapid' / name
        copy(cache / 'ocr-adapters-v0/assets/rapid' / name, target, entry['sha256'])
        files[target.relative_to(package).as_posix()] = entry['sha256']

    def portable_paths(value):
        if isinstance(value, dict):
            return {k: portable_paths(v) for k, v in value.items()}
        if isinstance(value, list):
            return [portable_paths(item) for item in value]
        if isinstance(value, str) and Path(value).is_absolute():
            path = Path(value)
            if path == font:
                return '@windows/Fonts/malgun.ttf'
            if path.is_relative_to(old_assets):
                return '@assets/' + ('' if path == old_assets else path.relative_to(old_assets).as_posix())
            raise ValueError('Unknown absolute path in frozen OCR metadata')
        return value

    write(package / 'experiments' / OCR_SETTINGS, {'metadata': portable_paths(meta)})
    return files


def project(package, cache):
    lock = read(HERE / 'source-lock.json')
    for name, expected in lock.items():
        # Preserve original RC1 archive names and digest checks.
        source = source_path(name)
        if name in {FREEZE, SPEC, OCR, RAPID}:
            if sha(source) != expected:
                raise ValueError(f'Build input differs: {name}')
        else:
            copy(source, package / 'experiments' / name, expected)
    write(package / GUI / 'catalog.json', [])  # Developer-only saved cases have no payload in RC1.
    files = model_assets(package, cache)
    exp = package / 'experiments'
    support = exp / 'ocr-ner-link-v0/support.py'
    edit(support, "Path(os.environ['LOCALAPPDATA']) / 'capture-masking/ocr-adapters-v0'", 'EXP.parent')
    edit(support, "ASSETS / 'env-rapid/Scripts/python.exe'", "EXP.parent / 'runtime/ocr/python.exe'")
    edit(support, "Path(os.environ['LOCALAPPDATA']) / 'capture-masking/TXT-01/venv/Scripts/python.exe'",
         "EXP.parent / 'runtime/ner/python.exe'")
    edit(exp / 'ocr-adapters-v0/common.py', "Path(os.environ['LOCALAPPDATA']) / 'capture-masking' / 'ocr-adapters-v0'", 'ROOT.parents[1]')
    for name in ('account-field-link-v0/runtime/inputs.py', 'account-field-link-v1/runtime/account2_output.py'):
        edit(exp / name, 'results/evaluation/ocr-run.json', 'ocr-settings.json')
    # Freeze the production subset of the independent upstream freeze. Original
    # digests are required before any reviewed relocation is applied.
    old = read(EXP / FREEZE)['files']
    for absolute, digest in old.items():
        parts = Path(absolute).parts
        if 'experiments' not in parts:
            continue
        key = Path(*parts[parts.index('experiments') + 1:]).as_posix()
        if key not in lock or (key not in (SPEC, OCR) and not key.endswith('.py')):
            continue
        if lock[key] != digest:
            raise ValueError(f'Upstream method and RC1 source disagree: {key}')
        path = exp / (OCR_SETTINGS if key == OCR else key)
        files[path.relative_to(package).as_posix()] = sha(path)
    write(exp / FREEZE, {'baseline_method_sha256': METHOD_SHA, 'files': files})
    relocate(package, sha(exp / FREEZE))
    shutil.copyfile(HERE / 'start.py', package / 'start.py')
    app_files = sorted(p for p in exp.rglob('*') if p.is_file()) + [package / 'start.py']
    index = package / 'application.sha256'
    index.write_bytes(''.join(f'{sha(p)}  {p.relative_to(package).as_posix()}\n' for p in app_files).encode())
    with tempfile.TemporaryDirectory() as build:
        cs = Path(build) / 'launcher.cs'
        cs.write_text((HERE / 'launcher.cs').read_text(encoding='utf-8').replace('__INDEX_SHA__', sha(index)), encoding='utf-8-sig')
        csc = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([str(csc), '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
                        '/reference:System.Windows.Forms.dll', '/out:' + str(package / '가림캡처.exe'), str(cs)], check=True)


def archive(package, output):
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        partial = Path(temp) / 'RC1.zip'
        with zipfile.ZipFile(partial, 'x', zipfile.ZIP_DEFLATED, compresslevel=5) as target:
            for path in sorted(package.rglob('*')):
                if path.is_file():
                    target.write(path, path.relative_to(package).as_posix())
        partial.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', type=Path, required=True, help='New empty local folder')
    parser.add_argument('--cache', type=Path, default=Path(os.environ['LOCALAPPDATA']) / 'capture-masking')
    parser.add_argument('--runtime', type=Path, help='Completed, clean runtime_build.py output')
    parser.add_argument('--sources', type=Path, help='Verified corresponding-source archive directory')
    parser.add_argument('--zip', type=Path)
    args = parser.parse_args()
    stage = args.stage.resolve()
    stage.mkdir(parents=True, exist_ok=True)
    if any(stage.iterdir()):
        parser.error('--stage must be empty')
    project(stage, args.cache)
    if args.zip:
        if not args.runtime or not args.sources:
            parser.error('--zip requires --runtime and --sources')
        external = ('libiomp5md.dll', 'libiompstubs5md.dll')
        shutil.copytree(args.runtime, stage / 'runtime',
                        ignore=shutil.ignore_patterns(*external, 'RUNTIME_VERIFICATION.json'))
        manifest = stage / 'runtime/RUNTIME_MANIFEST.json'
        inventory = read(manifest)
        inventory['recipient_preparation'] = {
            'origin': 'Official torch 2.7.1+cpu wheel, fixed ranges and SHA-256 in launcher',
            'files': ['ner/Lib/site-packages/torch/lib/' + name for name in external],
            'compressed_bytes': 701049, 'phase': 'before application startup on first run',
            'validation_scope': 'Builder smoke measured the prepared runtime with the original upstream DLLs.',
        }
        write(manifest, inventory)
        shutil.copytree(HERE / 'notices', stage / 'notices')
        for source in read(HERE / 'notices/corresponding-sources.json')['sources']:
            copy(args.sources / source['name'], stage / source['package_path'], source['sha256'])
        shutil.copyfile(HERE / '빠른 시작.txt', stage / '빠른 시작.txt')
        archive(stage, args.zip.resolve())
