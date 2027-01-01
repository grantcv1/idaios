"""What two homes had in common the last time: ``user_data/syhdir/node_9e00``.

Each home has a copy, named after the other node, and the one before it as ``.bak``.  The
newest that both have is used.  So a home put back from an old backup goes by what it knew
then, and one that has none is taken for new.

An object is noted as each home had it, ``[size, when]`` for a file.  A file that was
changed in the last moments before could be changed again within the same second and not show
it, so that has its fingerprint too.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import dataclass, field

from ..dm.editpad import write_text
from . import OWN, Home, Thing
from .look import fingerprint

_JUST_NOW = 2  # seconds; a FAT disk counts in twos


@dataclass
class History:
    id: str = ''
    date: float = 0
    #: For each name what it was in the first home and in the second.
    things: dict[str, list] = field(default_factory=dict)
    mail: set[str] = field(default_factory=set)


def _file(home: Home, other: Home) -> str:
    return home.at(f'{OWN}/node_{other.node}')


def prepare(home: Home) -> None:
    """Make the directory, and see what time it is on that node: files get their dates
    from its clock, not from ours."""
    os.makedirs(home.at(OWN), mode=0o700, exist_ok=True)
    try:
        os.unlink(home.at(f'{OWN}/part'))  # half a file, if a node went away the last time
    except FileNotFoundError:
        pass
    clock = home.at(f'{OWN}/clock')
    write_text(clock, 'SYHDIR looks at the time of this file.\n')
    home.clock = int(os.stat(clock).st_mtime)


def _versions(home: Home, other: Home) -> list[dict]:
    found = []
    for end in ('', '.bak'):
        try:
            with open(_file(home, other) + end, encoding='utf-8') as f:
                data = json.load(f)
            if data['homes'] == {home.node: home.path, other.node: other.path}:
                found.append(data)
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            pass  # none, or a broken one: both mean that nothing is known
    return found


def load(a: Home, b: Home) -> History | None:
    theirs = {data['id'] for data in _versions(b, a)}
    for data in _versions(a, b):
        if data['id'] in theirs:
            swap = a.node > b.node
            things = {rel: pair[::-1] if swap else pair for rel, pair in data['things'].items()}
            return History(data['id'], data['date'], things, set(data['mail']))
    return None


def save(a: Home, b: Home, history: History) -> None:
    swap = a.node > b.node
    text = json.dumps(
        {
            'id': secrets.token_hex(8),
            'date': time.time(),
            'homes': {a.node: a.path, b.node: b.path},
            'things': {rel: pair[::-1] if swap else pair for rel, pair in history.things.items()},
            'mail': sorted(history.mail),
        }
    )
    for home, other in ((b, a), (a, b)):  # the one that may go away first
        path = _file(home, other)
        write_text(path + '.new', text)
        if os.path.exists(path):
            os.replace(path, path + '.bak')
        os.replace(path + '.new', path)


def last_node(home: str) -> str:
    """The node whose home was last made the same as this one."""
    folder = os.path.join(home, OWN)
    try:
        found = [n for n in os.listdir(folder) if n.startswith('node_') and '.' not in n]
        found.sort(key=lambda n: os.stat(os.path.join(folder, n)).st_mtime)
    except OSError:
        return ''
    return found[-1][len('node_') :] if found else ''


def is_fresh(home: Home, thing: Thing) -> bool:
    """Was it changed so recently that another change could have the same date?"""
    return thing.kind == 'f' and thing.when >= home.clock - _JUST_NOW


def note(home: Home, thing: Thing, print_: str) -> list:
    if thing.kind != 'f':
        return [thing.kind, thing.to]
    return [thing.size, thing.when] + ([print_] if is_fresh(home, thing) else [])


def unchanged(home: Home, rel: str, thing: Thing, old: list) -> bool:
    if thing.kind != 'f':
        return old[:2] == [thing.kind, thing.to]
    if old[:2] != [thing.size, thing.when]:
        return False
    return len(old) < 3 or fingerprint(home, rel) == old[2]
