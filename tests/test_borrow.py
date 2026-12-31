"""The borrowed screen: which programs want it, the prompt in the pad, the DM
lending its display, and the root script, with stand-ins for the console."""

import json
import os
import select
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from idaios import borrow
from idaios.borrow import client, programs, runner

INSTALL = Path(__file__).parent.parent / 'install'


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(tmp_path))
    monkeypatch.setenv('HOME', str(tmp_path))
    return borrow.runtime()


# ------------------------------------------------------------------ which programs
@pytest.fixture
def apps(tmp_path, monkeypatch):
    d = tmp_path / 'data' / 'applications'
    d.mkdir(parents=True)
    monkeypatch.setattr(programs, '_folders', lambda: [d])

    def add(name, exec_, **more):
        extra = ''.join(f'{k}={v}\n' for k, v in more.items())
        (d / f'{name}.desktop').write_text(
            f'[Desktop Entry]\nType=Application\nExec={exec_}\n{extra}\n[Desktop Action new]\nExec=other --new\n'
        )

    return add


def test_desktop_programs(apps):
    apps('firefox_firefox', 'env BAMF_DESKTOP_FILE_HINT=/x.desktop /snap/bin/firefox %u')
    apps('writer', 'libreoffice --writer %U')
    apps('htop', 'htop', Terminal='true')
    apps('python', '/usr/bin/python3 /opt/tool.py')
    apps('snap', '/usr/bin/snap handle-link %u', NoDisplay='true')
    apps('report', 'ubuntu-report send')
    assert programs.title('firefox') == 'Firefox'
    assert programs.title('libreoffice') == 'Libreoffice'
    for name in ('htop', 'python3', 'snap', 'ubuntu-report', 'env', 'other', 'ls'):
        assert programs.title(name) is None, name


def test_only_prints():
    assert programs.only_prints(['--version']) and not programs.only_prints(['https://a.b'])


def test_shell_hands_over_only_on_its_own_screen(sh, apps, monkeypatch):
    class Tty:
        def isatty(self):
            return True

    apps('firefox', 'firefox %u')
    for name in ('DISPLAY', 'WAYLAND_DISPLAY'):
        monkeypatch.delenv(name, raising=False)
    s, tty = sh.shell, Tty()
    s.under_dm = True
    assert s.wants_screen('/usr/bin/firefox', [], tty, tty)
    assert not s.wants_screen('/usr/bin/firefox', ['--version'], tty, tty)
    assert not s.wants_screen('/usr/bin/ls', [], tty, tty)
    s.remote = object()
    assert not s.wants_screen('/usr/bin/firefox', [], tty, tty)
    s.remote = None
    monkeypatch.setenv('WAYLAND_DISPLAY', 'wayland-0')
    assert not s.wants_screen('/usr/bin/firefox', [], tty, tty)


def test_borrow_command_errors(sh):
    sh('borrow')
    assert 'which program' in sh.errors


# ------------------------------------------------------------------ the runner
def test_output_like_idaios(run_dir):
    want = {'output': 'DSI-1', 'mode': None, 'rotation': 90, 'scale': 1.5}
    assert runner.output_commands(want, ['DSI-1']) == ['output DSI-1 enable transform 90 scale 1.5']
    want = {'output': 'HDMI-A-1', 'mode': [1920, 1080], 'rotation': 0, 'scale': 1.0}
    assert runner.output_commands(want, ['DSI-1', 'HDMI-A-1']) == [
        'output HDMI-A-1 enable mode 1920x1080 transform normal scale 1',
        'output DSI-1 disable',
    ]
    # never switch every screen off
    assert runner.output_commands(want, ['DSI-1']) == ['output * scale 1']


class FakeSway:
    def __init__(self):
        self.open = [7]
        self.said = []

    def windows(self):
        return self.open

    def command(self, text):
        self.said.append(text)


