"""Zip and tar files as directories: ``parts.zip/lib/gate.v``.

An extension.  Linux has no directory there, so each archive gets one of ours, outside the
home, the first time that a name leads into it.  In it every file has its name, size and
date from the start, but no contents, and nobody may read it.  What a command is about to
read is taken out of the archive then (:func:`fill`).  So a look around costs little, and
a program that goes its own way is refused and never reads zeros.

Nothing there can be changed: an archive is read only.  The shell, the DM and people see
names such as ``/user/grant/parts.zip/lib`` (:func:`outer`), never the place itself.

An archive comes from anywhere, and isn't trusted.  A name or link that leads out of it is
left out, and so is what is neither file, directory nor link.
"""

from __future__ import annotations

import errno
import fcntl
import functools
import hashlib
import json
import lzma
import os
import re
import shutil
import stat
import tarfile
import tempfile
import threading
import time
import zipfile
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from ..net import mount

_ENDING = r'\.(?:(zip)|tar|tar\.gz|tgz|tar\.bz2|tbz2?|tar\.xz|txz)'
_NAME = re.compile(rf'[^/]{_ENDING}$', re.I)
_WITHIN = re.compile(rf'[^/]{_ENDING}/', re.I)
#: What the two libraries raise for a file that isn't what its name says, or is damaged.
_DAMAGE = (
    tarfile.TarError,
    zipfile.BadZipFile,
    EOFError,
    zlib.error,
    lzma.LZMAError,
    NotImplementedError,  # a zip file packed in a way that Python doesn't know
    ValueError,
)
MOST = 200_000  # names in one archive
LINK_MOST = 4096  # bytes that a link in a zip file may be long
PAGE_MOST = 100 * 10**6  # bytes that are unpacked for the sake of one page
ROOM = 500 * 10**6  # bytes that stay free on the disk
DAYS = 3  # that the files stay after their last use
RETRY = 5.0  # seconds for which a failure is not tried again
TELL_AFTER = 1.5  # seconds of work before a shell says so

#: Linux lets root read what nobody may, and that would be zeros.  So root gets it all at once.
at_once = os.geteuid() == 0

_bad: dict[tuple[str, str], tuple[float, str]] = {}


class ArchiveError(OSError):
    """Why it can't be read, to follow its name."""

    archive = ''  # its path


class Opening(mount.NotYet):
    """The archive has to be read first, in a thread that may take its time."""

    def __init__(self, path: str, work: Callable[[], object]) -> None:
        super().__init__('')
        self.what, self.work = path, work

    def wait(self) -> None:
        try:
            self.work()
        except OSError:
            pass  # the command is told when it tries again


@dataclass
class About:
    """What is in an archive, apart from the contents."""

    path: str
    #: Each file: which one in the archive it is, its permissions and its size
    files: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    left_out: int = 0
    #: For the versions of a file (see :mod:`.versions`): Git's repository, and what it calls
    #: the contents of each
    versions: list[str] = field(default_factory=list)
    blobs: dict[str, str] = field(default_factory=dict)


@dataclass
class _Entry:
    name: str
    kind: str  # file, dir, link or other
    number: int
    mode: int
    size: int
    when: float
    to: str = ''  # for a link, and for another name of a file before it ("same")


# ------------------------------------------------------------------ names
def _base() -> str:
    """Where the directories are: on the disk, since memory is short on a Pi."""
    return os.environ.get('IDAIOS_ARCHIVES') or f'/var/tmp/idaios-{os.getuid()}'


def kind(name: str) -> str:
    """'zip', 'tar' or ''.  Only the name counts, as with Markdown."""
    m = _NAME.search(name)
    return '' if m is None else 'zip' if m[1] else 'tar'


def leads_in(path: str) -> bool:
    """Could this name lead into an archive?  A quick look, without the disk."""
    return bool(_WITHIN.search(path))


def _archive(path: str) -> str:
    """The archive that this is, or that a link leads to, or ''."""
    for p in (path, os.path.realpath(path) if os.path.islink(path) else ''):
        if kind(p) and os.path.isfile(p):
            return p
    return ''


