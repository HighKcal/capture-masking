"""Verify the published source against the final evaluation ZIP without execution."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zip', type=Path, required=True)
    args = parser.parse_args()
    meta = json.loads((ROOT / 'release/source-runtime-map.json').read_text(encoding='utf-8'))
    with args.zip.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == meta['zip_sha256'], 'ZIP SHA-256 differs'
    with zipfile.ZipFile(args.zip) as content:
        assert content.testzip() is None, 'CRC failed'
        for item in meta['source_file_mappings']:
            data = (ROOT / item['source']).read_bytes()
            assert len(data) == item['bytes'] and sha(data) == item['sha256'], item['source']
            assert content.read(item['zip_member']) == data, item['zip_member']
        index = content.read('application.sha256')
        assert sha(index) == meta['application_sha256']
        app_files = 0
        for line in index.decode().splitlines():
            expected, name = line.split('  ', 1)
            assert sha(content.read(name)) == expected, name
            app_files += 1
        freeze = json.loads(content.read('experiments/account-field-link-v1/METHOD_FREEZE.json'))
        for name, expected in freeze['files'].items():
            assert sha(content.read(name)) == expected, name
        launcher = content.read('가림캡처.exe')
        assert sha(launcher) == meta['launcher_sha256']
        assert meta['application_sha256'].encode('utf-16-le') in launcher
        template = (ROOT / 'release/launcher.cs').read_text(encoding='utf-8')
        bound = (ROOT / 'release/launcher.bound.cs').read_text(encoding='utf-8-sig')
        assert template.replace('__INDEX_SHA__', meta['application_sha256']) == bound
        excluded = {'libiomp5md.dll', 'libiompstubs5md.dll', 'pyvenv.cfg', 'direct_url.json'}
        assert not any(Path(n).name in excluded for n in content.namelist())
    print(json.dumps(dict(status='pass', zip_sha256=meta['zip_sha256'],
                          matched_source_files=len(meta['source_file_mappings']),
                          application_files=app_files, frozen_method_files=len(freeze['files']),
                          crc='pass', launcher_binding='pass'), indent=2))

if __name__ == '__main__':
    main()
