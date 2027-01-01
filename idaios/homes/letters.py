"""The mailboxes of two homes.

A message has a number in each mailbox, and the same number is another message in the
other.  So messages are told apart by their text, and one that is carried over gets the next
number there.  Drafts are treated alike: one that was changed on both nodes becomes two.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..mail.box import Box
from . import OWN, Home
from .carry import Changed, put

_NAME = re.compile(r'\d+|draft\d*')


@dataclass
class Letters:
    boxes: list[Box]
    #: For each mailbox, the files by what is in them.  Two with the same text count as one.
    found: list[dict[str, list[str]]]
    #: (the text's mark, the home it comes from)
    copies: list[tuple[str, int]] = field(default_factory=list)
    #: (the mark, the home it is deleted from)
    deletes: list[tuple[str, int]] = field(default_factory=list)
    #: read on the other node
    seen: list[tuple[str, int]] = field(default_factory=list)


def _look(box: Box) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    try:
        names = [n for n in os.listdir(box.path) if _NAME.fullmatch(n)]
    except FileNotFoundError:
        return found
    for name in sorted(names, key=lambda n: (n.startswith('d'), len(n), n)):
        mark = hashlib.sha256((box.path / name).read_bytes()).hexdigest()
        found.setdefault(f'{"draft" if name.startswith("d") else "mail"} {mark}', []).append(name)
    return found


def look(homes: list[Home], known: set[str]) -> Letters:
    boxes = [Box(Path(h.at('user_data/mail'))) for h in homes]
    found = [_look(box) for box in boxes]
    new = [{str(n) for n in box.unread()} for box in boxes]
    todo = Letters(boxes, found)
    for side in (0, 1):
        for mark, names in found[side].items():
            if mark not in found[1 - side]:
                (todo.deletes if mark in known else todo.copies).append((mark, side))
            elif new[side].intersection(names) and not new[1 - side].intersection(
                found[1 - side][mark]
            ):
                todo.seen.append((mark, side))
    return todo


def carry(homes: list[Home], todo: Letters) -> set[str]:
    """Returns what both mailboxes have now."""
    for mark, side in todo.copies:
        _copy(todo, mark, side, homes[1 - side].at(f'{OWN}/part'))
    for mark, side in todo.seen:
        for name in todo.found[side][mark]:
            todo.boxes[side].seen(int(name))
    for mark, side in todo.deletes:
        for name in todo.found[side][mark]:
            if name.isdecimal():
                todo.boxes[side].delete(int(name))
            else:
                (todo.boxes[side].path / name).unlink(missing_ok=True)
    now = [_look(box) for box in todo.boxes]
    return now[0].keys() & now[1].keys()


def _copy(todo: Letters, mark: str, side: int, part: str) -> None:
    box, to = todo.boxes[side], todo.boxes[1 - side]
    name = todo.found[side][mark][0]
    st = (box.path / name).stat()
    to.make()
    with open(part, 'wb') as f:
        f.write((box.path / name).read_bytes())
        f.flush()
        os.fsync(f.fileno())
    os.chmod(part, 0o600)
    os.utime(part, ns=(st.st_mtime_ns, st.st_mtime_ns))
    with open(to.path / '.lock', 'w') as lock:
        # It keeps MAIL on this node out, but not on another, which may take the number first.
        fcntl.flock(lock, fcntl.LOCK_EX)
        while True:
            new = _next_name(to, name)
            try:
                put(part, str(to.path / new), new=True)
                break
            except Changed:
                continue
        if name.isdecimal() and (box.new / name).exists():
            (to.new / new).touch(mode=0o600)


def _next_name(box: Box, name: str) -> str:
    if name.isdecimal():
        return str(box.next_number())
    taken = {path.name for path in box.drafts()}
    return next(n for n in ('draft', *(f'draft{i}' for i in range(2, 9999))) if n not in taken)
