"""The older versions of a file by name: ``gate.v/-1``, ``gate.v/yesterday``.

An Apollo could do this for a file of the type that DSEE kept: its type manager got what came
after the file's name, and any program could read an old version so.  Linux says that a file
is not a directory.  So the name is translated here, and leads to a copy that can only be read.

Git holds the versions.  For a file that is in a Git repository they are its commits.  For any
other they are what SAVE has put in ``~/user_data/versions``, a repository without a working
directory: a line of commits for each file, with one file ``f`` in each.  The first line of a
commit's message is the version's number, which stays when others are dropped, and the last
is the name of the file.

The copies are in a directory like that of an archive (see :mod:`.archives`), so all that
knows how to show an archive's names, and that nothing can be written there, knows it of these.
``in/3`` is version 3 as LD lists it, and ``as/3/gate.v`` the same file, for programs that go
by the end of a name.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import json
import os
import re
import stat
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from ..net import mount
from . import archives

FOLDER = 'user_data/versions'
DAYS = 30  # for which every version stays; of the days before, the last of each
KNOWN = 5.0  # seconds that an answer is good for, when the DM asks again
_WHICH = re.compile(r'-[1-9]\d*|[1-9]\d*|original|yesterday|\d{4}-\d\d-\d\d')
_ZERO = '0' * 40

_known: dict[tuple, tuple[float, str | OSError]] = {}


class VersionError(archives.ArchiveError):
    """There is no such version, or it can't be had; to follow the file's name."""


@dataclass
class Version:
    number: int
    commit: str
    blob: str
    when: int
    runs: bool = False  # may be executed


# ------------------------------------------------------------------ git
def _git(where: list[str], *args: str, data: bytes | None = None, when: int = 0) -> bytes:
    """What Git answers.  ``where`` says which repository."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    for who in ('AUTHOR', 'COMMITTER'):
        env |= {f'GIT_{who}_NAME': 'IdaiOS', f'GIT_{who}_EMAIL': 'idaios@localhost'}
        env[f'GIT_{who}_DATE'] = f'@{when} +0000'
    # A repository from a stranger may name a program to run when Git looks for changes.
    safe = ['--no-optional-locks', '-c', 'core.fsmonitor=false', '-c', 'log.showSignature=false']
    try:
        done = subprocess.run(
            ['git', *safe, *where, *args], input=data or b'', capture_output=True, env=env
        )
    except FileNotFoundError:
        raise VersionError('Git keeps the versions, and it is not on this node') from None
    if done.returncode:
        said = done.stderr.decode(errors='replace').strip().splitlines() or ['Git failed']
        raise VersionError(said[-1].removeprefix('fatal: '))
    return done.stdout


def _tracked(path: str) -> bool:
    """Is this file in a Git repository, and not only beside one?"""
    folder = os.path.dirname(path)
    if not any(os.path.lexists(f'{p}/.git') for p in (folder, *map(str, Path(folder).parents))):
        return False
    try:
        return bool(_git(['-C', folder], 'ls-files', '-z', '--', _plain(path)))
    except VersionError:
        return False  # somebody else's, which Git won't touch


def _plain(path: str) -> str:
    return f':(literal){os.path.basename(path)}'


def _log(where: list[str], *what: str) -> Iterator[tuple[Version, str]]:
    """The versions, the newest first, each with the first line of its message."""
    form = '--format=%x00%x01%H %ct %P%x00%s'
    how = ['--raw', '--no-abbrev', '-z', '--root', '--diff-merges=first-parent', form]
    found = []
    for part in _git(where, 'log', *how, *what).split(b'\0\1')[1:]:
        head, subject, *raw = part.split(b'\0')
        commit, when, *parents = head.decode().split()
        fields = next((r for r in raw if r.lstrip().startswith(b':')), b'').decode().split()
        if len(fields) < 5 or fields[3] == _ZERO or not fields[1].startswith('100'):
            continue  # it was deleted then, or a link
        v = Version(0, commit, fields[3], int(when), fields[1] == '100755')
        found.append((v, subject.decode(errors='replace'), len(parents) > 1))
    made = {v.blob for v, _, merge in found if not merge}
    # A merge that only brought a version in is not another one, nor is a new name.
    found = [(v, subject) for v, subject, merge in found if not merge or v.blob not in made]
    older = [v.blob for v, _ in found[1:]] + ['']
    return ((v, s) for (v, s), before in zip(found, older, strict=True) if v.blob != before)


