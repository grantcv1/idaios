"""The installer's question about Chromium, which BROWSE needs."""

import os
import pty
import subprocess
from pathlib import Path

import pytest

TEXT = (Path(__file__).parents[1] / 'install/install.sh').read_text()
BLOCK = TEXT.split('- a browser for BROWSE\n')[1].split('\n# -----')[0]


@pytest.fixture
def ask(tmp_path):
    """Run that part of the installer: what it decided, what it said, and the answer kept."""
    kept = tmp_path / 'idaios/chromium'
    part = BLOCK.replace('/etc/idaios', str(kept.parent)).replace('/snap/bin', '/none')

    def run(typed=None, browser='', **settings):
        (tmp_path / 'bin').mkdir(exist_ok=True)
        if browser:
            (tmp_path / 'bin' / browser).symlink_to('/bin/true')
        for tool in ('mkdir', 'cat'):
            if not (tmp_path / 'bin' / tool).exists():
                (tmp_path / 'bin' / tool).symlink_to(f'/bin/{tool}')
        given = {'HEADLESS': 0, 'WSL': 0, 'CHROMIUM': '', **settings}
        start = 'set -euo pipefail\n' + ''.join(f'{k}="{v}"\n' for k, v in given.items())
        ours, theirs = pty.openpty()
        if typed is not None:
            os.write(ours, typed.encode())
        r = subprocess.run(
            ['/bin/bash', '-c', f'{start}{part}\necho "= $CHROMIUM"'],
            stdin=subprocess.DEVNULL if typed is None else theirs,
            capture_output=True,
            text=True,
            env={'PATH': str(tmp_path / 'bin')},
            timeout=20,
        )
        os.close(ours)
        os.close(theirs)
        assert r.returncode == 0, r.stderr
        return r.stdout.rpartition('= ')[2].strip(), r.stdout + r.stderr, kept.exists()

    return run


def test_no_is_the_default_and_is_asked_once(ask):
    chosen, said, kept = ask('\n')
    assert chosen == '0' and 'needs Chromium' in said and kept
    chosen, said, _ = ask('y\n')
    assert chosen == '0' and 'needs Chromium' not in said
    assert ask(CHROMIUM=1)[0] == '1'  # but the option still gets it


def test_yes_and_nobody_to_ask(ask):
    assert ask('y\n')[0] == '1'
    chosen, said, kept = ask(None)
    assert (chosen, said, kept) == ('0', '= 0\n', False)


@pytest.mark.parametrize(
    'case', [{'browser': 'google-chrome'}, {'HEADLESS': 1}, {'WSL': 1}, {'WSL': 1, 'CHROMIUM': 1}]
)
def test_not_where_it_is_of_no_use(ask, case):
    chosen, said, kept = ask('y\n', **case)
    assert chosen == '0' and 'needs Chromium' not in said and not kept