@pytest.fixture
def run(run_dir, monkeypatch):
    borrow.write_json(borrow.request(), {'argv': ['/bin/firefox'], 'cwd': '/', 'env': {}})
    r = runner.Runner()
    r.sway, r.owner = FakeSway(), object()
    clock = [1000.0]
    monkeypatch.setattr(runner.time, 'monotonic', lambda: clock[0])
    r.clock = clock

    def after(seconds):
        clock[0] += seconds
        r.look()
        return r.stop

    r.after = after
    return r


class Child:
    def __init__(self, code=None):
        self.returncode = code

    def poll(self):
        return self.returncode


def test_ends_with_the_program(run):
    child = Child()
    run.children = [child]
    assert not run.after(1)
    child.returncode, run.sway.open = 0, []
    assert not run.after(1)
    assert run.after(runner.LINGER + 1)


def test_program_that_hands_over_to_another(run):
    run.children, run.sway.open = [Child(0)], []
    run.after(1)
    run.sway.open = [9]
    assert not run.after(60)


def test_quit_lets_it_ask(run):
    run.children = [Child()]
    run.quit(force=False)
    assert run.sway.said == ['[con_id=7] kill']
    assert not run.after(60)
    run.sway.open = []  # closed, though the process stays on
    run.after(0.1)
    assert run.after(3)


def test_quit_by_force(run):
    run.children = [Child()]
    run.quit(force=True)
    assert run.after(4)


# ------------------------------------------------------------------ the prompt
class Pad:
    """The client on a terminal, with this test as the runner."""

    def __init__(self, tmp_path, env):
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.master, slave = os.openpty()
        code = (
            'import sys; from idaios.borrow import client, HELPER; client.installed = lambda: True; '
            "client.QUIT_TIME = 0.3; sys.argv[1:] = ['/bin/firefox', 'a']; sys.exit(client.main())"
        )
        self.proc = subprocess.Popen(
            ['setsid', '-c', sys.executable, '-c', code],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=tmp_path,
            env=env,
        )
        os.close(slave)
        self.text, self.buf = '', b''

    def see(self, what, timeout=10):
        end = time.monotonic() + timeout
        while what not in self.text and time.monotonic() < end:
            if select.select([self.master], [], [], 0.1)[0]:
                try:
                    self.text += os.read(self.master, 65536).decode()
                except OSError:
                    break
        assert what in self.text, self.text
        self.text = self.text.split(what, 1)[1]

    def serve(self):
        self.listener.bind(str(borrow.socket_path()))
        self.listener.listen()
        self.conn = self.listener.accept()[0]
        self.conn.settimeout(10)

    def told(self):
        while b'\n' not in self.buf:
            self.buf += self.conn.recv(4096)
        line, self.buf = self.buf.split(b'\n', 1)
        return json.loads(line)

    def type(self, text):
        os.write(self.master, text.encode())


@pytest.fixture
def pad(run_dir, tmp_path):
    env = {
        **os.environ,
        'IDAIOS_DM': 'idaios-tok',
        'PYTHONPATH': str(INSTALL.parent),
        'TERM': 'dumb',
        'MY_OWN': '1',
    }
    p = Pad(tmp_path, env)
    yield p
    p.proc.kill()
    p.proc.wait()
    os.close(p.master)


NOTE = '\x1b]idaios;idaios-tok;dm;BORROW\x07'


def test_prompt(pad, tmp_path, run_dir):
    pad.see('Ctrl+E comes back here')
    pad.see(NOTE)
    req = json.loads(borrow.request().read_text())
    assert req['argv'] == ['/bin/firefox', 'a'] and req['env']['MY_OWN'] == '1'
    assert 'IDAIOS_DM' not in req['env'] and 'TERM' not in req['env']
    pad.serve()
    assert pad.told() == {'owner': True}
    pad.see('Firefox> ')
    pad.type('\n')  # Return alone goes back to it
    pad.see(NOTE)
    pad.see('Firefox> ')
    (tmp_path / 'page.html').touch()
    pad.type('page.html --private https://x.y/z\n')
    assert pad.told() == {'open': [str(tmp_path / 'page.html'), '--private', 'https://x.y/z']}
    pad.see(NOTE)
    borrow.write_json(borrow.screen(), {'screen': 'DSI-1', 'scale': 1.5})
    pad.type('scale 9\n')
    pad.see('from 1 to 3')
    pad.type('scale 2\n')
    pad.see('2 times')
    assert json.loads(borrow.screen().read_text())['scale'] == 2
    assert 'appscale@dsi-1 = 2' in (tmp_path / 'user_data/dm/settings').read_text()
    pad.type('quit\n')
    assert pad.told() == {'quit': True, 'force': False}
    pad.see('still open')
    pad.conn.sendall(b'{"say": "oops", "ended": 3}\n')
    pad.see('oops')
    assert pad.proc.wait(10) == 3


