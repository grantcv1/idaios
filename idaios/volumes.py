"""The volumes that MTVOL has given a name, and the half of its work that needs root.

A volume's top directory, its entry directory, is cataloged under a name of the
person's choice, such as ``/floppy``.  Aegis knew a volume again by its unique
ID, whatever drive it was in.  Linux has the UUID of the file system for that,
so ``/etc/idaios/volumes`` holds one line for each volume: UUID, a tab, name.

In WSL, Windows's drives go by their letters.  WSL has them mounted already, as
``/mnt/c``, so the name is a link to that place, and :mod:`.aegis.names` shows
files there by the name.

MTVOL runs this file by itself, through sudo, for what only root may do.  So it
imports nothing else of IdaiOS, and answers in JSON.
"""

from __future__ import annotations

import errno
import functools
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CATALOG = Path(os.environ.get('IDAIOS_ETC') or '/etc/idaios') / 'volumes'
MOUNTINFO = Path('/proc/self/mountinfo')
OSRELEASE = Path('/proc/sys/kernel/osrelease')
#: The name that C: has until somebody gives it another, or takes this one away.
WINDOWS = '/windows'

#: File systems that don't know who owns a file: they are all given to one user.
_OWNERLESS = {'vfat', 'exfat', 'ntfs'}
KINDS = {'ext2', 'ext3', 'ext4', 'xfs', 'btrfs', 'iso9660', 'udf', *_OWNERLESS}
#: Without these, some write to the disk even when they are mounted to be read only.
_LEAVE_ALONE = {
    'ext3': ',noload',
    'ext4': ',noload',
    'xfs': ',norecovery',
    'btrfs': ',rescue=nologreplay',
}


class VolumeError(Exception):
    """Something the person should be told."""


@dataclass(frozen=True)
class Mount:
    kind: str
    source: str
    drive: str = ''  # "C:" if this is a drive of Windows


def _plain(field: str) -> str:
    """mountinfo writes a blank as ``\\040``."""
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), field)


def mounts() -> dict[str, Mount]:
    """What is mounted, by the directory it is mounted on."""
    out = {}
    for line in MOUNTINFO.read_text().splitlines():
        left, _, right = line.partition(' - ')
        where = _plain(left.split()[4])
        kind, source = (_plain(f) for f in right.split(' ')[:2])
        out[where] = Mount(kind, source, _drive(kind, source, where))
    return out


def _drive(kind: str, source: str, where: str) -> str:
    if kind not in ('9p', 'drvfs', 'virtiofs'):
        return ''
    letter = re.fullmatch(r'([A-Za-z]):\\?', source)
    if letter is None and _in_wsl():  # not every WSL has the letter in the source
        letter = re.fullmatch(r'/mnt/([a-z])', where)
    return f'{letter[1].upper()}:' if letter else ''


def _in_wsl() -> bool:
    try:
        return 'microsoft' in OSRELEASE.read_text().lower()
    except OSError:
        return False


@functools.cache
def _c_drive(mountinfo: Path) -> str:
    """Where WSL has C:, or ''.  Asked for with every name, and it doesn't change."""
    try:
        return next((where for where, m in mounts().items() if m.drive == 'C:'), '')
    except OSError:
        return ''


# ------------------------------------------------------------------ the catalog
def read(catalog: Path | None = None) -> dict[str, str]:
    """``{volume: entry directory}``.  A volume is a UUID, a drive letter such as
    ``C:``, or the path of a volume that has no UUID."""
    entries = _lines(catalog)
    if 'C:' not in entries and _c_drive(MOUNTINFO) and not os.path.lexists(WINDOWS):
        entries['C:'] = WINDOWS
    return {volume: entry for volume, entry in entries.items() if entry}


def _lines(catalog: Path | None) -> dict[str, str]:
    """The catalog as it is written.  C: without a name is one that shall have none."""
    try:
        lines = (catalog or CATALOG).read_text().splitlines()
    except OSError:
        return {}  # nothing has been mounted yet
    return dict(line.split('\t', 1) for line in lines if '\t' in line)


def _write(catalog: Path, entries: dict[str, str]) -> None:
    catalog.parent.mkdir(parents=True, exist_ok=True)
    new = catalog.with_name(catalog.name + '.new')
    new.write_text(''.join(f'{k}\t{v}\n' for k, v in entries.items()))
    new.chmod(0o644)
    new.replace(catalog)


