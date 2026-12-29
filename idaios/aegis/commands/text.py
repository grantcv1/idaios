"""Tools that read lines and write lines: SRF, DLDUPL, TLC, EXFLD, LAMF, REVL,
PAGF, FMC, FPATB and TEE.

All read the files they are given, or standard input, and write to standard
output, so they can be joined with ``|``.  They follow the 1987 Command
Reference.
"""

from __future__ import annotations

import heapq
import os
import re
import shutil
import time
from typing import Iterator

from .. import regex
from ..opts import parse, split_at_marker
from ..shell import ERROR, FALSE, OK, Arg, Ctx, ShellError, command
from .files import expand_all
from .pattern import _inputs

_ESC = {'n': '\n', 't': '\t', 'f': '\f'}


def escapes(s: str) -> str:
    """``@n`` a new line, ``@t`` a tab, ``@f`` a form feed; ``@`` makes anything else plain."""
    return re.sub(r'@(.)', lambda m: _ESC.get(m[1], m[1]), s, flags=re.S)


def lines_of(f) -> Iterator[str]:
    for line in f:
        yield line.rstrip('\n').rstrip('\r')


def all_lines(ctx: Ctx, names: list[Arg]) -> Iterator[str]:
    for _, f in _inputs(ctx, names):
        yield from lines_of(f)


def at_least(p, name: str, default: int, least: int) -> int:
    n = p.int(name, default)
    if n < least:
        raise ShellError(f'-{name} must be at least {least}')
    return n


# --------------------------------------------------------------------------
# SRF, DLDUPL


@command('SRF', 'SORT_FILE', 'sort lines, or merge sorted files')
def cmd_srf(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {
            '-B': 'flag',
            '-S': 'num',
            '-F': 'flag',
            '-D': 'flag',
            '-I': 'flag',
            '-M': 'flag',
            '-R': 'flag',
        },
        'SRF [-B] [-D] [-F] [-I] [-M] [-R] [-S n] [pathname ...]',
    )
    start = at_least(p, 'S', 1, 1) - 1

    def key(line: str) -> str:
        k = line[start:]
        if p.has('B'):
            k = k.lstrip(' \t')
        if p.has('D'):
            k = ''.join(c for c in k if c.isalnum() or c in ' \t')
        if p.has('I'):
            k = ''.join(c for c in k if c.isprintable() or c in ' \t')
        return k.lower() if p.has('F') else k

    if p.has('M'):
        files = [list(lines_of(f)) for _, f in _inputs(ctx, p.rest)]
        out = heapq.merge(*files, key=key, reverse=p.has('R'))
    else:
        out = sorted(all_lines(ctx, p.rest), key=key, reverse=p.has('R'))
    for line in out:
        ctx.stdout.write(line + '\n')
    return OK


@command('DLDUPL', 'DELETE_DUPLICATE_LINES', 'drop lines that repeat the one before')
def cmd_dldupl(ctx: Ctx) -> int:
    p = parse(ctx, {'-O': 'flag'}, 'DLDUPL [-O] [pathname ...]')
    last, n = None, 0

    def put() -> None:
        if last is not None:
            ctx.stdout.write((f'{n:>5} ' if p.has('O') else '') + last + '\n')

    for line in all_lines(ctx, p.rest):
        if line != last:
            put()
            last, n = line, 0
        n += 1
    put()
    return OK


# --------------------------------------------------------------------------
# TLC, REVL


def char_list(s: str) -> str:
    """The characters of ``a-z0-9``, with ranges filled in."""
    out: list[str] = []
    chars: list[tuple[str, bool]] = []  # (character, was it escaped)
    i = 0
    while i < len(s):
        if s[i] == '@' and i + 1 < len(s):
            chars.append((_ESC.get(s[i + 1], s[i + 1]), True))
            i += 2
        else:
            chars.append((s[i], False))
            i += 1
    i = 0
    while i < len(chars):
        if i + 2 < len(chars) and chars[i + 1] == ('-', False):
            a, b = chars[i][0], chars[i + 2][0]
            if a > b:
                raise ShellError(f'"{a}-{b}" - that range runs backwards')
            out += [chr(c) for c in range(ord(a), ord(b) + 1)]
            i += 3
        else:
            out.append(chars[i][0])
            i += 1
    return ''.join(out)


@command('TLC', 'TRANSLITERATE_CHARACTERS', 'change characters into others, one for one')
def cmd_tlc(ctx: Ctx) -> int:
    usage = 'TLC from-chars [to-chars]'
    p = parse(ctx, {}, usage)
    if not 1 <= len(p.rest) <= 2:
        raise ShellError(f'takes one or two lists of characters.  Usage: {usage}')
    frm = char_list(str(p.rest[0]))
    to = char_list(str(p.rest[1])) if len(p.rest) == 2 else ''
    table: dict[str, str] = {}
    for i, c in enumerate(frm):
        table.setdefault(c, to[min(i, len(to) - 1)] if to else '')
    # When the second list is shorter its last character stands for all the
    # rest, and a run of those becomes a single one.
    squeeze = (
        {c for i, c in enumerate(frm) if to and i >= len(to) - 1} if len(frm) > len(to) else set()
    )
    was_squeezed = False
    for chunk in iter(lambda: ctx.stdin.readline(), ''):
        out = []
        for c in chunk:
            if c in squeeze:
                if not was_squeezed:
                    out.append(table[c])
                was_squeezed = True
            else:
                out.append(table.get(c, c))
                was_squeezed = False
        ctx.stdout.write(''.join(out))
    return OK