def is_one(path: str) -> bool:
    return bool(_archive(path))


def _split(path: str) -> tuple[str, str] | None:
    """For a file in one of our directories, that directory and the name in the archive."""
    base = _base()
    if not path.startswith(f'{base}/'):
        return None
    key, _, rest = path[len(base) + 1 :].partition('/')
    top, _, name = rest.partition('/')
    if top == 'as':  # a version of a file, under the file's own name
        return f'{base}/{key}', name.partition('/')[0]
    return (f'{base}/{key}', name) if top == 'in' else None


def holds(path: str) -> bool:
    """Is this Linux path in an archive, or is it an older version of a file?"""
    return _split(path) is not None


def is_version(path: str) -> bool:
    at = _split(path)
    about = _about(at[0]) if at else None
    return bool(about and about.versions)


def itself(path: str) -> str:
    """The file that this is an older version of.  Anything else stays as it is."""
    return os.path.dirname(outer(path)) if is_version(path) else path


def outer(path: str) -> str:
    """The path by way of the archive, ``/home/grant/parts.zip/lib``, for a file in ours."""
    while at := _split(path):
        about = _about(at[0])
        if about is None:
            return path  # it is gone, and nobody knows any more what it was
        path = f'{about.path}/{at[1]}' if at[1] else about.path
    return path


def entry(path: str) -> str:
    """The archive itself, for the top of what is in it: that has one name in a tree."""
    at = _split(path)
    about = _about(at[0]) if at and not at[1] else None
    return about.path if about else path


def around(path: str) -> str:
    """A directory with what a page in an archive may need: all there is, or if that is a
    lot, only what is beside it."""
    folder, _ = _split(path)
    about = _about(folder)
    size = sum(size for _, _, size in about.files.values()) if about else 0
    return f'{folder}/in' if size <= PAGE_MOST else os.path.dirname(path)


def left_out(path: str) -> int:
    """How many names there are not in the directory for an archive, if this is one."""
    at = _split(path)
    about = _about(at[0]) if at and not at[1] else None
    return about.left_out if about else 0


def inside(path: str) -> str:
    """For an archive, the directory with what is in it.  Anything else stays as it is."""
    archive = _archive(path)
    return _root(archive) if archive else path


def enter(path: str, into: bool) -> str:
    """Follow a path through the archives on its way; with ``into``, also the last one."""
    at, parts = '', path.strip('/').split('/')
    for i, part in enumerate(parts):
        at = f'{at}/{part}'
        if (into or i < len(parts) - 1) and kind(part) and os.path.isfile(at):
            at = _root(at)
    return at


# ------------------------------------------------------------------ the directories
def _stamp(path: str) -> str:
    try:
        st = os.stat(path)
    except OSError as exc:
        raise ArchiveError((exc.strerror or str(exc)).lower()) from None
    said = f'{path}\0{st.st_mtime_ns}\0{st.st_size}'
    return hashlib.sha256(said.encode('utf-8', 'surrogateescape')).hexdigest()[:20]


def _about(folder: str) -> About | None:
    try:
        return _read_about(folder, os.stat(f'{folder}/about.json').st_mtime_ns)
    except OSError:
        return None


@functools.lru_cache(maxsize=16)
def _read_about(folder: str, changed: int) -> About:
    with open(f'{folder}/about.json', encoding='utf-8') as f:
        d = json.load(f)
    d['files'] = {k: tuple(v) for k, v in d['files'].items()}
    return About(**d)


def _root(path: str) -> str:
    """The directory for an archive, made now if need be."""
    fill([path])  # it may be in another archive
    folder = f'{_base()}/{_stamp(path)}'
    if _about(folder) is None:
        _work(path, (folder, ''), lambda: _build(path, folder))
    _used(folder)
    if at_once:
        fill([f'{folder}/in'], deep=True)
    return f'{folder}/in'


