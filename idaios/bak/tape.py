"""The tape: a folder with one backup after another in it, by number.

``tape_label``       says that this folder is a tape, and whose
``0007.tar.gz``      backup 7 (see :mod:`.archive`)
``0007.index.gz``    its label on the first line, then an entry for each object

The index of an incremental backup lists everything that was there, not only
what it saved; for the rest it says in which earlier backup the contents are.
So a directory comes back as it was that day, without what had been deleted
since the full backup.  An index is written last: a backup without one was
never finished, and doesn't count.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import subprocess
import time
from collections.abc import Callable, Iterator

from ..net import peers, remote
from ..net.peers import NetError
from . import BackupError
from .archive import new_label, save

LABEL = 'tape_label'
_FIRST = 'IdaiOS backup tape'
_FIRSTS = (_FIRST, 'Idaios backup tape', 'DN2026 backup tape')  # as earlier versions wrote it
_FILE = re.compile(r'(\d{4,})\.(tar\.gz|index\.gz|tar\.gz\.part|index\.gz\.part)')
STALE = 900  # an unfinished file that hasn't grown for so many seconds is nobody's


def is_tape(path: str) -> bool:
    try:
        with open(os.path.join(path, LABEL), encoding='utf-8', errors='replace') as f:
            return f.readline().strip() in _FIRSTS
    except OSError:
        return False


class Tape:
    def __init__(self, path: str, shown: str) -> None:
        self.path, self.shown = path, shown
        if not is_tape(path):
            raise BackupError(
                f'"{shown}" - '
                + (
                    'that folder is not a backup tape'
                    if os.path.isdir(path)
                    else 'no backup tape there'
                )
            )

    @classmethod
    def make(cls, path: str, shown: str) -> Tape:
        """The tape in this folder, a new one if the folder is new or empty."""
        if not is_tape(path):
            os.makedirs(path, mode=0o700, exist_ok=True)
            if os.listdir(path):
                raise BackupError(
                    f'"{shown}" - there are other things in that folder: name a new or an empty one'
                )
            os.chmod(path, 0o700)
            with open(os.path.join(path, LABEL), 'w', encoding='utf-8') as f:
                f.write(
                    f'{_FIRST}\n\nWBAK writes the files in this folder, and RBAK restores from them.\n'
                    'Each .tar.gz is an ordinary tar file.  An incremental backup needs the ones\n'
                    'before it, back to the last full one.\n'
                )
        return cls(path, shown)

    def file(self, no: int, what: str) -> str:
        return os.path.join(self.path, f'{no:04}.{what}.gz')

    def _found(self) -> list[re.Match]:
        return [m for m in map(_FILE.fullmatch, os.listdir(self.path)) if m]

    def numbers(self) -> list[int]:
        """The finished backups, oldest first."""
        found = self._found()
        whole = {int(m[1]) for m in found if m[2] == 'tar.gz'}
        return sorted(whole & {int(m[1]) for m in found if m[2] == 'index.gz'})

    def next(self) -> int:
        return max((int(m[1]) for m in self._found()), default=0) + 1

    # -------------------------------------------------------------- reading
    def label(self, no: int) -> dict:
        return next(self._lines(no))

    def labels(self) -> list[dict]:
        return [self.label(no) for no in self.numbers()]

    def index(self, no: int) -> Iterator[dict]:
        lines = self._lines(no)
        next(lines)
        return lines

    def _lines(self, no: int) -> Iterator[dict]:
        try:
            with gzip.open(self.file(no, 'index'), 'rt', encoding='ascii') as f:
                for line in f:
                    yield json.loads(line)
        except (EOFError, ValueError, gzip.BadGzipFile):
            raise BackupError(f'the index of backup {no} is damaged') from None

    # -------------------------------------------------------------- writing
    def write(
        self,
        roots: list[tuple[str, str]],
        *,
        kind: str = 'full',
        file_id: str = '',
        no: int = 0,
        skip: Callable[[str], bool] = lambda path: False,
        start: Callable[[dict], None] = lambda label: None,
        **how,
    ) -> dict:
        """Save ``roots`` as the next backup, and return its label.  ``kind`` is
        ``full``, ``incr``, or ``part`` when only some files are wanted.  ``start``
        is told the label first; for the rest see :func:`.archive.save`."""
        named = [{'n': name} for name, _ in roots]
        base = self._base(named, file_id) if kind == 'incr' else None
        old = {e['n']: e for e in self.index(base) if e['t'] == 'f'} if base else {}
        label = new_label(
            no or self.next(), 'full' if kind == 'incr' and not base else kind, file_id, named
        )
        if base:
            label['base'] = base
        start(label)
        tar, index = self.file(label['no'], 'tar'), self.file(label['no'], 'index')
        try:
            with _create(tar + '.part') as raw:
                entries = save(
                    raw, label, roots, old=old, skip=lambda p: is_tape(p) or skip(p), **how
                )
                _settle(raw)
            label['needs'] = sorted({e['b'][0] for e in entries if 'b' in e} - {label['no']})
            self._check(tar + '.part', label['sha256'])
            with _create(index + '.part') as raw:
                with gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as z:
                    for line in (label, *entries):
                        z.write(json.dumps(line, separators=(',', ':')).encode() + b'\n')
                _settle(raw)
            os.rename(tar + '.part', tar)
            os.rename(index + '.part', index)
        except OSError as exc:
            self._drop(tar + '.part', index + '.part')
            raise BackupError(f'cannot write the backup: {exc.strerror or exc}') from None
        except BaseException:
            self._drop(tar + '.part', index + '.part')
            raise
        return label

    def _base(self, roots: list[dict], file_id: str) -> int | None:
        """The backup that an incremental one goes on from: the last of the same
        things under the same ID, if all it needs is still there."""
        have = self.numbers()
        for no in reversed(have):
            label = self.label(no)
            if label['kind'] != 'part' and label['roots'] == roots and label['id'] == file_id:
                return no if set(label['needs']) <= set(have) else None
        return None

    def _check(self, path: str, sha: str) -> None:
        """Is it on the disk as it was sent?  The node that has the disk works
        that out, so that nothing has to come back over the network."""
        if path.startswith(f'{peers.NET_MOUNTS}/'):
            host, _, tail = path[len(str(peers.NET_MOUNTS)) + 1 :].partition('/')
            try:
                r = subprocess.run(
                    remote.ssh(host.removeprefix('node-'), ['sha256sum', '/' + tail]),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=3600,
                )
            except (NetError, OSError, subprocess.TimeoutExpired):
                raise BackupError('the other node stopped answering') from None
            if r.returncode:
                raise BackupError('the other node could not read the backup back')
            found = r.stdout.split()[0].lstrip('\\')
        else:
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                while data := f.read(1 << 20):
                    h.update(data)
            found = h.hexdigest()
        if found != sha:
            raise BackupError('the backup did not arrive whole')

    # -------------------------------------------------------------- old ones
    def sweep(self) -> None:
        """Delete what was left unfinished, when a node went out of reach say."""
        for m in self._found():
            path = os.path.join(self.path, m[0])
            if m[2].endswith('.part') and time.time() - os.stat(path).st_mtime > STALE:
                self._drop(path)

    def tidy(self, file_id: str, keep: int) -> list[int]:
        """Delete what is older than the last ``keep`` full backups with this ID.
        Returns the numbers deleted."""
        labels = self.labels()
        full = [lb['no'] for lb in labels if lb['id'] == file_id and lb['kind'] == 'full']
        if len(full) <= keep:
            return []
        first = full[-keep]
        needed = {
            n for lb in labels if lb['id'] != file_id or lb['no'] >= first for n in lb['needs']
        }
        old = [
            lb['no']
            for lb in labels
            if lb['id'] == file_id and lb['no'] < first and lb['no'] not in needed
        ]
        for no in old:
            os.unlink(self.file(no, 'index'))  # first, so that half a backup is never found
            os.unlink(self.file(no, 'tar'))
        return old

    @staticmethod
    def _drop(*paths: str) -> None:
        for path in paths:
            try:
                os.unlink(path)
            except OSError:
                pass  # never written, or gone already


def _create(path: str):
    return open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb')


def _settle(raw) -> None:
    raw.flush()
    os.fsync(raw.fileno())
