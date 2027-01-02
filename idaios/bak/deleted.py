"""What was deleted or replaced, for RBAK to bring back: ``~/user_data/deleted``.

There is a directory for each day, such as ``2027-01-01``.  In it everything keeps its name
and its contents, so that anybody can look there and copy a file out.  A hidden file beside
each, ``.plan.kept`` for ``plan``, says what it was called, when it went and why.  That is
written first, so that on a full disk nothing has happened yet.  The object appears in one
move, and a note without one doesn't count.

In the home, or anywhere else on its disk, a deleted object is only renamed.  From another
disk or another node it has to be copied, which a large one isn't worth: see
:class:`CannotKeep`.
"""

from __future__ import annotations

import errno
import filecmp
import json
import os
import re
import shutil
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta

from ..aegis import names
from ..aegis.dirtypes import MARK
from ..aegis.filetypes import set_in
from ..aegis.node import local_node

FOLDER = 'user_data/deleted'
TYPE = 'deleted'  # in /SYS/TYPES
DAYS = 30
COPY_MOST = 10**9  # bytes, of one object that has to be copied to be kept
COPY_FAR = 10**8  # the same, if it has to come from another node or go to one
ROOM = 2 * 10**9  # what stays free on the disk of the home, or a twentieth of a small one
_DAY = re.compile(r'\d{4}-\d\d-\d\d')


class CannotKeep(Exception):
    """It would be gone for good, for this reason.  Nothing has happened to it yet."""


@dataclass
class Item:
    """One object that was kept."""

    place: str
    name: str  # as :func:`full_name` gives it
    when: float
    by: str  # the command
    replaced: bool = False
    #: A directory with only those of its files that were replaced
    part: bool = False
    type: str = ''  # that was set for a file, in the index.type beside it


def full_name(path: str, home: str) -> str:
    """One name for a file, however it was typed and on whichever node: ``~/notes/plan``
    in the home, and otherwise ``//node_7ffa/tmp/plan``."""
    folder, leaf = os.path.split(path.rstrip('/'))
    path, home = os.path.join(names.real(folder or '/'), leaf), names.real(home)
    if path.startswith(f'{home}/'):
        return f'~{path[len(home) :]}'
    name = names.place(path)
    return name if name.startswith('//') else f'{local_node().path}{name}'


