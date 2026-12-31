"""MTVOL and DMTVOL: mount a volume under a name of your own, and dismount it.

What only root may do is in :mod:`idaios.volumes`, which runs through sudo.
"""

from __future__ import annotations

import json
import os
import re
import signal
import sys
import tempfile
import time
from dataclasses import dataclass

from ... import volumes, wsl
from ..names import NET_MOUNTS
from ..opts import Parsed, parse
from ..shell import FALSE, OK, Ctx, ShellError, command
from .files import confirm
from .locks import _above, _program
from .salvol import CHECKERS, _output, in_use, may_use_sudo

MOUNT_USAGE = 'MTVOL disk_type[unit] [log_vol_number] [pathname] [-F | -NQ] [-PR]'
DISMOUNT_USAGE = 'DMTVOL disk_type[unit] [log_vol_number] [pathname] [-FU] [-NW]'
TYPES = {'W': 'disk', 'S': 'USB disk', 'F': 'USB stick or card'}
#: Seconds that a process gets to end and let go of its files.
PATIENCE = 3.0


@dataclass(frozen=True)
class Volume:
    device: str  # as it is typed, "F0"
    number: int
    path: str
    size: str = ''
    kind: str = ''
    label: str = ''
    mounts: tuple[str, ...] = ()


# ------------------------------------------------------------------ finding a volume
def _volumes_of(disk: dict) -> list[dict]:
    """The partitions, or the disk itself if it has none, as a USB stick may."""
    parts = [d for d in disk.get('children') or [] if d.get('type') == 'part']
    return parts or [disk]


def _mounted_at(device: dict) -> list[str]:
    """Also what is mounted from inside it, such as an encrypted disk."""
    out = [m for m in device.get('mountpoints') or [] if m]
    for child in device.get('children') or []:
        out += _mounted_at(child)
    return out


def _type(disk: dict) -> str:
    if '/' in _mounted_at(disk):
        return 'W'  # the one the node runs from, whatever it is
    if disk.get('rm'):
        return 'F'
    return 'S' if disk.get('tran') == 'usb' else 'W'


def local_volumes() -> list[Volume]:
    text = _output('lsblk', '-J', '-o', 'PATH,TYPE,RM,TRAN,SIZE,FSTYPE,LABEL,MOUNTPOINTS')
    try:
        found = json.loads(text)['blockdevices']
    except (ValueError, KeyError):
        raise ShellError('Linux gives no list of the disks here') from None
    disks = [
        d
        for d in found
        if d.get('type') in ('disk', 'rom')
        and d.get('size') not in (None, '0B')  # a card reader without a card
        and not re.search(r'/(zram|ram|mtdblock)\d|boot\d$|rpmb$', d['path'])
    ]
    disks.sort(key=lambda d: ('/' not in _mounted_at(d), d['path']))
    units = dict.fromkeys(TYPES, 0)
    out = []
    for disk in disks:
        kind = _type(disk)
        for v in _volumes_of(disk):
            number = 1 if v is disk else int(re.search(r'\d+$', v['path'])[0])
            out.append(
                Volume(
                    f'{kind}{units[kind]}',
                    number,
                    v['path'],
                    v.get('size') or '',
                    v.get('fstype') or '',
                    v.get('label') or '',
                    tuple(_mounted_at(v)),
                )
            )
        units[kind] += 1
    return out


def _find(device: str, number: int) -> str:
    device = device.upper() if device[1:] else device.upper() + '0'
    there = [v for v in local_volumes() if v.device == device]
    for v in there:
        if v.number == number:
            return v.path
    if there:
        have = ', '.join(str(v.number) for v in there)
        raise ShellError(f'{device} has no logical volume {number}, only {have}')
    raise ShellError(
        f'there is no {TYPES[device[0]]} {device} in this node.  MTVOL alone lists the volumes'
    )


