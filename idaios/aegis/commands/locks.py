"""LLKOB, LKOB and ULKOB: what is locked on this node, and by whom.

Aegis locked every object that a program had open.  Linux locks a file only
when a program asks for it, and a lock ends with the process that holds it:
no other process can take it away.
"""

from __future__ import annotations

import errno
import fcntl
import os
import signal
import stat
import time
from collections.abc import Iterator
from dataclasses import dataclass

from ..names import NET_MOUNTS
from ..node import find_node, local_node
from ..opts import parse
from ..shell import ERROR, OK, Ctx, ShellError, command
from .files import confirm, expand_all

CONSTRAINT = 'nR_xor_1W'
UNNAMED = "--Another user's file--"
#: Seconds that a process gets to end and let go of its lock.
PATIENCE = 3.0

_FLAGS = {'R': fcntl.LOCK_SH, 'W': fcntl.LOCK_EX}
_WORDS = {'R': 'reading', 'W': 'writing'}

#: The locks LKOB has taken for this process: (device, inode) to (descriptor, use).
_ours: dict[tuple[int, int], tuple[int, str]] = {}


@dataclass(frozen=True)
class Lock:
    use: str  # R or W
    pid: int  # -1 if Linux doesn't say
    path: str  # '' if the holder is another user's process

    @property
    def home(self) -> str:
        """The ID of the node that the file is on."""
        if self.path.startswith(f'{NET_MOUNTS}/'):
            node = find_node(self.path[len(str(NET_MOUNTS)) + 1 :].partition('/')[0])
            if node is not None:
                return node.id
        return local_node().id


def _parse(line: str) -> tuple[str, ...] | None:
    """A line of /proc/locks without its number, or None for a process that
    only waits for a lock, and for leases, which keep nobody out."""
    fields = line.split()[1:]
    if len(fields) != 7 or fields[0] not in ('FLOCK', 'POSIX', 'OFDLCK'):
        return None
    return tuple(fields)


def _open_files() -> Iterator[tuple[int, str, tuple[str, ...]]]:
    """Every lock on a file that a process we may look into has open:
    process, pathname, and the lock as in /proc/locks."""
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            descriptors = os.listdir(f'/proc/{entry}/fdinfo')
        except OSError:
            continue
        for number in descriptors:
            try:
                with open(f'/proc/{entry}/fdinfo/{number}') as f:
                    found = [_parse(line[5:]) for line in f if line.startswith('lock:')]
                path = os.readlink(f'/proc/{entry}/fd/{number}') if found else ''
            except OSError:
                continue
            for lock in found:
                if lock is not None:
                    yield int(entry), path, lock


def all_locks() -> list[Lock]:
    # The process in /proc/locks may have ended and left the lock to a child,
    # so the processes that have the file open come first.
    holders: dict[tuple[str, ...], list[tuple[int, str]]] = {}
    for pid, path, lock in _open_files():
        holders.setdefault(lock, []).append((pid, path))
    out: dict[Lock, None] = {}
    with open('/proc/locks') as f:
        for line in f:
            lock = _parse(line)
            if lock is None:
                continue
            use = 'W' if lock[2] == 'WRITE' else 'R'
            for pid, path in holders.get(lock) or [(int(lock[3]), '')]:
                out[Lock(use, pid, path)] = None
    return sorted(out, key=lambda k: (k.path == '', k.path, k.pid))


def _program(pid: int) -> str:
    try:
        with open(f'/proc/{pid}/comm') as f:
            return f.read().strip()
    except OSError:
        return '?'


def _who(pid: int) -> str:
    return f'process {pid} ({_program(pid)})'


def _others(path: str) -> list[Lock]:
    """The locks that other processes hold on one file."""
    real, me = os.path.realpath(path), os.getpid()
    return [lock for lock in all_locks() if lock.path == real and lock.pid != me]


@command('LLKOB', 'LIST_LOCKED_OBJECTS', 'list locked objects')
def cmd_llkob(ctx: Ctx) -> int:
    spec = {'-R': 'flag', '-REMOTE': 'flag', '-C': 'flag', '-COUNT': 'flag'}
    p = parse(ctx, spec, 'LLKOB [-R[EMOTE]] [-C[OUNT]]')
    if p.rest:
        raise ShellError('takes no pathname.  Usage: LLKOB [-R[EMOTE]] [-C[OUNT]]')
    here = local_node().id
    locks = all_locks()
    away = [lock for lock in locks if lock.home != here]
    if p.has('C', 'COUNT'):
        n = len(locks)
        ctx.stdout.write(
            f'locked: {n} -- {n - len(away)} local, {len(away)} remote; '
            f'{n} locally locked, 0 remotely\n'
        )
        return OK
    ctx.stdout.write(
        f'{"":14}{"HOME":>7}{"LOCKING":>9}\n'
        f'USE CONSTRAINT{"NODE":>7}{"NODE":>9}  {"PROCESS":<22} FILE\n'
    )
    for lock in away if p.has('R', 'REMOTE') else locks:
        process = f'{lock.pid} {_program(lock.pid)}' if lock.pid > 0 else '?'
        file = ctx.show(lock.path) if lock.path else UNNAMED
        ctx.stdout.write(
            f' {lock.use}  {CONSTRAINT}{lock.home:>8}{here:>9}  {process:<22} {file}\n'
        )
    return OK


def _key(path: str) -> tuple[int, int]:
    st = os.stat(path)
    return st.st_dev, st.st_ino