class Store:
    def __init__(self, home: str) -> None:
        self.home, self.path = home, os.path.join(home, FOLDER)

    def name(self, path: str) -> str:
        return full_name(path, self.home)

    def holds(self, path: str) -> bool:
        """Is this the store, or in it?"""
        return _inside(self.name(path), self.name(self.path))

    # ------------------------------------------------------------ keeping
    def take(
        self, path: str, by: str, *, name: str = '', replaced: bool = False, kind: str = ''
    ) -> None:
        """Delete an object, and keep it.  ``name`` is what it was called, if it has
        another name by now, and ``kind`` the type that was set for it under that one."""
        st = os.lstat(path)
        if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode)):
            os.unlink(path)  # a pipe, a socket or a device has nothing in it to keep
            return
        name, kind = name or self.name(path), kind or set_in(path)
        if _inside(self.name(self.path), name):
            raise CannotKeep('what was deleted before is in it')
        if not os.access(os.path.dirname(path) or '.', os.W_OK):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
        with self._place(name, by, replaced=replaced, kind=kind) as place:
            if _rename(path, place):
                return
            self._copy(path, place)
        try:
            remove(path)
        except OSError:
            if os.path.lexists(path) and not stat.S_ISDIR(st.st_mode):
                _forget(place)  # it is still where it was
            raise

    @contextmanager
    def replacing(
        self, path: str, by: str, new: str = '', *, over: bool = False, part: Part | None = None
    ) -> Iterator[None]:
        """Around the writing of ``new`` in the place of a file or a link, which is kept
        unless the two are the same.  ``over`` says that it is written into the old file, so
        that other names for that file show the new contents too."""
        if over:
            path = os.path.realpath(path)  # the one behind a link is written
        was = os.lstat(path) if os.path.lexists(path) else None
        kind = stat.S_IFMT(was.st_mode) if was else 0
        # What is written to a device, such as /dev/null, replaces nothing.
        if kind not in (stat.S_IFREG, stat.S_IFLNK) or self.holds(path) or _alike(path, new):
            yield
            return
        mine = was.st_uid == os.getuid() and was.st_nlink == 1
        target = (
            part.place(path)
            if part
            else self._place(self.name(path), by, replaced=True, kind=set_in(path))
        )
        with target as place:
            moved = (mine or not over) and _rename(path, place)
            if not moved:
                self._copy(path, place)
        try:
            yield
        except BaseException:
            if moved:
                os.replace(place, path)
                _forget(place)
            elif os.path.lexists(path) and _stamp(os.lstat(path)) == _stamp(was):
                _forget(place)
            raise

    def part(self, top: str, by: str) -> Part:
        return Part(self, top, by)

    @contextmanager
    def _place(
        self, name: str, by: str, *, replaced: bool = False, part: bool = False, kind: str = ''
    ) -> Iterator[str]:
        """A free name in today's directory, for the caller to put the object there."""
        place = ''
        try:
            self.sweep()
            day = os.path.join(self.path, time.strftime('%Y-%m-%d'))
            os.makedirs(self.path, mode=0o700, exist_ok=True)
            self._mark()
            os.makedirs(day, mode=0o700, exist_ok=True)
            place = _free_name(day, name.rpartition('/')[2])
            about = {'name': name, 'when': time.time(), 'by': by, 'replaced': replaced}
            with open(_note(place), 'w', encoding='ascii') as f:
                # A version before 0.95 passes over a note that has anything more in it.
                json.dump(about | {'part': part} | ({'type': kind} if kind else {}), f)
            yield place
        except BaseException as exc:
            if place and not os.path.lexists(place):
                _forget(place)
            if isinstance(exc, (OSError, shutil.Error)):
                raise CannotKeep(_why(exc)) from None
            raise

    def _mark(self) -> None:
        """Say that the directory is of the type in ``/SYS/TYPES/deleted``, for its page."""
        try:
            with open(os.path.join(self.path, MARK), 'x', encoding='ascii') as f:
                f.write(f'{TYPE}\n')
        except OSError:
            pass  # it has one; or the disk is full, which matters more to what comes next

    def _copy(self, path: str, place: str) -> None:
        size = _size(path)
        far = names.leads_away(path) or names.leads_away(self.path)
        if size > (COPY_FAR if far else COPY_MOST):
            way = ' over the network' if far else ''
            raise CannotKeep(f'it is too large to copy to your home{way}')
        self.sweep(size)
        if free(self.path) - size < room(self.path):
            raise CannotKeep('the disk with your home is nearly full')
        half = os.path.join(os.path.dirname(place), f'.{os.getpid()}.part')
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.copytree(path, half, symlinks=True, copy_function=_copy_file)
            else:
                shutil.copy2(path, half, follow_symlinks=False)
            os.rename(half, place)
        finally:
            if os.path.lexists(half):
                remove(half)

    # ------------------------------------------------------------ finding
    def items(self) -> list[Item]:
        """Everything that can come back, the newest first."""
        found = []
        for day in self._days():
            folder = os.path.join(self.path, day)
            try:
                notes = os.listdir(folder)
            except OSError:
                continue  # another shell has just deleted it, since its time was up
            for note in notes:
                if not (note.startswith('.') and note.endswith('.kept')):
                    continue
                place = os.path.join(folder, note[1 : -len('.kept')])
                try:
                    with open(os.path.join(folder, note), encoding='ascii') as f:
                        item = Item(place, **json.load(f))
                except (OSError, ValueError, TypeError):
                    continue  # cut short, or not one of ours
                if os.path.lexists(place):
                    found.append(item)
        return sorted(found, key=lambda item: item.when, reverse=True)

    def _days(self) -> list[str]:
        try:
            return sorted(d for d in os.listdir(self.path) if _DAY.fullmatch(d))
        except FileNotFoundError:
            return []

    # ------------------------------------------------------------ the end
    def sweep(self, size: int = 0) -> None:
        """Delete for good what has waited long enough, and the oldest of the rest if the
        disk is nearly full or wouldn't have room for ``size`` bytes.  Today's and
        yesterday's stay even then."""
        self._mark()  # one from before there was a type gets it now
        today = date.today()
        last, recent = (str(today - timedelta(days=n)) for n in (DAYS, 1))
        for day in self._days():
            if day < last or (day < recent and free(self.path) - size < room(self.path)):
                try:
                    remove(os.path.join(self.path, day))
                except OSError:
                    pass  # somebody else's directory was in it: that stays, and does no harm