def links() -> dict[str, str]:
    """``{'/windows': '/mnt/c'}``: names for what is mounted somewhere else."""
    out = {}
    for volume, entry in read().items():
        if volume.endswith(':'):
            try:
                out[entry] = os.readlink(entry)
            except FileNotFoundError:
                if volume == 'C:' and _c_drive(MOUNTINFO):
                    out[entry] = _c_drive(MOUNTINFO)  # until the installer has made the link
            except OSError:
                continue  # a drive that is mounted under its name
    return out


def holds(path: str) -> str:
    """The entry directory of a volume that would go too if ``path`` were deleted,
    or ''."""
    entries = read()
    if not entries:
        return ''
    mounted = mounts()
    for entry, target in links().items():
        if path in (entry, target):
            return entry
    for entry in entries.values():
        if path == entry or (entry in mounted and entry.startswith(path.rstrip('/') + '/')):
            return entry
    return ''


# ------------------------------------------------------------------ as root
def _u16(data: bytes, at: int) -> int:
    return int.from_bytes(data[at : at + 2], 'little')


def needs_salvaging(kind: str, start: bytes) -> tuple[bool, bool]:
    """From the first 2 KB of a volume: was it left with errors or without being
    dismounted?  And does it have a journal from which Linux puts that right?"""
    if kind in ('ext2', 'ext3', 'ext4'):
        state = _u16(start, 1024 + 58)
        return not state & 1 or bool(state & 2), bool(start[1024 + 96] & 4)
    if kind == 'vfat':
        return bool(start[0x25 if _u16(start, 22) else 0x41] & 1), False
    if kind == 'exfat':
        return bool(_u16(start, 106) & 2), False
    return False, False  # Linux itself refuses to mount the others


def look(source: str) -> dict:
    """What is on a volume.  Nothing is written to it."""
    flags = os.O_RDONLY
    if stat.S_ISBLK(os.stat(source).st_mode):
        flags |= os.O_EXCL  # refused if anything uses it, also in another Ubuntu of WSL
    try:
        fd = os.open(source, flags)
    except OSError as exc:
        if exc.errno == errno.EBUSY:
            raise VolumeError('in use') from None
        if exc.errno == errno.ENOMEDIUM:
            raise VolumeError('there is no disk in it') from None
        raise
    with os.fdopen(fd, 'rb') as f:
        start = f.read(2048)
    said = subprocess.run(
        ['blkid', '-p', '-o', 'export', source], capture_output=True, text=True
    ).stdout
    tags = dict(line.split('=', 1) for line in said.splitlines() if '=' in line)
    kind = tags.get('TYPE', '')
    if kind not in KINDS:
        what = f'holds {kind}, which' if kind else 'has no file system that Linux knows, so it'
        raise VolumeError(f"{what} can't be mounted")
    damaged, journal = needs_salvaging(kind, start.ljust(2048, b'\0'))
    return {'kind': kind, 'id': tags.get('UUID') or source, 'damaged': damaged, 'journal': journal}


def _options(kind: str, protect: bool, force: bool, owner: tuple[int, int]) -> str:
    out = 'nosuid,nodev' + (',ro' + _LEAVE_ALONE.get(kind, '') if protect else '')
    if kind in _OWNERLESS:
        out += f',uid={owner[0]},gid={owner[1]},umask=022'
    return out + (',force' if kind == 'ntfs' and force and _type(kind) == 'ntfs3' else '')


def _type(kind: str) -> str:
    """The driver.  For NTFS that is the kernel's, or else the older ntfs-3g."""
    if kind != 'ntfs':
        return kind
    known = 'ntfs3' in Path('/proc/filesystems').read_text().split()
    modprobe = shutil.which('modprobe')
    if known or (modprobe and not subprocess.run([modprobe, '-q', 'ntfs3']).returncode):
        return 'ntfs3'
    return 'ntfs-3g'


def _run(*argv: str) -> None:
    r = subprocess.run(argv, capture_output=True, text=True)
    if r.returncode:
        said = [line.strip() for line in r.stderr.splitlines() if line.strip()]
        raise VolumeError(said[0].removeprefix(f'{argv[0]}: ') if said else f'{argv[0]} failed')


def _make_entry(catalog: Path, volume: str, entry: str) -> bool:
    """Have an empty directory ready to mount on.  True if it was made just now."""
    known = read(catalog).get(volume) == entry
    if not os.path.lexists(entry):
        os.mkdir(entry)
        return True
    if not known:
        raise VolumeError(f'"{entry}" - name already exists')
    if os.path.islink(entry) or not os.path.isdir(entry) or os.path.ismount(entry):
        raise VolumeError(f'"{entry}" - something else has this name now')
    if os.listdir(entry):
        raise VolumeError(f'"{entry}" - there are files in it, which the volume would hide')
    return False


