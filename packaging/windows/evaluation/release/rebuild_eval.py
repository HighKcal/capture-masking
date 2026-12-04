"""Reassemble this deployment source using a SHA-pinned published runtime ZIP.

Requires CPython 3.12 on Windows and the system .NET Framework x64 compiler.
No model download, dependency installation, source relocation or lock relaxation.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA = '2575abfe5d6b1a6bc3e49fa0c038b605020e82a2930d0ad99f61a88299de0adb'

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-zip', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path, help='New temporary compilation directory')
    args = parser.parse_args()
    mapping = json.loads((ROOT / 'release/source-runtime-map.json').read_text(encoding='utf-8'))
    if digest(args.base_zip) not in {BASE_SHA, mapping['zip_sha256']}:
        raise ValueError('Runtime donor is neither the published evaluation ZIP nor the verified RC1 ZIP')
    if args.output.exists() or args.work.exists():
        raise FileExistsError('Output and work paths must be new')
    replacements = {}
    for item in mapping['source_file_mappings']:
        source = ROOT / item['source']
        if digest(source) != item['sha256'] or source.stat().st_size != item['bytes']:
            raise ValueError('Source differs from this evaluation revision: ' + item['source'])
        replacements[item['zip_member']] = source.read_bytes()
    index = ROOT / 'application.sha256'
    if digest(index) != mapping['application_sha256']:
        raise ValueError('Application index differs')
    for line in index.read_text(encoding='utf-8').splitlines():
        expected, name = line.split('  ', 1)
        if digest(ROOT / name) != expected:
            raise ValueError('Application pin differs: ' + name)
    args.work.mkdir(parents=True)
    template = (ROOT / 'release/launcher.cs').read_text(encoding='utf-8')
    bound = template.replace('__INDEX_SHA__', digest(index))
    if bound != (ROOT / 'release/launcher.bound.cs').read_text(encoding='utf-8-sig'):
        raise ValueError('Bound launcher source differs from template plus index digest')
    cs = args.work / 'launcher.cs'
    cs.write_text(bound, encoding='utf-8-sig')
    exe = args.work / '가림캡처.exe'
    compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
                    '/reference:System.Windows.Forms.dll', '/out:' + str(exe), str(cs)], check=True)
    replacements['가림캡처.exe'] = exe.read_bytes()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Keep unrelated compressed records byte-for-byte, including their metadata.
    # The strict input ZIP pin makes the CPython 3.12 ZIP layout unambiguous.
    with zipfile.ZipFile(args.base_zip) as src, args.base_zip.open('rb') as raw:
        infos = src.infolist()
        with zipfile.ZipFile(args.output, 'x') as dst:
            for i, info in enumerate(infos):
                entry = copy.copy(info)
                if info.filename in replacements:
                    data = replacements[info.filename]
                    # Preserve unchanged members even when their source is tracked.
                    if hashlib.sha256(src.read(info)).digest() != hashlib.sha256(data).digest():
                        dst.writestr(entry, data, compress_type=info.compress_type, compresslevel=5)
                        continue
                start = info.header_offset
                end = infos[i + 1].header_offset if i + 1 < len(infos) else src.start_dir
                raw.seek(start)
                entry.header_offset = dst.fp.tell()
                remaining = end - start
                while remaining:
                    chunk = raw.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise EOFError(info.filename)
                    dst.fp.write(chunk)
                    remaining -= len(chunk)
                dst.filelist.append(entry)
                dst.NameToInfo[entry.filename] = entry
                dst._didModify = True
                dst.start_dir = dst.fp.tell()
            dst.comment = src.comment
    with zipfile.ZipFile(args.output) as result:
        if result.testzip() is not None:
            raise ValueError('Output CRC failed')
    print(json.dumps(dict(zip=args.output.name, sha256=digest(args.output),
                          application_sha256=digest(index),
                          note='Compiler PE timestamp/MVID can change launcher and ZIP bytes.'), indent=2))

if __name__ == '__main__':
    main()