def _work(path: str, key: tuple[str, str], do: Callable[[], object]) -> None:
    """Do what may take a while.  The DM doesn't, and is told what there is to do."""
    when, why = _bad.get(key, (0.0, ''))
    if why and time.monotonic() - when < RETRY:
        raise _error(path, why)

    def work() -> None:
        try:
            do()
        except _DAMAGE:
            why = f'is damaged, or not really a {kind(path)} file'
        except RuntimeError:  # what zipfile raises for a password
            why = 'is locked with a password.  unzip asks for it'
        except ArchiveError as exc:
            why = str(exc)
        except OSError as exc:
            why = f"can't be read: {(exc.strerror or str(exc)).lower()}"
        else:
            _bad.pop(key, None)
            return
        _bad[key] = time.monotonic(), why
        raise _error(path, why)

    if not mount.may_wait():
        raise Opening(outer(path), work)
    word = threading.Timer(TELL_AFTER, telling, [outer(path)]) if telling else None
    if word:
        word.daemon = True
        word.start()
    try:
        work()
    finally:
        if word:
            word.cancel()


def _error(path: str, why: str) -> ArchiveError:
    exc = ArchiveError(why)
    exc.archive = path
    return exc


#: Called with an archive's path when reading it keeps a shell waiting.
telling: Callable[[str], object] | None = None


def _used(folder: str) -> None:
    """So that :func:`_tidy` leaves it, also for a shell that only looks at it."""
    try:
        if time.time() - os.stat(folder).st_mtime > 600:
            os.utime(folder)
    except OSError:
        pass  # only its age is at stake


def _make_base() -> str:
    """Others can write in /var/tmp too, so see whose directory it is."""
    base = _base()
    os.makedirs(base, mode=0o700, exist_ok=True)
    st = os.lstat(base)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise ArchiveError(f"can't be read: {base} is not yours")
    return base


