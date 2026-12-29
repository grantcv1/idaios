"""Writing and reading a backup.

A backup is a gzipped tar file, so ``tar xzf`` can read it where there is no
IdaiOS.  Two things are added that tar passes over:

* A comment at the front holds the label: what was saved, when and how.
* The file is compressed in blocks of a megabyte or more, each of which can be
  read without those before it.  An index (see :mod:`.tape`) says where in
  which block a file is, so one file can be had from a large backup on another
  node without reading all of it.

An entry describes one object::

    n  name        t  "f", "d" or "l"     p  permissions
    s  size        m  time modified (ns)  c  time the inode changed (ns)
    l  where a link leads
    b  [backup number, block, where the block starts, where the file starts]:
       the block is a place in the compressed file, the others in the tar file
    k  CRC of the contents
    x  true if it wasn't saved well, and so has to be saved again

Names are kept as they were given if they are relative, and otherwise as
:func:`..aegis.names.to_aegis` shows them.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import stat
import tarfile
import time
import zlib
from collections.abc import Callable, Iterator

from . import BackupError

BLOCK = 1 << 20
_COMMENT = 'IdaiOS backup '
_COMMENTS = (_COMMENT, 'Idaios backup ', 'DN2026 backup ')  # as earlier versions wrote it
CHANGED = 'it changed while it was being saved'
_GZIP = 31  # zlib's number for a gzip file with the largest window


def in_tar(name: str) -> str:
    return name.lstrip('/')


# ------------------------------------------------------------------ writing
class _Blocks:
    """The file that tarfile writes to: it compresses, in blocks."""

    def __init__(self, raw) -> None:
        self.raw, self.sha = raw, hashlib.sha256()
        self.written = self.at = 0  # bytes compressed, and before that
        self.block = self.block_at = 0  # where this block starts, in each
        self.z = zlib.compressobj(wbits=_GZIP)

    def _put(self, data: bytes) -> None:
        if data:
            self.raw.write(data)
            self.sha.update(data)
            self.written += len(data)

    def write(self, data: bytes) -> int:
        self._put(self.z.compress(data))
        self.at += len(data)
        return len(data)

    def tell(self) -> int:
        return self.at

    def between_files(self) -> None:
        if self.at - self.block_at >= BLOCK:
            self.end()
            self.block, self.block_at = self.written, self.at
            self.z = zlib.compressobj(wbits=_GZIP)

    def end(self) -> None:
        self._put(self.z.flush())


class _Source:
    """A file being saved.  It may change meanwhile, but the tar file has
    already said how long it is: what is missing is filled up with zeros."""

    def __init__(self, f, size: int, blocks: _Blocks) -> None:
        self.f, self.left, self.blocks = f, size, blocks
        self.start: int | None = None
        self.crc = 0
        self.trouble = ''

    def read(self, n: int) -> bytes:
        if self.start is None:
            self.start = self.blocks.at  # tarfile has just written the header
        n = min(n, self.left)
        try:
            data = b'' if self.trouble else self.f.read(n)
        except OSError as exc:
            data, self.trouble = b'', f"part of it can't be read: {exc.strerror}"
        if len(data) < n:
            self.trouble = self.trouble or CHANGED
            data += bytes(n - len(data))
        self.left -= n
        self.crc = zlib.crc32(data, self.crc)
        return data


class Writer:
    def __init__(self, raw, label: dict) -> None:
        self.label, self.blocks = label, _Blocks(raw)
        self.tar = tarfile.TarFile(
            fileobj=self.blocks,
            mode='w',
            format=tarfile.PAX_FORMAT,
            pax_headers={'comment': _COMMENT + json.dumps(label)},
        )

    def add(self, entry: dict, path: str) -> str:
        """Save one object, and note in ``entry`` where it went.  Returns what was
        wrong with it, if anything.  Raises OSError if it can't be read, with
        nothing written, and BackupError if the backup can't be written."""
        info = tarfile.TarInfo(in_tar(entry['n']))
        info.mode, info.mtime = entry['p'], entry['m'] / 1e9
        self.blocks.between_files()
        if entry['t'] != 'f':
            info.type = tarfile.DIRTYPE if entry['t'] == 'd' else tarfile.SYMTYPE
            info.linkname = entry.get('l', '')
            self._write(info)
            return ''
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with open(fd, 'rb') as f:
            now = os.fstat(fd)
            if not stat.S_ISREG(now.st_mode):
                raise OSError(0, 'it is no longer a file')
            f.peek(1)  # so that one that can't be read says so before the header is out
            info.size = entry['s'] = now.st_size
            entry['m'], entry['c'] = now.st_mtime_ns, now.st_ctime_ns
            source = _Source(f, info.size, self.blocks)
            entry['b'] = [self.label['no'], self.blocks.block, self.blocks.block_at, 0]
            self._write(info, source)
            after = os.fstat(fd)
        entry['b'][3] = self.blocks.at if source.start is None else source.start
        entry['k'] = source.crc
        if (after.st_mtime_ns, after.st_size) != (now.st_mtime_ns, now.st_size):
            source.trouble = source.trouble or CHANGED
        if source.trouble:
            entry['x'] = True
        return source.trouble

    def _write(self, info: tarfile.TarInfo, source: _Source | None = None) -> None:
        try:
            self.tar.addfile(info, source)
        except OSError as exc:
            raise BackupError(f'cannot write the backup: {exc.strerror or exc}') from None

    def close(self) -> None:
        try:
            self.tar.close()
            self.blocks.end()
        except OSError as exc:
            raise BackupError(f'cannot write the backup: {exc.strerror or exc}') from None