@command('REVL', 'REVERSE_LINES', 'reverse the characters in each line')
def cmd_revl(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'REVL [pathname ...]')
    for line in all_lines(ctx, p.rest):
        ctx.stdout.write(line[::-1] + '\n')
    return OK


# --------------------------------------------------------------------------
# EXFLD, LAMF


def column_fields(spec: str) -> list[tuple[int, int]]:
    fields = []
    for part in spec.split(','):
        m = re.fullmatch(r'(\d+)(?:([-+])(\d+))?', part.strip())
        if not m:
            raise ShellError(
                f'"{part}" - a field is columns such as 5-10, or a start and a length such as 3+2'
            )
        a = int(m[1])
        b = a if m[2] is None else int(m[3]) if m[2] == '-' else a + int(m[3]) - 1
        if a < 1 or b < a:
            raise ShellError(f'"{part}" - not a range of columns')
        fields.append((a - 1, b))
    if len(fields) > 9:
        raise ShellError('at most nine fields')
    return fields


@command('EXFLD', 'EXTRACT_FIELDS', 'pick fields out of lines and lay them out again')
def cmd_exfld(ctx: Ctx) -> int:
    usage = 'EXFLD {columns | -T [c]} output_format [pathname ...]'
    p = parse(ctx, {'-T': 'flag'}, usage)
    rest = list(p.rest)
    sep = None
    fields: list[tuple[int, int]] = []
    if p.has('T'):
        sep = '\t'
        if len(rest) > 1 and len(escapes(str(rest[0]))) == 1:
            sep = escapes(str(rest.pop(0)))
    elif rest:
        fields = column_fields(str(rest.pop(0)))
    if not rest:
        raise ShellError(f"needs an output format such as '$2 $1'.  Usage: {usage}")
    form = str(rest.pop(0))
    pieces = re.split(r'(@.|\$[0-9])', form)
    for line in all_lines(ctx, rest):
        got = line.split(sep) if sep is not None else [line[a:b] for a, b in fields]
        out = []
        for s in pieces:
            if len(s) == 2 and s[0] == '$' and s[1].isdigit():
                k = int(s[1])
                out.append(line if k == 0 else got[k - 1] if k <= len(got) else '')
            else:
                out.append(escapes(s))
        ctx.stdout.write(''.join(out) + '\n')
    return OK


@command('LAMF', 'LAMINATE_FILE', 'join files side by side, line by line')
def cmd_lamf(ctx: Ctx) -> int:
    usage = 'LAMF [pathname ...] [-S string]'
    parts: list = []  # a string, or an iterator of lines
    opened = []
    args = list(ctx.args)
    st = OK
    try:
        stdin = lines_of(ctx.stdin)
        i = 0
        while i < len(args):
            a = args[i]
            if a.upper() == '-S':
                if i + 1 >= len(args):
                    raise ShellError('option -S needs a string')
                parts.append(escapes(str(args[i + 1])))
                i += 1
            elif a == '-':
                parts.append(stdin)
            elif a.startswith('-'):
                ctx.args = [a]
                parse(ctx, {}, usage)  # -HELP and the like, or a complaint
            else:
                for m, _ in expand_all(ctx, [a]):
                    try:
                        f = open(m.path, encoding='utf-8', errors='replace', newline='')
                    except OSError as exc:
                        ctx.err(f'"{m.shown}" - {exc.strerror.lower()}')
                        st = ERROR
                        continue
                    opened.append(f)
                    parts.append(lines_of(f))
            i += 1
        if st != OK:
            return st
        if all(isinstance(x, str) for x in parts):
            parts.append(stdin)
        while True:
            row, more = [], False
            for x in parts:
                if isinstance(x, str):
                    row.append(x)
                    continue
                s = next(x, None)
                more = more or s is not None
                row.append(s or '')
            if not more:
                return OK
            ctx.stdout.write(''.join(row) + '\n')
    finally:
        for f in opened:
            f.close()


# --------------------------------------------------------------------------
# PAGF, FMC


@command('PAGF', 'PAGINATE_FILE', 'divide files into pages with headings')
def cmd_pagf(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'num'}, 'PAGF [-L n] [pathname ...]')
    length = at_least(p, 'L', 66, 10)
    body = length - 9  # six lines of heading and three of footing
    for m, f in _inputs(ctx, p.rest):
        when = os.stat(m.path).st_mtime if m else time.time()
        date = time.strftime('%Y/%m/%d  %H:%M', time.localtime(when))
        name = ctx.show(m.path) if m else ''
        page: list[str] = []
        number = 0

        def put() -> None:
            nonlocal number
            number += 1
            head = f'{name}   {date}   Page {number}'.strip()
            ctx.stdout.write(
                '\n' * 2
                + head
                + '\n' * 4
                + ''.join(s + '\n' for s in page)
                + '\n' * (body - len(page) + 3)
            )
            page.clear()

        for line in lines_of(f):
            page.append(line)
            if len(page) == body:
                put()
        if page or not number:
            put()
    return OK


