"""What is in a home."""

from __future__ import annotations

import hashlib
import os
import stat

from ..aegis import names
from . import Home, Thing, check

#: At the top of a home: what the node's own programs keep there.  Besides these, names
#: that begin with a period.
_TOP = {'snap'}
#: In user_data: what is about this node, its screen, its disks and its keys.  The rest is how
#: a person has set up their environment, and goes with them.  Mail is brought together by
#: itself, in letters.py.
_NODE = {
    'backup',
    'deleted',
    'dm',
    'mail',
    'mail_waiting',
    'syhdir',
    'versions',
    'windows_dm',
    'windows_dm.bak',
}
#: Anywhere: made again on each node, and often for its processor only.
_MADE = {'.cache', '__pycache__', 'node_modules'}
_MARKS = {'CACHEDIR.TAG', 'pyvenv.cfg'}
#: IdaiOS itself, which each node updates on its own.
_INSTALL = {'idaios', 'install', 'SYS'}


def look(home: Home) -> None:
    """Fill in ``things`` and ``closed``.  Raises HomesError if the node goes away: half a
    list would look as if the rest had been deleted."""
    home.things.clear()
    home.closed.clear()
    disk = None if home.far else os.stat(home.top).st_dev
    todo = ['']
    while todo:
        rel = todo.pop()
        try:
            with os.scandir(home.at(rel)) as found:
                entries = list(found)
            if rel and _stays({e.name for e in entries}):
                home.closed[rel] = ''
                continue
            for entry in entries:
                name = f'{rel}/{entry.name}' if rel else entry.name
                if _own(rel, entry.name):
                    home.closed[name] = ''
                    continue
                st = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode) and disk not in (None, st.st_dev):
                    home.closed[name] = ''  # another disk is mounted there
                    continue
                thing = _thing(home, name, st)
                if thing is None:
                    home.closed[name] = ''  # a socket or the like
                    continue
                home.things[name] = thing
                if thing.kind == 'd':
                    todo.append(name)
        except OSError as exc:
            check([home], exc)
            if not rel:
                raise
            home.closed[rel] = f"can't be read on {home.name}: {exc.strerror.lower()}"
    _forget_closed(home)


def _own(folder: str, name: str) -> bool:
    if not folder:
        return name.startswith('.') or name in _TOP
    if folder == 'user_data':
        return name.startswith('.') or name in _NODE
    if folder == 'user_data/ask':
        return name != 'chats'  # the key, and which model this node can run
    # BACKUP keeps other nodes' backups there
    return name in _MADE or (folder == 'backup' and name.startswith('node_'))


def _stays(inside: set[str]) -> bool:
    return bool(inside & _MARKS) or inside >= _INSTALL


def _forget_closed(home: Home) -> None:
    for rel in [r for r in home.things if within(r, home.closed)]:
        del home.things[rel]


def within(rel: str, tops) -> bool:
    """Is this one of ``tops``, or inside one?"""
    while rel:
        if rel in tops:
            return True
        rel = rel.rpartition('/')[0]
    return False


def _thing(home: Home, rel: str, st: os.stat_result) -> Thing | None:
    mode = stat.S_IMODE(st.st_mode)
    if stat.S_ISREG(st.st_mode):
        return Thing('f', st.st_size, int(st.st_mtime_ns // 10**9), mode=mode)
    if stat.S_ISDIR(st.st_mode):
        return Thing('d', mode=mode)
    if stat.S_ISLNK(st.st_mode):
        to, text = _leads(home, rel)
        return Thing('l', to=to, text=text)
    return None


def _leads(home: Home, rel: str) -> tuple[str, str]:
    """Where a link leads, to compare it, and what to write for the same link elsewhere.

    sshfs shows an absolute link of another node as a relative one into ``/net/node-9e00``,
    and doesn't tell which it was.  Inside the home that makes no difference; what leads out
    of it gets its path on the node back."""
    text = os.readlink(home.at(rel))
    if names.web_address(text):
        return text, text
    net = home.top[: len(home.top) - len(home.path)] if home.far else ''
    full = os.path.normpath(os.path.join(home.top, os.path.dirname(rel), text))
    there = full[len(net) :] if net and full.startswith(f'{net}/') else full
    if there == home.path or there.startswith(f'{home.path}/'):
        inside = there[len(home.path) + 1 :]
        if text.startswith('/'):
            text = os.path.relpath(inside or '.', os.path.dirname(rel) or '.')
        return inside, text
    return there, there if home.far else text


def now(home: Home, rel: str) -> Thing | None:
    """What is there at this moment."""
    try:
        return _thing(home, rel, os.lstat(home.at(rel)))
    except (FileNotFoundError, NotADirectoryError):
        return None


def fingerprint(home: Home, rel: str) -> str:
    sha = hashlib.sha256()
    with open(home.at(rel), 'rb') as f:
        while data := f.read(1 << 20):
            sha.update(data)
    return sha.hexdigest()


def same_contents(a: Home, b: Home, rel: str) -> bool:
    with open(a.at(rel), 'rb') as f, open(b.at(rel), 'rb') as g:
        while True:
            one, other = f.read(1 << 20), g.read(1 << 20)
            if one != other:
                return False
            if not one:
                return True
