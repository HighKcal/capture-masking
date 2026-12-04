"""Assemble repository source with runtimes and assets from a pinned public release.

No package installation or administrator action is performed. Windows obtains
the two original OpenMP DLLs from the same fixed ranges used by the release
launcher; Microsoft CRT must already be installed. Linux uses the portable
Python in the DEB and relocates only generated interpreter configuration.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import urllib.request
import zipfile
import zlib

import assemble

ROOT = assemble.ROOT
RELEASES = json.loads((ROOT / 'packaging/source-releases.json').read_text('utf-8'))
WHEEL = 'https://download.pytorch.org/whl/cpu/torch-2.7.1%2Bcpu-cp312-cp312-win_amd64.whl'
OPENMP = [
    ('libiomp5md.dll', 113945469, 681901, 1602416,
     '15e6f874a53cb54a8e266099c8da92484c6f50301d117f9a5443846e9ece90b5'),
    ('libiompstubs5md.dll', 114627429, 19148, 43888,
     '92be85f03b359588d69d68b090880551c222e4a3837b1d2dedede767c3b6be2f'),
]
VC_INSTALLER = ('https://download.visualstudio.microsoft.com/download/pr/'
    '78d061c5-9ef3-42ab-98ed-3309d1095dc4/'
    '9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_archive(path, record):
    if path.stat().st_size != record['bytes'] or digest(path) != record['sha256']:
        raise ValueError('Release size/SHA-256 differs: ' + str(path))


def safe_new(path):
    path = path.absolute()
    if path.exists() or path.is_symlink():
        raise FileExistsError('Choose a new path; existing files are preserved: ' + str(path))
    for parent in path.parents:
        if parent.is_symlink() or getattr(parent, 'is_junction', lambda: False)():
            raise ValueError('Redirected output parent: ' + str(parent))
    return path


def download(record, directory):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / record['filename']
    if target.exists():
        verify_archive(target, record)
        return target
    partial = safe_new(target.with_suffix(target.suffix + '.part'))
    print('Download: ' + record['url'], flush=True)
    with urllib.request.urlopen(record['url'], timeout=60) as response, partial.open('xb') as stream:
        received = 0
        while block := response.read(1024 * 1024):
            received += len(block)
            if received > record['bytes']:
                raise ValueError('Release response exceeds pinned size')
            stream.write(block)
    verify_archive(partial, record)
    partial.rename(target)
    return target


def unpack_windows(archive, target):
    with zipfile.ZipFile(archive) as package:
        seen = set()
        for item in package.infolist():
            name = item.filename.rstrip('/')
            assemble.relative(name)
            if name.casefold() in seen or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError('Duplicate or symlink ZIP entry: ' + name)
            seen.add(name.casefold())
        package.extractall(target)


def verify_output(os_name, output):
    mapping, _ = assemble.verified_files(os_name)
    for name, item in (mapping['files'] | mapping.get('external_files', {})).items():
        path = output / assemble.relative(name)
        if not path.is_file() or path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
            raise ValueError('Assembled source/asset differs: ' + name)
    return mapping


def windows_crt(output):
    # Check the same conservative floor and aliases as the published launcher.
    system = Path(os.environ['SystemRoot']) / 'System32'
    script = """$ErrorActionPreference='Stop'
