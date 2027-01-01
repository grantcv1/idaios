"""The nightly backup, in place of the operator who came in every night.

A systemd timer runs ``aegis --backup-tick`` every quarter of an hour.  That
sees whether a backup is due and whether its tape can be reached, and mostly
does nothing.  So a node that was off at the set time, or away from home, makes
up for it soon after it is back.

``~/user_data/backup/settings`` is what BACKUP was told, and ``state`` what
happened last.  Both are JSON.
"""

from __future__ import annotations

import fcntl
import getpass
import json
import os
import time
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from ..aegis import names
from ..aegis.node import local_node
from . import BackupError
from .deleted import FOLDER, Store
from .tape import Tape, is_tape

ID = 'nightly'
DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
DEFAULTS = {
    'on': False,
    'to': '',
    'at': '02:00',
    'day': 'sunday',
    'keep': 4,
    'trees': [],
    'skip': [],
}
AGAIN = 3600  # seconds before another try after one that went wrong
WORRY = 7 * 86400  # so long without a backup is worth a message
TIMER = Path('/etc/systemd/system/idaios-backup.timer')


class Away(BackupError):
    """The tape is not there now: its node is off or out of reach, or a disk isn't plugged in."""


def folder() -> Path:
    return Path(os.path.expanduser('~/user_data/backup'))


def _read(name: str) -> dict:
    try:
        data = json.loads((folder() / name).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name: str, data: dict) -> None:
    from ..dm.editpad import write_text

    folder().mkdir(mode=0o700, parents=True, exist_ok=True)
    write_text(str(folder() / name), json.dumps(data, indent=1) + '\n')


def settings() -> dict:
    """What BACKUP was told on this node.  Settings that came here from another
    node, with a home that was restored or copied, are not for this one."""
    s = _read('settings')
    return DEFAULTS | (s if s.get('node') == local_node().id else {})


def set_up(new: dict) -> None:
    if not settings()['to'] or new['to'] != settings()['to'] or new['trees'] != settings()['trees']:
        _write('state', {})  # another tape: nothing is on it yet
    if new['on'] and not settings()['on']:
        _write('state', state() | {'since': time.time(), 'worried': False})
    _write('settings', new | {'node': local_node().id})


def state() -> dict:
    return _read('state')


def path_of(name: str) -> str:
    home = os.path.expanduser('~')
    return names.to_linux(name, home, home)


def tape() -> Tape:
    to = settings()['to']
    if not to:
        raise BackupError(
            'no backup tape is set: name one with -DEV, or set up the nightly backup (HELP BACKUP)'
        )
    try:
        path = path_of(to)
    except names.NameError_ as exc:
        raise Away(str(exc)) from None
    if not is_tape(path):
        raise Away(f'"{to}" - no backup tape there')
    return Tape(path, to)


# ------------------------------------------------------------------ when
def last_time(at: str, now: float, day: str = '') -> float:
    """The latest time that it was ``at`` o'clock, on that day of the week if one is given."""
    hour, minute = map(int, at.split(':'))
    t = datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    while t.timestamp() > now or (day and DAYS[t.weekday()] != day):
        t = (t - timedelta(days=1)).replace(hour=hour, minute=minute)
    return t.timestamp()


def due(s: dict, st: dict, now: float) -> str:
    """``full``, ``incr``, or nothing if tonight's has been made."""
    if st.get('full', 0) < last_time(s['at'], now, s['day']):
        return 'full'
    return 'incr' if st.get('last', 0) < last_time(s['at'], now) else ''


# ------------------------------------------------------------------ the run
@contextmanager
def _alone():
    folder().mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(folder() / 'lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BackupError('a backup is being made already') from None
        yield


def running() -> bool:
    try:
        with open(folder() / 'lock') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True


def not_saved(skip: list[str]) -> Callable[[str], bool]:
    """What the nightly backup passes over: caches, the desktop's wastebasket, what was
    deleted (the backups have that from before), and the directories that BACKUP -SKIP named."""
    paths = {path_of(name) for name in skip}

    def passed(path: str) -> bool:
        return (
            path in paths
            or os.path.basename(path) == '.cache'
            or path.endswith(('/.local/share/Trash', f'/{FOLDER}'))
            or os.path.lexists(os.path.join(path, 'CACHEDIR.TAG'))
        )

    return passed


def run(kind: str, **how) -> dict:
    """Make tonight's backup now, and keep the state.  ``how`` is for Tape.write."""
    with _alone():
        s = settings()
        began = time.time()
        try:
            where = tape()
            where.sweep()
            roots = []
            for name in s['trees']:
                path = path_of(name)
                if path.startswith(f'{names.NET_MOUNTS}/'):
                    raise BackupError(
                        f'"{name}" is on another node now ({names.place(path)}): set up its backup there'
                    )
                if not os.path.isdir(path):
                    raise BackupError(f'"{name}" - no such directory')
                roots.append((name, os.path.realpath(path)))
            label = where.write(roots, kind=kind, file_id=ID, skip=not_saved(s['skip']), **how)
        except Away as exc:
            _write('state', state() | {'away': str(exc)})
            raise
        except (BackupError, OSError) as exc:
            try:
                tape()  # was it cut off, by leaving the house say?
            except Away as gone:
                _write('state', state() | {'away': str(gone)})
                raise
            except BackupError:
                pass  # reachable, so the first error is the one to tell
            why = str(getattr(exc, 'strerror', None) or exc)
            _write('state', state() | {'error': why, 'tried': time.time(), 'away': ''})
            raise BackupError(why) from None
        new = {
            'last': began,
            'full': began if label['kind'] == 'full' else state().get('full', 0),
            'label': {k: v for k, v in label.items() if k not in ('roots', 'sha256', 'needs')},
        }
        _write('state', new)
        try:
            where.tidy(ID, s['keep'])
        except (BackupError, OSError) as exc:  # the backup itself is safe
            _write(
                'state',
                new | {'error': f"old backups can't be deleted: {exc}", 'tried': time.time()},
            )
        return label


def tick() -> str:
    """What the timer does.  Returns a line for the system's log."""
    Store(os.path.expanduser('~')).sweep()
    s, st, now = settings(), state(), time.time()
    if not s['on']:
        return ''
    kind = due(s, st, now)
    if not kind or (st.get('error') and 0 <= now - st.get('tried', 0) < AGAIN):
        return ''
    try:
        label = run(kind)
        return f'backup {label["no"]} is made: {label["saved"]} files'
    except BackupError as exc:
        said = str(exc)
    st = state()
    if st.get('error') and not st.get('told'):
        _tell(
            'The nightly backup did not work',
            f'{st["error"]}.\n\nIt is tried again every hour.  BACKUP shows how it '
            'stands, and BACKUP -NOW tries at once.',
        )
        _write('state', st | {'told': True})
    elif now - max(st.get('last', 0), st.get('since', 0)) > WORRY and not st.get('worried'):
        when = time.strftime('%A, %B %d', time.localtime(st['last'])) if st.get('last') else ''
        _tell(
            'No backup for a week',
            (f'The last backup was made on {when}.' if when else 'There is no backup yet.')
            + f'\n{said}.\n\nThe next one is made by itself when the tape can be reached.',
        )
        _write('state', st | {'worried': True})
    return said


def _tell(subject: str, text: str) -> None:
    from ..mail import MailError, post

    try:
        post.send(getpass.getuser(), f'{subject} (//node_{local_node().id})', text)
    except (MailError, OSError):
        pass  # BACKUP shows it all the same
