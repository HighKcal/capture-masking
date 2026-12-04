"""Start the real launcher and close its native window during real analysis."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--image', required=True, type=Path)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=False)
sessions = Path.home() / '.cache/capture-masking/linux-v0/sessions'
before = set(sessions.iterdir()) if sessions.exists() else set()
log = (args.output / 'launcher.log').open('w')
wm = subprocess.Popen(['openbox'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
process = None
try:
    time.sleep(.3)
    process = subprocess.Popen(['python3', str(ROOT / 'launch_linux.py'), '--image', str(args.image)],
                               stdout=log, stderr=subprocess.STDOUT)
    end = time.monotonic() + 20
    windows = []
    while time.monotonic() < end:
        assert process.poll() is None, 'launcher exited before opening a window'
        result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--pid', str(process.pid)],
                                capture_output=True, text=True)
        windows = result.stdout.split()
        if windows:
            break
        time.sleep(.1)
    assert windows, 'launcher window missing'
    time.sleep(2)
    subprocess.run(['xdotool', 'windowactivate', '--sync', windows[-1], 'key', 'alt+F4'], check=True)
    assert process.wait(timeout=20) == 0
    assert set(sessions.iterdir()) == before, 'launcher session was not cleaned'
    output = dict(result='passed', real_launcher=True, native_close=True, session_cleanup=True)
    (args.output / 'result.json').write_text(json.dumps(output, indent=2))
    print(json.dumps(output))
finally:
    if process is not None and process.poll() is None:
        process.terminate()
        process.wait(timeout=10)
    wm.terminate()
    wm.wait(timeout=10)
    log.close()
