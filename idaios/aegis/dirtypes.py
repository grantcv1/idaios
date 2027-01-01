"""Directory types: kinds of directories that can show what is in them.

An extension.  A type is a directory itself, with these files of text in it:

``type``   what it is, in a line, and below that names, which may be wildcards.  A directory
           that has all of these is of this type without being told so
``icon``   a picture for the parked window, a character to a dot
``show``   a script that writes a page about the directory
``small``  a smaller picture, for lists of names.  It may be left out

They are in ``~/user_data/types`` and ``/SYS/TYPES``, the first of these first, as help pages
are.  A directory says which type it is with that one word in a file ``index.type``.  It
can only name a type and never bring a script, so that looking at a stranger's directory
runs nothing of theirs.
"""

from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass, field

from .. import SYS_DIR
from ..net import mount
from . import names, wild
from .regex import AegisRegexError

MARK = 'index.type'
ICON = 24, 18  # dots across and down, at most
SMALL = 13, 13
MOST_TEXT = 4096  # bytes that are read of these files


@dataclass(frozen=True)
class DirectoryType:
    name: str
    path: str  # its own directory
    about: str = ''
    signs: tuple[str, ...] = ()
    icon: tuple[str, ...] = ()
    small: tuple[str, ...] = ()

    @property
    def script(self) -> str:
        return os.path.join(self.path, 'show')

    def fits(self, found: list[str]) -> bool:
        """Are all its signs among these names?"""
        return bool(self.signs) and all(
            any(pattern and pattern.fullmatch(name) for name in found)
            for pattern in map(_pattern, self.signs)
        )


@functools.lru_cache(maxsize=256)
def _pattern(sign: str) -> re.Pattern | None:
    try:
        return re.compile(wild._component_regex(sign))
    except (AegisRegexError, re.error):
        return None  # half a wildcard fits nothing


def _text(path: str) -> list[str]:
    """The lines of a short file, or none."""
    if not os.path.isfile(path):
        return []  # to open a pipe would mean waiting for whoever is at its other end
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read(MOST_TEXT).splitlines()
    except OSError:
        return []


def icon_rows(lines: list[str], size: tuple[int, int] = ICON) -> tuple[str, ...]:
    """The drawing in a file ``icon``: what is beyond its size doesn't count."""
    return tuple(line[: size[0]] for line in lines[: size[1]])


def _drawing(path: str, size: tuple[int, int] = ICON) -> tuple[str, ...]:
    """What is drawn in this file, or nothing if it has no dots."""
    rows = icon_rows(_text(path), size)
    return rows if any('#' in row for row in rows) else ()


def _read(name: str, path: str) -> DirectoryType:
    about, *more = _text(os.path.join(path, 'type')) or ['']
    signs = tuple(line.strip() for line in more if line.strip())
    icon = _drawing(os.path.join(path, 'icon'))
    small = _drawing(os.path.join(path, 'small'), SMALL)
    return DirectoryType(name, path, about.strip(), signs, icon, small)


def places(home: str) -> list[str]:
    return [os.path.join(home, 'user_data', 'types'), str(SYS_DIR / 'TYPES')]


def types_in(home: str) -> dict[str, DirectoryType]:
    """All types for the account that lives in ``home``, by their names."""
    found: dict[str, DirectoryType] = {}
    for place in places(home):
        try:
            entries = sorted(os.listdir(place))
        except OSError:
            continue  # most people have none of their own
        for name in entries:
            path = os.path.join(place, name)
            if name in found or name.startswith('.') or not name.isprintable():
                continue
            if os.path.isdir(path):
                found[name] = _read(name, path)
    return found


def mark_in(path: str) -> str:
    """What the directory says that it is, or ''."""
    return ' '.join(_text(os.path.join(path, MARK))).strip()


def fitting(
    path: str, found: list[str], types: dict[str, DirectoryType]
) -> tuple[list[DirectoryType], str]:
    """The types of a directory with these names in it, and its mark.  A mark that is
    no type's name stands for none, whatever else is there."""
    said = mark_in(path) if MARK in found else ''
    if said:
        return [types[said]] if said in types else [], said
    return [t for t in types.values() if t.fits(found)], ''


@dataclass
class Registry:
    """For the tree, which looks again every other second, and the menu of links.  It is
    never held up by the node that the home is on."""

    types: dict[str, DirectoryType] = field(default_factory=dict)
    _names: dict[str, tuple[int, list[str]]] = field(default_factory=dict)

    def refresh(self) -> None:
        try:
            with mount.no_waiting():
                home, _ = names.home_to_use()
        except mount.NotYet as exc:
            mount.ask(exc.node)
            return  # those from before will do until it answers
        self.types = types_in(home)

    def name_for(self, path: str, changed: int) -> str:
        """The name of a directory's type, or '' if it has none or could be of several."""
        had = self._names.get(path)
        if had is None or had[0] != changed:
            if len(self._names) > 1000:
                self._names.clear()
            try:
                had = changed, os.listdir(path)
            except OSError:
                return ''
            self._names[path] = had
        # the mark is read each time: a new word in it doesn't change the directory's date
        found, _ = fitting(path, had[1], self.types)
        return found[0].name if len(found) == 1 else ''

    def through(self, path: str) -> str:
        """The same for what a link on this node leads to."""
        try:
            return self.name_for(path, os.stat(path).st_mtime_ns)
        except OSError:
            return ''  # gone this moment

    def small_for(self, path: str) -> tuple[str, ...]:
        name = self.through(path)
        return self.types[name].small if name else ()
