"""SALVOL: check a volume that is not in use, and repair it if asked to.

The work is done by Linux's own programs, e2fsck and fsck.fat.  SALVOL finds
the volume, keeps away from one that is mounted, looks without writing, and
asks before it lets anything be changed.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..names import NET_MOUNTS
from ..opts import parse
from ..shell import FALSE, OK, Ctx, ShellError, command

USAGE = 'SALVOL [volume] [-V]'
#: Superusers' programs are not on everybody's PATH.
_SBIN = ':/usr/sbin:/sbin'


@dataclass(frozen=True)
class Checker:
    look: tuple[str, ...]
    repair: tuple[str, ...]
    package: str


_E2FSCK = Checker(('e2fsck', '-f', '-n'), ('e2fsck', '-f', '-y'), 'e2fsprogs')
_FAT = Checker(('fsck.fat', '-n'), ('fsck.fat', '-a', '-w'), 'dosfstools')
CHECKERS = {'ext2': _E2FSCK, 'ext3': _E2FSCK, 'ext4': _E2FSCK, 'vfat': _FAT}
#: From here on, the exit status of both programs says that they could not work.
_FAILED = 8


@dataclass(frozen=True)
class Volume:
    path: str
    size: str = ''
    kind: str = ''  # as Linux calls it: ext4, vfat ...
    label: str = ''
    mounts: tuple[str, ...] = field(default=())


def _tool(name: str) -> str | None:
    return shutil.which(name, path=os.environ.get('PATH', '') + _SBIN)


def _output(*argv: str) -> str:
    try:
        r = subprocess.run(
            argv, check=False, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20
        )
    except (OSError, subprocess.TimeoutExpired):
        return ''
    return r.stdout


def volumes() -> list[Volume]:
    """The node's disks and partitions that hold files, as lsblk tells them."""
    text = _output('lsblk', '-J', '-o', 'PATH,SIZE,FSTYPE,LABEL,MOUNTPOINTS')
    out = []

    def add(devices: list[dict]) -> None:
        for d in devices:
            if d.get('fstype') in CHECKERS:
                mounts = tuple(m for m in d.get('mountpoints') or () if m)
                out.append(
                    Volume(
                        d['path'], d.get('size') or '', d['fstype'], d.get('label') or '', mounts
                    )
                )
            add(d.get('children') or [])

    try:
        add(json.loads(text)['blockdevices'])
    except (ValueError, KeyError):
        raise ShellError(
            'Linux gives no list of the disks here.  Name the volume, as in SALVOL /dev/sda1'
        ) from None
    return out


def _choose(ctx: Ctx) -> str:
    """Show the volumes and ask for one."""
    found = volumes()
    if not found:
        raise ShellError('there is no volume here that SALVOL can check')
    ctx.stdout.write(f'{"":4}{"Volume":<20} {"Size":>7}  {"Type":<5} {"Label":<16} Use\n')
    for i, v in enumerate(found, 1):
        use = f'mounted on {", ".join(v.mounts)}' if v.mounts else 'not mounted'
        ctx.stdout.write(f'{i:>2}  {v.path:<20} {v.size:>7}  {v.kind:<5} {v.label:<16} {use}\n')
    ctx.stdout.flush()
    ctx.stderr.write('Volume to check (its number or name): ')
    ctx.stderr.flush()
    said = ctx.shell.tty_in.readline().strip()
    if not said:
        raise ShellError('nothing checked')
    if said.isdecimal():
        if not 0 < int(said) <= len(found):
            raise ShellError(f'"{said}" - there is no such number in the list')
        return found[int(said) - 1].path
    return said


def in_use(path: str) -> str:
    """What a disk or an image of one is being used for; '' if nothing."""
    st = os.stat(path)
    if stat.S_ISREG(st.st_mode):
        for file in Path('/sys/block').glob('loop*/loop/backing_file'):
            try:
                if os.path.samefile(file.read_text().strip(), path):
                    return f'in use as /dev/{file.parts[3]}'
            except OSError:
                continue  # that image has been deleted
        return ''
    number = f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}'
    with open('/proc/self/mountinfo') as f:
        for line in f:
            fields = line.split()
            if fields[2] == number:
                return f'mounted on {fields[4]}'
    with open('/proc/swaps') as f:
        for line in f.readlines()[1:]:
            swap = line.split()[0]
            if os.path.exists(swap) and os.stat(swap).st_rdev == st.st_rdev:
                return 'in use as swap space'
    holders = Path(f'/sys/dev/block/{number}/holders')
    if holders.is_dir() and any(holders.iterdir()):
        return f'part of {next(holders.iterdir()).name}'
    return ''


