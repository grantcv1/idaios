"""CRTY, INTY, LTY and DLTY: the types of directories (see ``aegis/dirtypes.py``).

The names are Aegis's, where a type was for files and had a program behind it, and each
disk had a list of its own.  Ours are directories in the home, so they need no list: to
put one there is to register it.  Which node to do it on, Aegis's -N, has no meaning then.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import zipfile

from .. import dirtypes, names
from ..opts import parse
from ..shell import OK, Ctx, ShellError, command

#: What CRTY puts in a new type.  It works as it is: a list of the files, to change.
STARTER = {
    'type': 'Say here what a directory of this type is\n',
    'icon': """\
........................
........................
..########..............
.#........#.............
.#.........############.
.#....................#.
.#....................#.
.######################.
.#....................#.
.#....................#.
.#....................#.
.#....................#.
.#....................#.
.#....................#.
.#....................#.
.######################.
........................
........................
""",
    'show': """\
# Writes index.md, the page that CV shows.  ^1 is the directory it is about.
# This lists the files in it, with links to them.  HELP TYPES tells more.
args "# ^1" "" >index.md
ld ^1/?* -c | edstr 's/?*@/{[~@/]*}$/* [@1](<&>)/' >>index.md
""",
}


def _home() -> str:
    home, off = names.home_to_use()
    if off:
        raise ShellError(f'your types are in your home: {off}')
    return home


def _name_in(ctx: Ctx, rest: list, usage: str, more: int = 0) -> str:
    if len(rest) != 1 + more:
        raise ShellError(f'needs a type name.  Usage: {usage}')
    name = str(rest[0])
    if name.startswith('.') or '/' in name or name != name.strip() or not name.isprintable():
        raise ShellError(f'"{name}" - not a name for a type')
    return name


def _put(ctx: Ctx, home: str, name: str, source: str, replace: bool) -> str:
    """Copy a type into the home, all of it or nothing."""
    place = dirtypes.places(home)[0]
    path = os.path.join(place, name)
    if os.path.lexists(path) and not replace and not dirtypes.is_off(home, name):
        raise ShellError(f'"{name}" - type already exists')
    os.makedirs(place, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.new-', dir=place) as folder:
        new, old = os.path.join(folder, 'new'), os.path.join(folder, 'old')
        shutil.copytree(source, new)
        if os.path.lexists(path):
            os.rename(path, old)
        os.rename(new, path)
        if os.path.islink(old) or os.path.isfile(old):
            os.unlink(old)
    return path


@command('CRTY', 'CREATE_TYPE', 'make a new type of directory')
def cmd_crty(ctx: Ctx) -> int:
    usage = 'CRTY type_name [-L]'
    p = parse(ctx, {'-L': 'flag'}, usage)
    name = _name_in(ctx, p.rest, usage)
    home = _home()
    if name in dirtypes.types_in(home):
        raise ShellError(f'"{name}" - type already exists')
    with tempfile.TemporaryDirectory() as folder:
        for file, text in STARTER.items():
            with open(os.path.join(folder, file), 'w', encoding='utf-8') as f:
                f.write(text)
        os.chmod(folder, 0o755)
        path = _put(ctx, home, name, folder, replace=False)
    ctx.stdout.write(f'Type "{name}" created.  Edit its files in {ctx.show(path)}\n')
    if p.has('L'):
        ctx.stdout.write(''.join(f'  {ctx.show(os.path.join(path, f))}\n' for f in STARTER))
    return OK


def _turn_on(ctx: Ctx, name: str) -> int:
    home = _home()
    own, installed = (os.path.join(place, name) for place in dirtypes.places(home))
    if not os.path.isdir(installed):
        raise ShellError(f'"{name}" - does not come with IdaiOS, so say where it is')
    if dirtypes.is_off(home, name):
        os.unlink(own)
        ctx.stdout.write(f'Type "{name}" is on again.\n')
    elif os.path.lexists(own):
        raise ShellError(f'"{name}" - you have your own.  DLTY deletes it, and ours is used then')
    else:
        ctx.stdout.write(f'Type "{name}" is on already.\n')
    return OK


def _turn_off(ctx: Ctx, home: str, name: str) -> int:
    own = os.path.join(dirtypes.places(home)[0], name)
    os.makedirs(os.path.dirname(own), exist_ok=True)
    with open(own, 'w', encoding='utf-8') as f:
        f.write(f'{dirtypes.OFF}\n')
    ctx.stdout.write(
        f'Type "{name}" comes with IdaiOS, and is off now.  INTY {name} turns it on.\n'
    )
    return OK


def _source_of(ctx: Ctx, name: str, path: str, shown: str) -> str:
    """Where a type of that name is: among others there, in a home, or the directory itself."""
    for found in (
        os.path.join(path, name),
        os.path.join(path, 'user_data', 'types', name),
        path,
    ):
        if os.path.isfile(os.path.join(found, 'show')):
            return found
    raise ShellError(f'"{shown}" - has no type "{name}" in it')


@command('INTY', 'INSTALL_TYPE', 'install a type of directory that somebody has made')
def cmd_inty(ctx: Ctx) -> int:
    usage = 'INTY type_name [source] [-R] [-L]'
    p = parse(ctx, {'-R': 'flag', '-L': 'flag'}, usage)
    if len(p.rest) == 1:
        return _turn_on(ctx, _name_in(ctx, p.rest, usage))
    name = _name_in(ctx, p.rest, usage, more=1)
    shown = str(p.rest[1])
    source, home = ctx.path(p.rest[1]), _home()
    if not os.path.exists(source):
        raise ShellError(f'"{shown}" - name not found')
    with tempfile.TemporaryDirectory() as folder:
        if os.path.isfile(source):
            try:
                with zipfile.ZipFile(source) as z:
                    z.extractall(folder)  # which keeps to that directory, whatever it says
            except (zipfile.BadZipFile, RuntimeError) as exc:
                raise ShellError(f'"{shown}" - not a directory or a zip file ({exc})') from None
            source = folder
        source = _source_of(ctx, name, source, shown)
        own = os.path.join(dirtypes.places(home)[0], name)
        if os.path.realpath(source) == os.path.realpath(own):
            raise ShellError(f'"{shown}" - is where the type is installed')
        path = _put(ctx, home, name, source, p.has('R'))
    ctx.stdout.write(f'Type "{name}" installed.  CV runs its script {ctx.show(path)}/show\n')
    if p.has('L'):
        ctx.stdout.write(''.join(f'  {ctx.show(path)}/{f}\n' for f in sorted(os.listdir(path))))
    return OK


@command('LTY', 'LIST_TYPES', 'list the types of directories')
def cmd_lty(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'LTY')
    if p.rest:
        raise ShellError('takes no names.  Usage: LTY')
    home, off = names.home_to_use()
    if off:
        ctx.err(f'your own types are in your home: {off}')
    types = dirtypes.types_in(home)
    wide = max(map(len, types), default=0) + 2
    own, installed = dirtypes.places(home)
    for place, shown in (own, ctx.show(own)), (installed, '/SYS/TYPES'):
        here = [t for t in types.values() if os.path.dirname(t.path) == place]
        if here:
            ctx.stdout.write(f'\nTypes in {shown}\n\n')
        for t in here:
            ctx.stdout.write(f'  {t.name:<{wide}}{t.about}'.rstrip() + '\n')
    off = [n for n in sorted(os.listdir(installed)) if dirtypes.is_off(home, n)]
    if off:
        ctx.stdout.write(f'\nTurned off: {", ".join(off)}.  INTY and the name turns one on.\n')
    ctx.stdout.write('\n' if types or off else 'There are no types.\n')
    return OK


@command('DLTY', 'DELETE_TYPE', 'delete a type of directory')
def cmd_dlty(ctx: Ctx) -> int:
    usage = 'DLTY type_name [-L]'
    p = parse(ctx, {'-L': 'flag'}, usage)
    name = _name_in(ctx, p.rest, usage)
    home = _home()
    own, installed = (os.path.join(place, name) for place in dirtypes.places(home))
    if dirtypes.is_off(home, name):
        raise ShellError(f'"{name}" - is off already')
    if not os.path.lexists(own):
        if os.path.isdir(installed):
            return _turn_off(ctx, home, name)
        raise ShellError(f'"{name}" - no such type.  LTY lists them')
    if os.path.islink(own):
        os.unlink(own)
    else:
        shutil.rmtree(own)
    if p.has('L'):
        ctx.stdout.write(f'"{name}" deleted.\n')
    if os.path.isdir(installed):
        ctx.stdout.write(f'The type "{name}" that comes with IdaiOS is used now.\n')
    return OK
