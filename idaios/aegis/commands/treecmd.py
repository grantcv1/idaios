"""OPD, its QUIT, CLD, SEL and UNSEL: the directory on top of a shell's window.

A click or a drag there is one of these commands, typed for you.
"""

from __future__ import annotations

import os

from .. import names
from ..opts import parse
from ..shell import ERROR, OK, OPD_COMMANDS, Arg, CommandInfo, Ctx, Shell, ShellError, command
from ..tree import Tree


def _tree(ctx: Ctx) -> Tree:
    if ctx.shell.tree is None:
        raise ShellError('this window has no directory on top.  OPD puts it there')
    return ctx.shell.tree


def _is_there(path: str) -> bool:
    return path == names.NET_ROOT or os.path.lexists(names.reach(path))


def _paths(ctx: Ctx, args: list[Arg]) -> tuple[list[str], int]:
    out, status = [], OK
    for arg in args:
        try:
            found = [m.path for m in ctx.expand(arg)]
            missing = [p for p in found if not _is_there(p)]
        except (OSError, ShellError) as exc:
            ctx.err(str(exc))
            status = ERROR
            continue
        if missing:
            ctx.err(f'"{arg}" - name not found')
            status = ERROR
            continue
        out += found
    return out, status


def _take_away(sh: Shell) -> int:
    if sh.tree is not None:
        sh.tree.close()
        sh.tree = None
        sh.dm_note('tree', '')
    return OK


@command('OPD', 'OPEN_DIRECTORY', 'show a directory on top of the window, and open those in it')
def cmd_opd(ctx: Ctx) -> int:
    p = parse(ctx, {'-OFF': 'flag'}, 'OPD [pathname ...] | -OFF')
    sh = ctx.shell
    if not sh.under_dm:
        raise ShellError('not running under the IdaiOS Display Manager')
    if p.has('OFF'):
        return _take_away(sh)
    paths, status = _paths(ctx, p.rest) if p.rest else ([sh.cwd], OK)
    for path in paths:
        if path != names.NET_ROOT and not os.path.isdir(names.inside(path)):
            ctx.err(f'"{ctx.show(path)}" - not a directory')
            status = ERROR
            continue
        if sh.tree is None:
            sh.tree = Tree(path)
        sh.tree.open_directory(path)
    sh.tell_tree()
    return status


def cmd_quit(ctx: Ctx) -> int:
    if ctx.args:
        raise ShellError('takes nothing after it.  Usage: QUIT')
    return _take_away(ctx.shell)


# as at Mail> and Edfont>; at $ there is nothing to quit
OPD_COMMANDS['QUIT'] = CommandInfo('QUIT', 'QUIT', cmd_quit)


@command('CLD', 'CLOSE_DIRECTORY', 'close directories in the one on top of the window')
def cmd_cld(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'CLD pathname ...')
    tree = _tree(ctx)
    if not p.rest:
        raise ShellError('needs a directory name.  QUIT takes the whole directory away')
    paths, status = _paths(ctx, p.rest)
    for path in paths:
        tree.close_directory(path)
    ctx.shell.tell_tree()
    return status


@command('SEL', 'SELECT_NAME', 'select names in the directory on top of the window')
def cmd_sel(ctx: Ctx) -> int:
    p = parse(ctx, {'-ADD': 'flag'}, 'SEL pathname ... [-ADD]')
    tree = _tree(ctx)
    if not p.rest:
        raise ShellError('needs a name')
    paths, status = _paths(ctx, p.rest)
    if not p.has('ADD') and paths:
        tree.selected = []
    for path in paths:
        tree.show(path)
        if path not in tree.selected:
            tree.selected.append(path)
    ctx.shell.tell_tree()
    return status


@command('UNSEL', 'UNSELECT_NAME', 'let go of names that SEL selected')
def cmd_unsel(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'UNSEL [pathname ...]')
    tree = _tree(ctx)
    if not p.rest:
        tree.selected = []
        ctx.shell.tell_tree()
        return OK
    paths, status = _paths(ctx, p.rest)
    tree.selected = [s for s in tree.selected if s not in paths]
    ctx.shell.tell_tree()
    return status
