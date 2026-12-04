"""Build the final Windows ZIP from verified source and a SHA-pinned runtime donor.

Requires Windows and CPython 3.12. No package/model download or pin relaxation.
The original donor is never modified. A fresh launcher binds the current app index.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import assemble

DONORS = {
    '2575abfe5d6b1a6bc3e49fa0c038b605020e82a2930d0ad99f61a88299de0adb': 'RC1',
    'a2002cdc777ea14a4d0e79a2a934d249e969ee67e56431cbc70349b4774ebf32': 'EVAL-20261123',
}
published = assemble.ROOT / 'packaging/windows/published-donors.json'
if published.is_file():
    DONORS.update(json.loads(published.read_text(encoding='utf-8')))
current_release = json.loads((assemble.ROOT / 'packaging/source-releases.json').read_text('utf-8'))['windows']
DONORS[current_release['sha256']] = current_release['filename']


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def overlay_zip(donor, output, replacements, retained):
    """Keep unchanged compressed records exactly, including third-party runtime."""
    with zipfile.ZipFile(donor) as src, donor.open('rb') as raw:
        infos = src.infolist()
        names = [info.filename for info in infos]
        if len(set(names)) != len(names):
            raise ValueError('Duplicate donor members')
        for name in names:
            assemble.relative(name.rstrip('/'))
        with zipfile.ZipFile(output, 'x') as dst:
            for i, info in enumerate(infos):
                if info.filename not in replacements and not retained(info.filename):
                    continue
                entry = copy.copy(info)
                data = replacements.get(info.filename)
                if data is not None and hashlib.sha256(src.read(info)).digest() != hashlib.sha256(data).digest():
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
            for name in sorted(set(replacements) - set(names)):
                assemble.relative(name)
                entry = zipfile.ZipInfo(name, date_time=(2026, 12, 4, 0, 0, 0))
                dst.writestr(entry, replacements[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=5)
            dst.comment = src.comment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-zip', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12):
        parser.error('Windows and CPython 3.12 are required')
    base_sha = digest(args.base_zip)
    if base_sha not in DONORS:
        raise ValueError('Runtime donor is not a verified RC1/evaluation ZIP')
    if args.output.exists() or args.work.exists():
        raise FileExistsError('Choose fresh output and work paths')
    manifest, source = assemble.verified_files('windows')
    replacements = {name.as_posix(): data for name, data in source.items()}
    application = {name: data for name, data in replacements.items()
                   if name.startswith(('src/', 'config/', 'assets/', 'models/'))}
    index = ''.join(hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
                    for name, data in sorted(application.items())).encode('utf-8')
    index_sha = hashlib.sha256(index).hexdigest()
    replacements['application.sha256'] = index
    template = (assemble.ROOT / 'packaging/windows/launcher.cs').read_text('utf-8-sig')
    if template.count('__INDEX_SHA__') != 1:
        raise ValueError('Unexpected launcher template')
    bound = template.replace('__INDEX_SHA__', index_sha)
    args.work.mkdir(parents=True)
    cs = args.work / 'launcher.cs'
    cs.write_text(bound, encoding='utf-8-sig', newline='')
    exe = args.work / '가림캡처.exe'
    compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
        '/reference:System.Windows.Forms.dll', '/out:' + str(exe), str(cs)], check=True)
    replacements['가림캡처.exe'] = exe.read_bytes()
    replacements['release/launcher.bound.cs'] = cs.read_bytes()
    replacements['release/launcher.cs'] = template.encode('utf-8')
    replacements['LICENSE'] = (assemble.ROOT / 'LICENSE').read_bytes()
    replacements['notices/PROJECT_LICENSE.md'] = (
        '# Project license\n\nThe capture-masking team source and documentation are licensed under the root MIT LICENSE. '
        'Third-party models, tokenizers, dictionaries, fonts and runtime libraries retain their individual terms. '
        'Earlier Windows notices are historical records; their statement that no project license was set describes the prior release.\n'
    ).encode('utf-8')
    replacements['README.md'] = (
        '# 가림캡처 Windows 0.1.2\n\n'
        '압축을 모두 풀고 가림캡처.exe를 실행하세요. 파일을 따로 옮기지 마세요. '
        '최초 실행은 엔진 DLL 준비 동의와 인터넷이 필요할 수 있고 Microsoft 런타임이 없으면 설치를 안내합니다. '
        '준비 후 이미지 분석은 CPU에서 로컬로 수행합니다.\n\n'
        '영역 캡처 또는 불투명 RGB/RGBA PNG를 열고 결과를 확인하세요. 개별 승인에서는 항목별 선택·해제가 가능합니다. '
        'ON·완전 자동 직접 캡처만 정상 처리 후 자동 복사하며, 파일 입력·OFF·개별 승인은 복사 버튼을 사용합니다. '
        '미탐·과잉 가림 가능성이 있으므로 공유 전 확인하세요.\n\n'
        '제품 소스는 src/windows 아래에 기능별로 배치되어 있습니다. '
        '현재 앱 파일과 런처의 대응은 release/FINAL_BUILD.json 및 application.sha256에 있습니다. '
        '이전 리팩터링과 평가 기록은 GitHub의 docs/history에서 볼 수 있습니다.\n\n'
        '소스·실행 안내: https://github.com/HighKcal/capture-masking\n'
        '프로젝트 MIT: LICENSE. 외부 구성요소: notices/THIRD_PARTY_NOTICES.ko.md. '
        '대응 소스 아카이브는 notices/sources/에 보존했습니다.\n'
    ).encode('utf-8')
    replacements['빠른 시작.txt'] = replacements['README.md']
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=assemble.ROOT, text=True).strip()
    record = {'schema': 'garim-windows-final-build-v1', 'source_version': manifest['version'], 'source_commit': commit,
        'original_manifest_sha256': manifest['original_manifest_sha256'], 'runtime_donor_sha256': base_sha,
        'application_sha256': index_sha, 'launcher_sha256': digest(exe),
        'application_files': {name: hashlib.sha256(data).hexdigest() for name, data in application.items()},
        'scope': 'Fresh launcher/index for final source; original models and third-party runtime retained'}
    replacements['release/FINAL_BUILD.json'] = (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    external = set(manifest.get('external_files', {}))
    retained = lambda name: name.startswith(('runtime/', 'notices/')) or name in external
    overlay_zip(args.base_zip, args.output, replacements, retained)
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None:
            raise ValueError('Output CRC failed')
        for name, expected in replacements.items():
            if archive.read(name) != expected:
                raise ValueError('Output replacement mismatch: ' + name)
        for name, expected in manifest.get('external_files', {}).items():
            with archive.open(name) as stream:
                value = hashlib.file_digest(stream, 'sha256').hexdigest()
            if value != expected['sha256']:
                raise ValueError('Model mismatch: ' + name)
        if any(name.endswith(('/libiomp5md.dll', '/libiompstubs5md.dll')) for name in archive.namelist()):
            raise ValueError('First-run acquired Intel DLLs must not be redistributed in this ZIP')
        count = len(archive.infolist())
        if any(name.startswith(('experiments/', 'validation/')) for name in archive.namelist()):
            raise ValueError('Historical runtime paths remained in output')
    report = dict(record, archive=args.output.name, archive_sha256=digest(args.output),
                  bytes=args.output.stat().st_size, members=count, crc='PASS', replacements_verified=len(replacements))
    (args.work / 'build.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    args.output.with_suffix(args.output.suffix + '.sha256').write_text(
        report['archive_sha256'] + '  ' + args.output.name + '\n', encoding='utf-8')
    print(json.dumps({key: report[key] for key in ('archive', 'archive_sha256', 'bytes', 'members', 'crc', 'replacements_verified')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