@contextmanager
def _alone(folder: str) -> Iterator[None]:
    """Two windows may want the same archive at once."""
    with open(f'{folder}.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _tidy(base: str) -> None:
    """Archives that nobody has looked at for some days."""
    for name in os.listdir(base):
        folder = os.path.join(base, name)
        try:
            if name.endswith('.lock') or time.time() - os.stat(folder).st_mtime < DAYS * 86400:
                continue
            _remove(folder)
            os.unlink(f'{folder}.lock')
        except OSError:
            continue  # another shell was faster


def _remove(folder: str) -> None:
    if not os.path.isdir(folder):
        return
    for top, _, _ in os.walk(folder):  # each is opened before the walk goes in
        os.chmod(top, 0o700)
    shutil.rmtree(folder)


def _build(path: str, folder: str) -> None:
    _make_directory(folder, lambda at: _Maker(path, f'{at}/in').make())


def directory_for(key: str, make: Callable[[str], About]) -> str:
    """The same kind of directory for what isn't an archive.  ``make`` fills its ``in``."""
    folder = f'{_base()}/{key}'
    if _about(folder) is None:
        _make_directory(folder, make)
    _used(folder)
    if at_once:
        fill([f'{folder}/in'], deep=True)
    return folder


def _make_directory(folder: str, make: Callable[[str], About]) -> None:
    base = _make_base()
    _tidy(base)
    with _alone(folder):
        if _about(folder) is not None:
            return
        _remove(folder)  # one that was stopped half-way
        os.makedirs(f'{folder}/in', mode=0o700)
        about = make(folder)
        part = f'{folder}/about.part'
        with open(part, 'w', encoding='utf-8') as f:
            json.dump(about.__dict__, f)
        os.replace(part, f'{folder}/about.json')


def _clean(name: str) -> str:
    """A name in the archive as one below its top, or '' if it leads out."""
    parts = [p for p in name.split('/') if p not in ('', '.')]
    return '' if '..' in parts else '/'.join(parts)


class _Maker:
    """Makes the directories, the links, and the files without their contents."""

    def __init__(self, path: str, top: str) -> None:
        self.top, self.about = top, About(path)
        self.dates: dict[str, float] = {}
        self.links: list[tuple[str, str]] = []

    def make(self) -> About:
        for n, e in enumerate(_entries(self.about.path)):
            if n >= MOST:
                raise ArchiveError(f'has more than {MOST:,} names in it')
            name = _clean(e.name)
            if not name:
                # many a tar file begins with "./", which is the top itself
                self.about.left_out += e.kind != 'dir' or '..' in e.name.split('/')
                continue
            try:
                self._add(name, e)
            except (OSError, ValueError, OverflowError) as exc:
                if getattr(exc, 'errno', 0) in (errno.ENOSPC, errno.EDQUOT):
                    raise
                self.about.left_out += 1  # too long a name, or below what is a file
        self._link()
        for folder, _, _ in os.walk(self.top, topdown=False):
            when = self.dates.get(os.path.relpath(folder, self.top))
            os.chmod(folder, 0o500)
            if when is not None:
                os.utime(folder, (when, when))
        return self.about

    def _add(self, name: str, e: _Entry) -> None:
        at = os.path.join(self.top, name)
        if e.kind == 'dir':
            os.makedirs(at, exist_ok=True)
            self.dates[name] = e.when
            return
        os.makedirs(os.path.dirname(at), exist_ok=True)
        if e.kind == 'link':
            self.links.append((name, e.to))
            return
        number, mode, size = e.number, e.mode, e.size
        if e.kind == 'same':
            number, mode, size = self.about.files.get(_clean(e.to), (-1, 0, 0))
        if e.kind == 'other' or number < 0:
            self.about.left_out += 1
            return
        if os.path.lexists(at):  # of two with one name the last counts
            os.unlink(at)
        with open(at, 'xb') as f:
            f.truncate(size)
        os.chmod(at, mode & 0o111)
        os.utime(at, (e.when, e.when))
        self.about.files[name] = number, mode, size

    def _link(self) -> None:
        """Links come last, so that no file is written by way of one."""
        made = []
        for name, to in self.links:
            at = os.path.join(self.top, name)
            try:
                os.symlink(to, at)
                made.append(at)
            except (OSError, ValueError):
                self.about.left_out += 1
        top = os.path.realpath(self.top)
        for at in made:
            if os.path.isabs(os.readlink(at)) or not f'{os.path.realpath(at)}/'.startswith(
                f'{top}/'
            ):
                os.unlink(at)
                self.about.left_out += 1


# ------------------------------------------------------------------ the two kinds
def _entries(path: str) -> Iterator[_Entry]:
    return _in_zip(path) if kind(path) == 'zip' else _in_tar(path)


def _in_zip(path: str) -> Iterator[_Entry]:
    with zipfile.ZipFile(path) as z:
        for n, info in enumerate(z.infolist()):
            mode = info.external_attr >> 16
            try:
                when = time.mktime((*info.date_time, 0, 0, -1))
            except (ValueError, OverflowError):
                when = 0.0  # programs that don't care write a month 0
            name = info.filename
            if '/' not in name:
                name = name.replace('\\', '/')  # some on Windows write them so
            what, to = 'dir' if name.endswith('/') else 'file', ''
            if stat.S_ISLNK(mode) and info.file_size <= LINK_MOST:
                what, to = 'link', z.read(info).decode('utf-8', 'surrogateescape')
            yield _Entry(name, what, n, stat.S_IMODE(mode) or 0o644, info.file_size, when, to)


def _in_tar(path: str) -> Iterator[_Entry]:
    with tarfile.open(path, 'r:*') as t:
        for n, info in enumerate(t):
            what = (
                'dir'
                if info.isdir()
                else 'link'
                if info.issym()
                else 'same'
                if info.islnk()
                else 'file'
                if info.isreg()
                else 'other'
            )
            when = max(0.0, float(info.mtime))
            yield _Entry(info.name, what, n, info.mode & 0o777, info.size, when, info.linkname)


@contextmanager
def _contents(path: str, wanted: set[int]) -> Iterator[Iterator[tuple[int, object]]]:
    """The files with these numbers, each open, in the order that they have there: a
    compressed tar file can only be read from its beginning."""
    if kind(path) == 'zip':
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            yield ((n, z.open(infos[n])) for n in sorted(wanted))
        return
    with tarfile.open(path, 'r:*') as t:

        def some() -> Iterator[tuple[int, object]]:
            left = set(wanted)
            for n, info in enumerate(t):
                if n in left:
                    yield n, t.extractfile(info)
                    left.discard(n)
                if not left:
                    return

        yield some()


# ------------------------------------------------------------------ the contents
def _empty(path: str) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and not st.st_mode & 0o400


def fill(paths: list[str], deep: bool = False) -> None:
    """Have the contents there of files in our directories; with ``deep``, also of all that
    is in the directories among them.  Other paths are fine too, and nothing happens."""
    wanted: dict[str, set[str]] = {}
    for path in paths:
        at = _split(os.path.realpath(path)) if holds(path) else None  # a link in there
        about = _about(at[0]) if at else None
        if about is None:
            continue
        folder, name = at
        names = [name]
        if deep and name not in about.files:
            names = [n for n in about.files if not name or n.startswith(f'{name}/')]
        some = {n for n in names if n in about.files and _empty(f'{folder}/in/{n}')}
        if some:
            wanted.setdefault(folder, set()).update(some)
    for folder, names in wanted.items():
        about = _about(folder)
        key = folder, min(names) if len(names) == 1 else f'{len(names)} files'
        _work(about.path, key, functools.partial(_fill, folder, about, names))


def _fill(folder: str, about: About, names: set[str]) -> None:
    if about.versions:
        _fill_versions(folder, about, names)
        return
    if not folder.endswith(f'/{_stamp(about.path)}'):
        raise ArchiveError('has changed since.  Name it again')
    with _alone(folder):
        by_number: dict[int, list[str]] = {}
        for name in names:
            if _empty(f'{folder}/in/{name}'):  # nobody else has done it meanwhile
                by_number.setdefault(about.files[name][0], []).append(name)
        need = sum(about.files[some[0]][2] for some in by_number.values())
        if need and shutil.disk_usage(folder).free - need < ROOM:
            raise ArchiveError(f'needs {need / 1e6:,.0f} MB on the disk, which has no room for it')
        with _contents(about.path, set(by_number)) as found:
            for number, source in found:
                with source, tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
                    try:
                        _copy(source, out, about.files[by_number[number][0]][2])
                    except BaseException:
                        os.unlink(out.name)
                        raise
                _put(out.name, [f'{folder}/in/{n}' for n in by_number[number]])


def _fill_versions(folder: str, about: About, names: set[str]) -> None:
    from . import versions

    with _alone(folder):
        for name in names:
            at = f'{folder}/in/{name}'
            if not _empty(at):
                continue
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
                try:
                    out.write(versions.contents(about, name))
                except BaseException:
                    os.unlink(out.name)
                    raise
            _put(out.name, [at])


def _copy(source, out, size: int) -> None:
    """No more than the archive said there is: a small one can be made to hold terabytes."""
    left = size
    while left > 0 and (data := source.read(min(left, 1 << 20))):
        out.write(data)
        left -= len(data)
    if left:
        raise ArchiveError('is damaged: the end is missing')


def _put(new: str, places: list[str]) -> None:
    """In one move, so that whoever reads there has all of it or nothing."""
    for i, at in enumerate(places):
        folder, old = os.path.dirname(at), os.lstat(at)
        part = new if i == len(places) - 1 else f'{new}.{i}'
        if part != new:
            shutil.copyfile(new, part)
        os.utime(part, ns=(old.st_mtime_ns, old.st_mtime_ns))
        os.chmod(part, _shown_mode(at))
        was = os.stat(folder)
        os.chmod(folder, 0o700)
        try:
            os.replace(part, at)
        finally:
            os.utime(folder, ns=(was.st_atime_ns, was.st_mtime_ns))
            os.chmod(folder, 0o500)


def _shown_mode(path: str) -> int:
    folder, name = _split(path)
    return _about(folder).files[name][1] & 0o555 | 0o400


def copied(source: str, target: str) -> None:
    """A copy out of an archive is an ordinary file, which its owner may change."""
    if not holds(source):
        return
    _unlock(target)
    for top, folders, files in os.walk(source):
        for name in folders + files:
            _unlock(os.path.join(target, os.path.relpath(os.path.join(top, name), source)))


def _unlock(path: str) -> None:
    if os.path.exists(path) and not os.path.islink(path):
        os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) | 0o200)
