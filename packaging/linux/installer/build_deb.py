"""Build the Ubuntu package from repository source and a pinned public DEB runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import assemble

PREFIX = Path('/opt/garim-capture')
PACKAGE = 'garim-capture'
VERSION = '0.1.2-1'
DEPENDENCIES = [
    'libc6 (>= 2.35)', 'libgcc-s1', 'libstdc++6', 'zlib1g', 'libzstd1',
    'libglib2.0-0t64', 'libdbus-1-3', 'libfontconfig1', 'libfreetype6',
    'libegl1', 'libgl1', 'libopengl0', 'libpulse0', 'libpipewire-0.3-0t64',
    'libx11-6', 'libx11-xcb1', 'libxext6', 'libxrender1', 'libxrandr2',
    'libxcb1', 'libxcb-cursor0', 'libxcb-icccm4', 'libxcb-image0',
    'libxcb-keysyms1', 'libxcb-randr0', 'libxcb-render0', 'libxcb-render-util0',
    'libxcb-shape0', 'libxcb-shm0', 'libxcb-sync1', 'libxcb-xfixes0', 'libxcb-xkb1',
    'libxkbcommon0', 'libxkbcommon-x11-0', 'libwayland-client0',
    'libwayland-cursor0', 'libwayland-egl1', 'libgssapi-krb5-2',
    'libdrm2', 'libexpat1', 'xdg-desktop-portal',
]


def digest(path, algorithm='sha256'):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    path.chmod(mode)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-deb', type=Path, required=True, help='Pinned public Ubuntu DEB; never modified')
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != 'linux':
        parser.error('Build on Ubuntu amd64 with dpkg-deb')
    OUT = args.output_dir.absolute()
    OUT.mkdir(parents=True, exist_ok=True)
    args.work = args.work.absolute()
    args.work.mkdir(parents=True, exist_ok=False)
    donor_sha = digest(args.base_deb)
    candidates = [json.loads((ROOT / name).read_text())['linux'] for name in
                  ('packaging/runtime-donors.json', 'packaging/source-releases.json')]
    donor_spec = next((item for item in candidates if item['sha256'] == donor_sha
                       and item['bytes'] == args.base_deb.stat().st_size), None)
    if donor_spec is None:
        raise ValueError('Public runtime donor size/SHA-256 differs')
    donor = args.work / 'donor'
    subprocess.run(['dpkg-deb', '--extract', str(args.base_deb), str(donor)], check=True)
    bundle = donor / str(PREFIX).lstrip('/')
    stage = args.work / 'stage'
    app = stage / str(PREFIX).lstrip('/')
    assemble.assemble('linux', app, bundle)
    manifest, _ = assemble.verified_files('linux')
    for name in ('runtime', 'notices'):
        shutil.copytree(bundle / name, app / name, dirs_exist_ok=True, symlinks=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name, item in (manifest['files'] | manifest.get('external_files', {})).items():
        if digest(app / name) != item['sha256'] or (app / name).stat().st_size != item['bytes']:
            raise ValueError('Staged source/asset differs: ' + name)
    # Keep portable CPython, installed wheels and their original licenses together.
    paths = {}
    for role in ('gui', 'ocr', 'ner'):
        env = app / 'runtime' / role
        python = env / 'bin/python'
        if not python.is_symlink() or os.readlink(python) != '../../python/bin/python3.12':
            raise ValueError('Unexpected public Python link: ' + str(python))
        write(env / 'pyvenv.cfg',
              f'home = {PREFIX}/runtime/python/bin\n'
              'include-system-site-packages = false\nversion = 3.12.16\n'
              f'executable = {PREFIX}/runtime/python/bin/python3.12\n')
        paths[role] = str(PREFIX / 'runtime' / role / 'bin/python')
    write(app / 'runtime/linux-paths.json', json.dumps(paths, indent=2) + '\n')
    write(stage / 'usr/bin/garim-capture',
          '#!/bin/sh\nset -eu\nunset PYTHONHOME PYTHONPATH\n'
          'export PYTHONDONTWRITEBYTECODE=1\n'
          f'exec {PREFIX}/runtime/python/bin/python3.12 -E -s -B '
          f'{PREFIX}/src/linux/runtime/launcher.py "$@"\n', 0o755)
    write(stage / 'usr/share/applications/org.capturemasking.Garim.desktop',
          '[Desktop Entry]\nType=Application\nVersion=1.5\n'
          'Name=Garim Capture\nName[ko]=가림캡처\n'
          'Comment=Capture and redact personal information locally\n'
          'Comment[ko]=화면과 PNG 이미지의 개인정보를 확인하고 가립니다\n'
          'Exec=/usr/bin/garim-capture\nTryExec=/usr/bin/garim-capture\n'
          'Icon=org.capturemasking.Garim\nTerminal=false\n'
          'Categories=Graphics;\nStartupNotify=true\n'
          'Keywords=capture;privacy;mask;캡처;가림;\n')
    write(stage / 'usr/share/icons/hicolor/scalable/apps/org.capturemasking.Garim.svg',
          '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
          '<rect x="4" y="4" width="120" height="120" rx="28" fill="#4f46c6"/>'
          '<rect x="25" y="30" width="78" height="68" rx="8" fill="white"/>'
          '<path d="M37 45h54M37 83h34" stroke="#c4c1f3" stroke-width="6"/>'
          '<rect x="33" y="55" width="62" height="16" rx="2" fill="#252443"/>'
          '</svg>\n')
    write(app / 'INSTALLER.txt',
          '가림캡처 Ubuntu 패키지 0.1.2\n\n'
          '앱 메뉴에서 가림캡처를 검색해 실행하세요. Python 설치와 setup_linux.py 실행은 필요 없습니다.\n'
          '소스는 src/linux의 기능별 폴더에 있습니다. 기존 GUI/분석 동작과 모델은 유지했습니다.\n'
          'Python 3.12.16, CPU 실행 환경, 모델과 Noto 폰트를 함께 포함합니다.\n'
          '이미지와 분석 중간 자료는 사용자 홈의 기존 세션 경로에서 처리됩니다.\n'
          '설치/삭제 시 사용자 홈의 파일, 클립보드, 원본 이미지에 접근하지 않습니다.\n'
          '제거: Ubuntu 앱 관리 또는 sudo apt remove garim-capture\n'
          '이전 Windows용 기록과 소스 README의 수동 설치 절차는 이 패키지 설치에 필요하지 않습니다.\n'
          '전체 설치 검증/버전/출처는 함께 제공한 설치 안내와 증거를 확인하세요.\n')
    prior_origin = json.loads((bundle / 'runtime/PACKAGE_ORIGIN.json').read_text())
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    notices = {
        'source_manifest': manifest,
        'python_origin': prior_origin['python_origin'],
        'source_commit': commit, 'runtime_donor': donor_spec,
        'package': PACKAGE, 'version': VERSION,
        'notes': 'Unmodified installed wheel files and their .dist-info licenses retained. '
                 'No static Qt linking; bundled libraries remain separately replaceable.',
    }
    write(app / 'runtime/PACKAGE_ORIGIN.json', json.dumps(notices, indent=2) + '\n')
    shutil.copyfile(Path(__file__).parent / 'SOURCE_AND_LICENSE.md', app / 'notices/PACKAGE_SCOPE.md')
    shutil.copyfile(ROOT / 'LICENSE', app / 'LICENSE')
    shutil.copyfile('/usr/share/common-licenses/LGPL-2.1',
                    app / 'notices/upstream/LGPL-2.1-FFmpeg.txt')
    write(stage / 'usr/share/doc/garim-capture/copyright',
          'Local capture-masking package. Application sources are included in /opt/garim-capture.\n'
          'Current Linux package scope and source links: /opt/garim-capture/notices/PACKAGE_SCOPE.md.\n'
          'Original project, model and font notices: /opt/garim-capture/notices and assets/fonts.\n'
          'Python distribution and bundled dependency licenses: /opt/garim-capture/runtime/python.\n'
          'Wheel license files: /opt/garim-capture/runtime/{gui,ocr,ner}/lib/python3.12/site-packages.\n'
          'Package origin and exact application file hashes: runtime/PACKAGE_ORIGIN.json.\n'
          'The project code is MIT licensed; third-party components retain their individual terms.\n')
    # Normalize copied file modes; retain executable binaries and native helper executables.
    size = 0
    for path in stage.rglob('*'):
        if path.is_symlink():
            target = (path.parent / os.readlink(path)).resolve()
            assert target.is_relative_to(stage.resolve()), ('escaping symlink', path, target)
        elif path.is_dir():
            path.chmod(0o755)
        elif path.is_file():
            size += path.stat().st_size
            path.chmod(0o755 if path.stat().st_mode & 0o111 else 0o644)
    control = stage / 'DEBIAN'
    control.mkdir()
    write(control / 'control',
          f'Package: {PACKAGE}\nVersion: {VERSION}\nArchitecture: amd64\n'
          'Maintainer: capture-masking local project\nSection: graphics\nPriority: optional\n'
          f'Installed-Size: {(size + 1023) // 1024}\nDepends: {", ".join(DEPENDENCIES)}\n'
          'Recommends: xdg-desktop-portal-gnome\n'
          'Description: Local screenshot privacy masking with bundled CPU Python runtime\n'
          ' Includes Python 3.12, OCR and Korean name models. Launch Garim Capture\n'
          ' from the application menu after installation. No pip or Python setup needed.\n')
    md5 = []
    for path in sorted(stage.rglob('*')):
        if path.is_file() and not path.is_symlink() and not path.is_relative_to(control):
            md5.append(digest(path, 'md5') + '  ' + path.relative_to(stage).as_posix())
    write(control / 'md5sums', '\n'.join(md5) + '\n')
    archive = OUT / f'{PACKAGE}_{VERSION}_amd64.deb'
    assert not archive.exists(), archive
    subprocess.run(['dpkg-deb', '--root-owner-group', '-Zzstd', '-z3', '--threads-max=2',
                    '--build', str(stage), str(archive)], check=True)
    report = dict(package=PACKAGE, version=VERSION, archive=archive.name,
                  sha256=digest(archive), bytes=archive.stat().st_size,
                  installed_bytes=size, application_source_files_verified=len(manifest['files']),
                  python='3.12.16', architecture='amd64', prefix=str(PREFIX),
                  maintainer_scripts=False, source_commit=commit,
                  source_layout='src/linux', runtime_donor_sha256=donor_spec['sha256'])
    write(OUT / 'evidence/build.json', json.dumps(report, indent=2) + '\n')
    write(OUT / (archive.name + '.sha256'), report['sha256'] + '  ' + archive.name + '\n')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
