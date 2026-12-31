"""CPSCR: the screen in a file.  The DM makes the picture; this asks it to and waits."""

from __future__ import annotations

import os
import time

from ... import screens
from .. import names
from ..opts import parse
from ..shell import OK, Ctx, ShellError, command

PATIENCE = 10.0  # seconds: a big screen, saved on another node over a slow Wi-Fi


def _stamp(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_ino, st.st_mtime_ns


def _for_the_dm(name: str) -> str:
    """What goes between quotes there: its special character is @."""
    return name.replace('@', '@@').replace("'", "@'")


@command('CPSCR', 'COPY_SCREEN', 'copy the screen to a file, as a picture')
def cmd_cpscr(ctx: Ctx) -> int:
    usage = 'CPSCR [pathname] [-INV] [-R]'
    p = parse(ctx, {'-INV': 'flag', '-R': 'flag'}, usage)
    if len(p.rest) > 1:
        raise ShellError(f'takes one pathname.  Usage: {usage}')
    if not ctx.shell.under_dm:
        raise ShellError('not running under the IdaiOS Display Manager')
    options = ' -r' * p.has('R') + ' -inv' * p.has('INV')
    if os.environ.get('IDAIOS_CPO'):
        # Nobody waits here.  So the DM takes the picture at once, and sees to it that it
        # gets to its place, even if that is on a node that has yet to answer.
        named = f" '{_for_the_dm(str(p.rest[0]))}'" if p.rest else ''
        ctx.shell.dm_note('from', ctx.shell.cwd)
        ctx.shell.dm_command(f'cpscr{named}{options}')
        return OK
    if p.rest:
        path = screens.with_type(ctx.path(str(p.rest[0])))
    else:
        folder, away = screens.folder()
        path = os.path.join(folder, screens.own_name())
        os.makedirs(folder, exist_ok=True)
        if away:
            ctx.err(f'{away}.  The picture goes to the home on this node')
    before = _stamp(path)
    if before and not p.has('R'):
        raise ShellError(f'"{ctx.show(path)}" - already exists.  -R replaces it')
    if not os.access(os.path.dirname(path), os.W_OK):
        raise ShellError(f'"{ctx.show(os.path.dirname(path))}" - no such directory, or no rights')
    if any(ord(c) < 32 for c in path):
        raise ShellError('the DM cannot take a name with control characters')

    name = names.for_other_nodes(path) if ctx.shell.remote else path
    ctx.shell.dm_command(f"cpscr '{_for_the_dm(name)}'{options}")
    end = time.monotonic() + PATIENCE
    while _stamp(path) in (None, before):
        if time.monotonic() > end:
            raise ShellError('no picture came.  The DM says why on its own line')
        time.sleep(0.05)
    if not p.rest:
        ctx.stdout.write(ctx.show(path) + '\n')
    return OK