def _blob_id(data: bytes) -> str:
    return hashlib.sha1(b'blob %d\0' % len(data) + data, usedforsecurity=False).hexdigest()


# ------------------------------------------------------------------ the store in the home
class Store:
    """``~/user_data/versions``."""

    def __init__(self, home: str) -> None:
        self.home, self.path = home, os.path.join(home, FOLDER)
        self.where = [f'--git-dir={self.path}']

    def name(self, path: str) -> str:
        from ..bak.deleted import full_name

        return full_name(path, self.home)

    @staticmethod
    def _ref(name: str) -> str:
        return 'refs/files/' + hashlib.sha256(os.fsencode(name)).hexdigest()[:40]

    def versions(self, path: str) -> list[Version]:
        """The newest first."""
        ref = self._ref(self.name(path))
        if not os.path.isdir(self.path) or not self._tip(ref):
            return []
        found = []
        for v, subject in _log(self.where, ref):
            v.number = int(subject)
            found.append(v)
        return found

    def _tip(self, ref: str) -> str:
        return _git(self.where, 'for-each-ref', '--format=%(objectname)', ref).decode().strip()

    def _commit(self, tree: str, parent: str, message: str, when: int) -> str:
        after = ['-p', parent] if parent else []
        args = ['commit-tree', tree, *after, '-F', '-']
        said = os.fsencode(message)
        return _git(self.where, *args, data=said, when=when).decode().strip()

    def keep(self, path: str, data: bytes, when: float, runs: bool) -> None:
        """Another version, unless it is the same as the newest."""
        name = self.name(path)
        self._make()
        kept = self.versions(path)
        blob = _blob_id(data)
        if kept and kept[0].blob == blob:
            return
        _git(self.where, 'hash-object', '-w', '--stdin', data=data)
        line = f'100{"755" if runs else "644"} blob {blob}\tf\n'
        tree = _git(self.where, 'mktree', data=line.encode()).decode().strip()
        newest = kept[0] if kept else None
        number = newest.number + 1 if newest else 1
        at = max(int(when), newest.when if newest else 0)
        tip = newest.commit if newest else ''
        new = self._commit(tree, tip, f'{number}\n\n{name}\n', at)
        _git(self.where, 'update-ref', self._ref(name), new, tip or _ZERO)
        self._thin(name, [Version(number, new, blob, at, runs), *kept])
        _git(self.where, 'gc', '--auto', '--quiet')

    def _make(self) -> None:
        if os.path.exists(f'{self.path}/HEAD'):
            return
        os.makedirs(self.path, mode=0o700, exist_ok=True)
        _git([], 'init', '--quiet', '--bare', '--template=', self.path)
        # Each version is a few small files until Git packs them: do that early, and wait.
        _git(self.where, 'config', 'gc.auto', '600')
        _git(self.where, 'config', 'gc.autoDetach', 'false')

    def _thin(self, name: str, kept: list[Version]) -> None:
        """Of the days before the last 30, only the last version of each stays, and the first
        of all."""
        recent = str(date.today() - timedelta(days=DAYS))
        stay, days = [], set()
        for v in kept:
            day = str(date.fromtimestamp(v.when))
            if day >= recent or day not in days or v is kept[-1]:
                stay.append(v)
            days.add(day)
        if len(stay) == len(kept):
            return
        parent, changed = '', False
        for v, before in zip(reversed(stay), [None, *reversed(stay)], strict=False):
            was = kept[kept.index(v) + 1] if v is not kept[-1] else None
            changed = changed or was is not before
            if changed:
                tree = _git(self.where, 'rev-parse', f'{v.commit}^{{tree}}').decode().strip()
                parent = self._commit(tree, parent, f'{v.number}\n\n{name}\n', v.when)
            else:
                parent = v.commit
        _git(self.where, 'update-ref', self._ref(name), parent, kept[0].commit)

    def moved(self, old: str, new: str) -> None:
        """An object has another name now: the versions of it, or of the files in it, go
        along.  A name that has versions of its own keeps those."""
        if not os.path.isdir(self.path):
            return
        form = '--format=%(refname) %(objectname)%00%(contents)%00'
        parts = _git(self.where, 'for-each-ref', form, 'refs/files/').split(b'\0')
        for head, message in zip(parts[::2], parts[1::2], strict=False):
            ref, tip = head.decode().split()
            number, _, name = os.fsdecode(message).rstrip('\n').partition('\n\n')
            if name != old and not name.startswith(f'{old}/'):
                continue
            name = new + name[len(old) :]
            if self._tip(self._ref(name)):
                continue
            about = _git(self.where, 'log', '-1', '--format=%T %ct %P', tip).decode().split()
            tree, when, *parent = about
            tip_now = self._commit(tree, ''.join(parent), f'{number}\n\n{name}\n', int(when))
            _git(self.where, 'update-ref', self._ref(name), tip_now, _ZERO)
            _git(self.where, 'update-ref', '-d', ref, tip)