def _take(name: str, path: str, use: str) -> None:
    if not (stat.S_ISREG(os.stat(path).st_mode) or os.path.isdir(path)):
        raise ShellError(f'"{name}" - only files and directories can be locked')
    key = _key(path)
    if key in _ours:
        raise ShellError(f'"{name}" - already locked here for {_WORDS[_ours[key][1]]}')
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, _FLAGS[use] | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno == errno.EWOULDBLOCK:
            raise ShellError(_refused(name, path)) from None
        raise
    _ours[key] = fd, use


def _refused(name: str, path: str) -> str:
    holders = ', '.join(_who(lock.pid) for lock in _others(path))
    return f'"{name}" - locked by {holders or "another process"}'


def _change(name: str, path: str, old: str, new: str) -> None:
    key = _key(path)
    fd, use = _ours.get(key, (-1, ''))
    if use != old:
        raise ShellError(f'"{name}" - not locked here for {_WORDS[old]}')
    try:
        fcntl.flock(fd, _FLAGS[new] | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno != errno.EWOULDBLOCK:
            raise
        why = _refused(name, path)
        try:  # Linux drops the old lock before it tries the new one
            fcntl.flock(fd, _FLAGS[old] | fcntl.LOCK_NB)
        except OSError:
            os.close(_ours.pop(key)[0])
            why += ', and the lock held here is lost'
        raise ShellError(why) from None
    _ours[key] = fd, new


@command('LKOB', 'LOCK_OBJECT', 'lock an object')
def cmd_lkob(ctx: Ctx) -> int:
    usage = 'LKOB pathname ... [-R | -W | -R2W | -W2R]'
    p = parse(ctx, dict.fromkeys(('-R', '-W', '-R2W', '-W2R'), 'flag'), usage)
    if not p.rest or len(p.flags) > 1:
        raise ShellError(f'Usage: {usage}')
    how = next(iter(p.flags), 'R')
    status = OK
    for m, _ in expand_all(ctx, p.rest):
        try:
            if '2' in how:
                _change(m.shown, m.path, how[0], how[2])
            else:
                _take(m.shown, m.path, how)
        except ShellError as exc:
            ctx.err(str(exc))
            status = ERROR
    return status


def _above() -> set[int]:
    """This process and those it was started by, up to the first of all."""
    out = {1}
    pid = os.getpid()
    while pid > 1:
        out.add(pid)
        try:
            with open(f'/proc/{pid}/stat') as f:
                pid = int(f.read().rpartition(')')[2].split()[1])
        except OSError:
            break
    return out


def _force(ctx: Ctx, name: str, path: str, state: dict) -> bool:
    """Free a file that other processes have locked, by ending them.  Each is asked about."""
    locks = _others(path)
    if not locks:
        ctx.err(f'"{name}" - not locked, or locked by a process of another user')
        return False
    for pid in dict.fromkeys(lock.pid for lock in locks):
        if pid <= 0 or pid in _above():
            ctx.err(f'"{name}" - locked by {_who(pid)}, which IdaiOS itself runs in or under')
            return False
        question = (
            f'"{name}" is locked by {_who(pid)}.  Only ending that process frees it, '
            'and what it has not saved is lost.  End it'
        )
        if confirm(ctx, 'QA', False, question, state) != 'y':
            ctx.err(f'"{name}" - still locked')
            return False
        if not any(lock.pid == pid for lock in _others(path)):
            continue  # it has let go meanwhile
        try:
            os.kill(pid, signal.SIGTERM)
            os.kill(pid, signal.SIGCONT)  # one that is paused must run again to hear it
        except ProcessLookupError:
            pass
        except PermissionError:
            ctx.err(f'"{name}" - not allowed to end {_who(pid)}')
            return False
    until = time.monotonic() + PATIENCE
    while left := _others(path):
        if time.monotonic() > until:
            ctx.err(
                f'"{name}" - still locked by {_who(left[0].pid)}.  SIGP {left[0].pid} -B ends it at once'
            )
            return False
        time.sleep(0.05)
    return True


@command('ULKOB', 'UNLOCK_OBJECT', 'unlock an object')
def cmd_ulkob(ctx: Ctx) -> int:
    usage = 'ULKOB pathname ... [-R | -W | -F] [-L]'
    p = parse(ctx, dict.fromkeys(('-R', '-W', '-F', '-L'), 'flag'), usage)
    modes = p.flags - {'L'}
    if not p.rest or len(modes) > 1:
        raise ShellError(f'Usage: {usage}')
    want = next(iter(modes), '')
    status = OK
    state: dict = {}
    for m, _ in expand_all(ctx, p.rest):
        key = _key(m.path)
        fd, use = _ours.get(key, (-1, ''))
        if use and want in ('', 'F', use):
            os.close(fd)
            del _ours[key]
        elif use:
            ctx.err(f'"{m.shown}" - locked here for {_WORDS[use]}, not for {_WORDS[want]}')
            status = ERROR
            continue
        elif want != 'F':
            others = _others(m.path)
            ctx.err(
                f'"{m.shown}" - locked by {_who(others[0].pid)}, not by this shell.  See HELP ULKOB'
                if others
                else f'"{m.shown}" - not locked by this shell'
            )
            status = ERROR
            continue
        if want == 'F' and (not use or _others(m.path)) and not _force(ctx, m.shown, m.path, state):
            status = ERROR
            continue
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" unlocked.\n')
    return status
