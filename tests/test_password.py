"""Passwords that a program asks for in a shell pad."""

import builtins
import os
import sys
import time

import pytest

pygame = pytest.importorskip('pygame')
from test_pads import F, make  # noqa: E402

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
    assert d.dm.cur.session.wants_input(True)
    d.type('apollo\n')
    assert d.wait(lambda: 'right' in d.dm.transcript.lines, 5)