def _kind(path: str) -> str:
    """The type of file system, as well as this user can tell."""
    seen = ''
    if stat.S_ISBLK(os.stat(path).st_mode):
        seen = _output('lsblk', '-d', '-n', '-o', 'FSTYPE', path).strip()
    return (
        seen or _output(_tool('blkid') or 'blkid', '-p', '-o', 'value', '-s', 'TYPE', path).strip()
    )


def _volume(ctx: Ctx, name: str) -> tuple[str, Checker]:
    path = os.path.realpath(ctx.path(name))
    if path.startswith(f'{NET_MOUNTS}/'):
        raise ShellError(
            f'"{name}" - on another node.  Open a shell there with CRP and use SALVOL in it'
        )
    mode = os.stat(path).st_mode
    if not (stat.S_ISBLK(mode) or stat.S_ISREG(mode)):
        raise ShellError(
            f'"{name}" - not a volume.  Give a device such as /dev/sda1, or the image of one'
        )
    kind = _kind(path)
    if kind not in CHECKERS:
        what = f'holds {kind}' if kind else 'has no file system that Linux knows'
        raise ShellError(f'"{name}" - {what}.  SALVOL checks ext2, ext3, ext4 and vfat')
    return path, CHECKERS[kind]


def may_use_sudo(ctx: Ctx, refusal: str) -> list[str]:
    """Have the password asked for now, if one is needed.  Returns how to begin a line."""
    sudo = ['sudo', '-p', 'Linux password for %p: ']
    with open(os.devnull) as nothing:  # sudo asks the terminal; what is typed ahead is for us
        if ctx.shell.run_linux([*sudo, '-v'], nothing, ctx.stdout, ctx.stderr):
            raise ShellError(refusal)
    return sudo


def _run(ctx: Ctx, checker: Checker, argv: tuple[str, ...], path: str, access: int) -> int:
    """Run e2fsck or fsck.fat on a volume that nothing uses; returns its status."""
    use = in_use(path)
    if use:
        raise ShellError(f'"{path}" - {use}.  SALVOL works only on a volume that is not in use')
    program = _tool(argv[0])
    if program is None:
        raise ShellError(f'{argv[0]} is not installed: sudo apt install {checker.package}')
    line = [program, *argv[1:], path]
    if not os.access(path, access):
        refusal = f'"{path}" - only a user who may use sudo can check it'
        line = [*may_use_sudo(ctx, refusal), *line]
    with open(os.devnull) as nothing:  # the next line typed is an answer to SALVOL
        status = ctx.shell.run_linux(line, nothing, ctx.stdout, ctx.stderr)
    if status >= _FAILED:
        raise ShellError(f'"{path}" - {argv[0]} could not finish (status {status})')
    return status


@command('SALVOL', 'SALVAGE_VOLUME', 'check a volume, and repair it')
def cmd_salvol(ctx: Ctx) -> int:
    p = parse(ctx, {'-V': 'flag'}, USAGE)
    if len(p.rest) > 1:
        raise ShellError(f'Usage: {USAGE}')
    path, checker = _volume(ctx, str(p.rest[0]) if p.rest else _choose(ctx))
    ctx.stdout.write(f'Checking {path}.  Nothing is written to it.\n')
    if not _run(ctx, checker, checker.look, path, os.R_OK):
        ctx.stdout.write(f'{path} is in order.\n')
        return OK
    if p.has('V'):
        ctx.stdout.write(f'{path} has errors.  Nothing was changed.\n')
        return FALSE
    question = f'{path} has errors.  A repair may lose files that are damaged.  Repair it ?'
    if ctx.query(question) not in ('y', 'g'):
        ctx.stdout.write('Nothing was changed.\n')
        return FALSE
    _run(ctx, checker, checker.repair, path, os.R_OK | os.W_OK)
    ctx.stdout.write('Checking it once more.\n')
    if _run(ctx, checker, checker.look, path, os.R_OK):
        raise ShellError(f'"{path}" - some errors could not be repaired')
    ctx.stdout.write(f'{path} is repaired.\n')
    return OK