def _mount_on(catalog: Path, volume: str, entry: str, *how: str) -> None:
    made = _make_entry(catalog, volume, entry)
    try:
        _run('mount', *how, entry)
    except VolumeError:
        if made:
            os.rmdir(entry)
        raise
    _write(catalog, {**_lines(catalog), volume: entry})


def mount(
    catalog: Path, source: str, entry: str, protect: bool, force: bool, owner: tuple[int, int]
) -> None:
    found = look(source)
    options = _options(found['kind'], protect, force, owner)
    if stat.S_ISREG(os.stat(source).st_mode):
        options += ',loop'
    _mount_on(catalog, found['id'], entry, '-t', _type(found['kind']), '-o', options, source)


def mount_drive(
    catalog: Path, drive: str, entry: str, protect: bool, owner: tuple[int, int]
) -> None:
    """A drive of Windows: a name for where WSL has it, or mounted if it hasn't."""
    there = next((at for at, m in mounts().items() if m.drive == drive and at != entry), None)
    if there is None:
        options = f'uid={owner[0]},gid={owner[1]}' + (',ro' if protect else '')
        _mount_on(catalog, drive, entry, '-t', 'drvfs', '-o', options, drive)
        return
    if protect:
        raise VolumeError(f"Windows's drive {drive} is in use, so it can't be protected")
    if read(catalog).get(drive) == entry and os.path.islink(entry):
        os.unlink(entry)  # it may lead to where the drive was before
    elif os.path.lexists(entry):
        raise VolumeError(f'"{entry}" - name already exists')
    os.symlink(there, entry)
    _write(catalog, {**_lines(catalog), drive: entry})


def dismount(catalog: Path, entry: str, uncatalog: bool, gone: bool) -> None:
    entries = read(catalog)
    if entry not in entries.values():
        raise VolumeError(f'"{entry}" - not mounted with MTVOL')
    if entry in mounts():
        _run('umount', *(['-l'] if gone else []), entry)
    if not uncatalog:
        return
    left = {k: v for k, v in entries.items() if v != entry}
    _write(catalog, left | ({'C:': ''} if entries.get('C:') == entry else {}))
    try:
        if os.path.islink(entry):
            os.unlink(entry)
        elif os.path.isdir(entry):
            os.rmdir(entry)
    except OSError as exc:
        raise VolumeError(
            f'"{entry}" - dismounted, but the directory stays: {(exc.strerror or "").lower()}'
        ) from None


def users(entry: str) -> list[int]:
    """The processes that have something on a volume open.  Only names are compared:
    to look at the files themselves could mean waiting for another node."""

    def on_it(path: str) -> bool:
        return path == entry or path.startswith(entry + '/')

    out = []
    for pid in filter(str.isdigit, os.listdir('/proc')):
        proc = f'/proc/{pid}'
        try:
            names = [f'{proc}/{n}' for n in ('cwd', 'root', 'exe')]
            names += [f'{proc}/fd/{n}' for n in os.listdir(f'{proc}/fd')]
            mapped = Path(f'{proc}/maps').read_text(errors='replace').splitlines()
        except OSError:
            continue  # it has ended
        if any(on_it(_target(n)) for n in names) or any(
            on_it(line.split(maxsplit=5)[5]) for line in mapped if line.count('/')
        ):
            out.append(int(pid))
    return out


def _target(link: str) -> str:
    try:
        return os.readlink(link)
    except OSError:
        return ''  # closed meanwhile, or a process of the kernel


def main(argv: list[str]) -> dict:
    catalog, what, *names = argv
    flags = {n for n in names if n.startswith('--')}
    names = [n for n in names if n not in flags]
    owner = (
        int(os.environ.get('SUDO_UID', os.getuid())),
        int(os.environ.get('SUDO_GID', os.getgid())),
    )
    if what == 'look':
        return look(*names)
    if what == 'users':
        return {'users': users(*names)}
    if what == 'mount':
        mount(Path(catalog), *names, '--protect' in flags, '--force' in flags, owner)
    elif what == 'drive':
        mount_drive(Path(catalog), *names, '--protect' in flags, owner)
    elif what == 'dismount':
        dismount(Path(catalog), *names, '--uncatalog' in flags, '--gone' in flags)
    else:
        raise VolumeError(f'"{what}" - not known')
    return {}


if __name__ == '__main__':
    os.chdir('/')  # so as not to be on the volume itself
    try:
        print(json.dumps(main(sys.argv[1:])))
    except VolumeError as exc:
        print(json.dumps({'error': str(exc)}))
    except OSError as exc:
        print(json.dumps({'error': f'"{exc.filename}" - {(exc.strerror or str(exc)).lower()}'}))