def test_refusal_is_shown(pad):
    pad.see(NOTE)
    borrow.refusal().write_text('The screen could not be lent: no')
    pad.see('could not be lent')
    assert pad.proc.wait(10) == 1


def test_ctrl_z_help_and_quit_by_force(pad):
    pad.see(NOTE)
    pad.serve()
    pad.told()
    pad.see('Firefox> ')
    pad.type('help\n')
    pad.see('QUIT -F without asking')
    pad.see('Firefox> ')
    pad.type("don't panic\n")  # half a quotation is taken as it is
    assert pad.told() == {'open': ["don't", 'panic']}
    pad.see('Firefox> ')
    pad.type('\x04')  # a bare terminal's end of file; in a pad it is Ctrl+Z
    assert pad.told() == {'quit': True, 'force': False}
    pad.see('still open')
    pad.see('Firefox> ')
    pad.type('quit -f\n')
    assert pad.told() == {'quit': True, 'force': True}
    pad.conn.sendall(b'{"ended": 0}\n')
    assert pad.proc.wait(10) == 0


def test_ended_without_a_word(pad):
    pad.see(NOTE)
    pad.serve()
    pad.told()
    pad.see('Firefox> ')
    pad.conn.close()
    pad.see('Firefox is gone.')
    assert pad.proc.wait(10) == 1


def test_ended_before_it_knew_the_pad(pad):
    pad.see(NOTE)
    pad.serve()
    pad.told()
    pad.see('Firefox> ')
    borrow.refusal().write_text('Firefox could not start: no.')
    pad.conn.close()
    pad.see('Firefox could not start: no.')
    assert pad.proc.wait(10) == 1


@pytest.fixture
def told_dm(run_dir, tmp_path, monkeypatch):
    """How often the DM was asked for the display, by a client in this process."""
    asked = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(client, 'installed', lambda: True)
    monkeypatch.setattr(client.Client, 'ask_dm', staticmethod(lambda: asked.append(1)))
    return asked


@pytest.fixture
def running(run_dir):
    """Firefox has the borrowed screen already."""
    borrow.write_json(borrow.request(), {'argv': ['/bin/firefox'], 'cwd': '/', 'env': {}})
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(borrow.socket_path()))
        listener.listen()
        yield listener


def heard(listener):
    conn = listener.accept()[0]
    with conn, conn.makefile() as f:
        return json.loads(f.readline())


def test_a_second_firefox_opens_in_the_first(told_dm, running, tmp_path):
    (tmp_path / 'page.html').touch()
    assert client.Client('/bin/firefox', ['page.html', 'https://x.y/z']).run() == 0
    assert heard(running) == {'open': [str(tmp_path / 'page.html'), 'https://x.y/z'], 'new': False}
    assert client.Client('/usr/bin/firefox', []).run() == 0
    assert heard(running) == {'open': [], 'new': True}
    assert len(told_dm) == 2


def test_only_one_program_has_the_screen(told_dm, running, capsys):
    assert client.Client('/bin/xclock', []).run() == 1
    assert 'Firefox has the borrowed screen.  QUIT at its prompt' in capsys.readouterr().err
    assert not told_dm


def test_says_what_to_install(run_dir, monkeypatch, capsys):
    monkeypatch.setattr(client, 'installed', lambda: False)
    assert client.Client('/bin/firefox', []).run() == 1
    assert 'install.sh --apps' in capsys.readouterr().err
    assert not borrow.request().exists()


