"""Run a private GNOME/Wayland/PipeWire test desktop inside an existing Xvfb.

Use dbus-run-session around this script. No Windows-host surface is captured.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--output', required=True, type=Path)
parser.add_argument('--image', required=True, type=Path)
parser.add_argument('--baseline', required=True, type=Path)
parser.add_argument('--script', choices=('check_capture.py', 'check_capture_cancel.py'), default='check_capture.py')
parser.add_argument('--allow-test-screen', action='store_true', help='Click the previously inspected Share button in this private 1600x1000 test desktop only')
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=False)
private = Path(tempfile.mkdtemp(prefix='garim-gnome-'))
env = dict(os.environ, XDG_RUNTIME_DIR=str(private / 'run'), XDG_CONFIG_HOME=str(private / 'config'),
           XDG_DATA_HOME=str(private / 'data'), XDG_CACHE_HOME=str(private / 'cache'),
           XDG_CURRENT_DESKTOP='GNOME', XDG_SESSION_TYPE='wayland', GSETTINGS_BACKEND='memory',
           LIBGL_ALWAYS_SOFTWARE='1', MUTTER_DEBUG_DUMMY_MODE_SPECS='1600x1000',
           QT_MEDIA_BACKEND='ffmpeg')
for key in ('XDG_RUNTIME_DIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME'):
    Path(env[key]).mkdir(mode=0o700)
env.pop('WAYLAND_DISPLAY', None)
env.pop('QT_QPA_PLATFORM', None)
processes, logs = [], []


def start(name, command, environment):
    log = (args.output / (name + '.log')).open('w')
    logs.append(log)
    process = subprocess.Popen(command, env=environment, stdout=log, stderr=subprocess.STDOUT,
                               start_new_session=True)
    processes.append(process)
    return process


try:
    compositor = start('gnome', ['gnome-shell', '--nested', '--wayland', '--no-x11', '--wayland-display', 'garim-wayland'], env)
    end = time.monotonic() + 15
    while not (private / 'run/garim-wayland').exists() and time.monotonic() < end:
        if compositor.poll() is not None:
            raise RuntimeError('GNOME failed')
        time.sleep(.1)
    assert (private / 'run/garim-wayland').exists(), 'Wayland socket missing'
    env['WAYLAND_DISPLAY'] = 'garim-wayland'
    env['QT_QPA_PLATFORM'] = 'wayland'
    # Resize the nested compositor's outer X11 host window; this is a test display.
    time.sleep(2)
    tree = subprocess.check_output(['xwininfo', '-root', '-tree'], env=env, text=True)
    (args.output / 'outer-windows.txt').write_text(tree)
    found = subprocess.run(['xdotool', 'search', '--pid', str(compositor.pid)], env=env, text=True, capture_output=True)
    windows = found.stdout.split()
    if not windows:
        import re
        windows = [m[1] for line in tree.splitlines()
                   if (m := re.match(r'\s+(0x[0-9a-f]+).*?\s(\d+)x(\d+)\+', line))
                   and int(m[2]) >= 1000 and int(m[3]) >= 600]
    assert windows, tree
    for wid in windows:
        subprocess.run(['xdotool', 'windowsize', wid, '1600', '1000'], env=env, check=True)
    subprocess.run(['xdotool', 'windowfocus', windows[0], 'key', 'Escape'], env=env, check=True)
    subprocess.run(['dbus-update-activation-environment', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR',
                    'XDG_CURRENT_DESKTOP', 'XDG_SESSION_TYPE', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
                    'XDG_CACHE_HOME', 'GSETTINGS_BACKEND'], env=env, check=True)
    start('pipewire', ['pipewire'], env)
    start('wireplumber', ['wireplumber'], env)
    start('portal-gnome', ['/usr/libexec/xdg-desktop-portal-gnome'], env)
    start('portal', ['/usr/libexec/xdg-desktop-portal'], env)
    time.sleep(2)
    state = dict(display=env['DISPLAY'], xauthority=env.get('XAUTHORITY'), wayland=env['WAYLAND_DISPLAY'], runtime=str(private),
                 dbus=env['DBUS_SESSION_BUS_ADDRESS'], nested_windows=windows)
    (args.output / 'session.json').write_text(json.dumps(state, indent=2))
    test = start('test', [sys.executable, '-B', str(ROOT / 'tests' / args.script),
                         '--image', str(args.image), '--baseline', str(args.baseline),
                         '--output', str(args.output / 'capture')], env)
    print('Nested GNOME ready:', str(args.output), flush=True)
    # UI interaction comes from a test control file, so permission is never bypassed.
    command_file = args.output / 'input.json'
    deadline = time.monotonic() + 180
    permission_started = None
    permission_clicked = False
    while test.poll() is None and time.monotonic() < deadline:
        if args.allow_test_screen and (args.output / 'capture/capture.started').exists() and not permission_clicked:
            if permission_started is None:
                permission_started = time.monotonic()
            elif time.monotonic() - permission_started > 4:
                subprocess.run(['xdotool', 'mousemove', '1080', '289', 'click', '1'], env=env, check=True)
                permission_clicked = True
        if command_file.exists():
            command = json.loads(command_file.read_text())
            command_file.unlink()
            subprocess.run(['xdotool', *command], env=env, check=True)
        time.sleep(.1)
    if test.poll() is None:
        raise RuntimeError('Nested capture test timeout')
    raise SystemExit(test.returncode)
finally:
    for process in reversed(processes):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
    for process in reversed(processes):
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    for log in logs:
        log.close()