@command('FMC', 'FORMAT_MULTI_COLUMN', 'set lines out in columns')
def cmd_fmc(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-C': 'num', '-L': 'num', '-W': 'num', '-G': 'num', '-D': 'num'},
        'FMC [-C n] [-L n] [-W n] [-G n] [-D n] [pathname ...]',
    )
    if p.has('D'):
        width, length = at_least(p, 'D', 10, 1), 24
        screen = shutil.get_terminal_size().columns
        cols = max(1, (screen + 1) // (width + 1))
        gutter = (screen - cols * width) // (cols - 1) if cols > 1 else 0
    else:
        width, length = at_least(p, 'W', 60, 1), at_least(p, 'L', 55, 1)
        cols, gutter = at_least(p, 'C', 2, 1), at_least(p, 'G', 8, 0)
    page: list[str] = []

    def put() -> None:
        for r in range(min(length, len(page))):
            row = (' ' * gutter).join(
                page[k][:width].ljust(width) for k in range(r, len(page), length)
            )
            ctx.stdout.write(row.rstrip() + '\n')
        page.clear()

    for line in all_lines(ctx, p.rest):
        page.append(line.expandtabs())
        if len(page) == length * cols:
            put()
    put()
    return OK


# --------------------------------------------------------------------------
# FPATB, TEE


def blocks(lines: Iterator[str], start, end) -> Iterator[list[str]]:
    """Groups of lines between blank ones; or from a line that matches
    ``start`` to the next such line, or to one that matches ``end``."""
    now: list[str] | None = None if start else []
    for line in lines:
        if start is None:
            if line.strip():
                now.append(line)
            elif now:
                yield now
                now = []
            continue
        if start.search(line) and (now is None or end is None):
            if now:
                yield now
            now = [line]
        elif now is not None:
            now.append(line)
            if end is not None and end.search(line):
                yield now
                now = None
    if now:
        yield now


@command('FPATB', 'FIND_PATTERN_BLOCK', 'find blocks of lines that match patterns')
def cmd_fpatb(ctx: Ctx) -> int:
    usage = 'FPATB [options] [pathname ... -P] pattern ... [-OUT pathname]'
    p = parse(
        ctx,
        {
            '-A': 'flag',
            '-X': 'flag',
            '-C': 'flag',
            '-LF': 'flag',
            '-L': 'num',
            '-B': 'value',
            '-E': 'value',
            '-OUT': 'value',
        },
        usage,
        stop_at='-P',
    )
    before, after = split_at_marker(p.rest)
    names, pat_args = (before, after) if after is not None else ([], before)
    if not pat_args:
        raise ShellError(f'needs a pattern.  Usage: {usage}')
    if len(pat_args) > 9:
        raise ShellError('at most nine patterns')
    if p.has('E') and not p.has('B'):
        raise ShellError('-E goes with -B, which says where a block starts')
    pats = [regex.compile(str(a)) for a in pat_args]
    start = regex.compile(p.get('B')) if p.has('B') else None
    end = regex.compile(p.get('E')) if p.has('E') else None
    first = at_least(p, 'L', 1, 1) if p.has('L') else None
    out = open(ctx.path(p.get('OUT')), 'w', encoding='utf-8') if p.has('OUT') else ctx.stdout
    total = 0
    try:
        for m, f in _inputs(ctx, names):
            if p.has('LF') and m:
                ctx.stdout.write(f'{m.shown}:\n')
            found = 0
            for block in blocks(lines_of(f), start, end):
                hits = [any(pat.search(s) for s in block) for pat in pats]
                if not (all(hits) if p.has('A') else not any(hits) if p.has('X') else any(hits)):
                    continue
                found += 1
                if p.has('C'):
                    continue
                if first is not None:
                    block = block[:first] + [''] * (first - len(block))
                elif start is None and total + found > 1:
                    out.write('\n')  # what kept them apart
                out.write(''.join(s + '\n' for s in block))
            total += found
            if p.has('C'):
                ctx.stdout.write(f'{found}' + (f'  {m.shown}' if m else '') + '\n')
    finally:
        if out is not ctx.stdout:
            out.close()
    return OK if total else FALSE


@command('TEE', 'TEE', 'copy standard input to files as well as to the output')
def cmd_tee(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'TEE pathname ...')
    if not p.rest:
        raise ShellError('needs a pathname')
    files, st = [], OK
    try:
        for a in p.rest:
            try:
                files.append(open(ctx.path(a), 'w', encoding='utf-8'))
            except OSError as exc:
                ctx.err(f'"{a}" - {exc.strerror.lower()}')
                st = ERROR
        for line in iter(ctx.stdin.readline, ''):
            ctx.stdout.write(line)
            for f in files:
                f.write(line)
    finally:
        for f in files:
            f.close()
    return st
