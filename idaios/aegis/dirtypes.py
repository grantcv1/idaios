"""Types of directories and files: kinds that can show what is in them.

An extension.  A type is a directory itself, with these files of text in it:

``type``   what it is, in a line, and below that names, which may be wildcards.  A directory
           that has all of these is of this type without being told so
``files``  names of files that are of this type: one of them is enough.  It may be left out
``icon``   a picture for the parked window, a character to a dot
``show``   a script that writes a page about the directory
``small``  a smaller picture, for lists of names.  It may be left out
``marks``  a script that finds words for names in the tree (see ``marks.py``), or none

They are in ``~/user_data/types`` and ``/SYS/TYPES``, the first of these first, as help pages
are.  A directory says which type it is with that one word in a file ``index.type``.  A
line there with a type and a name is for a file in it (see ``filetypes.py``).  Both can only
name a type and never bring a script, so that looking at a stranger's directory runs
nothing of theirs.

Those in ``/SYS/TYPES`` come with IdaiOS.  A file in the place where your own of that name
would be, with the word ``off`` in it, turns one off.  It is in the home, so an update leaves
it alone.
"""

from __future__ import annotations

import functools
import os
import re
import shlex
from collections.abc import Container
from dataclasses import dataclass, field

from .. import SYS_DIR
from ..net import mount
from . import names, wild
from .regex import AegisRegexError

MARK = 'index.type'
ICON = 24, 18  # dots across and down, at most
SMALL = 13, 13
OFF = 'off'
MOST_TEXT = 4096  # bytes that are read of these files
MOST_MARKS = 1 << 18  # and of an index.type, which has a line for each file with a type


@dataclass(frozen=True)
class DirectoryType:
    name: str
    path: str  # its own directory
    about: str = ''
    signs: tuple[str, ...] = ()
    icon: tuple[str, ...] = ()
    small: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    own: bool = False  # in the home, and not one that comes with IdaiOS

    @property
    def script(self) -> str:
        return os.path.join(self.path, 'show')

    @property
    def marks(self) -> str:
        path = os.path.join(self.path, 'marks')
        return path if os.path.isfile(path) else ''

    @property
    def gives_way(self) -> bool:
        """Does it go only by names with a dot in front?  Those tell how a directory is kept
        and not what is in it, so a type that knows the files themselves goes first."""
        return all(sign.startswith('.') for sign in self.signs)

    def fits(self, found: list[str]) -> bool:
        """Are all its signs among these names?"""
        return bool(self.signs) and all(
            any(pattern and pattern.fullmatch(name) for name in found)
            for pattern in map(_pattern, self.signs)
        )

    def fits_file(self, name: str) -> bool:
        """Is a file of this name of this type?  Capitals don't matter, as they don't for
        the endings that IdaiOS knows itself: Windows programs write BILLS.CSV."""
        patterns = (_pattern(name_, re.I) for name_ in self.files)
        return any(pattern and pattern.fullmatch(name) for pattern in patterns)


@functools.lru_cache(maxsize=256)
def _pattern(sign: str, flags: int = 0) -> re.Pattern | None:
    try:
        return re.compile(wild._component_regex(sign), flags)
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


def _names(lines: list[str]) -> tuple[str, ...]:
    return tuple(line.strip() for line in lines if line.strip())


def _read(name: str, path: str, own: bool) -> DirectoryType:
    about, *more = _text(os.path.join(path, 'type')) or ['']
    files = _names(_text(os.path.join(path, 'files')))
    icon = _drawing(os.path.join(path, 'icon'))
    small = _drawing(os.path.join(path, 'small'), SMALL)
    return DirectoryType(name, path, about.strip(), _names(more), icon, small, files, own)


def places(home: str) -> list[str]:
    return [os.path.join(home, 'user_data', 'types'), str(SYS_DIR / 'TYPES')]


