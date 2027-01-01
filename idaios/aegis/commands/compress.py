"""COMPRESS and UNCOMPRESS: make a zip or tar file, and unpack one.

Extensions.  Aegis had nothing like them.  Domain/OS had COMPRESS and UNCOMPRESS in its
Unix environment, for one file at a time, which they replaced by one that ended in ``.Z``.
Ours leave alone what they are given, and a directory becomes one file too.
"""

from __future__ import annotations

import bz2
import gzip
import lzma
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
import zipfile
import zlib
from collections.abc import Callable, Iterator

from .. import archives, names
from ..opts import Parsed, parse
from ..shell import ERROR, OK, Arg, Ctx, ShellError, command
from .files import GOOD, Keeper, copy_tree, expand_all

#: How tar files are packed, by the letters in the last ending.
_PACKED = {'gz': 'gz', 'tgz': 'gz', 'bz2': 'bz2', 'tbz': 'bz2', 'tbz2': 'bz2', 'xz': 'xz'}
_PACKED['txz'] = 'xz'
_OPENS: dict[str, Callable] = {'.gz': gzip.open, '.bz2': bz2.open, '.xz': lzma.open}
_OPTIONS = {'-R': 'flag', '-L': 'flag'} | GOOD


# ------------------------------------------------------------------ making one
class _Zip:
    def __init__(self, path: str, name: str) -> None:
        # dates before 1980 don't fit, and become that
        self.z = zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, strict_timestamps=False)

    def add(self, path: str, name: str, st: os.stat_result) -> None:
        if not stat.S_ISLNK(st.st_mode):
            self.z.write(path, name)
            return
        info = zipfile.ZipInfo(name, max(time.localtime(st.st_mtime)[:6], (1980, 1, 1, 0, 0, 0)))
        info.create_system, info.external_attr = 3, st.st_mode << 16  # Unix, which has links
        self.z.writestr(info, os.readlink(path))

    def close(self) -> None:
        self.z.close()


class _Tar:
    def __init__(self, path: str, name: str) -> None:
        how = _PACKED.get(name.lower().rpartition('.')[2], '')
        self.t = tarfile.open(path, f'w:{how}')  # noqa: SIM115

    def add(self, path: str, name: str, st: os.stat_result) -> None:
        self.t.add(path, name, recursive=False)

    def close(self) -> None:
        self.t.close()


def _objects(path: str, name: str) -> Iterator[tuple[str, str]]:
    """An object and all that is in it: where it is, and its name in the archive."""
    yield path, name
    if os.path.isdir(path) and not os.path.islink(path):
        for leaf in sorted(os.listdir(path)):
            yield from _objects(os.path.join(path, leaf), f'{name}/{leaf}')


def _make(ctx: Ctx, p: Parsed, sources: list[str], path: str, target: str) -> None:
    """Write an archive at ``path`` that will be called ``target``."""
    out = _Zip(path, target) if archives.kind(target) == 'zip' else _Tar(path, target)
    try:
        for source in sources:
            for at, name in _objects(source, os.path.basename(archives.outer(source))):
                if at in (path, target):
                    continue  # it is being put in the directory that it is made of
                st = os.lstat(at)
                if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)) and (
                    not stat.S_ISLNK(st.st_mode)
                ):
                    ctx.err(f'"{ctx.show(at)}" - left out: it is a device, a pipe or a socket')
                    continue
                out.add(at, name, st)
                if p.has('L') and not stat.S_ISDIR(st.st_mode):
                    ctx.stdout.write(f'"{name}" compressed.\n')
    finally:
        out.close()


