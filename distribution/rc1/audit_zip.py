"""Audit the finished ZIP, including packaged wheels' RECORD hashes and release pins."""
import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile


def verify(archive, inventory):
    hashes, lengths, seen = {}, {}, set()
    def markers_for(path):
        return {str(path).replace('\\', sep).lower().encode(charset)
                for sep in ('/', '\\', '\\\\') for charset in ('utf-8', 'utf-16-le')}
    personal = markers_for(Path.home())
    project = markers_for(Path(__file__).resolve().parents[2])
    extensions = {'.pyc', '.pyo', '.png', '.jpg', '.jpeg', '.bmp', '.gif', '.tiff',
                  '.log', '.dmp', '.venv', '.ttf', '.otf', '.sqlite', '.db', '.pem.key'}
    with ZipFile(archive) as content:
        for entry in content.infolist():
            name = entry.filename
            path = PurePosixPath(name)
            if (name.lower() in seen or name.startswith('/') or ':' in name or '\\' in name
                    or '..' in path.parts or path.suffix.lower() in extensions
                    or path.name in ('direct_url.json', 'pyvenv.cfg')
                    or {'__pycache__', '.git', 'sessions', 'evidence', 'test-data'}.intersection(path.parts)
                    or re.match(r'^(msvc[pr]|vcruntime|concrt|vcomp)\d+.*\.dll$', path.name, re.I)
                    or path.name.lower() in {'libiomp5md.dll', 'libiompstubs5md.dll'}):
                raise ValueError(f'Unexpected ZIP entry: {name}')
            seen.add(name.lower())
            # The attribution guide identifies the public project folder name.
            # User profile paths are disallowed throughout, including notices.
            markers = personal if name == 'notices/THIRD_PARTY_NOTICES.ko.md' else personal | project
            digest, leftover = hashlib.sha256(), b''
            with content.open(entry) as file:
                while chunk := file.read(1024 * 1024):
                    digest.update(chunk)
                    block = leftover + chunk.lower()
                    if any(marker in block for marker in markers):
                        raise ValueError(f'Build machine path in ZIP: {name}')
                    leftover = block[-256:]
            hashes[name], lengths[name] = digest.hexdigest(), entry.file_size
        for line in content.read('application.sha256').decode().splitlines():
            digest, name = line.split('  ', 1)
            if hashes.get(name) != digest:
                raise ValueError(f'Application manifest differs: {name}')
        def checked(item):
            name = item['package_path']
            if hashes.get(name) != item['sha256'] or ('bytes' in item and lengths.get(name) != item['bytes']):
                raise ValueError('Pinned asset differs: ' + name)
        sources = json.loads(content.read('notices/corresponding-sources.json'))['sources']
        for item in sources:
            checked(item)
        models = json.loads(content.read('notices/models-acquisition.json'))
        def inspect(items):
            if isinstance(items, dict):
                if 'package_path' in items and 'sha256' in items:
                    checked(items)
                else:
                    for item in items.values():
                        inspect(item)
            elif isinstance(items, list):
                for item in items:
                    inspect(item)
        inspect(models)
        missing = {f"runtime/ner/Lib/site-packages/{item['name']}" for item in models['intel_openmp_acquisition']['files']}
        records = entries = 0
        for name in hashes:
            if not re.fullmatch(r'runtime/[^/]+/Lib/site-packages/[^/]+\.dist-info/RECORD', name):
                continue
            records += 1
            prefix = PurePosixPath(name).parent.parent
            for rel, checksum, size in csv.reader(io.StringIO(content.read(name).decode('utf-8'))):
                key = (prefix / rel).as_posix()
                if key in missing:
                    continue
                if key not in hashes:
                    raise ValueError('Missing wheel member: ' + key)
                if checksum:
                    encoded = base64.urlsafe_b64encode(bytes.fromhex(hashes[key])).decode().rstrip('=')
                    if checksum != 'sha256=' + encoded or lengths[key] != int(size):
                        raise ValueError('Wheel digest differs: ' + key)
                    entries += 1
    inventory.write_text(''.join(f'{digest}  {name}\n' for name, digest in sorted(hashes.items())), encoding='utf-8')
    with archive.open('rb') as file:
        digest = hashlib.file_digest(file, 'sha256').hexdigest()
    return dict(zip=archive.name, bytes=archive.stat().st_size, sha256=digest, files=len(hashes),
                unpacked_bytes=sum(lengths.values()), longest_member=max(map(len, hashes)),
                wheel_records=records, checked_wheel_entries=entries, central_directory_and_crc='pass',
                developer_path_scan='pass', application_source_pins='pass', pinned_assets='pass',
                optional_component_dlls_in_zip=0, app_entry_sha256=hashes['experiments/gui-selection-v0/app.py'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.zip, args.report.with_suffix('.sha256'))
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(report)
