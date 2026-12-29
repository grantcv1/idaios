"""Other nodes' files, at ``/net/node-<id>``.

A node's whole file system is mounted there with sshfs the first time a
``//node_<id>/...`` name is used, and stays until the machine is shut down.
If the node goes away, names on it fail after some seconds; when it is back,
sshfs connects again by itself.

Nothing can interrupt a program that waits for a file on a node that has gone
quiet, not even Ctrl+Q.  So before a name is used, a small program of its own
looks whether the files answer, and only that one is left waiting.
"""

from __future__ import annotations

import errno
import fcntl
import os
import subprocess
import time

from . import peers, wire
from .connect import alive
from .peers import NET_MOUNTS, NetError

_failed: dict[str, tuple[float, str]] = {}
_answered: dict[str, float] = {}
RETRY = 5.0
QUIET = 8.0  # seconds a node may take to say something about its disk
GOOD = 3.0  # and for how long its answer is good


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
            _failed[node_id] = (time.monotonic(), f'//node_{node_id} does not answer')
            raise NetError(_failed[node_id][1])
        if not _answers(path):
            _failed[node_id] = (time.monotonic(), f'//node_{node_id} does not answer')
            raise NetError(_failed[node_id][1])
        try:
            os.stat(path)
            return path
        except OSError as exc:
            if exc.errno not in (errno.ENOTCONN, errno.ECONNABORTED):
                raise NetError(f'//node_{node_id} does not answer') from None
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
            raise NetError(f'//node_{node_id} does not answer') from None
        if r.returncode:
            why = (r.stderr.strip().splitlines() or [''])[-1]
            if 'does not answer' in r.stderr or 'reset by peer' in why:
                raise NetError(f'//node_{node_id} does not answer')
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