@dataclass(frozen=True)
class Named:
    """What was typed after MTVOL or DMTVOL."""

    said: str
    drive: str  # "C:", or ''
    device: str  # "F0", or '' for a pathname
    number: int
    entry: str  # a Linux path, or ''

    def source(self, ctx: Ctx) -> str:
        if self.device:
            return _find(self.device, self.number)
        path = os.path.realpath(ctx.path(self.said))
        if path.startswith(f'{NET_MOUNTS}/'):
            raise ShellError(
                f'"{self.said}" - on another node.  Open a shell there with CRP and mount it in that'
            )
        if not os.path.exists(path) or os.path.isdir(path):
            raise ShellError(
                f'"{self.said}" - not a volume.  Give W, S or F, a device such as /dev/sda1, '
                'or the image of one'
            )
        return path


def _read(ctx: Ctx, p: Parsed, usage: str) -> Named:
    rest = [str(a) for a in p.rest]
    if not rest:
        raise ShellError(f'Usage: {usage}')
    said = rest.pop(0)
    drive = re.fullmatch(r'([A-Za-z]:)[\\/]?', said)
    device = re.fullmatch(r'[WSFwsf]\d*', said)
    number = int(rest.pop(0)) if device and rest and rest[0].isdecimal() else 1
    if len(rest) > 1:
        raise ShellError(f'Usage: {usage}')
    if drive and not wsl.here():
        raise ShellError(f'"{said}" - only a PC where IdaiOS runs inside Windows has such drives')
    entry = _entry(ctx, rest[0]) if rest else ''
    return Named(said, drive[1].upper() if drive else '', said if device else '', number, entry)


def _entry(ctx: Ctx, name: str) -> str:
    # The name itself is wanted, not where it leads if it is /windows
    parent, leaf = os.path.split(name.rstrip('/'))
    path = os.path.join(ctx.path(parent or ('/' if name.startswith('/') else '')), leaf)
    if path.startswith(f'{NET_MOUNTS}/'):
        raise ShellError(f'"{name}" - on another node.  A volume is mounted on the node it is in')
    if leaf in ('', '.', '..') or path.startswith('//') or not path.isprintable():
        raise ShellError(f'"{name}" - not a name for an entry directory')
    if not os.path.isdir(os.path.dirname(path)):
        raise ShellError(f'"{name}" - there is no directory to put it in')
    return path


# ------------------------------------------------------------------ asking root
def _root(ctx: Ctx, what: str, *words: str) -> dict:
    line = [sys.executable, '-I', volumes.__file__, str(volumes.CATALOG), what, *words]
    if os.geteuid():
        line = [*may_use_sudo(ctx, 'only a user who may use sudo can mount volumes'), *line]
    with tempfile.TemporaryFile('w+') as out, open(os.devnull) as nothing:
        ctx.shell.run_linux(line, nothing, out, ctx.stderr)
        out.seek(0)
        try:
            said = json.loads(out.read())
        except ValueError:
            raise ShellError('Linux did not do it') from None
    if 'error' in said:
        raise ShellError(said['error'])
    return said


# ------------------------------------------------------------------ MTVOL
def _list(ctx: Ctx) -> int:
    entries = volumes.read()
    mounted = volumes.mounts()
    here = set()
    row = '{:<4} {:>3}  {:<16} {:>7}  {:<7} {:<14} {}\n'
    ctx.stdout.write(
        row.format('Disk', 'Vol', 'Linux name', 'Size', 'Type', 'Label', 'Entry directory')
    )
    for v in local_volumes():
        at = ', '.join(ctx.show(m) for m in v.mounts) or '-- not mounted'
        here.update(v.mounts)
        ctx.stdout.write(row.format(v.device, v.number, v.path, v.size, v.kind, v.label[:14], at))
    for where, m in sorted(mounted.items(), key=lambda item: item[1].drive):
        if m.drive:
            here.add(entries.get(m.drive))
            ctx.stdout.write(row.format(m.drive, '', '', '', 'Windows', '', ctx.show(where)))
    for entry in entries.values():
        if entry in here:
            continue
        if entry in mounted:
            note = f'{mounted[entry].source}, mounted'
        else:
            note = 'its volume is not mounted'
        ctx.stdout.write(f'"{ctx.show(entry)}" - {note}\n')
    return OK


