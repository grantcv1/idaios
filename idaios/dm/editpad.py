"""Pads: the text the Display Manager's windows look into.

A :class:`Pad` is a list of lines with one way to change it, ``replace``.
Everything else (typing, cut, paste, substitute, undo, redo) is built on that, so
undo, marks and other windows on the same pad always stay right.

Kinds of pad:

``edit``        a text file, or a new one; read-only until RO says otherwise
                when it was opened with CV
``input``       lines on their way to a program (or to the DM)
``transcript``  what a shell has written; never changed by the user
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field

MAX_FILE = 64 * 1024 * 1024
UNDO_ENTRIES = {'edit': 8192, 'input': 128}

_UNPRINTABLE = re.compile('[\x00-\x1f\x7f-\x9f\ud800-\udfff]')
TABSTOP = 8  # how a real tab character in a file is shown


class PadError(Exception):
    """Something the DM should say in its output area."""


# ------------------------------------------------------------------ columns
def expand(s: str) -> str:
    """The line as it is drawn: tabs opened out, other control characters as dots."""
    if '\t' in s:
        s = s.expandtabs(TABSTOP)
    return _UNPRINTABLE.sub('.', s)


def visual_col(s: str, col: int) -> int:
    """Where character ``col`` of the line is drawn (``col`` may be past the end)."""
    if '\t' not in s:
        return col
    return len(s[:col].expandtabs(TABSTOP)) + max(0, col - len(s))


def char_col(s: str, vis: int) -> int:
    """The character drawn at screen column ``vis``."""
    if '\t' not in s:
        return vis
    x = 0
    for i, ch in enumerate(s):
        w = TABSTOP - x % TABSTOP if ch == '\t' else 1
        if vis < x + w:
            return i
        x += w
    return len(s) + vis - x


# ------------------------------------------------------------------ pads
@dataclass(eq=False)
class Mark:
    """A place in a pad that moves with the text around it."""

    pad: Pad
    line: int
    col: int
    xy: tuple[int, int] | None = None  # where it was on the screen when it was made


@dataclass
class _Change:
    group: int
    line: int
    col: int
    old: str
    new: str
    version: int  # the pad's version before this change
    cursor: tuple[int, int]


@dataclass(eq=False)
class Pad:
    kind: str = 'edit'
    lines: list[str] = field(default_factory=lambda: [''])
    path: str | None = None
    readonly: bool = False
    insert: bool = True
    title: str = ''  # for a pad that is not a file, such as help
    mail: bool = False  # a message being written: EXIT sends it

    def __post_init__(self) -> None:
        self.followers: list = []  # Marks and Views: anything with .line and .col
        self.changes: list[_Change] = []
        # what UNDO took back, each with the pad's version after it, for REDO
        self.undone: list[tuple[_Change, int]] = []
        self.version = 0
        self.saved_version = 0
        self._next_version = 1
        # the file's (mtime, size) as last read or written
        self.stamp: tuple[int, int] | None = None
        self.new_file = False
        self.backed_up = False
        #: What the last SAVE wrote over, and its date, if that wasn't from here
        self.replaced: tuple[bytes, float] | None = None
        self.newline = '\n'
        self.final_newline = True
        self._typing_at: tuple[int, int] | None = None
        self.saved_by = 0  # the DM command line that last saved it (see WC)

    # -------------------------------------------------------------- reading
    @property
    def modified(self) -> bool:
        return self.kind == 'edit' and self.version != self.saved_version

    @property
    def count(self) -> int:
        return max(1, len(self.lines))

    def line(self, i: int) -> str:
        return self.lines[i] if 0 <= i < len(self.lines) else ''

    def text(self, l1: int, c1: int, l2: int, c2: int) -> str:
        if l1 == l2:
            return self.line(l1)[c1:c2]
        return '\n'.join([self.line(l1)[c1:], *self.lines[l1 + 1 : l2], self.line(l2)[:c2]])

    def clip(self, line: int, col: int) -> tuple[int, int]:
        """The nearest place that has text (the cursor may float past the end of a line)."""
        line = min(max(0, line), self.count - 1)
        return line, min(max(0, col), len(self.line(line)))

    # -------------------------------------------------------------- changing
    def replace(
        self,
        l1: int,
        c1: int,
        l2: int,
        c2: int,
        new: str,
        group: int,
        cursor: tuple[int, int] | None = None,
    ) -> tuple[int, int]:
        """Put ``new`` where the text from (l1, c1) to (l2, c2) was; return where it ends."""
        l1, c1 = self.clip(l1, c1)
        l2, c2 = self.clip(l2, c2)
        old = self.text(l1, c1, l2, c2)
        if old == new:
            return self._end_of(l1, c1, new)
        self.undone.clear()
        self.changes.append(_Change(group, l1, c1, old, new, self.version, cursor or (l1, c1)))
        limit = UNDO_ENTRIES.get(self.kind, 0)
        while len(self.changes) > limit:  # forget whole sets, oldest first
            g = self.changes[0].group
            if g == self.changes[-1].group:
                break
            while self.changes[0].group == g:
                del self.changes[0]
        self.version = self._next_version
        self._next_version += 1
        self._typing_at = None
        return self._splice(l1, c1, l2, c2, new)

    def type(self, line: int, col: int, text: str, group: int) -> tuple[int, int]:
        """Typed characters: a run of them is one step for UNDO."""
        s = self.line(line)
        cursor = (line, col)
        start = min(col, len(s))
        end = start if self.insert else min(len(s), col + len(text))
        full = ' ' * (col - start) + text
        last = self.changes[-1] if self.changes else None
        if last and self._typing_at == (line, col) and end == start == col:
            last.new += full
            self.version = self._next_version
            self._next_version += 1
            pos = self._splice(line, start, line, end, full)
        else:
            pos = self.replace(line, start, line, end, full, group, cursor)
        self._typing_at = pos
        return pos

    @staticmethod
    def _end_of(line: int, col: int, text: str) -> tuple[int, int]:
        n = text.count('\n')
        return (line + n, len(text) - text.rfind('\n') - 1) if n else (line, col + len(text))

    def _splice(self, l1: int, c1: int, l2: int, c2: int, new: str) -> tuple[int, int]:
        joined = self.line(l1)[:c1] + new + self.line(l2)[c2:]
        self.lines[l1 : l2 + 1] = joined.split('\n')
        el, ec = self._end_of(l1, c1, new)
        for f in self.followers:
            p = (f.line, f.col)
            if p <= (l1, c1):
                continue
            if p < (l2, c2):
                f.line, f.col = l1, c1
            elif f.line == l2:
                f.line, f.col = el, ec + f.col - c2
            else:
                f.line += el - l2
        return el, ec

    def undo(self) -> tuple[int, int] | None:
        """Take back the last set of changes; return where the cursor was."""
        if not self.changes:
            return None
        g = self.changes[-1].group
        where = None
        while self.changes and self.changes[-1].group == g:
            ch = self.changes.pop()
            el, ec = self._end_of(ch.line, ch.col, ch.new)
            self._splice(ch.line, ch.col, el, ec, ch.old)
            self.undone.append((ch, self.version))
            self.version = ch.version
            where = ch.cursor
        self._typing_at = None
        return where

    def redo(self) -> tuple[int, int] | None:
        """Make the last set that UNDO took back again; return where it ends."""
        if not self.undone:
            return None
        g = self.undone[-1][0].group
        where = None
        while self.undone and self.undone[-1][0].group == g:
            ch, version = self.undone.pop()
            el, ec = self._end_of(ch.line, ch.col, ch.old)
            where = self._splice(ch.line, ch.col, el, ec, ch.new)
            self.changes.append(ch)
            self.version = version
        self._typing_at = None
        return where

    def forget_changes(self) -> None:
        """Leave nothing for UNDO or REDO."""
        self.changes.clear()
        self.undone.clear()
        self._typing_at = None

    def drop_first_line(self) -> None:
        """The program has read the first line of this input pad."""
        self._splice(0, 0, 1, 0, '')
        self.forget_changes()

    def clear(self) -> None:
        """Empty this input pad, with nothing for UNDO or REDO to bring back."""
        last = self.count - 1
        self._splice(0, 0, last, len(self.line(last)), '')
        self.forget_changes()

    def shift_up(self, n: int) -> None:
        """``n`` lines have gone from the top (a transcript at its size limit)."""
        for f in self.followers:
            f.line, f.col = (f.line - n, f.col) if f.line >= n else (0, 0)
            if hasattr(f, 'top'):
                f.top = max(0, f.top - n)

    # -------------------------------------------------------------- files
    @classmethod
    def open(cls, path: str, readonly: bool) -> Pad:
        pad = cls('edit', path=path, readonly=readonly)
        if not os.path.lexists(path):
            if readonly:
                raise PadError('name not found')
            if not os.path.isdir(os.path.dirname(path)):
                raise PadError('the directory does not exist')
            pad.new_file = True
            return pad
        if os.path.isdir(path):
            raise PadError('is a directory')
        if not os.path.isfile(path):
            raise PadError('is not an ordinary file')
        text = read_text(path)
        pad.stamp = stamp_of(path)
        if text.count('\r\n') and text.count('\r\n') == text.count('\n'):
            pad.newline = '\r\n'
            text = text.replace('\r\n', '\n')
        if text.endswith('\n'):
            text = text[:-1]
        elif text:
            pad.final_newline = False
        pad.lines[:] = text.split('\n')
        return pad

    def contents(self) -> str:
        if self.lines in ([], ['']):
            return ''
        text = '\n'.join(self.lines) + ('\n' if self.final_newline else '')
        return text.replace('\n', self.newline) if self.newline != '\n' else text

    def changed_on_disk(self) -> bool:
        return self.path is not None and stamp_of(self.path) != self.stamp

    def save(self) -> str:
        """Write the pad to its file.  The first time, the file as it was is
        kept as NAME.bak.  Returns a note for the DM output area, or ''."""
        assert self.path
        note, self.replaced = '', None
        if os.path.exists(self.path) and (not self.backed_up or self.changed_on_disk()):
            self.replaced = _contents_of(self.path)
        if not self.backed_up and os.path.exists(self.path):
            try:
                shutil.copy2(self.path, self.path + '.bak')
            except OSError as exc:
                note = f'(no .bak: {exc.strerror})'
        write_text(self.path, self.contents())
        self.backed_up = True
        self.new_file = False
        self.stamp = stamp_of(self.path)
        self.saved_version = self.version
        return note


def _contents_of(path: str) -> tuple[bytes, float] | None:
    """What is in the file, and since when."""
    try:
        with open(path, 'rb') as f:
            return f.read(), os.fstat(f.fileno()).st_mtime
    except OSError:
        return None  # writing to it says why


def stamp_of(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size) if st.st_size else (0, 0)


def read_text(path: str) -> str:
    """A text file's contents.  Bytes that aren't UTF-8 survive a round trip."""
    if os.path.getsize(path) > MAX_FILE:
        raise PadError(f'is too big for a pad (over {MAX_FILE >> 20} MB)')
    with open(path, 'rb') as f:
        data = f.read()
    if b'\0' in data[:8192]:
        raise PadError('is not a text file')
    return data.decode('utf-8', 'surrogateescape')


def write_text(path: str, text: str) -> None:
    """Write a file so that a crash leaves the old one or the new one, never half."""
    data = text.encode('utf-8', 'surrogateescape')
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
    except FileNotFoundError:
        st = None
    folder = os.path.dirname(real)
    if st and (st.st_nlink > 1 or st.st_uid != os.geteuid() or not os.access(folder, os.W_OK)):
        with open(real, 'r+b') as f:  # keep the hard links or the owner: write in place
            f.write(data)
            f.truncate()
        return
    if st and not os.access(real, os.W_OK):
        raise PermissionError(13, 'Permission denied', path)
    fd, tmp = tempfile.mkstemp(prefix='.idaios-', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if st:
            os.chmod(tmp, st.st_mode & 0o7777)
            if st.st_gid != os.stat(tmp).st_gid:
                try:
                    os.chown(tmp, -1, st.st_gid)
                except OSError:
                    pass  # not in that group ourselves: the file gets our own
        else:
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(tmp, 0o666 & ~mask)
        os.replace(tmp, real)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
