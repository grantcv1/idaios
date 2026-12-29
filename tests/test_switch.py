"""Switching between IdaiOS and the desktop: the DM command, and the shell
scripts run against stand-ins for systemctl and friends."""

import os
import subprocess
from pathlib import Path

import pytest

INSTALL = Path(__file__).parent.parent / 'install'


@pytest.fixture
def dm(tmp_path, monkeypatch):
    pygame = pytest.importorskip('pygame')
    import pygame.freetype

    for name in ('DISPLAY', 'WAYLAND_DISPLAY'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('HOME', str(tmp_path))
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm import commands
    from idaios.dm.screen import DisplayManager

    monkeypatch.setattr(commands, 'DESKTOP_SWITCH', '/bin/true')
    d = DisplayManager(pygame.display.set_mode((1280, 1024)), require_login=False)
    yield d
    d.end_session()
    pygame.quit()


@pytest.mark.parametrize('name', ['aside', 'desktop'])
def test_aside_command(dm, name):
    dm.execute(name)
    assert dm.exit_action == 'desktop'


def test_desktop_keeps_unsaved_pads(dm, monkeypatch):
    class Unsaved:
        path = '/tmp/f.txt'

    monkeypatch.setattr(dm, 'unsaved', lambda: [Unsaved])
    dm.execute('aside')
    assert dm.exit_action is None and 'f.txt not saved' in dm.dm_output
    dm.execute('aside -f')
    assert dm.exit_action == 'desktop'


def test_desktop_when_not_set_up(dm, monkeypatch):
    from idaios.dm import commands

    monkeypatch.setattr(commands, 'DESKTOP_SWITCH', '/nonexistent')
    dm.execute('aside')
    assert dm.exit_action is None and 'set up' in dm.dm_output


def test_desktop_from_a_window(dm, monkeypatch):
    monkeypatch.setenv('WAYLAND_DISPLAY', 'wayland-0')
    dm.execute('aside')
    assert dm.exit_action is None and 'already' in dm.dm_output


# ------------------------------------------------------------------ the scripts
@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Commands that log their arguments; a session file per logged-in session."""
    bin_ = tmp_path / 'bin'
    bin_.mkdir()
    log = tmp_path / 'log'
    log.touch()
    sessions = tmp_path / 'sessions'
    sessions.mkdir()

    def make(name, body='exit 0'):
        f = bin_ / name
        f.write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\n{body}\n')
        f.chmod(0o755)

    for name in ('timeout', 'chvt', 'systemd-run', 'sudo', 'gnome-session-quit', 'zenity'):
        make(name)
    make('chown')
    monkeypatch.setenv('X11_DIR', str(tmp_path / 'x11'))
    make('systemctl', 'case "$*" in *is-active*graphical*) exit 3 ;; esac')
    # the wait: the desktop session ends during the second sleep
    make('sleep', f'n=$(grep -c "^sleep" {log}); [ "$n" -ge 2 ] && rm -f {sessions}/user; exit 0')
    make(
        'loginctl',
        f'case "$1" in list-users) echo "1000 grant" ;; list-sessions) ls {sessions} ;; *) cat {sessions}/$2 ;; esac',
    )
    monkeypatch.setenv('PATH', f'{bin_}:{os.environ["PATH"]}')
    for name in ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_CURRENT_DESKTOP'):
        monkeypatch.delenv(name, raising=False)

    class Fake:
        def __call__(self, script, *args):
            r = subprocess.run(
                [str(INSTALL / script), *args], capture_output=True, text=True, timeout=30
            )
            lines = [
                s
                for s in log.read_text().splitlines()
                if not s.startswith(('loginctl', 'chown')) and 'is-active' not in s
            ]
            return r.returncode, lines

    fake = Fake()
    fake.make, fake.sessions = make, sessions
    return fake


CONSOLE = [
    'systemctl stop display-manager.service',
    'chvt 1',
    'systemctl restart getty@tty1.service',
]


def test_root_to_desktop(fake):
    code, log = fake('idaios-switch-root', 'run', 'desktop')
    assert code == 0
    assert log[:3] == [
        'systemctl stop getty@tty1.service',
        'systemctl stop idaios-app.service',
        'systemctl start display-manager.service',
    ]
    assert 'chvt 1' not in log


@pytest.mark.parametrize('before', ['missing', 'wrong', 'link'])
def test_the_x11_directory_is_made_right_for_gnome(fake, tmp_path, before):
    x11, other = tmp_path / 'x11', tmp_path / 'other'
    other.mkdir(mode=0o700)
    if before == 'wrong':
        x11.mkdir(mode=0o755)
    elif before == 'link':
        x11.symlink_to(other)
    assert fake('idaios-switch-root', 'run', 'desktop')[0] == 0
    log = (tmp_path / 'log').read_text().splitlines()
    assert log.index(f'chown -h root:root {x11}') < log.index(
        'systemctl start display-manager.service'
    )
    assert not x11.is_symlink() and x11.stat().st_mode & 0o7777 == 0o1777
    assert other.stat().st_mode & 0o7777 == 0o700


def test_root_comes_back_if_the_desktop_fails(fake):
    fake.make('systemctl', 'case "$*" in *is-active*) exit 3 ;; esac')
    code, log = fake('idaios-switch-root', 'run', 'desktop')
    assert code == 1 and log[-3:] == CONSOLE


def test_leftover_desktop_session_is_ended_first(fake):
    fake.make('systemctl')  # graphical-session.target is still active
    code, log = fake('idaios-switch-root', 'run', 'desktop')
    assert code == 0
    assert log[2].startswith(
        'timeout 20 systemctl --user --machine=1000@.host stop graphical-session.target'
    )
    assert log[3] == 'systemctl start display-manager.service'


@pytest.mark.parametrize(
    'kind, starts', [('tty', True), ('', True), ('wayland', False), ('x11', False)]
)
def test_login_hook_leaves_desktop_logins_alone(tmp_path, kind, starts):
    text = (INSTALL / 'install.sh').read_text()
    hook = text.split("<<'HOOK'\n")[1].split('\nHOOK\n')[0]
    env = {'PATH': os.environ['PATH'], 'XDG_SESSION_TYPE': kind}
    r = subprocess.run(
        ['sh', '-c', 'tty() { echo /dev/tty1; }; dm() { echo DM; }\n' + hook],
        capture_output=True,
        text=True,
        env=env,
    )
    assert r.returncode == 0 and (r.stdout == 'DM\n') is starts, r.stderr


def test_root_waits_for_the_log_out(fake):
    (fake.sessions / 'user').write_text('Type=wayland\nClass=user\nState=active\n')
    (fake.sessions / 'greeter').write_text('Type=wayland\nClass=greeter\nState=active\n')
    (fake.sessions / 'ssh').write_text('Type=tty\nClass=user\nState=active\n')
    (fake.sessions / 'old').write_text('Type=wayland\nClass=user\nState=closing\n')
    code, log = fake('idaios-switch-root', 'run', 'idaios')
    assert code == 0 and log == ['sleep 1', 'sleep 1'] + CONSOLE


def test_root_stays_if_the_log_out_is_cancelled(fake):
    (fake.sessions / 'stays').write_text('Type=wayland\nClass=user\nState=active\n')
    code, log = fake('idaios-switch-root', 'run', 'idaios')
    assert code == 0 and set(log) == {'sleep 1'}


def test_root_refuses_anything_else(fake):
    code, log = fake('idaios-switch-root', 'desktop', '; reboot')
    assert code == 2 and log == []


def test_icon_logs_out_through_gnome(fake, monkeypatch):
    monkeypatch.setenv('WAYLAND_DISPLAY', 'wayland-0')
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'ubuntu:GNOME')
    code, log = fake('idaios-switch', 'idaios')
    assert code == 0
    assert log == [
        'sudo -n /usr/local/sbin/idaios-switch-root idaios',
        'gnome-session-quit --logout',
    ]


def test_icon_says_when_it_cannot_switch(fake, monkeypatch):
    monkeypatch.setenv('WAYLAND_DISPLAY', 'wayland-0')
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'ubuntu:GNOME')
    fake.make('sudo', 'exit 1')
    code, log = fake('idaios-switch', 'idaios')
    assert code == 1 and log[-1].startswith('zenity --error')


def test_icon_asks_on_other_desktops(fake, monkeypatch):
    monkeypatch.setenv('DISPLAY', ':0')
    fake.make('zenity', 'exit 1')
    code, log = fake('idaios-switch', 'idaios')
    assert code == 0 and not any(s.startswith('sudo') for s in log)