def _mount_drive(ctx: Ctx, named: Named, p: Parsed) -> str:
    known = volumes.read().get(named.drive, '')
    entry = _agreed(ctx, named, known)
    if (
        known
        and os.path.lexists(entry)
        and (entry in volumes.mounts() or volumes.links().get(entry) in volumes.mounts())
    ):
        raise ShellError(f'already mounted, entry directory is "{ctx.show(entry)}"')
    _root(ctx, 'drive', named.drive, entry, *(['--protect'] if p.has('PR') else []))
    return entry


def _agreed(ctx: Ctx, named: Named, known: str) -> str:
    """The entry directory: the one typed, or the one the volume had before."""
    if named.entry and known and named.entry != known:
        raise ShellError(
            f'this volume is already cataloged as "{ctx.show(known)}".  '
            f'DMTVOL {named.said} {ctx.show(known)} takes that name away'
        )
    if not (named.entry or known):
        raise ShellError(
            'no entry directory is cataloged for this volume.  '
            f'Give it a name, as in MTVOL {named.said} /mydisk'
        )
    return named.entry or known


def _mount(ctx: Ctx, named: Named, p: Parsed) -> str | None:
    source = named.source(ctx)
    already = _entry_of(source)
    if already:
        raise ShellError(f'already mounted, entry directory is "{ctx.show(already)}"')
    busy = in_use(source)
    if busy:
        raise ShellError(f'"{source}" - {busy}')
    try:
        found = _root(ctx, 'look', source)
    except ShellError as exc:
        raise ShellError(f'"{source}" - {exc}') from None
    entry = _agreed(ctx, named, volumes.read().get(found['id'], ''))
    if found['id'] not in volumes.read() and os.path.lexists(entry):
        raise ShellError(f'"{ctx.show(entry)}" - name already exists')
    # A journal can't be used without writing to the disk
    if (found['damaged'] or (p.has('PR') and found['journal'])) and not p.has('F'):
        what = f'{source} was not dismounted, or has errors, and needs salvaging'
        salvol = f'.  SALVOL {source} does that' if found['kind'] in CHECKERS else ''
        if p.has('NQ'):
            raise ShellError(f'{what}{salvol}.  Not mounted')
        if ctx.query(f'{what}{salvol}.  Mount it as it is ?') not in ('y', 'g'):
            return None
    options = [f'--{word}' for word, flag in (('protect', 'PR'), ('force', 'F')) if p.has(flag)]
    _root(ctx, 'mount', source, entry, *options)
    return entry


@command('MTVOL', 'MOUNT_VOLUME', 'mount a volume under a name of its own')
def cmd_mtvol(ctx: Ctx) -> int:
    p = parse(ctx, {'-F': 'flag', '-NQ': 'flag', '-PR': 'flag'}, MOUNT_USAGE)
    if not p.rest and not p.flags:
        return _list(ctx)
    if p.has('F') and p.has('NQ'):
        raise ShellError(f'Usage: {MOUNT_USAGE}')
    named = _read(ctx, p, MOUNT_USAGE)
    entry = _mount_drive(ctx, named, p) if named.drive else _mount(ctx, named, p)
    if entry is None:
        ctx.stdout.write('Not mounted.\n')
        return FALSE
    if not named.entry:
        ctx.stdout.write(f'Volume mounted, entry directory is "{ctx.show(entry)}"\n')
    return OK


# ------------------------------------------------------------------ DMTVOL
def _source_of(m: volumes.Mount) -> str:
    """The device, or the image that a loop device stands for."""
    loop = re.fullmatch(r'/dev/(loop\d+)', m.source)
    if loop:
        try:
            with open(f'/sys/block/{loop[1]}/loop/backing_file') as f:
                return f.read().rstrip('\n')
        except OSError:
            pass  # not in use any more
    return m.source


def _entry_of(source: str) -> str | None:
    """Where MTVOL has mounted this device or image."""
    mounted = volumes.mounts()
    for entry in volumes.read().values():
        if entry in mounted and _source_of(mounted[entry]) == source:
            return entry
    return None


