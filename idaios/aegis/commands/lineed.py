"""ED and EDSTR, the line editor and the stream editor."""

from __future__ import annotations

from collections.abc import Iterator

from .. import lined
from ..opts import parse
from ..shell import ERROR, OK, Arg, Ctx, ShellError, command


def _typed(ctx: Ctx) -> Iterator[str]:
    while line := ctx.stdin.readline():
        yield line.rstrip('\n')


@command('ED', 'LINE_EDITOR', 'edit a file by lines, by hand or from a script')
def cmd_ed(ctx: Ctx) -> int:
    usage = 'ED [-N] [pathname]'
    p = parse(ctx, {'-N': 'flag'}, usage)
    if len(p.rest) > 1:
        raise ShellError(f'takes one pathname.  Usage: {usage}')

    def out(text: str) -> None:
        ctx.stdout.write(text + '\n')
        ctx.stdout.flush()

    ed = lined.Editor(lined.Files(ctx.path), _typed(ctx), out, counts=not p.has('N'))
    fine = True
    if p.rest:
        ed.name = str(p.rest[0])  # also for a file that is yet to be made
        try:
            ed.edit([], ed.name)
        except lined.EditError as exc:
            fine = False
            out(f'?  {exc}')
    fine = ed.run() and fine
    if ed.changed and not ed.warned:  # the end of the script, without W
        ctx.err('the changes were not written')
        fine = False
    return OK if fine or ctx.shell.interactive else ERROR


@command('EDSTR', 'EDIT_STREAM', 'edit text on its way through, for scripts')
def cmd_edstr(ctx: Ctx) -> int:
    usage = 'EDSTR [-N] {command | -E command | -F cmdfile ...} [pathname ...]'
    stream = lined.Stream(lined.Files(ctx.path))
    # -E and -F are obeyed in the order they stand, so take them out one by one
    left: list[Arg] = []
    given = False
    args = iter(ctx.args)
    try:
        for a in args:
            option = a.upper()
            if option not in ('-E', '-F'):
                left.append(a)
                continue
            value = next(args, None)
            if value is None:
                raise ShellError(f'option {a} needs a value')
            given = True
            if option == '-E':
                stream.add(str(value))
                continue
            commands = iter(lined.read_lines(ctx.path(str(value))))
            for line in commands:
                stream.add(line, commands)
        ctx.args = left
        p = parse(ctx, {'-N': 'flag'}, usage)
        rest = p.rest
        if not given:
            if not rest:
                raise ShellError(f'needs a command.  Usage: {usage}')
            stream.add(str(rest.pop(0)))
        texts: list[str] = []
        for a in rest:
            for m in ctx.expand(a):
                texts += lined.read_lines(m.path)
        if not rest:
            texts = lined.split_lines(ctx.stdin.read())
        for piece in stream.run(texts, quiet=p.has('N')):
            ctx.stdout.write(piece)
    except lined.EditError as exc:
        raise ShellError(str(exc)) from None
    return OK
