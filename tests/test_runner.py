"""The part of the borrowed screen that runs the program: from its start to its
end, with stand-ins for Sway and for the programs around it."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from idaios import borrow
from idaios.borrow import runner

# As much of Sway as the runner uses.  The files beside it say which windows and
# outputs there are; ``asks`` is a program that asks something before it closes.
SWAY = r"""
import json, os, re, select, socket, struct, subprocess, sys
from pathlib import Path

here = Path(__file__).parent
if (here / 'broken').exists():
    sys.exit('no display')
listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
listener.bind(os.environ['SWAYSOCK'])
listener.listen()
for line in Path(sys.argv[2]).read_text().splitlines():
    if line.startswith('exec '):
        env = {**os.environ, 'WAYLAND_DISPLAY': 'wayland-7', 'DISPLAY': ':7'}
        subprocess.run(['sh', '-c', line[5:]], env=env, check=True)


def windows():
    return json.loads((here / 'windows').read_text())


def answer(kind, text):
    if kind == 3:
        return json.loads((here / 'outputs').read_text())
    if kind == 4:
        one = [{'id': n, 'type': 'con', 'pid': 1, 'nodes': []} for n in windows()]
        return {'id': 1, 'type': 'root', 'nodes': [
            {'id': 2, 'type': 'workspace', 'nodes': one[:1], 'floating_nodes': [
                {**w, 'type': 'floating_con'} for w in one[1:]]}]}
    with (here / 'said').open('a') as f:
        f.write(text + '\n')
    kill = re.fullmatch(r'\[con_id=(\d+)\] kill', text)
    if kill and not (here / 'asks').exists():
        left = [n for n in windows() if n != int(kill[1])]
        (here / 'new').write_text(json.dumps(left))
        (here / 'new').replace(here / 'windows')
    return [{'success': 'nonsense' not in text, 'error': 'what?'}]


conn = listener.accept()[0]
while head := conn.recv(14, socket.MSG_WAITALL):
    length, kind = struct.unpack('=II', head[6:])
    text = conn.recv(length, socket.MSG_WAITALL).decode() if length else ''
    body = json.dumps(answer(kind, text)).encode()
    conn.sendall(b'i3-ipc' + struct.pack('=II', len(body), kind) + body)
