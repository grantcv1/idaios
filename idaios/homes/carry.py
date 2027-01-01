"""Doing what the plan says."""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from collections.abc import Callable

from ..bak.deleted import CannotKeep, Store
from . import OWN, Home, Thing, check
from .history import note
from .look import now
from .plan import Plan

CHANGED = 'changed in the meantime: left for the next time'


class Changed(OSError):
    def __init__(self) -> None:
        super().__init__(0, CHANGED)


class Carrier:
    """``done`` is called after each object, and ``trouble`` with the name and
    the reason if one couldn't be done."""

    def __init__(self, plan: Plan, done: Callable, trouble: Callable) -> None:
        self.p, self.homes = plan, plan.homes
        self.done, self.trouble = done, trouble
        #: What is deleted or replaced stays on its own node, for RBAK there.
        self.kept = [Store(home.top) for home in self.homes]

    def run(self) -> None:
        # Nothing is deleted before everything is copied.
        for rel, src in sorted(self.p.folders):
            self._try(rel, self._folder, src)
        for rel, newer, name in self.p.both:
            self._try(rel, self._keep_both, newer, name)
        for rel, src in self.p.copies:
            self._try(rel, self._copy, src)
        for rel, side in self.p.deletes:
            self._try(rel, self._delete, side)
        for rel, side in sorted(self.p.empties, reverse=True):
            self._try(rel, self._empty, side)

    def _try(self, rel: str, do: Callable, *args) -> None:
        try:
            try:
                do(rel, *args)
            except CannotKeep as exc:
                raise OSError(0, f"can't be kept for RBAK, so it was left: {exc}") from None
        except OSError as exc:
            if not isinstance(exc, Changed):
                check(self.homes, exc)
            if (was := self.p.was(rel)) and rel not in self.p.things:
                self.p.things[rel] = was
            self.trouble(rel, (exc.strerror or str(exc)).lower())

    # ------------------------------------------------------------ directories
    def _folder(self, rel: str, src: int) -> None:
        home, to = self.homes[src], self.homes[1 - src]
        if not rel or os.path.isdir(to.at(rel)):
            return
        self._folder(os.path.dirname(rel), src)
        mode = stat.S_IMODE(os.stat(home.at(rel)).st_mode)
        os.mkdir(to.at(rel))
        os.chmod(to.at(rel), mode | stat.S_IRWXU)  # files have to go in
        self.p.things[rel] = [['d', ''], ['d', '']]

    def _empty(self, rel: str, side: int) -> None:
        try:
            os.rmdir(self.homes[side].at(rel))
        except OSError as exc:
            # sshfs says "operation not permitted" for one that isn't empty
            if exc.errno == errno.ENOTEMPTY or os.listdir(self.homes[side].at(rel)):
                return  # something new is in it, or something that stays on that node
            raise
        self.done()

    # ------------------------------------------------------------ files and links
    def _check(self, home: Home, rel: str, expected: Thing | None) -> None:
        there = now(home, rel)
        if (there and there[:4]) != (expected and expected[:4]):
            raise Changed

    def _delete(self, rel: str, side: int) -> None:
        home = self.homes[side]
        self._check(home, rel, home.things[rel])
        self._check(self.homes[1 - side], rel, None)
        self.kept[side].take(home.at(rel), 'SYHDIR')
        self.done()

    def _keep_both(self, rel: str, newer: int, name: str) -> None:
        """First the older one gets its new name where it is.  If the node goes away after
        that, two ordinary files are left that each have to be copied."""
        old = self.homes[1 - newer]
        self._check(old, rel, old.things[rel])
        for home in self.homes:
            self._check(home, name, None)
        os.rename(old.at(rel), old.at(name))
        old.things[name] = old.things.pop(rel)
        self._copy(name, 1 - newer, say=False)
        self._copy(rel, newer, say=False)
        self.done()

    def _copy(self, rel: str, src: int, say: bool = True) -> None:
        home, to = self.homes[src], self.homes[1 - src]
        thing, before = home.things[rel], to.things.get(rel)
        self._folder(os.path.dirname(rel), src)
        self._check(to, rel, before)
        part = to.at(f'{OWN}/part')
        try:
            os.unlink(part)
        except FileNotFoundError:
            pass
        print_ = ''
        if thing.kind == 'l':
            self._check(home, rel, thing)
            os.symlink(thing.text, part)
        else:
            print_ = _copy_file(home.at(rel), part, thing)
        with self.kept[1 - src].replacing(to.at(rel), 'SYHDIR'):
            put(part, to.at(rel), new=before is None)
        there = now(to, rel)
        if there is not None:
            pair = [(home, thing), (to, there)]
            self.p.things[rel] = [note(h, t, print_) for h, t in (pair if src == 0 else pair[::-1])]
        if say:
            self.done()


def _copy_file(source: str, part: str, thing: Thing) -> str:
    """Returns the fingerprint of what was copied."""
    sha, size = hashlib.sha256(), 0
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with open(fd, 'rb') as f:
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as g:
            while data := f.read(1 << 20):
                g.write(data)
                sha.update(data)
                size += len(data)
            g.flush()
            os.fsync(g.fileno())
        st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or (size, st.st_size, int(st.st_mtime_ns // 10**9)) != (
        thing.size,
        thing.size,
        thing.when,
    ):
        raise Changed
    os.chmod(part, stat.S_IMODE(st.st_mode))
    os.utime(part, ns=(st.st_mtime_ns, st.st_mtime_ns))
    return sha.hexdigest()


def put(part: str, path: str, new: bool) -> None:
    if new and not os.path.islink(part):
        try:
            os.link(part, path)  # which, unlike a rename, never replaces a file
            os.unlink(part)
            return
        except OSError:
            pass  # there is one now, or this disk has no hard links
    if new and os.path.lexists(path):
        raise Changed
    os.replace(part, path)