def test_does_not_wait_for_ever(told_dm, monkeypatch, capsys):
    monkeypatch.setattr(client, 'START_TIME', 0.2)
    assert client.Client('/bin/firefox', []).run() == 1
    assert 'Firefox did not start.' in capsys.readouterr().err and told_dm


# ------------------------------------------------------------------ the DM
@pytest.fixture
def dm(run_dir, tmp_path, monkeypatch):
    import pygame
    import pygame.freetype

    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm import screen
    from idaios.dm.displays import Output
    from idaios.dm.main import Shown

    panel = Output('card1', 'DSI-1', True, (720, 1280), 1)

    def take():
        return Shown(pygame.display.set_mode((720, 1280)), 'DSI-1', panel, 90, True, False)

    first = take()
    d = screen.DisplayManager(
        first.surface,
        require_login=False,
        rotation=90,
        fullscreen=True,
        scale='auto',
        screen_name='DSI-1',
    )
    d.shown, d.reopen = first, take
    front = tmp_path / 'front'
    front.write_text('tty1\n')
    monkeypatch.setattr(screen, 'FRONT', str(front))
    helper = tmp_path / 'helper'
    helper.write_text('#!/bin/sh\necho tty8 > ' + str(front) + '\n')
    helper.chmod(0o755)
    monkeypatch.setattr(borrow, 'HELPER', str(helper))
    sudo = tmp_path / 'bin' / 'sudo'
    sudo.parent.mkdir()
    sudo.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    sudo.chmod(0o755)
    monkeypatch.setenv('PATH', f'{sudo.parent}:{os.environ["PATH"]}')
    d.front, d.helper = front, helper
    d.pygame, d.lend = pygame, lambda: screen.lend(d)
    borrow.write_json(borrow.request(), {'argv': ['/bin/firefox']})
    yield d
    d.end_session()
    pygame.quit()


def test_lends_and_takes_back(dm):
    dm.execute('borrow')
    assert dm.lending
    seen = {}
    size = dm.screen.get_size(), dm.scale

    def meanwhile():
        time.sleep(0.4)
        seen['open'] = dm.pygame.display.get_init()
        seen['away'] = dm.away
        dm.front.write_text('tty1\n')

    t = threading.Thread(target=meanwhile)
    t.start()
    dm.lend()
    t.join()
    assert seen == {'open': False, 'away': True}
    assert not dm.away and not dm.lending and dm.pygame.display.get_init()
    assert (dm.screen.get_size(), dm.scale) == size
    dm.draw()
    assert json.loads(borrow.screen().read_text()) == {
        'screen': 'DSI-1',
        'output': 'DSI-1',
        'mode': None,
        'rotation': 90,
        'scale': 1.5,
        'timeout': 30,
        'lock': False,  # started without a log-in
    }


def test_comes_back_when_it_cannot_lend(dm):
    dm.helper.write_text('#!/bin/sh\necho no such unit >&2\nexit 1\n')
    dm.execute('borrow')
    dm.lend()
    assert not dm.away and 'no such unit' in borrow.refusal().read_text()


def test_a_full_screen_memory_ends_the_program_not_the_dm(dm, monkeypatch):
    from idaios.dm import screen

    monkeypatch.setattr(screen, 'ROOM_TIME', 0.1)
    dm.helper.write_text('#!/bin/sh\n')  # comes straight back
    asked = []
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(borrow.socket_path()))
    server.listen()

    def runner():
        conn = server.accept()[0]
        asked.append(json.loads(conn.makefile().readline()))

    t = threading.Thread(target=runner)
    t.start()
    dm.fits = lambda: bool(asked)
    dm.lend()
    t.join()
    server.close()
    assert asked[0]['quit'] and asked[0]['force'] and 'HELP BORROW' in asked[0]['why']
    assert not dm.away and 'Firefox was closed' in dm.dm_output