def _store() -> Store:
    from . import names

    return Store(names.home_to_use()[0])


def keep(path: str, data: bytes, when: float | None = None) -> None:
    """What SAVE has written, or is about to replace.  A file that Git looks after gets its
    versions from the commits."""
    from . import names

    path = names.real(path)
    store = _store()
    if _tracked(path) or f'{path}/'.startswith(f'{names.real(store.path)}/'):
        return
    runs = bool(os.stat(path).st_mode & 0o100)
    store.keep(path, data, time.time() if when is None else when, runs)


class Renaming:
    """A command is about to rename an object, and its versions go along."""

    def __init__(self, path: str) -> None:
        store = _store()
        self.store = store if os.path.isdir(store.path) else None
        self.name = store.name(path) if self.store else ''

    def done(self, path: str) -> str:
        """It has this path now.  Says what went wrong, or ''."""
        try:
            if self.store:
                self.store.moved(self.name, self.store.name(path))
        except (OSError, ValueError) as exc:
            return f'its older versions stay under the old name: {exc}'
        return ''


# ------------------------------------------------------------------ finding
def _all(path: str) -> tuple[list[str], list[Version]]:
    """Where the versions of a file are, and which there are, the newest first."""
    if not _tracked(path):
        store = _store()
        return store.where, store.versions(path)
    where = ['-C', os.path.dirname(path)]
    try:
        found = [v for v, _ in _log(where, '--follow', '--', _plain(path))]
    except VersionError:
        return where, []  # added, but nothing was ever committed
    for i, v in enumerate(reversed(found)):
        v.number = i + 1
    return where, found


def is_named(path: str) -> bool:
    """Is this a version under the name of its file, and not as LD lists it?"""
    return archives.is_version(path) and path.split('/')[-3] == 'as'


def leads_in(path: str) -> tuple[str, str] | None:
    """For a path that goes on past a file, the file and which version."""
    folder, _, which = path.rpartition('/')
    if not _WHICH.fullmatch(which) or archives.holds(folder):
        return None
    return (folder, which) if os.path.isfile(folder) else None


def find(path: str, which: str) -> str:
    """The path of a copy of that version.  With ``which`` empty, of a directory with all."""
    from . import names

    real = names.real(path)
    st = os.stat(real)
    key = real, which, st.st_mtime_ns, st.st_size
    when, answer = _known.get(key, (0.0, ''))
    if not mount.may_wait() and time.monotonic() - when < KNOWN:
        if isinstance(answer, OSError):
            raise answer
        if os.path.lexists(answer):
            return answer
    work = functools.partial(_look, key, path, real, which)
    if not mount.may_wait():
        raise archives.Opening(path, work)
    return work()


def _look(key: tuple, path: str, real: str, which: str) -> str:
    _known.clear()  # one answer at a time is enough
    try:
        answer = _found(real, which)
    except OSError as exc:
        if isinstance(exc, VersionError):
            exc.archive = path
        _known[key] = time.monotonic(), exc
        raise
    _known[key] = time.monotonic(), answer
    return answer


