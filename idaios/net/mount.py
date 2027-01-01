"""Other nodes' files, at ``/net/node-<id>``.

A node's whole file system is mounted there with sshfs the first time a
``//node_<id>/...`` name is used, and stays until the machine is shut down.
If the node goes away, names on it fail after some seconds; when it is back,
sshfs connects again by itself.

Nothing can interrupt a program that waits for a file on a node that has gone
quiet, not even Ctrl+Q.  So before a name is used, a small program of its own
looks whether the files answer, and only that one is left waiting.

Even so, a node that is off takes ten seconds and more to be given up on.  A shell
says what it is waiting for (``telling``).  The DM must not wait at all, since the
whole screen would: inside ``no_waiting`` a name on another node is only used if that
node has just answered, and otherwise :class:`NotYet` says which one has to be asked.

That happens once.  From then on the node is known to be off (:mod:`.away`), and its names
fail at once until it is back.
"""

from __future__ import annotations

import errno
import fcntl
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from . import away, peers, wire
from .connect import alive, answered_lately
from .peers import NET_MOUNTS, NetError

_failed: dict[str, tuple[float, str]] = {}
_answered: dict[str, float] = {}
RETRY = 5.0
QUIET = 8.0  # seconds a node may take to say something about its disk
GOOD = 3.0  # and for how long its answer is good

TELL_AFTER = 1.5  # seconds of waiting before a shell says so

#: What each node said last, or why it didn't ('' if it did), and when.
_said: dict[str, tuple[float, str]] = {}
_thread = threading.local()

#: Called with ``//node_9e00`` when that node keeps a shell waiting.
telling: Callable[[str], object] | None = None

#: Threads that wait for a node, and those of them that Ctrl+Q has given up on.
_asking: set[str] = set()  # the nodes that a thread of ask() is at
_waiting: set[int] = set()
_left: set[int] = set()


class NotYet(Exception):
    """This node has to be asked first, in a thread that may wait.  Not an OSError: nothing
    has failed, and whoever goes on without the file must not take it for that."""

    def __init__(self, node_id: str) -> None:
        super().__init__(f'waiting for //node_{node_id}')
        self.node = node_id
        self.what = f'//node_{node_id}'

    def wait(self) -> None:
        """What the thread does."""
        try:
            reach(self.node)
        except NetError:
            pass  # the command is told when it tries again


@contextmanager
def no_waiting() -> Iterator[None]:
    before = getattr(_thread, 'no_waiting', False)
    _thread.no_waiting = True
    try:
        yield
    finally:
        _thread.no_waiting = before


def may_wait() -> bool:
    return not getattr(_thread, 'no_waiting', False)


def _off(node_id: str) -> str:
    return f'//node_{node_id} does not answer'


def problem_with(node_id: str) -> str:
    """Ask a node for its files.  '' if they are there, and a note of it for others."""
    problem = ''
    try:
        ensure(node_id)
    except (NetError, OSError) as exc:
        problem = str(exc) if isinstance(exc, NetError) else _failure(node_id, exc)
    if not problem:
        away.came(node_id)
    elif problem == _off(node_id):
        away.went(node_id, quiet=answered_lately(node_id))
    return problem


def _failure(node_id: str, exc: OSError) -> str:
    return f'//node_{node_id}: {exc.strerror or exc}'


def reach(node_id: str) -> None:
    """Make sure a node's files are there, for a program that is about to use them."""
    waits = may_wait()
    if away.is_off(node_id) and not (waits and away.may_be_back(node_id)):
        ask(node_id)
        raise NetError(_off(node_id))
    if not waits:
        when, problem = _said.get(node_id, (-99.0, ''))
        if time.monotonic() - when > (RETRY if problem else GOOD):
            raise NotYet(node_id)
        if problem:
            raise NetError(problem)
        return
    me = threading.get_ident()
    word = threading.Timer(TELL_AFTER, telling, [f'//node_{node_id}']) if telling else None
    if word:
        word.daemon = True
        word.start()
    _waiting.add(me)
    problem = ''
    try:
        problem = problem_with(node_id)
        if problem:
            raise NetError(problem)
    finally:
        _said[node_id] = (time.monotonic(), problem)
        _waiting.discard(me)
        if word:
            word.cancel()
        if me in _left:
            _left.discard(me)
            raise SystemExit  # ends the thread: nobody wants its command any more


def ask(node_id: str) -> None:
    """Find out in the background whether a node is there, and say nothing about it.  For
    whoever got a NotYet and will look again."""
    when, problem = _said.get(node_id, (-99.0, ''))
    if node_id in _asking or (problem and time.monotonic() - when < RETRY):
        return
    _asking.add(node_id)

    def question() -> None:
        problem = 'no answer'
        try:
            problem = problem_with(node_id)
        finally:
            _said[node_id] = (time.monotonic(), problem)
            _asking.discard(node_id)

    threading.Thread(target=question, name='question', daemon=True).start()