def _mounted_entry(ctx: Ctx, named: Named) -> str:
    """The entry directory of the volume that DMTVOL is about."""
    entries, mounted = volumes.read(), volumes.mounts()
    if named.entry and named.entry not in entries.values():
        raise ShellError(f'"{ctx.show(named.entry)}" - not an entry directory that MTVOL made')
    if named.drive:
        entry = entries.get(named.drive)
    else:
        try:
            source = named.source(ctx)
        except ShellError:
            m = mounted.get(named.entry)
            if named.entry and (m is None or not os.path.exists(_source_of(m))):
                return named.entry  # the disk is gone, but its name is still here
            raise
        entry = _entry_of(source)
        if entry is None and named.entry and named.entry not in mounted:
            return named.entry  # not mounted: only the name is to go
    if entry is None:
        raise ShellError(f'"{named.said}" - not mounted with MTVOL')
    if named.entry and named.entry != entry:
        raise ShellError(
            f'"{ctx.show(named.entry)}" - another volume\'s.  This one\'s is "{ctx.show(entry)}"'
        )
    return entry


def _who(pids: list[int]) -> str:
    return ', '.join(f'process {pid} ({_program(pid)})' for pid in pids)


def _end_users(ctx: Ctx, entry: str) -> None:
    """-FU: Linux can't take an open file away from a process, so the process ends."""
    state: dict = {}
    for pid in _root(ctx, 'users', entry)['users']:
        who = _who([pid])
        if pid in _above():
            raise ShellError(
                f'"{ctx.show(entry)}" - in use by {who}, which this shell runs in or under'
            )
        question = (
            f'{who} uses the volume.  Only ending it frees the volume, '
            'and what it has not saved is lost.  End it'
        )
        if confirm(ctx, 'QA', False, question, state) != 'y':
            raise ShellError(f'"{ctx.show(entry)}" - still in use, so not dismounted')
        try:
            os.kill(pid, signal.SIGTERM)
            os.kill(pid, signal.SIGCONT)  # one that is paused must run again to hear it
        except ProcessLookupError:
            pass
        except PermissionError:
            raise ShellError(f"not allowed to end {who}, which is another user's") from None
    until = time.monotonic() + PATIENCE
    while (left := _root(ctx, 'users', entry)['users']) and time.monotonic() < until:
        time.sleep(0.1)
    if left:
        raise ShellError(f'"{ctx.show(entry)}" - still in use by {_who(left)}')


def _refuse_if_used(ctx: Ctx, entry: str) -> None:
    left = _root(ctx, 'users', entry)['users']
    if not left and not f'{ctx.shell.cwd}/'.startswith(f'{entry}/'):
        return
    if not left or set(left) & _above():
        raise ShellError(
            f'"{ctx.show(entry)}" - in use by this shell itself, or what it runs in.  '
            'Set the working directory somewhere else with WD'
        )
    raise ShellError(
        f'"{ctx.show(entry)}" - in use by {_who(left)}.  Close what is open there, or see HELP DMTVOL'
    )


@command('DMTVOL', 'DISMOUNT_VOLUME', 'dismount a volume, before you take it out')
def cmd_dmtvol(ctx: Ctx) -> int:
    p = parse(ctx, {'-FU': 'flag', '-NW': 'flag'}, DISMOUNT_USAGE)
    named = _read(ctx, p, DISMOUNT_USAGE)
    entry = _mounted_entry(ctx, named)
    m = volumes.mounts().get(entry)
    if m is None and not named.entry:
        raise ShellError(
            f'Windows itself has {named.drive} mounted.  '
            f'DMTVOL {named.drive} {ctx.show(entry)} takes only the name away'
            if os.path.islink(entry)
            else f'"{named.said}" - not mounted'
        )
    if m is not None:
        gone = not m.drive and not os.path.exists(_source_of(m))
        if p.has('NW') and not gone:
            raise ShellError(
                'the disk is still there.  Leave out -NW, so that all is written to it'
            )
        if p.has('FU'):
            _end_users(ctx, entry)
        elif not gone:
            _refuse_if_used(ctx, entry)
    options = [f'--{w}' for w, on in (('uncatalog', named.entry), ('gone', p.has('NW'))) if on]
    _root(ctx, 'dismount', entry, *options)
    return OK
