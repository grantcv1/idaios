"""What type a file is of: one that was set, one that its name tells, or a built-in kind.

On the Apollo each object had a type, and a program that could read and write it.  OBTY
showed it and set it.  The rest is an extension: a file is known by its name, and its type
(see ``dirtypes.py``) only has a script that shows it.  The file stays the plain file it is.

A type that was set is a line in the file ``index.type`` of the directory, the type, a blank
and the file's name.  An attribute of the file itself would be closer to Aegis, but sshfs
doesn't pass those on, so another node would see another type, and Git, zip and cp lose them.
"""

from __future__ import annotations

import contextlib
import os
import re
import stat
import tempfile

from . import archives, names
from .dirtypes import MARK, MOST_MARKS, DirectoryType, mark_lines, marks_in

ENDINGS = {
    '.md': 'Markdown',
    '.markdown': 'Markdown',
    '.adoc': 'AsciiDoc',
    '.asciidoc': 'AsciiDoc',
    '.html': 'HTML',
    '.htm': 'HTML',
    '.xhtml': 'HTML',
}

NONE = 'nil'  # Aegis's word for no type
TEXT = 'uasc'
#: What IdaiOS shows by itself.  Of these, OBTY can set those that only the name tells.
BUILT_IN = {
    'asciidoc': 'AsciiDoc, formatted',
    'html': 'Web pages',
    'markdown': 'Markdown, formatted',
    'pdf': 'PDF files, by what is in them',
    'picture': 'Photos and other pictures, by what is in them',
    'svg': 'SVG drawings, by what is in them',
    'tar': 'Tar files, which open as directories',
    TEXT: 'Text',
    'zip': 'Zip files, which open as directories',
}
FORMATS = {'asciidoc': 'AsciiDoc', 'html': 'HTML', 'markdown': 'Markdown'}
SETTABLE = (*FORMATS, TEXT)
#: Words that LD has for objects, so no type of your own can have them for a name
TAKEN = (*BUILT_IN, NONE, 'binary', 'dev', 'dir', 'elf', 'file', 'link')

_BEFORE_XML = re.compile(rb'\s+|<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^>[]*(?:\[.*?\]\s*)?>', re.S)