def is_off(home: str, name: str) -> bool:
    """Has the account turned off the type of this name that comes with IdaiOS?"""
    return _text(os.path.join(places(home)[0], name)) == [OFF]


def types_in(home: str) -> dict[str, DirectoryType]:
    """All types for the account that lives in ``home``, by their names."""
    found: dict[str, DirectoryType] = {}
    for own, place in zip((True, False), places(home)):
        try:
            entries = sorted(os.listdir(place))
        except OSError:
            continue  # most people have none of their own
        for name in entries:
            path = os.path.join(place, name)
            if name in found or name.startswith('.') or not name.isprintable():
                continue
            if os.path.isdir(path) and not is_off(home, name):
                found[name] = _read(name, path, own)
    return found


def marks_in(path: str, types: Container[str] = ()) -> tuple[str, dict[str, str]]:
    """What an ``index.type`` says: the type of its directory, or '', and those of files by
    their names.  A type of your own may have a blank in its name, which only a look at the
    types that there are can tell."""
    words, files = [], {}
    for line in mark_lines(path):
        word = line.strip()
        kind, blank, name = line.lstrip().partition(' ')
        if not blank or not name.strip() or word in types:
            words += [word] if word else []
        else:
            files[name] = kind
    return ' '.join(words), files


def mark_lines(path: str) -> list[str]:
    """The lines of a directory's ``index.type``.  Names that aren't UTF-8 survive."""
    path = os.path.join(path, MARK)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding='utf-8', errors='surrogateescape') as f:
            return f.read(MOST_MARKS).removesuffix('\n').split('\n')
    except OSError:
        return []


def mark_in(path: str, types: Container[str] = ()) -> str:
    """What the directory says that it is, or ''."""
    return marks_in(path, types)[0]


def fitting(
    path: str, found: list[str], types: dict[str, DirectoryType]
) -> tuple[list[DirectoryType], str]:
    """The types of a directory with these names in it, and its mark.  A mark that is
    no type's name stands for none, whatever else is there."""
    said = mark_in(path, types) if MARK in found else ''
    if said:
        return [types[said]] if said in types else [], said
    fit = [t for t in types.values() if t.fits(found)]
    return [t for t in fit if not t.gives_way] or fit, ''


def program_of(path: str) -> list[str]:
    """What runs a script: the program in its first line, if it names one as Linux's
    scripts do, or else our shell.  A script that was copied may have lost the right to be
    run by itself, so this doesn't ask for it."""
    from .shell import AEGIS  # which needs the tree, and that the types

    with open(path, 'rb') as f:
        first = f.readline(1000)
    if not first.startswith(b'#!'):
        return [*AEGIS, '-n']
    return shlex.split(first[2:].decode('utf-8', 'replace')) or ['/bin/sh']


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
        # the mark is read each time: a new word in it doesn't change the directory's date
        found, _ = fitting(path, self._names_in(path, changed), self.types)
        return found[0].name if len(found) == 1 else ''

    def _names_in(self, path: str, changed: int) -> list[str]:
        had = self._names.get(path)
        if had is None or had[0] != changed:
            if len(self._names) > 1000:
                self._names.clear()
            try:
                had = changed, os.listdir(path)
            except OSError:
                return []
            self._names[path] = had
        return had[1]

    def all_for(self, path: str) -> list[DirectoryType]:
        """Every type that fits a directory on this node, also where its mark says another."""
        try:
            found = self._names_in(path, os.stat(path).st_mtime_ns)
        except OSError:
            return []
        said = mark_in(path, self.types) if MARK in found else ''
        return [t for t in self.types.values() if t.name == said or t.fits(found)]

    def through(self, path: str) -> str:
        """The same for what a link on this node leads to."""
        try:
            return self.name_for(path, os.stat(path).st_mtime_ns)
        except OSError:
            return ''  # gone this moment

    def small_for(self, path: str) -> tuple[str, ...]:
        name = self.through(path)
        return self.types[name].small if name else ()
