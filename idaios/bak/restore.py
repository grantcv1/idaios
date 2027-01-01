"""Putting saved objects back on disk.

Each file is written beside its place and then moved there, so nobody ever
sees half of one, and a file that is on disk is only gone once the saved one
is whole.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable, Iterator

from . import BackupError
from .archive import Reader, contents
from .tape import Tape


def part_of(entry: dict, name: str) -> str | None:
    """Where in the tree called ``name`` this is: "" for its top.  None if it isn't in it."""
    n = entry['n']
    if n == name:
        return ''
    top = name.rstrip('/') + '/'
    return n[len(top) - 1 :] if n.startswith(top) and '..' not in n.split('/') else None


def from_tape(tape: Tape, entries: Iterable[dict]) -> Iterator[tuple[dict, Iterator[bytes]]]:
    """The entries with their contents: directories and links first, then the
    files in the order in which they are on the tape."""
    entries = list(entries)
    yield from ((e, iter(())) for e in entries if e['t'] != 'f')
    reader, at = None, 0
    try:
        for e in sorted(
            (e for e in entries if e['t'] == 'f'), key=lambda e: (e['b'][0], e['b'][3])
        ):
            if reader is None or at != e['b'][0]:
                if reader:
                    reader.close()
                    reader = None
                at = e['b'][0]
                try:
                    reader = Reader(tape.file(at, 'tar'))
                except FileNotFoundError:
                    raise BackupError(
                        f'backup {at}, which holds part of this, is gone from the tape'
                    ) from None
            yield e, _found(reader, e)
    finally:
        if reader:
            reader.close()


def _found(reader: Reader, entry: dict) -> Iterator[bytes]:
    def read(n: int) -> bytes:
        nonlocal there
        if not there:
            reader.seek(entry['b'])
            there = True
        return reader.read(n)

    there = False
    yield from contents(read, entry)


class Restorer:
    """``mode`` is what happens to an object that is on disk already: ``cr``
    leaves it alone and says so, ``md`` leaves it alone, ``ms`` replaces it.
    ``md`` and ``ms`` go on into directories that are there."""

    def __init__(
        self,
        mode: str,
        dates: bool,
        rights: bool,
        done: Callable[[dict, str], None],
        err: Callable[[str], None],
        show: Callable[[str], str],
        instead: Callable[[str, str, str], None] = lambda new, dest, top: os.replace(new, dest),
    ) -> None:
        self.mode, self.dates, self.rights = mode, dates, rights
        self.done, self.err, self.show = done, err, show
        self.instead = instead  # puts a restored file in the place of the one on disk
        self.closed: set[str] = set()  # directories that are not to be gone into
        self.made: list[tuple[str, dict]] = []  # their rights and dates come last
        self.restored = self.kept = self.failed = 0

    def put(self, entry: dict, dest: str, top: str, data: Iterator[bytes]) -> None:
        """Restore one object as ``dest``.  ``top`` is the top of the tree it is in."""
        try:
            self._put(entry, dest, top, data)
        except (OSError, BackupError) as exc:
            self.failed += 1
            if entry['t'] == 'd':
                self.closed.add(dest)
            why = getattr(exc, 'strerror', None)
            self.err(f'"{self.show(dest)}" - {why}' if why else str(exc))

    def _put(self, entry: dict, dest: str, top: str, data: Iterator[bytes]) -> None:
        parent = os.path.dirname(dest)
        if dest == top:
            os.makedirs(parent, exist_ok=True)
        elif self._outside(parent, top):
            return
        try:
            now = os.lstat(dest)
        except FileNotFoundError:
            now = None
        here = now is not None and stat.S_ISDIR(now.st_mode)
        if entry['t'] == 'd':
            if here and self.mode != 'cr':
                return  # merge
            if now is not None and self.mode != 'ms':
                self._keep(dest, top)
                self.closed.add(dest)
                return
            if now is not None:
                os.unlink(dest)
            os.mkdir(dest, 0o700)
            self.made.append((dest, entry))
        else:
            if now is not None and self.mode != 'ms':
                self._keep(dest, top)
                return
            if here:
                raise BackupError(
                    f'"{self.show(dest)}" - a directory is there now: move it away first'
                )
            self._write(entry, dest, top, data)
        self.restored += 1
        self.done(entry, dest)

    def _outside(self, parent: str, top: str) -> bool:
        """Was the directory this belongs in passed over, or is it a link now?"""
        while len(parent) >= len(top):
            if parent in self.closed:
                return True
            if os.path.islink(parent) and parent != top:
                self.closed.add(parent)
                return True
            if parent == top:
                break
            parent = os.path.dirname(parent)
        return False

    def _keep(self, dest: str, top: str) -> None:
        self.kept += 1
        if self.mode == 'cr':
            self.failed += 1
            self.err(
                f'"{self.show(dest)}" - already exists.  -R replaces it, -AS gives the restored one another name'
            )

    def _write(self, entry: dict, dest: str, top: str, data: Iterator[bytes]) -> None:
        new = os.path.join(os.path.dirname(dest), f'.{os.path.basename(dest)[:200]}.rbak-new')
        if os.path.lexists(new):
            os.unlink(new)
        try:
            if entry['t'] == 'l':
                os.symlink(entry['l'], new)
            else:
                with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                    for piece in data:
                        f.write(piece)
                self._finish(new, entry)
            self.instead(new, dest, top)
        except BaseException:
            if os.path.lexists(new):
                os.unlink(new)
            raise

    def _finish(self, path: str, entry: dict) -> None:
        if self.rights:
            os.chmod(path, entry['p'] & 0o1777)
        else:
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(path, (0o777 if entry['t'] == 'd' else 0o666) & ~mask)
        if self.dates:
            os.utime(path, ns=(entry['m'], entry['m']))

    def finish(self) -> None:
        """Give the directories their rights and dates, now that all is in them."""
        for path, entry in reversed(self.made):
            try:
                self._finish(path, entry)
            except OSError as exc:
                self.failed += 1
                self.err(f'"{self.show(path)}" - {exc.strerror}')
        self.made.clear()


def swap(new: str, dest: str, gone: Callable[[str], None]) -> None:
    """Put ``new`` in the place of ``dest``.  Only when that has worked is ``gone`` told where
    the old one is now."""
    old = f'{new}.old'
    os.rename(dest, old)
    try:
        os.rename(new, dest)
    except OSError:
        os.rename(old, dest)
        raise
    gone(old)
