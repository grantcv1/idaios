"""FPAT and CHPAT: find and change text patterns, using Aegis patterns.

Both commands use :mod:`idaios.aegis.regex`, the same translator the DM's
searches will use, so a pattern means the same thing everywhere.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable
from typing import TextIO

from .. import regex, wild
from ..names import why_not
from ..opts import parse, split_at_marker
from ..shell import ERROR, FALSE, OK, Arg, Ctx, ShellError, command
from .files import expand_all


def _inputs(ctx: Ctx, names: list[Arg] | None) -> Iterable[tuple[wild.Match | None, TextIO]]:
    """Yield (match, open file) for each input; (None, stdin) if there are none."""
    if not names:
        yield None, ctx.stdin
        return
    for m, _ in expand_all(ctx, names):
        if os.path.isdir(m.path):
            ctx.err(f'"{m.shown}" - is a directory')
            continue
        try:
            f = open(m.path, encoding='utf-8', errors='replace', newline='')  # noqa: SIM115
        except OSError as exc:
            ctx.err(f'"{m.shown}" - {why_not(m.path, exc.strerror.lower())}')
            continue
        with f:
            yield m, f


def _selector(pats: list[regex.AegisPattern], mode: str):
    """Line selection: any pattern (default), all (-A) or none (-X)."""
    if mode == 'A':
        return lambda line: all(p.search(line) for p in pats)
    if mode == 'X':
        return lambda line: not any(p.search(line) for p in pats)
    return lambda line: any(p.search(line) for p in pats)


def _output_for(ctx: Ctx, out_raw: str | None, m: wild.Match | None) -> str | None:
    """Work out where -OUT sends the output for one input (``=`` derives from its name)."""
    if out_raw is None:
        return None
    name = wild.derive(out_raw, m.shown, m.tags) if m is not None else wild.unescape(out_raw)
    return ctx.target(name)


class SafeWriter:
    """Write to a temporary file, then rename over the target (safe in place)."""

    def __init__(self, target: str):
        self.target = target
        d = os.path.dirname(target) or '.'
        fd, self.tmp = tempfile.mkstemp(prefix='.idaios-', dir=d)
        self.f = os.fdopen(fd, 'w', encoding='utf-8', errors='surrogateescape', newline='')

    def write(self, s: str) -> None:
        self.f.write(s)

    def commit(self) -> None:
        self.f.close()
        try:
            st = os.stat(self.target)
            os.chmod(self.tmp, st.st_mode & 0o7777)
        except OSError:
            pass  # a new file, with nobody's rights to keep
        os.replace(self.tmp, self.target)

    def abort(self) -> None:
        self.f.close()
        try:
            os.unlink(self.tmp)
        except OSError:
            pass


_FPAT_SPEC = {
    '-A': 'flag',
    '-X': 'flag',
    '-C': 'flag',
    '-I': 'flag',
    '-L': 'flag',
    '-M': 'num',
    '-LF': 'flag',
    '-LM': 'flag',
    '-RM': 'num',
    '-RMF': 'num',
    '-OUT': 'value',
}


@command('FPAT', 'FIND_PATTERN', 'find lines that match patterns')
def cmd_fpat(ctx: Ctx) -> int:
    usage = 'FPAT [options] [pathname ... -P] pattern ...'
    p = parse(ctx, _FPAT_SPEC, usage, stop_at='-P')
    before, after = split_at_marker(p.rest)
    names, pat_args = (before, after) if after is not None else ([], before)
    if not pat_args:
        raise ShellError(f'needs a pattern.  Usage: {usage}')
    pats = [regex.compile(str(a), ignore_case=p.has('I')) for a in pat_args]
    mode = 'A' if p.has('A') else 'X' if p.has('X') else ''
    select = _selector(pats, mode)
    max_lines = p.int('M')
    max_total = p.int('RM')
    max_file = p.int('RMF')
    out_raw = p.get('OUT')
    if out_raw is not None:
        out_raw = next((a.raw for a in ctx.args if str(a) == out_raw), out_raw)
    total = 0
    for m, f in _inputs(ctx, names):
        shown = m.shown if m else None
        if max_total is not None and total >= max_total:
            break
        target = _output_for(ctx, out_raw, m)
        out: TextIO = ctx.stdout
        if target:
            out = open(target, 'w', encoding='utf-8')  # noqa: SIM115
        try:
            if p.has('LF') and shown is not None:
                ctx.stdout.write(f'{shown}:\n')
            found = 0
            for n, line in enumerate(f, 1):
                if max_lines is not None and n > max_lines:
                    break
                text = line.rstrip('\n').rstrip('\r')
                if not select(text):
                    continue
                found += 1
                total += 1
                if p.has('LM') and found == 1 and shown is not None:
                    ctx.stdout.write(f'{shown}\n')
                if not p.has('C') and not p.has('LM'):
                    prefix = f'({n:>3}) ' if p.has('L') else ''
                    out.write(prefix + text + '\n')
                if (max_file is not None and found >= max_file) or (
                    max_total is not None and total >= max_total
                ):
                    break
            if p.has('C'):
                label = f'  {shown}' if shown is not None else ''
                ctx.stdout.write(f'{found}{label}\n')
        finally:
            if target:
                out.close()
    return OK if total else FALSE


_CHPAT_SPEC = {
    '-A': 'flag',
    '-X': 'flag',
    '-O': 'flag',
    '-L': 'flag',
    '-OUT': 'value',
    '-I': 'flag',
}


@command('CHPAT', 'CHANGE_PATTERN', 'change text that matches a pattern')
def cmd_chpat(ctx: Ctx) -> int:
    usage = 'CHPAT [options] [pathname ... -P] [select_pattern ...] from_pattern [to_text]'
    p = parse(ctx, _CHPAT_SPEC, usage, stop_at='-P')
    before, after = split_at_marker(p.rest)
    names, rest = (before, after) if after is not None else ([], before)
    if not rest:
        raise ShellError(f'needs a pattern.  Usage: {usage}')
    if len(rest) == 1:
        sel_args, frm, to = [], rest[0], ''
    elif len(rest) == 2:
        sel_args, frm, to = [], rest[0], str(rest[1])
    else:
        sel_args, frm, to = rest[:-2], rest[-2], str(rest[-1])
    ic = p.has('I')
    from_pat = regex.compile(str(frm), ignore_case=ic)
    # Check the replacement now so a bad @n is reported before any file is touched.
    from_pat.sub(to, '')
    sel_pats = [regex.compile(str(a), ignore_case=ic) for a in sel_args]
    mode = 'A' if p.has('A') else 'X' if p.has('X') else ''
    if sel_pats:
        select = _selector(sel_pats, mode)
    elif mode == 'X':

        def select(line: str) -> bool:
            return not from_pat.search(line)
    else:

        def select(line: str) -> bool:
            return True

    out_raw = p.get('OUT')
    if out_raw is not None:
        out_raw = next((a.raw for a in ctx.args if str(a) == out_raw), out_raw)
    st = OK
    for m, f in _inputs(ctx, names):
        shown = m.shown if m else None
        target = _output_for(ctx, out_raw, m)
        writer: SafeWriter | None = None
        out: TextIO | SafeWriter
        if target:
            try:
                writer = SafeWriter(target)
            except OSError as exc:
                ctx.err(f'"{target}" - {exc.strerror.lower()}')
                st = ERROR
                continue
            out = writer
        else:
            out = ctx.stdout
        if p.has('L') and shown is not None:
            ctx.stdout.write(f'{shown}:\n')
        try:
            for line in f:
                body = line.rstrip('\n')
                nl = line[len(body) :]
                if body.endswith('\r'):
                    body, nl = body[:-1], '\r' + nl
                if select(body):
                    new, _ = from_pat.sub(to, body)
                    out.write(new + nl)
                elif not p.has('O'):
                    out.write(line)
        except Exception:
            if writer:
                writer.abort()
            raise
        if writer:
            writer.commit()
    return st