def _sources(ctx: Ctx, args: list[Arg]) -> list[str]:
    found = []
    for m, _ in expand_all(ctx, args):
        path = names.follow(m.path).rstrip('/')
        if not path or path == names.NET_ROOT.rstrip('/'):
            raise ShellError(f'"{m.shown}" - is too much for one archive')
        if os.path.islink(path):  # what it leads to is packed, by the name that has
            path = os.path.realpath(path)
        if not os.path.exists(path):
            raise ShellError(f'"{m.shown}" - name not found')
        found.append(path)
    if not found:
        raise ShellError('nothing to compress')
    names.unpack(found, deep=True)
    leaves = [os.path.basename(archives.outer(f)) for f in found]
    for leaf in leaves:
        if leaves.count(leaf) > 1:
            raise ShellError(f'"{leaf}" - there are two of this name')
    return found


@command('COMPRESS', 'COMPRESS', 'pack files and directories in a zip or tar file')
def cmd_compress(ctx: Ctx) -> int:
    usage = 'COMPRESS pathname ... [archive_name] [-R] [-L] [-NKEEP]'
    p = parse(ctx, _OPTIONS, usage)
    if not p.rest:
        raise ShellError(f'needs a pathname.  Usage: {usage}')
    keeper = Keeper(ctx, p)
    args, last = p.rest, p.rest[-1]
    if len(args) > 1 and archives.kind(str(last)) and not last.wild:
        jobs = [(_sources(ctx, args[:-1]), ctx.target(last))]
    else:
        jobs = [
            ([path], names.writable(f'{archives.outer(path)}.zip', f'{ctx.show(path)}.zip'))
            if not archives.holds(path)
            else ([path], names.writable(path))
            for path in _sources(ctx, args)
        ]
    status = OK
    for sources, target in jobs:
        shown = ctx.show(target)
        if os.path.isdir(target) or (os.path.lexists(target) and not p.has('R')):
            how = 'is a directory' if os.path.isdir(target) else 'name already exists (use -R)'
            ctx.err(f'"{shown}" - {how}')
            status = ERROR
            continue
        if not _write(ctx, p, keeper, sources, target, shown):
            break
    return status


def _write(
    ctx: Ctx, p: Parsed, keeper: Keeper, sources: list[str], target: str, shown: str
) -> bool:
    """All of it or nothing.  False if the answer to a question was to quit."""
    folder = os.path.dirname(target)
    fd, part = tempfile.mkstemp(prefix='.idaios-', dir=folder)
    os.close(fd)
    try:
        _make(ctx, p, sources, part, target)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(part, 0o666 & ~mask)
        size = os.path.getsize(part)
        ans = keeper.replace(target, shown, lambda: os.replace(part, target))
    finally:
        if os.path.lexists(part):
            os.unlink(part)
    if ans == 'y':
        ctx.stdout.write(f'"{shown}" made, {size:,} bytes.\n')
    return ans != 'q'


# ------------------------------------------------------------------ and unpacking
def _stem(name: str) -> str:
    """``notes`` for ``notes.zip`` and for ``notes.tar.gz``."""
    stem = name.rpartition('.')[0]
    return stem[:-4] if stem.lower().endswith('.tar') else stem


@command('UNCOMPRESS', 'UNCOMPRESS', 'unpack zip and tar files, and single compressed files')
def cmd_uncompress(ctx: Ctx) -> int:
    usage = 'UNCOMPRESS archive_name ... [target] [-R] [-L] [-NKEEP]'
    p = parse(ctx, _OPTIONS, usage)
    if not p.rest:
        raise ShellError(f'needs the name of an archive.  Usage: {usage}')
    keeper = Keeper(ctx, p)
    args, to = p.rest, ''
    if len(args) > 1 and not args[-1].wild and not _packed(ctx.path(args[-1])):
        args, to = args[:-1], ctx.target(args[-1])
    status = OK
    found = expand_all(ctx, args)
    if to and len(found) > 1 and not os.path.isdir(to):
        raise ShellError(f'"{ctx.show(to)}" - not a directory, which several archives need')
    for m, _ in found:
        if os.path.isdir(m.path) or not os.path.exists(m.path):
            ctx.err(
                f'"{m.shown}" - {"is a directory" if os.path.isdir(m.path) else "name not found"}'
            )
            status = ERROR
        elif archives.is_one(m.path):
            status = max(status, _unpack(ctx, p, keeper, m.path, to))
        elif _packed(m.path):
            status = max(status, _unpack_file(ctx, p, keeper, m.path, to))
        else:
            ctx.err(f'"{m.shown}" - not a zip, tar, gz, bz2, xz or Z file')
            status = ERROR
    return status