class Part:
    """A directory of which some files are replaced.  They are kept together, as one
    object, so that they can be put back together."""

    def __init__(self, store: Store, top: str, by: str) -> None:
        self.store, self.top, self.by = store, os.path.realpath(top), by
        self.at = ''

    @contextmanager
    def place(self, path: str) -> Iterator[str]:
        rel = os.path.relpath(path, self.top)
        if rel.startswith('../'):  # by way of a link
            with self.store._place(self.store.name(path), self.by, replaced=True) as place:
                yield place
            return
        try:
            if not self.at:
                name = self.store.name(self.top)
                with self.store._place(name, self.by, replaced=True, part=True) as at:
                    os.mkdir(at, 0o700)
                self.at = at
            place = os.path.join(self.at, rel)
            os.makedirs(os.path.dirname(place), exist_ok=True)
            yield place
        except (OSError, shutil.Error, CannotKeep) as exc:
            if self.at and not os.listdir(self.at):
                _forget(self.at)
                self.at = ''
            raise exc if isinstance(exc, CannotKeep) else CannotKeep(_why(exc)) from None


def find(items: list[Item], name: str) -> tuple[Item, str] | None:
    """The newest that has this name, or a directory that had it in it; and its path."""
    for item in items:
        if _inside(name, item.name):
            path = item.place + name[len(item.name) :]
            if os.path.lexists(path):
                return item, path
    return None


def remove(path: str) -> None:
    """Delete for good.  Rights on a directory don't protect what is in it: it was deleted
    before, when only the rights of the directory around it counted."""
    if os.path.islink(path) or not os.path.isdir(path):
        os.unlink(path)
        return
    try:
        shutil.rmtree(path)
    except PermissionError:
        os.chmod(path, 0o700)
        for folder, inside, _ in os.walk(path):
            for leaf in inside:
                at = os.path.join(folder, leaf)
                if not os.path.islink(at) and os.stat(at).st_uid == os.getuid():
                    os.chmod(at, 0o700)  # before walk goes into it
        shutil.rmtree(path)


def free(path: str) -> int:
    disk = os.statvfs(path)
    return disk.f_bavail * disk.f_frsize


def room(path: str) -> int:
    disk = os.statvfs(path)
    return min(ROOM, disk.f_blocks * disk.f_frsize // 20)


# ------------------------------------------------------------------ small things
def _inside(name: str, top: str) -> bool:
    return name == top or name.startswith(f'{top}/')


def _note(place: str) -> str:
    folder, leaf = os.path.split(place)
    return os.path.join(folder, f'.{leaf}.kept')


def _free_name(day: str, leaf: str) -> str:
    """``plan``, or ``plan.2`` if there is one.  The end of ``report.md`` stays, since CV
    and other programs go by it."""
    stem, end = os.path.splitext(leaf)
    while len(os.fsencode(stem + end)) > 200:  # the note's name is longer
        stem, end = (stem[:-1], end) if stem else (end[:100], '')
    n, place = 1, os.path.join(day, stem + end)
    while True:
        if not os.path.lexists(place):
            try:
                os.close(os.open(_note(place), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                return place
            except FileExistsError:
                pass  # taken, by another shell perhaps
        n += 1
        place = os.path.join(day, f'{stem}.{n}{end}')


def _forget(place: str) -> None:
    for path in (place, _note(place)):
        if os.path.lexists(path):
            remove(path)


def _rename(path: str, place: str) -> bool:
    try:
        os.rename(path, place)
        return True
    except OSError:
        return False  # on another disk, or not ours to move: a copy will have to do


def _copy_file(source: str, to: str) -> None:
    if stat.S_ISREG(os.lstat(source).st_mode):
        shutil.copy2(source, to)


def _size(path: str) -> int:
    if os.path.islink(path) or not os.path.isdir(path):
        return os.lstat(path).st_size
    return sum(
        os.lstat(os.path.join(folder, f)).st_size
        for folder, _, files in os.walk(path)
        for f in files
    )


def _stamp(st: os.stat_result) -> tuple[int, int, int]:
    return st.st_ino, st.st_size, st.st_mtime_ns


def _alike(path: str, new: str) -> bool:
    if not new or os.path.islink(path) or os.path.islink(new) or not os.path.isfile(new):
        return False
    try:
        return filecmp.cmp(path, new, shallow=False)
    except OSError:
        return False


def _why(exc: OSError | shutil.Error) -> str:
    if isinstance(exc, shutil.Error) and exc.args and isinstance(exc.args[0], list):
        return 'part of it cannot be read'
    return (exc.strerror or str(exc)).lower()
