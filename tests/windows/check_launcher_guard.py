"""Exercise the unmodified evaluation EXE's index guard in a disposable directory.

The deliberately invalid index fails before runtime/network preparation. Closes
only this test process's expected error dialog, then requires a failure exit.
"""
import argparse
import ctypes
from ctypes import wintypes as W
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=False)
    exe = args.work / '가림캡처.exe'
    shutil.copyfile(args.exe, exe)
    (args.work / 'application.sha256').write_bytes(b'deliberately-invalid-test-index\n')
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    user.EnumWindows.argtypes = [callback_type, W.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    user.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    user.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    process = subprocess.Popen([str(exe.resolve())], cwd=args.work.resolve(),
                               creationflags=subprocess.CREATE_NO_WINDOW)
    found = []
    @callback_type
    def inspect(hwnd, _):
        pid = W.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == process.pid:
            title = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(hwnd, title, 256)
            if title.value == '가림캡처 RC1':
                found.append(hwnd)
        return True
    until = time.monotonic() + 15
    try:
        while not found and process.poll() is None and time.monotonic() < until:
            user.EnumWindows(inspect, 0)
            time.sleep(.05)
        assert found, 'Expected integrity-error dialog not observed'
        user.PostMessageW(found[0], 0x0010, 0, 0)
        code = process.wait(timeout=10)
        assert code == 1, code
        assert not (args.work / 'runtime').exists()
        report = dict(status='pass', observed='original launcher rejected changed index',
                      exit_code=code, preparation_reached=False,
                      launcher_sha256=hashlib.sha256(exe.read_bytes()).hexdigest())
        (args.work / 'result.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2))
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)

if __name__ == '__main__':
    main()
