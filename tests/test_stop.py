"""Stopping dm from outside: Ctrl+C in its terminal, kill, the terminal closing."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip('pygame')
ROOT = Path(__file__).parent.parent


def until(cond, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def gone(pid):
    try:
        return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z'
    except OSError:
        return True


@pytest.mark.parametrize('sig', [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_stopped_from_outside(tmp_path, sig):
    (tmp_path / 'user_data').mkdir()
    (tmp_path / 'f.txt').write_text('one\n')
    (tmp_path / 'user_data/startup_dm').write_text(f"ce {tmp_path}/f.txt\nes 'precious '\n")
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    env |= {
        'HOME': str(tmp_path),
        'SDL_VIDEODRIVER': 'dummy',
        'IDAIOS_NODE_ID': '4e0',
        'PYTHONPATH': str(ROOT),
    }
    pid = tmp_path / 'pid'
    p = subprocess.Popen(
        [
            sys.executable,
            '-m',
            'idaios.dm.main',
            '--window',
            '--no-login',
            '--run',
            f"/bin/sh -c 'echo $$ > {pid}; exec sleep 300'",
        ],
        env=env,
        cwd=tmp_path,
        stderr=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        text=True,
    )
    try:
        assert until(lambda: pid.exists() and pid.read_text().strip()), (
            "the shell's program did not start"
        )
        p.send_signal(sig)
        time.sleep(0.01)
        p.send_signal(sig)  # an impatient second one
        err = p.communicate(timeout=20)[1]
    finally:
        p.kill()
    assert p.returncode == 128 + sig
    assert 'Traceback' not in err and 'unsaved changes are in' in err
    (kept,) = (tmp_path / 'user_data/dm/recover').iterdir()
    assert kept.read_text() == 'precious one\n'
    assert (tmp_path / 'f.txt').read_text() == 'one\n'
    assert until(lambda: gone(int(pid.read_text())), 5)  # the shell's program ended too