"""

#: The program.  It ends when its windows have been closed, or with a status.
XCLOCK = """#!/bin/sh
cd "$(dirname "$0")"
echo "$WAYLAND_DISPLAY $DISPLAY $MY_OWN $*" >> started
while [ ! -e status ] && [ "$(cat windows)" != "[]" ]; do sleep 0.05; done
[ -e status ] || exit 0
echo '[]' > windows
echo; echo 'no more time'
exit "$(cat status)"
"""

#: Says how it was called, and stays until it is ended.
STAYS = '#!/bin/sh\necho "$(basename "$0") $*" >> "$(dirname "$0")/called"\nexec sleep 100\n'

PANEL = {'name': 'DSI-1', 'active': True}
MONITOR = {'name': 'HDMI-A-1', 'active': True}


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(tmp_path))
    monkeypatch.setenv('HOME', str(tmp_path))
    return borrow.runtime()


def until(true, timeout=10):
    end = time.monotonic() + timeout
    while not true():
        assert time.monotonic() < end, 'it did not come to that'
        time.sleep(0.02)


class Borrowed:
    """The runner as a program of its own, with this test as the pad."""

    def __init__(self, tmp_path):
        self.dir = tmp_path / 'bin'
        self.dir.mkdir()
        self.program('sway', f'#!{sys.executable}\n{SWAY}')
        self.program('xclock', XCLOCK)
        self.program('swayidle', STAYS)
        self.program('wl-paste', STAYS)
        self.program('wl-copy', '#!/bin/sh\ncat > "$(dirname "$0")/offered"\n')
        self.program('sudo', STAYS.replace('exec sleep 100', 'exit 0'))
        self.set('windows', [7])
        self.set('outputs', [PANEL])
        self.show()
        self.proc = self.conn = None
        self.buf = b''

    def program(self, name, text):
        (self.dir / name).write_text(text)
        (self.dir / name).chmod(0o755)

    def set(self, name, value):
        tmp = self.dir / f'{name}.new'
        tmp.write_text(json.dumps(value))
        tmp.replace(self.dir / name)

    def lines(self, name):
        f = self.dir / name
        return f.read_text().splitlines() if f.exists() else []

    def show(self, **more):
        """What the DM says about the screen."""
        want = {'screen': 'DSI-1', 'output': 'DSI-1', 'mode': None, 'rotation': 90, 'scale': 1.5}
        borrow.write_json(borrow.screen(), want | more)

    def start(self, *args, name='xclock'):
        borrow.write_json(
            borrow.request(),
            {'argv': [str(self.dir / name), *args], 'cwd': '/', 'env': {'MY_OWN': 'mine'}},
        )
        # the light of the computer that runs the tests stays as it is
        code = (
            'import sys; from pathlib import Path; from idaios.borrow import runner; '
            f'log = Path({str(self.dir / "lights")!r}).open("a", buffering=1); '
            'runner.lights = lambda on: print(on, file=log); sys.exit(runner.main())'
        )
        self.proc = subprocess.Popen(
            [sys.executable, '-c', code],
            env={
                **os.environ,
                'PATH': f'{self.dir}:{os.environ["PATH"]}',
                'PYTHONPATH': str(Path(__file__).parent.parent),
            },
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )

    def lend(self, *args):
        """Start, and be the pad that asked for it."""
        self.start(*args)
        until(borrow.socket_path().exists)
        self.conn = self.connect()
        self.say(owner=True)

    @staticmethod
    def connect():
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(10)
        s.connect(str(borrow.socket_path()))
        return s

    def say(self, **what):
        self.conn.sendall(json.dumps(what).encode() + b'\n')

    def told(self):
        while b'\n' not in self.buf:
            data = self.conn.recv(4096)
            assert data, 'the runner said nothing'
            self.buf += data
        line, self.buf = self.buf.split(b'\n', 1)
        return json.loads(line)

    def ended(self):
        assert self.proc.wait(15) == 0
        assert not borrow.socket_path().exists()
        return self.proc.stderr.read()


@pytest.fixture
def lent(run_dir, tmp_path):
    b = Borrowed(tmp_path)
    yield b
    if b.conn:
        b.conn.close()
    if b.proc:
        if b.proc.poll() is None:
            b.proc.terminate()  # it ends what it has started
            b.proc.wait(15)
        b.proc.stderr.close()


# ------------------------------------------------------------------ from start to end
def test_starts_opens_more_and_quits(lent):
    lent.lend('-digital')
    until(lambda: lent.lines('started') == ['wayland-7 :7 mine -digital'])
    assert lent.lines('said') == ['output DSI-1 enable transform 90 scale 1.5']
    lent.say(open=['two words', '-x'], new=False)
    until(lambda: lent.lines('started')[1:] == ['wayland-7 :7 mine two words -x'])
    lent.say(open=[], new=True)
    until(lambda: len(lent.lines('started')) == 3)
    lent.set('windows', [7, 9])
    lent.say(quit=True, force=False)
    assert lent.told() == {'ended': 0}
    assert lent.ended() == ''
    assert lent.lines('said')[1:] == ['[con_id=7] kill', '[con_id=9] kill']


def test_says_how_it_failed(lent):
    lent.lend()
    until(lambda: lent.lines('started'))
    (lent.dir / 'status').write_text('3')
    assert lent.told() == {'ended': 3, 'say': 'no more time\nXclock ended with status 3.'}
    lent.ended()


def test_goes_on_while_it_asks_and_ends_with_its_pad(lent):
    (lent.dir / 'asks').touch()
    lent.lend()
    until(lambda: lent.lines('started'))
    lent.say(quit=True, force=False)
    until(lambda: '[con_id=7] kill' in lent.lines('said'))
    time.sleep(0.5)
    assert lent.proc.poll() is None
    lent.conn.close()  # the pad's window was closed
    lent.ended()


def test_the_pad_says_why_the_dm_ended_it(lent):
    (lent.dir / 'asks').touch()
    lent.lend()
    until(lambda: lent.lines('started'))
    assert borrow.close_program('There is too little memory.') == 'Xclock'
    assert lent.told() == {'ended': 0, 'say': 'There is too little memory.'}
    lent.ended()


def test_ends_all_it_started_when_it_is_stopped(lent):
    lent.show(timeout=5)
    lent.lend()
    until(lambda: lent.lines('started') and any('wl-paste' in s for s in lent.lines('called')))
    lent.proc.send_signal(signal.SIGTERM)
    lent.ended()
    left = subprocess.run(['ps', '-eo', 'args'], capture_output=True, text=True).stdout
    assert str(lent.dir / 'xclock') not in left and str(lent.dir / 'sway') not in left


# ------------------------------------------------------------------ what can go wrong
def test_says_that_sway_did_not_start(lent):
    (lent.dir / 'broken').touch()
    lent.start()
    assert 'did not start' in lent.ended()
    assert borrow.refusal().read_text() == (
        'Xclock could not start: the window system (sway) did not start.'
    )
    assert 'no display' in (borrow.runtime() / 'sway.log').read_text()


def test_says_that_the_program_is_not_there(lent):
    lent.start(name='xeyes')
    lent.ended()
    said = borrow.refusal().read_text()
    assert said.startswith('Xeyes could not start: ') and 'No such file' in said


def test_says_that_sway_stopped(lent):
    lent.lend()
    lent.say(open=[], new=True)
    until(lambda: len(lent.lines('started')) == 2)  # so it knows its pad
    (lent.dir / 'windows').write_text('nonsense')  # this Sway can't bear it
    said = lent.told()
    assert said['ended'] == 1 and said['say'].startswith('Xclock ended: ')
    lent.ended()


def test_needs_sway(run_dir, monkeypatch, capsys):
    monkeypatch.setenv('PATH', str(run_dir))
    assert runner.main() == 1
    assert 'sway is not installed' in capsys.readouterr().err


# ------------------------------------------------------------------ the screen
def test_follows_the_screen(lent):
    lent.set('outputs', [PANEL, MONITOR])
    lent.lend()
    until(lambda: lent.lines('started'))
    lent.show(output='HDMI-A-1', mode=[1920, 1080], rotation=0, scale=2)
    until(
        lambda: (
            lent.lines('said')[-2:]
            == [
                'output HDMI-A-1 enable mode 1920x1080 transform normal scale 2',
                'output DSI-1 disable',
            ]
        )
    )


def test_a_command_sway_refuses_ends_nothing(lent):
    lent.set('outputs', [{'name': 'nonsense', 'active': True}])
    lent.show(output='nonsense')
    lent.lend()
    until(lambda: lent.lines('started'))
    lent.say(quit=True)
    assert lent.told() == {'ended': 0}
    assert 'sway: output nonsense enable transform 90 scale 1.5: what?' in lent.ended()


def test_goes_dark_and_comes_back(lent):
    dark = borrow.runtime() / 'dark'
    lent.set('outputs', [PANEL, MONITOR, {'name': 'DP-1', 'active': False}])
    lent.show(timeout=5)
    lent.lend()
    until(lambda: any(s.startswith('swayidle') for s in lent.lines('called')))
    (idle,) = [s for s in lent.lines('called') if s.startswith('swayidle')]
    assert idle == f'swayidle -w timeout 300 touch {dark} resume rm -f {dark}'
    dark.touch()  # as swayidle does it
    until(lambda: lent.lines('lights') == ['False'])
    until(lambda: lent.lines('said')[-1] == 'output HDMI-A-1 power off')
    dark.unlink()
    until(lambda: lent.lines('lights') == ['False', 'True'])
    until(lambda: lent.lines('said')[-1] == 'output HDMI-A-1 power on')
    dark.touch()
    until(lambda: len(lent.lines('lights')) == 3)
    lent.say(quit=True)
    lent.told()
    lent.ended()
    assert lent.lines('lights')[-1] == 'True'  # never left dark


def test_no_timeout_no_swayidle(lent):
    lent.show(timeout=5)
    lent.lend()
    until(lambda: any(s.startswith('swayidle') for s in lent.lines('called')))
    (borrow.runtime() / 'dark').touch()
    until(lambda: lent.lines('lights') == ['False'])
    lent.show(timeout=0)
    until(lambda: lent.lines('lights') == ['False', 'True'])
    assert not (borrow.runtime() / 'dark').exists()


def test_gives_the_screen_back_to_ask_for_the_password(lent):
    lent.show(timeout=5, lock=True)
    lent.lend()
    until(lambda: any(s.startswith('swayidle') for s in lent.lines('called')))
    (borrow.runtime() / 'dark').touch()
    until(lambda: f'sudo -n {borrow.HELPER} hide' in lent.lines('called'))
    assert borrow.locked().exists() and not lent.lines('lights')  # the DM goes dark itself


def test_goes_dark_itself_if_it_cannot_give_the_screen_back(lent):
    lent.program('sudo', '#!/bin/sh\nexit 1\n')
    lent.show(timeout=5, lock=True)
    lent.lend()
    until(lambda: any(s.startswith('swayidle') for s in lent.lines('called')))
    (borrow.runtime() / 'dark').touch()
    until(lambda: lent.lines('lights') == ['False'])


# ------------------------------------------------------------------ copy and paste
def test_offers_what_was_copied_in_a_pad(lent):
    borrow.write_private(borrow.clip_for_program(), b'from before')
    lent.lend()
    until(lambda: lent.lines('offered') == ['from before'])
    borrow.write_private(borrow.clip_for_program(), 'größer'.encode())
    until(lambda: lent.lines('offered') == ['größer'])


def test_offers_what_the_last_program_copied(lent):
    borrow.write_private(borrow.clip_for_program(), b'older')
    time.sleep(0.02)
    borrow.write_private(borrow.clip_from_program(), b'newer')
    lent.lend()
    until(lambda: lent.lines('offered') == ['newer'])
    assert not borrow.clip_from_program().exists()


def test_keeps_what_the_program_copied(run_dir):
    mine, theirs = borrow.clip_for_program(), borrow.clip_from_program()

    def copied(data):
        subprocess.run(['sh', '-c', runner.KEEP, 'sh', theirs, mine], input=data, check=True)
        return theirs.read_bytes() if theirs.exists() else None

    mine.write_bytes(b'from a pad')
    assert copied(b'from a pad') is None  # it is only back from there
    assert copied(b'') is None
    assert copied(b'new\n') == b'new\n'
    assert theirs.stat().st_mode & 0o777 == 0o600
    assert len(copied(b'x' * (borrow.CLIP_LIMIT + 50))) == borrow.CLIP_LIMIT + 1
    assert sorted(p.name for p in run_dir.iterdir()) == ['clip.dm', 'clip.program']


# ------------------------------------------------------------------ the console
def test_the_consoles_keyboard(monkeypatch):
    text = (
        'XKBMODEL="pc105"\nXKBLAYOUT="de"\nXKBVARIANT=""\nXKBOPTIONS=ctrl:nocaps\nBACKSPACE="x"\n'
    )
    monkeypatch.setattr(runner.Path, 'read_text', lambda self: text)
    assert runner.keyboard() == {
        'XKB_DEFAULT_MODEL': 'pc105',
        'XKB_DEFAULT_LAYOUT': 'de',
        'XKB_DEFAULT_OPTIONS': 'ctrl:nocaps',
    }

    def missing(self):
        raise FileNotFoundError

    monkeypatch.setattr(runner.Path, 'read_text', missing)
    assert runner.keyboard() == {}


def test_which_console_is_in_front(monkeypatch):
    monkeypatch.setattr(runner.os, 'ttyname', lambda fd: '/dev/tty8')
    monkeypatch.setattr(runner.Path, 'read_text', lambda self: 'tty8\n')
    assert runner.in_front()
    monkeypatch.setattr(runner.Path, 'read_text', lambda self: 'tty1\n')
    assert not runner.in_front()


def test_counts_the_time_anew_when_it_comes_to_the_front(run_dir, monkeypatch):
    borrow.write_json(borrow.request(), {'argv': ['/bin/xclock'], 'cwd': '/', 'env': {}})
    r = runner.Runner()
    front, watched, lit = [False], [], []
    monkeypatch.setattr(runner, 'in_front', lambda: front[0])
    monkeypatch.setattr(runner, 'lights', lit.append)
    monkeypatch.setattr(r, 'watch_idle', watched.append)
    r.idle_after = 5
    (r.dir / 'dark').touch()
    r.follow_idle()
    assert not watched and not lit  # behind IdaiOS the light is not ours
    (r.dir / 'dark').unlink()
    front[0] = True
    r.follow_idle()
    r.follow_idle()
    assert watched == [5]