$names='msvcp140','msvcp140_1','msvcp140_2','vcruntime140','vcruntime140_1','concrt140'
foreach ($name in $names) {
  $file=Join-Path ([Environment]::SystemDirectory) ($name+'.dll')
  if (!(Test-Path -LiteralPath $file)) { throw ('Missing '+$name) }
  if ($name -in @('msvcp140','vcruntime140')) {
    $v=[Diagnostics.FileVersionInfo]::GetVersionInfo($file)
    if ([version]::new($v.FileMajorPart,$v.FileMinorPart,$v.FileBuildPart,$v.FilePrivatePart) -lt [version]'14.44.35229.0') { throw ('Old '+$name) }
  }
}
"""
    check = subprocess.run(['powershell.exe', '-NoProfile', '-Command', script], capture_output=True)
    if check.returncode:
        raise RuntimeError('Install Microsoft Visual C++ v14 x64 >= 14.44.35229 first: ' + VC_INSTALLER)
    manifest = json.loads((output / 'runtime/RUNTIME_MANIFEST.json').read_text('utf-8'))
    source = system / 'msvcp140.dll'
    for relative in manifest['msvc_prerequisite']['recipient_crt_alias_targets']:
        target = output / 'runtime' / assemble.relative(relative)
        if target.exists():
            if digest(target) != digest(source):
                raise ValueError('Existing CRT alias differs; use a new source output: ' + relative)
        else:
            shutil.copyfile(source, target)
    return manifest


def prepare_windows(output):
    manifest = windows_crt(output)
    lib = output / 'runtime/ner/Lib/site-packages/torch/lib'
    for name, offset, compressed, expanded, expected in OPENMP:
        target = lib / name
        if target.exists():
            if target.stat().st_size != expanded or digest(target) != expected:
                raise ValueError('Existing OpenMP file differs: ' + name)
            continue
        end = offset + compressed - 1
        request = urllib.request.Request(WHEEL, headers={'Range': f'bytes={offset}-{end}'})
        with urllib.request.urlopen(request, timeout=60) as response:
            if (response.status != 206 or response.headers.get('Content-Range') != f'bytes {offset}-{end}/215985616'
                    or response.headers.get('Content-Length') != str(compressed)):
                raise ValueError('PyTorch server did not return the pinned byte range')
            raw = response.read(compressed + 1)
        data = zlib.decompress(raw, -15)
        if len(raw) != compressed or len(data) != expanded or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('OpenMP size/SHA-256 differs: ' + name)
        with target.open('xb') as stream:
            stream.write(data)
    probe = ('import importlib.metadata as m,json,sys; '
             'print(json.dumps({"python":".".join(map(str,sys.version_info[:3])), '
             '"packages":{n:m.version(n) for n in json.loads(sys.argv[1])}}))')
    result = {}
    for role, packages in manifest['roles'].items():
        expected = {p['name']: p['version'] for p in packages}
        actual = json.loads(subprocess.check_output([str(output / f'runtime/{role}/python.exe'), '-I', '-B', '-c', probe,
                                                    json.dumps(list(expected))], text=True))
        if actual != {'python': manifest['python'], 'packages': expected}:
            raise ValueError('Windows runtime versions differ: ' + role)
        result[role] = actual
    return result


def prepare_linux(output):
    python = output / 'runtime/python/bin/python3.12'
    version = subprocess.check_output([str(python), '-I', '-c', 'import platform;print(platform.python_version())'], text=True).strip()
    if version != '3.12.16':
        raise ValueError('Unexpected packaged Python: ' + version)
    paths = {}
    for role in ('gui', 'ocr', 'ner'):
        env = output / 'runtime' / role
        entry = env / 'bin/python'
        if entry.resolve() != python.resolve():
            raise ValueError('Runtime interpreter link differs: ' + role)
        (env / 'pyvenv.cfg').write_text(f'home = {python.parent}\ninclude-system-site-packages = false\n'
                                      f'version = {version}\nexecutable = {python}\n', encoding='utf-8')
        paths[role] = str(entry)
    (output / 'runtime/linux-paths.json').write_text(json.dumps(paths, indent=2) + '\n', encoding='utf-8')
    return json.loads(subprocess.check_output([str(python), '-B', str(output / 'verify_linux.py')], text=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=('windows', 'linux'), required=True)
    parser.add_argument('--archive', type=Path, help='Already downloaded pinned public ZIP/DEB; verified before extraction')
    parser.add_argument('--output', type=Path, help='New app folder; default .local/<platform> in this checkout')
    parser.add_argument('--runtime-only', action='store_true', help='Retry runtime preparation in a previously assembled folder')
    args = parser.parse_args()
    wanted_host = 'win32' if args.platform == 'windows' else 'linux'
    if sys.platform != wanted_host or platform.machine().lower() not in ('amd64', 'x86_64') or sys.version_info[:2] != (3, 12):
        parser.error('Run on the target x64 OS with Python 3.12')
    output = (args.output or ROOT / '.local' / args.platform).absolute()
    spec = RELEASES[args.platform]
    if not args.runtime_only:
        safe_new(output)
        donor = safe_new(output.with_name(output.name + '-release'))
        assemble.verified_files(args.platform)  # Fail before downloads/writes if repository source changed without its map.
        archive = args.archive.absolute() if args.archive else download(spec, ROOT / '.local/downloads')
        verify_archive(archive, spec)
        donor.mkdir(parents=True)
        print('Extracting verified release: ' + str(donor), flush=True)
        if args.platform == 'windows':
            unpack_windows(archive, donor)
            bundle = donor
        else:
            subprocess.run(['dpkg-deb', '--extract', str(archive), str(donor)], check=True)
            bundle = donor / 'opt/garim-capture'
        assemble.assemble(args.platform, output, bundle)
        for name in ('runtime', 'notices'):
            shutil.copytree(bundle / name, output / name, dirs_exist_ok=True, symlinks=True)
    mapping = verify_output(args.platform, output)
    versions = prepare_windows(output) if args.platform == 'windows' else prepare_linux(output)
    verify_output(args.platform, output)
    report = {'platform': args.platform, 'release': spec, 'source_version': mapping['version'],
              'source_files_verified': len(mapping['files']), 'external_files_verified': len(mapping.get('external_files', {})),
              'runtime_versions': versions, 'app_root': str(output),
              'scope': 'Runtime/source/assets prepared; GUI and actual inference are separate checks'}
    (output / 'runtime/SOURCE_SETUP.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