def test_never_opens_the_display_without_room(dm, monkeypatch):
    from idaios.dm import screen

    monkeypatch.setattr(screen, 'ROOM_TIME', 0.1)
    monkeypatch.setattr(screen, 'CLOSE_TIME', 0.1)
    dm.helper.write_text('#!/bin/sh\n')
    dm.fits, dm.reopen = lambda: False, lambda: pytest.fail('opened the display')
    with pytest.raises(dm.pygame.error, match='screen memory'):
        dm.lend()


def test_tryout(tmp_path, monkeypatch):
    from argparse import Namespace

    from idaios.dm import tryout

    info = tmp_path / 'meminfo'
    monkeypatch.setattr(tryout, 'MEMINFO', info)
    size = (720, 1280)
    assert not tryout.low(size)  # no such file
    info.write_text('CmaTotal:  0 kB\nCmaFree:  0 kB\n')
    assert not tryout.low(size)
    info.write_text('CmaTotal:  262144 kB\nCmaFree:  200000 kB\n')
    assert not tryout.low(size)
    info.write_text('CmaTotal:  65536 kB\nCmaFree:  2048 kB\n')
    assert tryout.low(size) and tryout.describe() == '2 MB free of 64 MB'

    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    ns = Namespace(display=None, mode=None, rotate=None)
    assert tryout.fits(ns)  # really opens one
    fake = tmp_path / 'python'
    monkeypatch.setattr(tryout.sys, 'executable', str(fake))
    for script, ok in (
        ('kill -SEGV $$', False),
        ('echo Cannot allocate memory >&2; exit 1', False),
        ('echo no such display >&2; exit 1', True),
    ):
        fake.write_text(f'#!/bin/sh\n{script}\n')
        fake.chmod(0o755)
        assert tryout.fits(ns) is ok


def test_shell_commands_wait_while_the_screen_is_lent(dm):
    dm.away = True
    dm.waiting_commands.append((dm.cur, 'scale 1'))
    dm.pump()
    assert dm.waiting_commands and dm.scale == 2
    dm.away = False
    dm.pump()
    assert dm.scale == 1


def test_not_from_a_window(dm):
    dm.reopen = None
    dm.execute('borrow')
    assert not dm.lending and 'window' in dm.dm_output and borrow.refusal().exists()


# ------------------------------------------------------------------ the root script
def root(tmp_path, *args, front='tty1', start=0):
    bin_ = tmp_path / 'rootbin'
    bin_.mkdir(exist_ok=True)
    (tmp_path / 'tty').write_text(front + '\n')
    script = (
        (INSTALL / 'idaios-app-root')
        .read_text()
        .replace('/sys/class/tty/tty0/active', str(tmp_path / 'tty'))
    )
    script = script.replace('/run/idaios', str(tmp_path / 'rundn'))
    (bin_ / 'app-root').write_text(script)
    log = tmp_path / 'log'
    log.write_text('')
    for name, body in (('chvt', f'echo tty$1 > {tmp_path}/tty'), ('systemctl', f'exit {start}')):
        (bin_ / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\n{body}\n')
        (bin_ / name).chmod(0o755)
    r = subprocess.run(
        ['sh', str(bin_ / 'app-root'), *args],
        capture_output=True,
        text=True,
        env={'PATH': f'{bin_}:{os.environ["PATH"]}'},
    )
    return r.returncode, log.read_text().splitlines()


def test_root_show_and_hide(tmp_path):
    assert root(tmp_path, 'show', front='tty3') == (
        0,
        ['chvt 8', 'systemctl start idaios-app.service'],
    )
    assert root(tmp_path, 'hide', front='tty8') == (0, ['chvt 3'])
    assert root(tmp_path, 'ended', front='tty2') == (0, [])  # never away from another console


def test_root_goes_back_if_it_does_not_start(tmp_path):
    code, log = root(tmp_path, 'show', start=1)
    assert code == 1 and log[-1] == 'chvt 1'


def test_root_refuses_anything_else(tmp_path):
    assert root(tmp_path, 'show', 'x') == (2, [])
