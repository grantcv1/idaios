"""A shell process attached to a pad through a pseudo-terminal.

The DM is the terminal: it keeps the input line itself and sends a whole
line when you press Return, so the terminal stays in its normal line mode.
Programs that turn echo off (password prompts) still work, and the DM hides
what you type while echo is off.
"""

from __future__ import annotations

import codecs
import fcntl
import os
import platform
import signal
import struct
import subprocess
import sys
import termios
import threading
from collections.abc import Callable, Mapping

from ..aegis import names
from ..aegis.shell import PAD_ENV

# System call numbers for "waiting to read" (see wants_input).
if platform.machine() in ('x86_64', 'amd64'):
    _READ_CALL, _WAIT_CALLS = 0, {7, 23, 232, 270, 271, 281}  # read; poll, select, epoll
else:  # arm64 and riscv64
    _READ_CALL, _WAIT_CALLS = 63, {22, 72, 73}


def _child_setup() -> None:  # runs in the child between fork and exec
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


_EXITING = 0x4  # PF_EXITING, in the flags of /proc/N/stat


def _ended(pid: int) -> bool:
    """Has it ended, or is it just ending, even if the shell hasn't taken note of
    that yet?"""
    try:
        with open(f'/proc/{pid}/stat') as f:
            stat = f.read().rsplit(')', 1)[1].split()
        return stat[0] in 'ZX' or bool(int(stat[6]) & _EXITING)
    except (OSError, IndexError):
        return True