# ------------------------------------------------------------------ what there is to save
def look(name: str, path: str) -> dict | None:
    """The entry for one object, or None for a socket or a device."""
    st = os.lstat(path)
    entry = {
        'n': name,
        't': '',
        'p': stat.S_IMODE(st.st_mode),
        's': 0,
        'm': st.st_mtime_ns,
        'c': st.st_ctime_ns,
    }
    if stat.S_ISDIR(st.st_mode):
        entry['t'] = 'd'
    elif stat.S_ISLNK(st.st_mode):
        entry['t'], entry['l'] = 'l', os.readlink(path)
    elif stat.S_ISREG(st.st_mode):
        entry['t'], entry['s'] = 'f', st.st_size
    else:
        return None
    return entry


def walk(
    name: str, path: str, skip: Callable[[str], bool], trouble: Callable[[str, OSError], None]
) -> Iterator[tuple[dict, str]]:
    """A tree, each directory before what is in it.  Other file systems mounted
    in it, such as another node's files, are left out.  ``skip`` is asked about
    each directory in the tree."""
    device = os.lstat(path).st_dev

    def tree(name: str, path: str, top: bool) -> Iterator[tuple[dict, str]]:
        try:
            entry = look(name, path)
            if entry is None:
                return
            if entry['t'] == 'd':
                if not top and (os.lstat(path).st_dev != device or skip(path)):
                    return
                inside = sorted(os.listdir(path))
        except OSError as exc:
            trouble(name, exc)
            return
        yield entry, path
        if entry['t'] == 'd':
            for leaf in inside:
                yield from tree(f'{name.rstrip("/")}/{leaf}', os.path.join(path, leaf), False)

    yield from tree(name, path, True)


def save(
    raw,
    label: dict,
    roots: list[tuple[str, str]],
    *,
    old: dict[str, dict] | None = None,
    wanted: Callable[[dict], bool] | None = None,
    skip: Callable[[str], bool] = lambda path: False,
    listing: Callable[[dict], None] = lambda entry: None,
    trouble: Callable[[str, str], None] = lambda name, why: None,
) -> list[dict]:
    """Write a backup of ``roots``, pairs of a name and a path, to the file ``raw``.
    Files that are as in ``old`` are not saved again, nor are those that aren't
    ``wanted``.  Returns the entries, and puts the totals in the label."""
    old, entries = old or {}, []
    count = saved = size = troubles = 0
    try:
        out = os.fstat(raw.fileno())
        itself = out.st_dev, out.st_ino  # the backup may be written into the tree
    except OSError:
        itself = None

    def bad(name: str, why: object) -> None:
        nonlocal troubles
        troubles += 1
        trouble(name, str(getattr(why, 'strerror', None) or why))

    writer = Writer(raw, label)
    for name, path in roots:
        for entry, where in walk(name, path, skip, bad):
            before = old.get(entry['n'])
            if entry['t'] == 'f' and wanted and not wanted(entry):
                continue
            if before and same(before, entry):
                entry['b'], entry['k'] = before['b'], before['k']
            else:
                try:
                    st = os.lstat(where)
                    if (st.st_dev, st.st_ino) == itself:
                        continue
                    why = writer.add(entry, where)
                except FileNotFoundError:
                    continue  # deleted meanwhile
                except OSError as exc:
                    bad(entry['n'], exc)
                    if before:  # better the last copy than none
                        entries.append({**before, 'x': True})
                    continue
                if why:
                    bad(entry['n'], why)
                if entry['t'] == 'f':
                    saved += 1
                    size += entry['s']
                listing(entry)
            count += entry['t'] == 'f'
            entries.append(entry)
    writer.close()
    label |= {
        'files': count,
        'saved': saved,
        'size': size,
        'packed': writer.blocks.written,
        'sha256': writer.blocks.sha.hexdigest(),
        'troubles': troubles,
    }
    return entries


