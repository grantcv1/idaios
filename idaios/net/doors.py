"""Doors: how a node is reached that nobody can connect to.

An extension to Aegis.  Ubuntu inside Windows can connect to other nodes, but
Windows lets no connection in to it.  So such a node calls each of the others
(``aegis --net-doors``, a service that install.sh sets up on a PC) and keeps the
line open.  At the other end ssh makes a door for it, a socket in
``~/.ssh/idaios/doors`` that only this user can open, and whoever goes in there
comes out at the caller's own ssh server.  Nothing changes in Windows, and the
door is gone when the PC sleeps or IdaiOS closes.

Behind a door ssh checks the host key as it does anywhere else.
"""

from __future__ import annotations

import os
import re
import secrets
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import peers, remote, wire
from .peers import NetError

EVERY = 15  # seconds between looks at the lines
AGAIN = 60  # seconds before a node that didn't take the call is called again
GOOD = 10.0  # seconds for which a door that was open is taken to be open still
PURPOSE = 'doors'
UNIX = Path('/proc/net/unix')
ACCEPTS = 0x10000  # the kernel's flag for a socket that listens
_NAME = re.compile(r'([0-9a-f]{1,8})-(wire|other)')


# ------------------------------------------------------------------ the end with the door
def _folder() -> Path:
    return peers.ssh_dir() / 'doors'


def frame(name: str) -> dict:
    """``aegis --net-door c1d-wire``: a caller asks where its door may be."""
    m = _NAME.fullmatch(name)
    if not m or m[1] not in peers.load()['nodes']:
        raise NetError('only a node in the catalogue can have a door here')
    _folder().mkdir(mode=0o700, exist_ok=True)
    # It has no line of that kind, or it wouldn't ask, so these lead nowhere.
    for old in _folder().glob(f'{name}-*'):
        old.unlink(missing_ok=True)
    # A new name each time: ssh won't use one that an ended call left behind.
    return {'path': str(_folder() / f'{name}-{secrets.token_hex(4)}')}


def _doors(node_id: str) -> list[Path]:
    """That node's doors, by cable first, but those where nobody spoke go last."""
    found = []
    for p in _folder().glob(f'{node_id}-*-*'):
        try:
            found.append((_mute(p), p.name.split('-')[1] != 'wire', p))
        except OSError:
            continue  # it closed just now
    return [p for *_, p in sorted(found)]


def waiting() -> list[str]:
    """The names of the doors that somebody keeps open, those by cable last.  The
    kernel's list says so, and nobody has to go in."""
    try:
        rows = [r.split(None, 7) for r in UNIX.read_text(errors='replace').splitlines()[1:]]
    except OSError:
        return []
    listening = {os.path.basename(r[7]) for r in rows if len(r) == 8 and int(r[3], 16) & ACCEPTS}
    found = []
    for p in _folder().glob('*-*-*'):
        try:
            if p.name in listening and not _mute(p):
                found.append(p.name)
        except OSError:
            continue  # it closed just now
    return sorted(found, key=lambda name: (name.split('-')[1] == 'wire', name))


def _mute(path: Path) -> bool:
    return path.stat().st_mtime == 0  # so marked by enter()


def enter(node_id: str) -> tuple[socket.socket, str] | None:
    """A connection to that node through a door, and the way its call came."""
    for path in _doors(node_id):
        s = socket.socket(socket.AF_UNIX)
        try:
            s.settimeout(1 if _mute(path) else 3)
            s.connect(str(path))
            # A caller that fell asleep still has its door here, but nobody speaks.
            if s.recv(4, socket.MSG_PEEK) == b'SSH-':
                s.settimeout(None)
                os.utime(path)
                (_folder() / f'{node_id}.open').touch(mode=0o600)
                return s, path.name.split('-')[1]
        except ConnectionRefusedError:
            path.unlink(missing_ok=True)  # the call has ended
        except TimeoutError:
            os.utime(path, (0, 0))
            (_folder() / f'{node_id}.open').unlink(missing_ok=True)
        except OSError:
            pass  # try the next one
        s.close()
    return None


def is_open(node_id: str) -> str:
    """The way that node is reached through a door, "wire" or "other", or ""."""
    doors = _doors(node_id)
    if not doors:
        return ''
    try:
        if 0 <= time.time() - (_folder() / f'{node_id}.open').stat().st_mtime < GOOD:
            return doors[0].name.split('-')[1]
    except OSError:
        pass  # nobody went in yet
    got = enter(node_id)
    if got is None:
        return ''
    got[0].close()
    return got[1]


# ------------------------------------------------------------------ the end that calls
def _call(node_id: str, way: str) -> subprocess.Popen:
    from ..aegis.node import local_node

    path = remote.ask(node_id, ['--net-door', f'{local_node().id}-{way}'], since='0.37')['path']
    options = [
        '-N',
        '-T',
        *('-o', 'ControlMaster=no'),
        *('-o', 'ControlPath=none'),
        *('-o', 'ExitOnForwardFailure=yes'),
        *('-R', f'{path}:127.0.0.1:22'),
    ]
    return subprocess.Popen(
        remote.ssh(node_id, [], *options)[:-1],  # no command
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ | {wire.PURPOSE: PURPOSE},
    )


class Caller:
    """The lines from this node to the others."""

    def __init__(self) -> None:
        self.lines: dict[str, dict[str, subprocess.Popen]] = {}
        self.tried: dict[tuple[str, str], float] = {}

    def look(self) -> None:
        """Call whoever has no line, and hang up on who was taken out."""
        nodes = list(peers.load()['nodes'])
        for nid in set(self.lines) - set(nodes):
            for line in self.lines.pop(nid).values():
                line.terminate()
        if nodes:
            with ThreadPoolExecutor(len(nodes)) as pool:
                list(pool.map(self._tend, nodes))

    def _tend(self, nid: str) -> None:
        lines = {w: p for w, p in self.lines.get(nid, {}).items() if p.poll() is None}
        self.lines[nid] = lines
        way = 'wire' if wire.wanted(nid, PURPOSE) else 'other'
        if way == 'other' and 'wire' in lines:
            lines.pop('wire').terminate()
        # A line by Wi-Fi stays when the cable comes: somebody may be at work on it.
        if way in lines or time.monotonic() - self.tried.get((nid, way), -AGAIN) < AGAIN:
            return
        self.tried[nid, way] = time.monotonic()
        try:
            lines[way] = _call(nid, way)
        except (NetError, OSError):
            pass  # it is off, or has an older version: called again in a minute


def keep_calling() -> None:
    caller = Caller()
    while True:
        caller.look()
        time.sleep(EVERY)
