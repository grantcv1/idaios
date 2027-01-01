"""CMF and CMT: compare files line by line, and directory trees object by object."""

from __future__ import annotations

import difflib
import filecmp
import os
import stat

from .. import names, wild
from ..opts import QUERY, parse
from ..shell import FALSE, OK, Ctx, ShellError, command
from .files import expand_unit, name_units
from .text import at_least


def differences(a: list[str], b: list[str], match: int) -> list[tuple[int, int, int, int]]:
    """Where ``b`` differs from ``a``: (from, to) in each.  Fewer than
    ``match`` equal lines between two differences don't separate them."""
    out: list[tuple[int, int, int, int]] = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'equal':
            continue
        if out and a1 - out[-1][1] < match:
            out[-1] = (out[-1][0], a2, out[-1][2], b2)
        else:
            out.append((a1, a2, b1, b2))
    return out


@command('CMF', 'COMPARE_FILE', 'show how text files differ')
def cmd_cmf(ctx: Ctx) -> int:
    usage = 'CMF file_a file_b [... file_e] [-BR] [-L] [-M n] [-TB] [-R pathname]'
    p = parse(ctx, {'-R': 'value', '-TB': 'flag', '-BR': 'flag', '-L': 'flag', '-M': 'num'}, usage)
    if not 2 <= len(p.rest) <= 5:
        raise ShellError(f'compares two to five files.  Usage: {usage}')
    match = at_least(p, 'M', 3, 1)
    report = next((a for a in ctx.args if p.has('R') and str(a) == p.get('R')), None)
    written: set[str] = set()
    piped: str | None = None
    same = True

    def read(path: str | None) -> tuple[list[str], list[str]]:
        """The lines to show, and what is compared."""
        nonlocal piped
        if path is None:
            if piped is None:
                piped = ctx.stdin.read()
            text = piped
        else:
            if os.path.isdir(path):
                raise ShellError(f'"{ctx.show(path)}" - is a directory.  CMT compares trees')
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
        shown = text.split('\n')
        ended = shown[-1] == ''
        if ended:
            shown.pop()
        if not p.has('TB'):
            return shown, [s.rstrip(' \t') for s in shown]
        return shown, [*shown[:-1], shown[-1] + ('' if ended else '\0')] if shown else []

    for m in expand_unit(ctx, [p.rest[0]]) if p.rest[0] != '-' else [None]:
        out: list[str] = []
        a_shown, a_key = read(m.path if m else None)
        for letter, other in zip('BCDE', p.rest[1:]):
            if other == '-':
                name, path = '-', None
            else:
                name = (
                    wild.derive(other.raw, m.shown, m.tags)
                    if m and wild.is_derived(other.raw)
                    else str(other)
                )
                path = ctx.path(name)
                if m and os.path.isdir(path):
                    leaf = os.path.basename(m.path)
                    name, path = name.rstrip('/') + '/' + leaf, os.path.join(path, leaf)
            if p.has('L'):
                out.append(f'A: {m.shown if m else "-"}   {letter}: {name}')
            b_shown, b_key = read(path)
            diffs = differences(a_key, b_key, match)
            for a1, a2, b1, b2 in diffs:
                out += describe(a_shown, b_shown, a1, a2, b1, b2, letter, p.has('BR'))
            n = len(diffs)
            same = same and not n
            out.append(f'{n} discrepanc{"y" if n == 1 else "ies"} found.')
        text = ''.join(s + '\n' for s in out)
        ctx.stdout.write(text)
        if report is not None:
            target = ctx.target(wild.derive(report.raw, m.shown, m.tags) if m else str(report))
            with open(target, 'a' if target in written else 'w', encoding='utf-8') as f:
                f.write(text)
            written.add(target)
    return OK if same else FALSE


def describe(
    a: list[str], b: list[str], a1: int, a2: int, b1: int, b2: int, letter: str, brief: bool
) -> list[str]:
    def side(who: str, lines: list[str], i: int, j: int) -> list[str]:
        if brief:
            return [f'{who}{i + 1}' + (f' to {who}{j}' if j > i + 1 else '')] if j > i else []
        return [f'{who}{k + 1:<5}{lines[k]}' for k in range(i, j)]

    old, new = side('A', a, a1, a2), side(letter, b, b1, b2)
    if not old:
        what = f'inserted after A{a1}' if a1 else 'inserted before A1'
        out = [*new, what]
    elif not new:
        out = [
            *old,
            f'deleted before end of file {letter}'
            if b1 == len(b)
            else f'deleted before {letter}{b1 + 1}',
        ]
    else:
        out = [*old, 'changed to', *new]
    return [' '.join(out)] if brief else [*out, '']


@command('CMT', 'COMPARE_TREE', 'check that one directory tree matches another')
def cmd_cmt(ctx: Ctx) -> int:
    usage = 'CMT source target [source target ...] [-L | -LD | -LF] [-AE]'
    p = parse(ctx, {'-L': 'flag', '-LD': 'flag', '-LF': 'flag', '-AE': 'flag', **QUERY}, usage)
    units = name_units(p.rest)
    if not units or len(units) % 2:
        raise ShellError(f'names must come in pairs: source target.  Usage: {usage}')
    same = True

    def differs(text: str) -> bool:
        """True if this is the place to stop."""
        nonlocal same
        same = False
        ctx.stdout.write(text + '\n')
        return p.has('AE')

    def kind(path: str) -> int | None:
        try:
            return stat.S_IFMT(os.lstat(path).st_mode)
        except FileNotFoundError:
            return None

    def compare(a: str, b: str, top: bool = False) -> bool:
        """Goes on until it returns True."""
        if top:  # links given by name are followed
            a, b = names.inside(os.path.realpath(a)), names.inside(os.path.realpath(b))
            names.unpack([a, b], deep=True)
        ka, kb = kind(a), kind(b)
        name = ctx.show(a)
        if ka is None:
            raise ShellError(f'"{name}" - name not found')
        if kb is None:
            return differs(f'"{name}" - not in the target')
        if ka != kb:
            return differs(f'"{name}" - compare failed: not the same type of object')
        isdir = ka == stat.S_IFDIR
        if p.has('L') or p.has('LD' if isdir else 'LF'):
            ctx.stdout.write(f'{name}\n')
        try:
            if isdir:
                return any(
                    compare(os.path.join(a, n), os.path.join(b, n)) for n in sorted(os.listdir(a))
                )
            if ka == stat.S_IFLNK:
                equal = os.readlink(a) == os.readlink(b)
            elif ka == stat.S_IFREG:
                equal = filecmp.cmp(a, b, shallow=False)
            else:
                equal = os.lstat(a).st_rdev == os.lstat(b).st_rdev
        except OSError as exc:
            return differs(f'"{name}" - compare failed: {(exc.strerror or "").lower()}')
        return False if equal else differs(f'"{name}" - compare failed')

    for k in range(0, len(units), 2):
        target = units[k + 1][0]
        if len(units[k + 1]) != 1:
            raise ShellError('the target cannot be a group of names')
        for m in expand_unit(ctx, units[k]):
            other = (
                wild.derive(target.raw, m.shown, m.tags)
                if wild.is_derived(target.raw)
                else str(target)
            )
            if compare(m.path, ctx.path(other), top=True):
                return FALSE
    return OK if same else FALSE