def leave(threads: list[threading.Thread]) -> bool:
    """Ctrl+Q, which reaches only the main thread: if one of these commands is waiting for
    a node, it is not to go on when that is over.  True if there was one."""
    idents = {t.ident for t in threads} & _waiting
    _left.update(idents)
    return bool(idents)


def _mounted(path: str) -> bool:
    with open('/proc/self/mountinfo') as f:
        return any(line.split()[4] == path for line in f)


def ensure(node_id: str) -> str:
    """Make sure a node's files are there.  Returns the Linux directory."""
    path = str(NET_MOUNTS / peers.alias(node_id))
    if _mounted(path):
        _change_over(node_id, path)
    if _mounted(path):
        when, why = _failed.get(node_id, (0.0, ''))
        if when and time.monotonic() - when < RETRY:
            raise NetError(why)
        if not alive(node_id):
            _failed[node_id] = (time.monotonic(), _off(node_id))
            raise NetError(_failed[node_id][1])
        if not _answers(path):
            _failed[node_id] = (time.monotonic(), _off(node_id))
            raise NetError(_failed[node_id][1])
        try:
            os.stat(path)
            return path
        except OSError as exc:
            if exc.errno not in (errno.ENOTCONN, errno.ECONNABORTED):
                raise NetError(_off(node_id)) from None
            _fusermount(path)  # sshfs itself died
    when, why = _failed.get(node_id, (0.0, ''))
    if time.monotonic() - when < RETRY and when:
        raise NetError(why)
    try:
        _mount(node_id, path)
    except NetError as exc:
        _failed[node_id] = (time.monotonic(), str(exc))
        raise
    _failed.pop(node_id, None)
    return path


def _change_over(node_id: str, path: str) -> None:
    """Take the files to the cable when there is one, and off it when it is gone."""
    on_wire, wanted = wire.way(node_id, 'files')[0] == 'wire', wire.wanted(node_id, 'files')
    if on_wire and not wanted:
        wire.drop_files_connection(node_id)
    elif wanted and not on_wire:
        # Refused while a program has a file or its directory there; then the files
        # stay on the old connection, which still works, until a later look.
        _fusermount(path, '-u')


def _answers(path: str) -> bool:
    """Do the files there answer?  Asks about the disk, which sshfs passes on
    each time, while it may still know the files themselves."""
    if time.monotonic() - _answered.get(path, -99) < GOOD:
        return True
    try:
        p = subprocess.Popen(
            ['stat', '-f', path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd='/',
            start_new_session=True,
        )
    except OSError:
        return True  # can't look: find out by using them
    try:
        p.wait(QUIET)  # an error is an answer too
    except subprocess.TimeoutExpired:
        p.kill()  # it goes when sshfs gives up
        return False
    _answered[path] = time.monotonic()
    return True


def _mount(node_id: str, path: str) -> None:
    if node_id not in peers.load()['nodes']:
        raise NetError(
            f"//node_{node_id} doesn't know this node yet: CTNODE node_{node_id} introduces them"
        )
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        raise NetError(f'cannot make {path}: run install/install.sh again') from None
    with open(peers.ssh_dir() / 'mount.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # two shells may want it at once
        if _mounted(path):
            return
        cmd = [
            'sshfs',
            '-F',
            peers.config(),
            f'{peers.alias(node_id)}:/',
            path,
            '-o',
            'reconnect,idmap=user,transform_symlinks,BatchMode=yes',
            '-o',
            'ControlMaster=no,ControlPath=none,ServerAliveCountMax=2',
            '-o',
            f'fsname={peers.alias(node_id)}',
        ]
        try:
            # A session of its own, so that quitting a command can't take it down.
            r = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=20,
                start_new_session=True,
                env=os.environ | {wire.PURPOSE: 'files'},
            )
        except FileNotFoundError:
            raise NetError('sshfs is not installed: run install/install.sh again') from None
        except subprocess.TimeoutExpired:
            raise NetError(_off(node_id)) from None
        if r.returncode:
            why = (r.stderr.strip().splitlines() or [''])[-1]
            if 'does not answer' in r.stderr or 'reset by peer' in why:
                raise NetError(_off(node_id))
            raise NetError(f'cannot reach the files on //node_{node_id}: {why}')


def _fusermount(path: str, how: str = '-uz') -> None:
    for tool in ('fusermount3', 'fusermount'):
        try:
            subprocess.run(
                [tool, how, path], stdin=subprocess.DEVNULL, capture_output=True, timeout=5
            )
            return
        except (OSError, subprocess.TimeoutExpired):
            continue


def unmount(node_id: str) -> None:
    path = str(NET_MOUNTS / peers.alias(node_id))
    if _mounted(path):
        _fusermount(path)
    try:
        os.rmdir(path)
    except OSError:
        pass  # still in use, or never made