class ShellSession:
    def __init__(
        self,
        on_output: Callable[[str], None],
        on_exit: Callable[[int], None],
        cols: int = 80,
        rows: int = 24,
        cwd: str | None = None,
        command: list[str] | None = None,
        token: str = '',
        pad: str = '',
        login: bool = False,
        wd: str | None = None,
        extra: Mapping[str, str] | None = None,
    ) -> None:
        self.on_output = on_output
        self.on_exit = on_exit
        self.master, slave = os.openpty()
        self.tty = os.ttyname(slave)
        self.resize(cols, rows)
        # The DM echoes nothing itself: the terminal echoes each line it is sent,
        # which puts "$ command" into the transcript after the prompt.
        env = os.environ.copy()
        # Programs ask the terminal how wide the window is, since GROW changes it.
        for name in ('COLUMNS', 'LINES', 'MANWIDTH'):
            env.pop(name, None)
        env.update(PAD_ENV)
        env.update(extra or {})  # what the DM's ENV has set
        env['IDAIOS_DM'] = token
        env['IDAIOS_PAD'] = pad  # what DSPST calls this shell
        from .. import DN_HOME

        env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(DN_HOME), env.get('PYTHONPATH')]))
        self.env = env
        self.is_shell = command is None
        self.started = False  # our shell has shown its first prompt
        # While CRP has this pad on another node, its shell says where it is
        # and whether its terminal echoes; this node's terminal can't tell.
        self.where = ''
        self.remote_echo: bool | None = None
        cmd = command or [
            sys.executable,
            '-m',
            'idaios.aegis.main',
            *(['--login'] if login else []),
            *(['--wd', wd] if wd else []),
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=cwd or os.path.expanduser('~'),
            env=env,
            preexec_fn=_child_setup,  # noqa: PLW1509
            close_fds=True,
        )
        os.close(slave)
        self.alive = True
        self.used = False  # it was sent something: it did start, and work
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    # ------------------------------------------------------------------
    def _read_loop(self) -> None:
        dec = codecs.getincrementaldecoder('utf-8')('replace')
        while True:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                data = b''
            if not data:
                break
            self.on_output(dec.decode(data))
        code = self.proc.wait()
        self.alive = False
        self.on_exit(code)

    # ------------------------------------------------------------------
    def send_line(self, text: str) -> None:
        self._write((text + '\n').encode('utf-8'))

    def send_raw(self, data: bytes) -> None:
        self._write(data)

    def interrupt(self) -> None:
        """Ctrl+Q: quit the running command (the terminal's interrupt character)."""
        self._write(bytes([termios.tcgetattr(self.master)[6][termios.VINTR][0]]))

    def eof(self) -> None:
        """Ctrl+Z (EEF): end of file for whatever is reading the pad."""
        self._write(bytes([termios.tcgetattr(self.master)[6][termios.VEOF][0]]))

    def _write(self, data: bytes) -> None:
        if not self.alive:
            return
        self.used = True
        try:
            os.write(self.master, data)
        except OSError:
            pass  # the shell has just ended; pump() will notice

    def echo_on(self) -> bool:
        if self.remote_echo is not None:
            return self.remote_echo
        try:
            return bool(termios.tcgetattr(self.master)[3] & termios.ECHO)
        except termios.error:
            return True

    def takes_lines(self) -> bool:
        """Is the terminal in its line mode?  Password prompts mostly leave it
        there; programs with a line editor of their own don't."""
        try:
            return self.remote_echo is None and bool(
                termios.tcgetattr(self.master)[3] & termios.ICANON
            )
        except termios.error:
            return False

    def resize(self, cols: int, rows: int) -> None:
        try:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
        except OSError:
            pass

    def cwd_name(self) -> str | None:
        """The same as an Aegis name, for which no other node has to be asked."""
        return self.where or self.cwd()

    def cwd(self) -> str | None:
        """The working directory of the program in front (the shell or what it runs).  Raises
        NameError_ if that is on a node that doesn't answer."""
        if self.where:
            return names.to_linux(self.where, '/', '/')
        try:
            fg = os.tcgetpgrp(self.master)
            return os.readlink(f'/proc/{fg}/cwd')
        except OSError:
            try:
                return os.readlink(f'/proc/{self.proc.pid}/cwd')
            except OSError:
                return None

    def busy(self) -> bool:
        """True if the shell is running a program (it has child processes)."""
        try:
            for task in os.listdir(f'/proc/{self.proc.pid}/task'):
                with open(f'/proc/{self.proc.pid}/task/{task}/children') as f:
                    if f.read().strip():
                        return True
        except OSError:
            pass
        return False

    def wants_input(self, prompted: bool) -> bool:
        """Is the program in front asking for a line?  ``prompted`` says it has
        written part of a line, which is a prompt.  At the shell's own prompt
        that is enough; while a program runs, look at what it is waiting for,
        so that lines typed ahead stay in the input pad until they are read."""
        # Before its first prompt the shell may look for the home on another node.  The
        # programs that do that are not for whoever types, and some, such as ping, don't
        # let us see what they wait for.
        if self.is_shell and (not self.started or not self.busy()):
            return prompted or self._shell_reads()
        try:
            front = os.tcgetpgrp(self.master)
        except OSError:
            return True
        known = secret = False
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            try:
                if os.getpgid(int(entry)) != front:
                    continue
            except OSError:
                continue
            try:
                with open(f'/proc/{entry}/syscall') as f:
                    call = f.read().split()
            except OSError as exc:
                if _ended(int(entry)):
                    # Linux refuses to say what it waits for.  It waits for nothing, and
                    # the next line would come before the prompt that it is meant for.
                    known = True
                elif isinstance(exc, PermissionError):
                    secret = True  # another user's, such as sudo asking for a password
                continue
            known = True
            if not call or not call[0].isdigit():
                continue  # running, not waiting
            n = int(call[0])
            if n in _WAIT_CALLS and self._may_read_here(entry):
                return True
            if n == _READ_CALL:
                try:
                    # ssh asks for a password on /dev/tty, which is this terminal too
                    if os.readlink(f'/proc/{entry}/fd/{int(call[1], 16)}') in (
                        self.tty,
                        '/dev/tty',
                    ):
                        return True
                except (OSError, ValueError, IndexError):
                    continue
        if known or secret:
            return secret
        try:
            os.killpg(front, 0)
        except ProcessLookupError:
            return False  # it has ended since we asked if the shell was busy
        except OSError:
            pass
        return True  # can't tell here: hand it over at once

    def _may_read_here(self, pid: str) -> bool:
        """This process waits for one of several things.  Can the terminal be among them?  Not
        if it is the shell, which waits for a program, nor for a program that has no terminal,
        such as the ssh that looks for another node."""
        if self.is_shell and int(pid) == self.proc.pid:
            return False
        try:
            fds = [os.readlink(f'/proc/{pid}/fd/{fd}') for fd in os.listdir(f'/proc/{pid}/fd')]
        except FileNotFoundError:
            return False  # it has ended, or closed one just now: look again
        except OSError:
            return True  # can't tell
        return self.tty in fds or '/dev/tty' in fds

    def _shell_reads(self) -> bool:
        """Is one of the shell's own commands, such as DCALC, reading from the
        terminal?  Those write no prompt.  In a pipe it is one of the shell's
        threads that reads."""
        here = f'/proc/{self.proc.pid}'
        try:
            for task in os.listdir(f'{here}/task'):
                with open(f'{here}/task/{task}/syscall') as f:
                    call = f.read().split()
                if len(call) < 2 or call[0] != str(_READ_CALL):
                    continue
                if os.readlink(f'{here}/fd/{int(call[1], 16)}') in (self.tty, '/dev/tty'):
                    return True
        except (OSError, ValueError):
            pass  # can't tell: wait for the prompt
        return False

    def close(self, timeout: float = 1.0) -> None:
        if self.alive:
            try:
                os.killpg(self.proc.pid, signal.SIGHUP)
            except OSError:
                pass
            try:
                self.proc.wait(timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
        try:
            os.close(self.master)
        except OSError:
            pass
