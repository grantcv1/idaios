"""Nodes that are known to be off, so that nobody waits for one of them twice.

To find out that a node is off takes ten seconds and more.  Whoever has found out makes a
note in ``~/.ssh/idaios``, for all the programs of this node and until the node answers, even
if this one is switched off in between.  A program that needs the node then fails at once.
Every now and then one has a quick look first, in case it is back.

The DM keeps asking in the background (``Watch``) and says when a node is back.  It also passes
on what the node has missed, such as a CHHDIR.

* ``off-7ffa``     the node is off: since when, and when it was last asked (the file's time)
* ``told-7ffa``    a shell has said so, and doesn't have to again
* ``knows-7ffa``   which state of the network it was last told, so that it gets to know what
                 CHHDIR, CTNODE or UCTNODE changed while it was off

An extension to Aegis.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import connect, peers

EVERY = 10.0  # seconds between the DM's looks
STALE = 20.0  # after this, a program has a look of its own
SEARCH = 60.0  # between looks for one that isn't where it was
AGAIN = 600.0  # before one that answers but can't be told is tried again


def _note(node_id: str, what: str) -> Path:
    return peers.ssh_dir() / f'{what}-{node_id}'


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _put(path: Path, data: dict) -> None:
    try:
        peers._write(path, json.dumps(data))
        os.utime(path)
    except OSError:
        pass  # then the next program finds out for itself


def _remove(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


# ------------------------------------------------------------------ the notes
def is_off(node_id: str) -> bool:
    return _note(node_id, 'off').exists()


def went(node_id: str, quiet: bool = False) -> None:
    """It didn't answer.  ``quiet``: it is there, but its files say nothing."""
    path = _note(node_id, 'off')
    _put(path, {'since': _read(path).get('since') or time.time(), 'quiet': quiet})


def came(node_id: str) -> None:
    _remove(_note(node_id, 'off'))


def may_be_back(node_id: str) -> bool:
    """For a program that needs a node which is known to be off: is it worth asking?
    Takes a second at most, and mostly nothing."""
    path = _note(node_id, 'off')
    try:
        if 0 <= time.time() - path.stat().st_mtime < STALE:
            return False
    except OSError:
        return True  # it has just come back
    if _read(path).get('quiet'):
        return False  # a look would say yes, and its files could take many seconds to say no
    if connect.glance(node_id):
        return True
    went(node_id)
    return False


def to_be_said(node_id: str) -> bool:
    """Is this the first time that somebody is told that the node is off?"""
    since, told = _read(_note(node_id, 'off')).get('since'), _note(node_id, 'told')
    if since and _read(told).get('since') == since:
        return False
    _put(told, {'since': since})
    return True


def _state() -> str:
    """What the nodes tell each other, in short."""
    data = peers.load()
    since = {n: rec['since'] for n, rec in data['nodes'].items()}
    text = json.dumps([since, data['gone'], data['homes']], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def knows(node_id: str) -> bool:
    return _read(_note(node_id, 'knows')).get('state') == _state()


def told_all(node_id: str) -> None:
    _put(_note(node_id, 'knows'), {'state': _state()})


# ------------------------------------------------------------------ the DM's part
class Watch:
    def __init__(self) -> None:
        self.news: queue.Queue[str] = queue.Queue()  # what the DM should say
        self.search: dict[str, float] = {}  # when to look everywhere for one that is off
        self.later: dict[str, float] = {}  # and to try one again that could not be told
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread is None:
            self.thread = threading.Thread(target=self._watch, name='away', daemon=True)
            self.thread.start()

    def _watch(self) -> None:
        while True:
            try:
                self.look()
            except Exception:  # a node's files may be half written; there is a next time
                pass
            time.sleep(EVERY)

    def look(self) -> None:
        nodes = [
            n
            for n in peers.load()['nodes']
            if is_off(n) or _note(n, 'told').exists() or not knows(n)
        ]
        if nodes:
            with ThreadPoolExecutor(len(nodes)) as pool:
                list(pool.map(self._look_at, nodes))

    def _look_at(self, node_id: str) -> None:
        from . import mount

        if is_off(node_id):
            _touch(_note(node_id, 'off'))  # nobody else has to look meanwhile
            if not self._found(node_id) or mount.problem_with(node_id):
                return
        if _note(node_id, 'told').exists():
            _remove(_note(node_id, 'told'))
            self.news.put(_back(node_id))
        if not knows(node_id) and time.monotonic() >= self.later.get(node_id, 0):
            from . import join

            if join.tell([node_id]) and not is_off(node_id):
                self.later[node_id] = time.monotonic() + AGAIN

    def _found(self, node_id: str) -> bool:
        if connect.glance(node_id):
            return True
        if time.monotonic() < self.search.get(node_id, 0):
            return False
        self.search[node_id] = time.monotonic() + SEARCH
        return connect.alive(node_id)


def _touch(path: Path) -> None:
    try:
        os.utime(path)
    except OSError:
        pass  # another program has just found it back


def _back(node_id: str) -> str:
    import getpass

    home = peers.load()['homes'].get(getpass.getuser())
    there = '  New shells start in your home there.' if home and home['id'] == node_id else ''
    return f'//node_{node_id} is back.{there}'