# ------------------------------------------------------------------ what is built in
def kind_in(head: bytes) -> str | None:
    """The same, by the first bytes."""
    if b'%PDF-' in head[:1024]:
        return 'pdf'
    if (
        head.startswith(
            (b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF87a', b'GIF89a', b'II*\0', b'MM\0*')
        )
        or (head[:4] == b'RIFF' and head[8:12] == b'WEBP')
        or (head[:2] == b'BM' and head[6:10] == bytes(4))
    ):
        return 'picture'
    return 'svg' if _is_svg(head) else None


def _is_svg(head: bytes) -> bool:
    """Is svg the first element?  A web page may have one further on."""
    at = 3 if head.startswith(b'\xef\xbb\xbf') else 0
    # Step by step: one pattern for all of it takes for ever on a file that begins
    # with many blanks or comments and is something else.
    while m := _BEFORE_XML.match(head, at):
        at = m.end()
    return re.compile(rb'<(?:\w+:)?svg[\s>]').match(head, at) is not None


def built_in(path: str, head: bytes = b'') -> str:
    """The built-in kind of a file, by its name and its first bytes, or ''."""
    if archive := archives.kind(path):
        return archive
    return kind_in(head) or ENDINGS.get(os.path.splitext(path)[1].lower(), '').lower()


def _plain(path: str, head: bytes) -> str:
    if head.startswith(b'\x7fELF'):
        return 'elf'
    return 'binary' if b'\0' in head[:1024] else TEXT


# ------------------------------------------------------------------ which type it is
def set_in(path: str) -> str:
    """The type that was set for a file, or ''.  An older version has that of the file."""
    folder, name = os.path.split(archives.itself(path))
    return marks_in(folder)[1].get(name, '')


def by_name(name: str, types: dict[str, DirectoryType]) -> list[DirectoryType]:
    """The types whose names this file has.  Your own go before those of IdaiOS."""
    fit = [t for t in types.values() if t.fits_file(name)]
    return [t for t in fit if t.own] or fit


def fitting(path: str, types: dict[str, DirectoryType]) -> tuple[list[DirectoryType], str]:
    """The types of a file, and the one that was set.  A word there that is no type's
    name stands for none, as it does for a directory."""
    path = archives.itself(path)
    if archives.holds(path):
        names.unpack([os.path.join(os.path.dirname(path), MARK)])
    said = set_in(path)
    if said:
        return [types[said]] if said in types else [], said
    return by_name(os.path.basename(path), types), ''


class Look:
    """The word for each of many objects, for LD and the tree."""

    def __init__(self, types: dict[str, DirectoryType], known: dict | None = None) -> None:
        self.types = types
        self._set: dict[str, dict[str, str]] = {}  # by directory
        self._known = {} if known is None else known  # what a look into files has found

    def word(self, path: str, st: os.stat_result, away: bool = False) -> str:
        """``away`` is for a file on another node, which isn't asked: only its name counts."""
        for is_it, word in (stat.S_ISDIR, 'dir'), (stat.S_ISLNK, 'link'):
            if is_it(st.st_mode):
                return word
        if not stat.S_ISREG(st.st_mode):
            return 'dev'
        held = archives.holds(path)
        path = archives.itself(path)
        folder, name = os.path.split(path)
        if not away:
            if folder not in self._set:
                self._set[folder] = marks_in(folder)[1]
            said = self._set[folder].get(name, '')
            if said in self.types or said in SETTABLE:
                return said
        fit = by_name(name, self.types)
        if len(fit) == 1:
            return fit[0].name
        if away or held:  # what is in it would have to be fetched first
            return built_in(path) or 'file'
        key = path, st.st_mtime_ns, st.st_size
        if key not in self._known:
            self._known[key] = self._inside(path)
        return self._known[key]

    @staticmethod
    def _inside(path: str) -> str:
        try:
            with open(path, 'rb') as f:
                head = f.read(8192)  # an SVG file may begin with long comments
        except OSError:
            return 'file'  # a plain file we may not read, e.g. /swapfile
        return built_in(path, head) or _plain(path, head)


# ------------------------------------------------------------------ setting it
def set_type(path: str, kind: str) -> None:
    """Keep a file's type, or with '' forget it."""
    folder, name = os.path.split(path)
    if '\n' in name:
        raise OSError(0, 'a name with a line end in it can have no type')
    lines = mark_lines(folder)
    if sum(len(os.fsencode(line)) + 1 for line in lines) > MOST_MARKS:
        raise OSError(0, f'{MARK} is too large')
    kept = [line for line in lines if line.lstrip().partition(' ')[2] != name]
    if kind:
        kept.append(f'{kind} {name}')
    _write(folder, lines, kept)


def set_directory(path: str, kind: str, types: dict[str, DirectoryType]) -> None:
    """The same for a directory, whose type is the one word without a name."""
    lines = mark_lines(path)
    files = [s for s in lines if s.strip().partition(' ')[2] and s.strip() not in types]
    _write(path, lines, [*([kind] if kind else []), *files])


def _write(folder: str, before: list[str], lines: list[str]) -> None:
    """In one move: another shell, or another node, may be reading it."""
    if lines == before:
        return
    path = os.path.realpath(os.path.join(folder, MARK))
    if not any(line.strip() for line in lines):
        os.unlink(path)
        return
    there = os.path.exists(path)
    if there and not os.access(path, os.W_OK):
        raise PermissionError(13, 'Permission denied')
    fd, new = tempfile.mkstemp(prefix='.idaios-', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', errors='surrogateescape') as f:
            f.writelines(f'{line}\n' for line in lines)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(new, stat.S_IMODE(os.stat(path).st_mode) if there else 0o666 & ~mask)
        os.replace(new, path)
    except BaseException:
        with contextlib.suppress(OSError):  # the first trouble is the one to tell
            os.unlink(new)
        raise


def carry(said: str, target: str, was_there: bool) -> None:
    """A file that had this type was put at ``target``, over another if one ``was_there``.
    Without a type, a line that is there already came along in an index.type."""
    if said or was_there:
        set_type(target, said)
