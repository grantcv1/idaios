"""Passwords that a program asks for in a shell pad."""

import builtins
import io
import os
import sys

import pygame
import pytest
from driver import F, make

from idaios.dm.session import ShellSession

# Asks as sudo does (line mode) or as sudo-rs does (not), for as long as it is told
ASK = """import sys, termios
t = termios.tcgetattr(0)
old = list(t)
t[3] &= ~termios.ECHO & (~0 if sys.argv[1] == "lines" else ~termios.ICANON)
termios.tcsetattr(0, termios.TCSADRAIN, t)
print("[sudo: authenticate] Password: ", end="", flush=True)
try:
    word = sys.stdin.buffer.raw.read(100)
except KeyboardInterrupt:
    word = b""
termios.tcsetattr(0, termios.TCSADRAIN, old)
print()
print("right" if word == b"apollo\\n" else "wrong")
"""


@pytest.fixture(params=['lines', 'keys'])
def d(request, tmp_path, monkeypatch):
    drv = make(tmp_path, monkeypatch)
    assert drv.prompt()
    (tmp_path / 'ask.py').write_text(ASK)
    drv.type(f'{sys.executable} {tmp_path}/ask.py {request.param}\n')
    assert drv.wait(lambda: 'Password: ' in drv.dm.transcript.partial_text and drv.dm.cur.secret)
    yield drv
    drv.dm.end_session()
    pygame.quit()


def nowhere(d, word):
    win = d.dm.cur
    return not any(
        word in text
        for text in (
            *win.transcript.lines,
            *win.in_pad.lines,
            *win.inp.history,
            *d.dm.buffers.values(),
            *(c.new + c.old for c in win.in_pad.changes),
        )
    )


def test_a_password_is_sent_and_not_kept(d):
    d.type('apollo\n')
    assert d.wait(lambda: 'right' in d.dm.transcript.lines and d.prompt())
    assert nowhere(d, 'apollo') and not d.dm.cur.secret


def test_what_was_typed_goes_when_the_question_goes(d):
    d.type('apo')
    d.cmd('dq')  # CTRL/Q
    assert d.wait(lambda: 'wrong' in d.dm.transcript.lines and d.prompt())
    assert d.dm.cur.in_pad.lines == [''] and nowhere(d, 'apo')


def test_line_del_does_not_keep_it(d):
    d.type('apollx')
    d.key(F[6])
    assert d.dm.cur.in_pad.lines == [''] and not any('apollx' in b for b in d.dm.buffers.values())
    d.type('apollo\n')
    assert d.wait(lambda: 'right' in d.dm.transcript.lines)


def test_a_program_of_another_user_gets_its_line(d, monkeypatch):
    """sudo runs as root, and only root may see what it waits for."""
    shell, real = d.dm.cur.session.proc.pid, builtins.open

    def guarded(path, *args, **kw):
        if (
            str(path).startswith('/proc/')
            and str(path).endswith('/syscall')
            and str(path) != f'/proc/{shell}/syscall'
        ):
            raise PermissionError(path)
        return real(path, *args, **kw)

    monkeypatch.setattr(builtins, 'open', guarded)
    front = os.tcgetpgrp(d.dm.cur.session.master)
    assert os.getpgid(shell) == front  # the shell is in the same group: it alone says nothing
    assert d.dm.cur.session.program_reads()
    d.type('apollo\n')
    assert d.wait(lambda: 'right' in d.dm.transcript.lines, 5)


def test_a_program_that_has_just_ended_is_not_a_password_prompt(monkeypatch):
    """Ubuntu refuses to show what an ended program waits for, as if it were sudo."""
    shell, ended = 5, 6
    looked = []

    def group(pid):
        looked.append(pid)
        if looked.count(ended) > 1:
            raise ProcessLookupError(pid)
        return 5

    def opened(path):
        if path == f'/proc/{ended}/syscall':
            raise PermissionError(path)
        return io.StringIO('61 0x6')  # the shell waits for the program to end

    session = object.__new__(ShellSession)
    session.is_shell, session.master, session.tty = False, 0, '/dev/pts/0'
    monkeypatch.setattr(os, 'tcgetpgrp', lambda fd: 5)
    monkeypatch.setattr(os, 'listdir', lambda path: [str(shell), str(ended)])
    monkeypatch.setattr(os, 'getpgid', group)
    monkeypatch.setattr(builtins, 'open', opened)
    assert not session.program_reads()


# An ssh that looks for the node, and then wants a password from the terminal
SSH = f"""#!{sys.executable}
import sys
if sys.argv[0].endswith('ssh-keyscan'):
    print('new ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA')
    sys.exit()
import termios
tty = open('/dev/tty', 'rb+', buffering=0)
t = termios.tcgetattr(tty)
t[3] &= ~termios.ECHO
termios.tcsetattr(tty, termios.TCSAFLUSH, t)
tty.write(b'Password: ')
word = tty.readline()
t[3] |= termios.ECHO
termios.tcsetattr(tty, termios.TCSAFLUSH, t)
tty.write(b'\\n')
sys.exit('ssh got ' + ('it' if word == b'apollo\\n' else 'something else'))
"""


def test_ctnode_gets_the_password_of_the_new_node(tmp_path, monkeypatch):
    programs = tmp_path / 'bin'
    programs.mkdir()
    for name in ('ssh', 'ssh-keyscan'):
        (programs / name).write_text(SSH)
        (programs / name).chmod(0o755)
    monkeypatch.setenv('PATH', f'{programs}:{os.environ["PATH"]}')
    d = make(tmp_path, monkeypatch)
    assert d.prompt()
    shown = d.dm.transcript
    d.type('ctnode node_32d8 -at 127.0.0.1\n')
    assert d.wait(lambda: '(y/n)' in shown.partial_text), shown.lines
    d.type('y\n')
    assert d.wait(lambda: 'Password: ' in shown.partial_text and d.dm.cur.secret), shown.lines
    d.type('apollo\n')
    assert d.wait(lambda: 'ssh got it' in '\n'.join(shown.lines)), shown.lines
    d.dm.end_session()
    pygame.quit()