def same(old: dict, new: dict) -> bool:
    """Is this file as it was in the last backup?  The inode's time also tells of a
    file that was moved here, which may be older than that backup."""
    return (
        old['t'] == new['t'] == 'f'
        and 'b' in old
        and 'x' not in old
        and all(old[k] == new[k] for k in 'smc')
    )


# ------------------------------------------------------------------ reading
class Reader:
    """Files out of a backup on a tape, by where the index says they are."""

    def __init__(self, path: str) -> None:
        self.raw = open(path, 'rb')  # noqa: SIM115
        self.block, self.gz, self.at = -1, None, 0

    def seek(self, where: list) -> None:
        _, block, block_at, start = where
        if self.gz is None or not self.at <= start or start - self.at > 4 * BLOCK:
            self.raw.seek(block)
            self.gz, self.at = gzip.GzipFile(fileobj=self.raw), block_at
        while self.at < start:
            self.read(min(start - self.at, BLOCK))

    def read(self, n: int) -> bytes:
        data = self.gz.read(n)
        if len(data) < n:
            raise EOFError
        self.at += len(data)
        return data

    def close(self) -> None:
        self.raw.close()


def contents(read: Callable[[int], bytes], entry: dict) -> Iterator[bytes]:
    """A saved file's contents, a piece at a time, checked at the end."""
    left, crc = entry['s'], 0
    try:
        while left:
            data = read(min(left, BLOCK))
            if not data:
                raise EOFError
            left -= len(data)
            crc = zlib.crc32(data, crc)
            yield data
    except (EOFError, zlib.error, gzip.BadGzipFile):
        raise BackupError(f'"{entry["n"]}" - the backup is damaged here') from None
    if crc != entry.get('k', crc):
        raise BackupError(f'"{entry["n"]}" - the backup is damaged here')


class Stream:
    """A backup read from front to back: a file written with -TO, or a pipe."""

    def __init__(self, raw) -> None:
        try:
            self.tar = tarfile.open(  # noqa: SIM115
                fileobj=gzip.GzipFile(fileobj=raw), mode='r|'
            )
            comment = self.tar.pax_headers.get('comment', '')
        except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile):
            comment = ''
        if not comment.startswith(_COMMENTS):
            raise BackupError('that is not a backup that WBAK wrote')
        self.label = json.loads(comment[comment.index('{') :])

    def __iter__(self) -> Iterator[tuple[dict, Iterator[bytes]]]:
        roots = [(in_tar(r['n']), r['n']) for r in self.label['roots']]
        try:
            for info in self.tar:
                name = next(
                    (
                        r + info.name[len(t) :]
                        for t, r in roots
                        if info.name == t or info.name.startswith(t.rstrip('/') + '/') or not t
                    ),
                    info.name,
                )
                kind = 'd' if info.isdir() else 'l' if info.issym() else 'f' if info.isreg() else ''
                if not kind:
                    continue
                entry = {
                    'n': name,
                    't': kind,
                    'p': info.mode & 0o7777,
                    's': info.size,
                    'm': round(info.mtime * 1e9),
                }
                if kind == 'l':
                    entry['l'] = info.linkname
                f = self.tar.extractfile(info) if kind == 'f' else None
                yield entry, contents(f.read, entry) if f else iter(())
        except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile):
            raise BackupError('the backup is damaged, or was cut short') from None


def new_label(
    no: int, kind: str, file_id: str, roots: list[dict], when: float | None = None
) -> dict:
    import getpass

    from .. import __version__
    from ..aegis.node import local_node

    return {
        'no': no,
        'kind': kind,
        'id': file_id,
        'date': when or time.time(),
        'node': local_node().id,
        'user': getpass.getuser(),
        'version': __version__,
        'roots': roots,
    }