def _packed(path: str) -> bool:
    ending = os.path.splitext(path)[1]
    return bool(archives.kind(path)) or ending.lower() in _OPENS or ending == '.Z'


def _place(ctx: Ctx, p: Parsed, path: str, leaf: str, to: str) -> str:
    """Where it goes: beside the archive, in the directory ``to``, or by that name."""
    if to and not os.path.isdir(to):
        target = to
    else:
        target = os.path.join(to or os.path.dirname(names.writable(path)), leaf)
    if os.path.lexists(target) and not p.has('R'):
        raise ShellError(f'"{ctx.show(target)}" - name already exists (use -R to replace)')
    return target


def _unpack(ctx: Ctx, p: Parsed, keeper: Keeper, path: str, to: str) -> int:
    source, leaf = names.inside(path), _stem(os.path.basename(path))
    inside = os.listdir(source)
    if len(inside) == 1:  # most often a directory, and another around it would be of no use
        source, leaf = os.path.join(source, inside[0]), inside[0]
    target = _place(ctx, p, path, leaf, to)
    if os.path.isdir(source) and not os.path.islink(source):
        if os.path.lexists(target) and not os.path.isdir(target):
            raise ShellError(f'"{ctx.show(target)}" - is not a directory')
        copy_tree(ctx, p, keeper, source, target)
    else:
        names.unpack([source])
        _put(ctx, keeper, target, lambda: _copied(source, target))
    ctx.stdout.write(f'"{ctx.show(path)}" unpacked to "{ctx.show(target)}".\n')
    return OK


def _copied(source: str, target: str) -> None:
    shutil.copy2(source, target, follow_symlinks=False)
    archives.copied(source, target)


def _put(ctx: Ctx, keeper: Keeper, target: str, do: Callable[[], object]) -> None:
    if os.path.isdir(target):
        raise ShellError(f'"{ctx.show(target)}" - is a directory')
    if keeper.replace(target, ctx.show(target), do) != 'y':
        raise ShellError(f'stopped at "{ctx.show(target)}"')


def _unpack_file(ctx: Ctx, p: Parsed, keeper: Keeper, path: str, to: str) -> int:
    """One file that gzip, bzip2, xz or the old compress has packed."""
    stem, ending = os.path.splitext(path)
    target = _place(ctx, p, path, os.path.basename(stem), to)
    fd, part = tempfile.mkstemp(prefix='.idaios-', dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, 'wb') as out:
            if ending == '.Z':  # Python can't read these, and gzip can
                done = subprocess.run(
                    ['gzip', '-dc', '--', path], stdout=out, stderr=subprocess.DEVNULL
                )
                if done.returncode:
                    raise EOFError
            else:
                with _OPENS[ending.lower()](path, 'rb') as f:
                    shutil.copyfileobj(f, out)
        shutil.copystat(path, part)
        _put(ctx, keeper, target, lambda: os.replace(part, target))
    except (EOFError, zlib.error, lzma.LZMAError, OSError) as exc:
        if isinstance(exc, OSError) and exc.errno:
            raise
        raise ShellError(
            f'"{ctx.show(path)}" - is damaged, or not really a {ending[1:]} file'
        ) from None
    finally:
        if os.path.lexists(part):
            os.unlink(part)
    ctx.stdout.write(f'"{ctx.show(path)}" unpacked to "{ctx.show(target)}".\n')
    return OK