def _found(path: str, which: str) -> str:
    where, kept = _all(path)
    if not which:
        if not kept:
            raise VersionError('has no older versions yet')
        return f'{_listing(path, where, kept)}/in'
    with open(path, 'rb') as f:
        data = f.read()
    changed = not kept or kept[0].blob != _blob_id(data)
    st = os.stat(path)
    now = Version(0, '', _blob_id(data), int(st.st_mtime), bool(st.st_mode & 0o100))
    v = _choose([now, *kept] if changed else kept, which)
    if v is now:  # the file has been as it is since then
        folder = _listing(path, where, [now], which)
        _write(folder, which, data, now)
    else:
        folder, which = _listing(path, where, kept), str(v.number)
        archives.fill([f'{folder}/in/{which}'])
    return _with_its_name(folder, which, os.path.basename(path))


def _choose(found: list[Version], which: str) -> Version:
    """``found`` begins with the file as it is now, which has number 0 if it wasn't kept."""
    if which.startswith('-'):
        if int(which[1:]) < len(found):
            return found[int(which[1:])]
        back = len(found) - 1
        raise VersionError(f'goes back only to -{back}' if back else 'has no older versions yet')
    kept = [v for v in found if v.number]
    if which == 'original':
        if not kept:
            raise VersionError('has no older versions yet')
        return kept[-1]
    if which.isdigit():
        v = next((v for v in kept if v.number == int(which)), None)
        if v is None:
            raise VersionError(f'has no version {which}')
        return v
    return _at_the_end_of(found, which)


def _at_the_end_of(found: list[Version], which: str) -> Version:
    try:
        day = (
            date.today() - timedelta(days=1) if which == 'yesterday' else date.fromisoformat(which)
        )
    except ValueError:
        raise VersionError(f'{which} is not a date') from None
    until = datetime.combine(day + timedelta(days=1), datetime.min.time()).timestamp()
    v = next((v for v in found if v.when < until), None)
    if v is None:
        raise VersionError(f'has no version from {which} or before')
    return v


# ------------------------------------------------------------------ the copies
def _listing(path: str, where: list[str], kept: list[Version], name: str = '') -> str:
    """The directory with a file for each version, made now if need be.  The contents come
    when somebody reads them."""
    said = json.dumps([path, where, name, [[v.number, v.blob, v.when] for v in kept]])
    key = hashlib.sha256(said.encode('utf-8', 'surrogateescape')).hexdigest()[:20]
    sizes = [] if name else _sizes(where, kept)

    def make(folder: str) -> archives.About:
        about = archives.About(path, versions=where)
        for v, size in zip(kept, sizes, strict=False):
            at = f'{folder}/in/{v.number}'
            with open(at, 'xb') as f:
                f.truncate(size)
            os.chmod(at, 0o100 if v.runs else 0)
            os.utime(at, (v.when, v.when))
            about.files[str(v.number)] = v.number, 0o755 if v.runs else 0o644, size
            about.blobs[str(v.number)] = v.blob
        os.chmod(f'{folder}/in', 0o500)
        return about

    return archives.directory_for(key, make)


def _sizes(where: list[str], kept: list[Version]) -> list[int]:
    asked = ''.join(f'{v.blob}\n' for v in kept).encode()
    said = _git(where, 'cat-file', '--batch-check=%(objectsize)', data=asked)
    return [int(line) for line in said.split()]


def contents(about: archives.About, name: str) -> bytes:
    return _git(about.versions, 'cat-file', 'blob', about.blobs[name])


def _write(folder: str, name: str, data: bytes, v: Version) -> None:
    at = f'{folder}/in/{name}'
    if os.path.exists(at):
        return
    os.chmod(f'{folder}/in', 0o700)
    with open(f'{at}.part', 'wb') as f:
        f.write(data)
    os.utime(f.name, (v.when, v.when))
    os.chmod(f.name, 0o500 if v.runs else 0o400)
    os.replace(f.name, at)
    os.chmod(f'{folder}/in', 0o500)


def _with_its_name(folder: str, which: str, leaf: str) -> str:
    """The same file under the name that the file has.  ``cc gate.c/-1`` needs the ``.c``."""
    at = f'{folder}/as/{which}/{leaf}'
    source = f'{folder}/in/{which}'
    os.makedirs(os.path.dirname(at), exist_ok=True)
    try:
        os.link(source, at)
    except OSError as exc:
        if exc.errno != errno.EEXIST:
            raise
        if not stat.S_IMODE(os.stat(at).st_mode) & 0o400:
            raise VersionError('has no contents for that version') from None
    return at
