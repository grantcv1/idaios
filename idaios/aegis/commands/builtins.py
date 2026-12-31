"""Shell built-ins: variables, directories, flags and flow control."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import quote

from .. import names, wild
from ..expr import to_text
from ..opts import parse
from ..shell import (
    ERROR,
    FALSE,
    OK,
    WARNING,
    Arg,
    Ctx,
    LoopExit,
    LoopNext,
    ReturnSignal,
    Shell,
    ShellError,
    ShellQuit,
    command,
)

__all__: list[str] = []


@command('ARGS', 'ARGUMENTS', 'write the arguments to standard output')
def cmd_args(ctx: Ctx) -> int:
    out = ctx.stdout
    words = list(ctx.args)
    if words and words[0].upper() == '-ERROUT':
        out = ctx.stderr
        words = words[1:]
    for w in words:
        out.write(w + '\n')
    return OK


@command('WD', 'WORKING_DIRECTORY', 'show or change the working directory')
def cmd_wd(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'WD [pathname]')
    sh = ctx.shell
    if not p.rest:
        ctx.stdout.write(ctx.show(sh.cwd) + '\n')
        return OK
    target = _one_dir(ctx, p.rest[0])
    os.chdir(target)
    sh.cwd = target
    os.environ['PWD'] = target
    if sh.tree:
        sh.tree.open_directory(target)  # also if you were in it, and had closed it
    return OK


@command('ND', 'NAMING_DIRECTORY', 'show or change the naming directory (~)')
def cmd_nd(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'ND [pathname]')
    sh = ctx.shell
    if not p.rest:
        ctx.stdout.write(ctx.show(sh.nd) + '\n')
        return OK
    sh.nd = _one_dir(ctx, p.rest[0])
    return OK


def _one_dir(ctx: Ctx, arg: Arg) -> str:
    ms = ctx.expand(arg)
    if len(ms) != 1:
        raise ShellError(f'"{arg}" - names more than one directory')
    path = names.follow(ms[0].path)
    if path == names.NET_ROOT:
        raise ShellError('"//" is the network root; name a node, as in //node_7ffa')
    if not os.path.isdir(path):
        if os.path.exists(path):
            raise ShellError(f'"{arg}" - not a directory')
        raise ShellError(f'"{arg}" - {names.why_not(path, "name not found")}')
    return path


@command('CSR', 'COMMAND_SEARCH_RULES', 'show or set where the shell looks for commands')
def cmd_csr(ctx: Ctx) -> int:
    sh = ctx.shell
    words = list(ctx.args)
    if not words:
        for d in sh.csr:
            ctx.stdout.write(d + '\n')
        return OK
    if words[0].upper() == '-A':
        sh.csr.extend(str(w) for w in words[1:])
    else:
        sh.csr = [str(w) for w in words]
    return OK


@command('CASEMODE', 'CASEMODE', 'choose case-sensitive or case-insensitive names')
def cmd_casemode(ctx: Ctx) -> int:
    p = parse(ctx, {'-IGNORE': 'flag', '-EXACT': 'flag'}, 'CASEMODE [-IGNORE | -EXACT]')
    sh = ctx.shell
    if p.has('IGNORE'):
        sh.ignore_case = True
    elif p.has('EXACT'):
        sh.ignore_case = False
    else:
        ctx.stdout.write(
            'Names ignore case.\n' if sh.ignore_case else 'Names are case-sensitive.\n'
        )
    return OK


@command('SETVAR', 'SET_VARIABLE', 'set a shell variable')
def cmd_setvar(ctx: Ctx) -> int:
    p = parse(ctx, {'-TYPE': 'value'}, 'SETVAR name value [-TYPE STRING|INTEGER|BOOLEAN]')
    if not p.rest:
        raise ShellError('needs a variable name')
    vtype = p.get('TYPE')
    if vtype and vtype.upper() not in ('STRING', 'INTEGER', 'BOOLEAN'):
        raise ShellError(f'"{vtype}" - type must be STRING, INTEGER or BOOLEAN')
    value = ' '.join(p.rest[1:])
    if vtype and vtype.upper() == 'INTEGER' and value == '':
        value = '0'
    ctx.shell.set_var(p.rest[0], value, vtype)
    return OK


@command('LVAR', 'LIST_VARIABLES', 'list shell variables')
def cmd_lvar(ctx: Ctx) -> int:
    sh = ctx.shell
    want = [a.upper() for a in ctx.args]
    for key in sorted(sh.vars):
        if want and key not in want:
            continue
        t = sh.var_types.get(
            key,
            'STRING'
            if isinstance(sh.vars[key], str)
            else 'BOOLEAN'
            if isinstance(sh.vars[key], bool)
            else 'INTEGER',
        )
        mark = ' (exported)' if key in sh.exported else ''
        ctx.stdout.write(f'{key:<20} {t:<8} {to_text(sh.vars[key])}{mark}\n')
    return OK


@command('DLVAR', 'DELETE_VARIABLE', 'delete shell variables')
def cmd_dlvar(ctx: Ctx) -> int:
    sh = ctx.shell
    st = OK
    for a in ctx.args:
        key = a.upper()
        if key in sh.vars:
            del sh.vars[key]
            sh.var_types.pop(key, None)
            if key in sh.exported:
                sh.exported.discard(key)
                os.environ.pop(str(a), None)
        else:
            ctx.err(f'"{a}" - variable not set')
            st = WARNING
    return st


@command('EXPORT', 'EXPORT', 'make shell variables visible to programs')
def cmd_export(ctx: Ctx) -> int:
    sh = ctx.shell
    for a in ctx.args:
        name, eq, value = str(a).partition('=')
        if eq:
            sh.set_var(name, value)
        key = name.upper()
        if key not in sh.vars:
            ctx.err(f'"{name}" - variable not set')
            return ERROR
        sh.exported.add(key)
        os.environ[name] = to_text(sh.vars[key])
    return OK


@command('EXISTVAR', 'EXIST_VARIABLE', 'test whether a variable is set')
def cmd_existvar(ctx: Ctx) -> int:
    if not ctx.args:
        raise ShellError('needs a variable name')
    return OK if all(a.upper() in ctx.shell.vars for a in ctx.args) else FALSE


@command('EXISTF', 'EXISTF', 'test whether objects exist')
def cmd_existf(ctx: Ctx) -> int:
    if not ctx.args:
        raise ShellError('needs a pathname')
    for a in ctx.args:
        if a.wild:
            if not wild.expand(a.raw, ctx.path, ctx.shell.ignore_case):
                return FALSE
        else:
            p = ctx.path(a)
            if p != names.NET_ROOT and not os.path.lexists(p):
                return FALSE
    return OK


@command('EQS', 'EQUAL_STRING', 'test whether two strings are equal')
def cmd_eqs(ctx: Ctx) -> int:
    args = list(ctx.args)
    fold = False
    if args and args[0].upper() == '-I':
        fold = True
        args = args[1:]
    if len(args) == 1:
        args.append(Arg(''))
    if len(args) != 2:
        raise ShellError('needs two strings')
    a, b = str(args[0]), str(args[1])
    if fold:
        a, b = a.lower(), b.lower()
    return OK if a == b else FALSE


@command('NOT', 'NOT', 'run a command and flip its true/false result')
def cmd_not(ctx: Ctx) -> int:
    if not ctx.args:
        return FALSE
    st = _run_words(ctx, ctx.args)
    return FALSE if st == OK else OK


def _run_words(ctx: Ctx, words: list[Arg]) -> int:
    from ..parser import Seg, Simple, Word

    simple = Simple([Word([Seg('lit', str(w), True, w.raw)]) for w in words])
    return ctx.shell.run_simple(simple, list(words), ctx.stdin, ctx.stdout)


@command('EXIT', 'EXIT', 'leave the innermost loop')
def cmd_exit(ctx: Ctx) -> int:
    if ctx.shell.depth == 0:
        raise ShellError('EXIT is only allowed inside WHILE or FOR')
    raise LoopExit


@command('NEXT', 'NEXT', 'go on to the next time round the loop')
def cmd_next(ctx: Ctx) -> int:
    if ctx.shell.depth == 0:
        raise ShellError('NEXT is only allowed inside WHILE or FOR')
    raise LoopNext


_SEVERITY = {'-OK': OK, '-TRUE': OK, '-FALSE': FALSE, '-WARNING': WARNING, '-ERROR': ERROR}


@command('RETURN', 'RETURN', 'leave this script or shell level with a status')
def cmd_return(ctx: Ctx) -> int:
    st = OK
    for a in ctx.args:
        if a.upper() in _SEVERITY:
            st = _SEVERITY[a.upper()]
        elif a.lstrip('-').isdigit():
            st = int(a)
        else:
            raise ShellError(f'"{a}" - use -OK, -TRUE, -FALSE, -WARNING, -ERROR or a number')
    raise ReturnSignal(st)


@command('SOURCE', 'SOURCE', 'run a script in this shell, keeping its variables')
def cmd_source(ctx: Ctx) -> int:
    if not ctx.args:
        raise ShellError('needs a script name')
    sh = ctx.shell
    path = ctx.path(ctx.args[0])
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    saved = sh.params
    sh.params = [path] + [str(a) for a in ctx.args[1:]]
    try:
        return sh.run_text(text)
    except ReturnSignal as r:
        return r.status
    finally:
        sh.params = saved


def _flag(name: str, on: bool):
    def f(ctx: Ctx) -> int:
        ctx.shell.flags[name] = on
        return OK

    return f


for _n, _on in (
    ('E', True),
    ('E', False),
    ('V', True),
    ('V', False),
    ('X', True),
    ('X', False),
    ('B', True),
    ('B', False),
):
    _what = f'turn the -{_n} flag {"on" if _on else "off"}'
    if _n == 'E':
        _what = 'put in ^name variables everywhere' if _on else 'put in ^name only in expressions'
    command(_n + ('ON' if _on else 'OFF'), '', _what)(_flag(_n, _on))


@command('SET', 'SET', "change this shell's flags and prompts")
def cmd_set(ctx: Ctx) -> int:
    sh = ctx.shell
    args = list(ctx.args)
    if not args:
        for k, v in sh.flags.items():
            ctx.stdout.write(f'-{k} {"on" if v else "off"}\n')
        ctx.stdout.write(f'prompts "{sh.prompt1}" "{sh.prompt2}"\n')
        return OK
    i = 0
    while i < len(args):
        a = args[i].upper()
        if len(a) == 4 and a[0] == '-' and a[1] in 'BEVX' and a[2:] in ('ON', 'OF'):
            sh.flags[a[1]] = a.endswith('ON')
        elif a in ('-BOFF', '-EOFF', '-VOFF', '-XOFF'):
            sh.flags[a[1]] = False
        elif a in ('-PROMPT1', '-PROMPT2') and i + 1 < len(args):
            if a == '-PROMPT1':
                sh.prompt1 = str(args[i + 1])
            else:
                sh.prompt2 = str(args[i + 1])
            i += 1
        else:
            raise ShellError(f'"{args[i]}" - unknown option')
        i += 1
    return OK


@command('RDYM', 'READY_MESSAGE', 'show the time each command takes')
def cmd_rdym(ctx: Ctx) -> int:
    p = parse(ctx, {'-ON': 'flag', '-OFF': 'flag'}, 'RDYM -ON | -OFF')
    if p.rest or p.has('ON') == p.has('OFF'):
        raise ShellError('needs -ON or -OFF (SET -PROMPT1 changes the prompt)')
    ctx.shell.ready = p.has('ON')
    return OK


@command('READLN', 'READLN', 'read a line into a variable')
def cmd_readln(ctx: Ctx) -> int:
    p = parse(ctx, {'-PROMPT': 'value'}, 'READLN [-PROMPT "text"] name')
    if not p.rest:
        raise ShellError('needs a variable name')
    if p.get('PROMPT') is not None:
        ctx.stdout.write(p.get('PROMPT') + ' ')
        ctx.stdout.flush()
    line = ctx.stdin.readline()
    if not line:
        return FALSE
    ctx.shell.set_var(p.rest[0], line.rstrip('\n'))
    return OK


@command('READ', 'READ', 'read values into variables')
def cmd_read(ctx: Ctx) -> int:
    p = parse(
        ctx, {'-PROMPT': 'value', '-TYPE': 'value'}, 'READ [-PROMPT "text"] [-TYPE type] name ...'
    )
    if not p.rest:
        raise ShellError('needs a variable name')
    vtype = p.get('TYPE')
    while True:
        if p.get('PROMPT') is not None:
            ctx.stdout.write(p.get('PROMPT') + ' ')
            ctx.stdout.flush()
        line = ctx.stdin.readline()
        if not line:
            return FALSE
        words = line.split()
        try:
            for i, name in enumerate(p.rest):
                if i == len(p.rest) - 1:
                    value = ' '.join(words[i:])
                else:
                    value = words[i] if i < len(words) else ''
                ctx.shell.set_var(name, value, vtype)
            return OK
        except ShellError as exc:
            ctx.err(str(exc))
            if p.get('PROMPT') is None:
                return ERROR


@command('SH', 'SHELL', 'start a new Aegis shell, or run a script in one')
def cmd_sh(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-C': 'value', '-E': 'flag', '-V': 'flag', '-X': 'flag', '-B': 'flag'},
        'SH [script [args]] [-C command] [-E] [-V] [-X]',
    )
    parent = ctx.shell
    if p.rest:
        path = parent.find_program(p.rest[0])
        if path is None:
            raise ShellError(f'"{p.rest[0]}" - name not found')
        return parent.run_script(
            path[0],
            [str(a) for a in p.rest[1:]],
            ctx.stdin,
            ctx.stdout,
            ctx.stderr,
            flags=''.join(f for f in 'EVXB' if p.has(f)),
        )
    sub = Shell(
        ctx.stdin,
        ctx.stdout,
        ctx.stderr,
        ['sh'],
        interactive=p.get('C') is None and parent.interactive,
    )
    sub.cwd, sub.nd, sub.csr, sub.ignore_case = (
        parent.cwd,
        parent.nd,
        list(parent.csr),
        parent.ignore_case,
    )
    sub.tty_in = parent.tty_in
    sub.remote = parent.remote
    for f in 'EVXB':
        sub.flags[f] = p.has(f)
    sub.ready = parent.ready
    saved = os.getcwd()
    try:
        if p.get('C') is not None:
            return sub.run_toplevel(p.get('C'))  # type: ignore[arg-type]
        return sub.repl()
    finally:
        parent.ready = parent.ready or sub.ready
        os.chdir(saved)


@command('XDMC', 'EXECUTE_DM_COMMAND', 'run a Display Manager command from the shell')
def cmd_xdmc(ctx: Ctx) -> int:
    if not ctx.args:
        raise ShellError('needs a DM command')
    if not ctx.shell.dm_command(' '.join(ctx.args)):
        raise ShellError('not running under the IdaiOS Display Manager')
    return OK


def _for_dm(word: str) -> str:
    """To stand between quotes for the DM, whose special character is @."""
    return word.replace('@', '@@').replace("'", "@'")


def _open_pad(ctx: Ctx, name: str) -> int:
    if not ctx.args:
        raise ShellError('needs a pathname')
    st = OK
    for a in ctx.args:
        # where a ? isn't a wildcard; that of a file can have a place in the file after a #
        web = re.match('https?://', a, re.I) or ('#' in a and names.file_name(a))
        paths = [str(a)] if web else [m.path for m in ctx.expand(a)] if a.wild else [ctx.path(a)]
        for p in paths:
            if ctx.shell.remote and web and names.file_name(a):
                here = names.for_other_nodes(ctx.path(a))
                p = f'file:{quote(here)}#{a.partition("#")[2]}'
            elif ctx.shell.remote and not web:  # the DM is on another node
                p = names.for_other_nodes(p)
            q = _for_dm(p)
            if any(ord(c) < 32 for c in p):
                ctx.err(f'"{a}" - the DM cannot open a name with control characters')
                st = ERROR
            elif not ctx.shell.dm_command(f"{name} '{q}'"):
                raise ShellError('not running under the IdaiOS Display Manager')
    return st


@command('CE', 'CREATE_EDIT', 'open a file in an edit pad (a DM command)')
def cmd_ce(ctx: Ctx) -> int:
    return _open_pad(ctx, 'CE')


@command('CV', 'CREATE_VIEW', 'open a file to read in a pad (a DM command)')
def cmd_cv(ctx: Ctx) -> int:
    return _open_pad(ctx, 'CV')


@command('BROWSE', 'BROWSE', 'read a web page after its JavaScript has run (a DM command)')
def cmd_browse(ctx: Ctx) -> int:
    if len(ctx.args) != 1 or ctx.args[0].startswith('-'):
        raise ShellError('needs one web address')
    address = str(ctx.args[0])
    if not re.match('https?://', address, re.I):  # a link or a file of that name comes first
        path = ctx.path(ctx.args[0])
        address = names.web_link(path) or address
        if os.path.exists(path):
            address = names.for_other_nodes(path) if ctx.shell.remote else path
    if not ctx.shell.dm_command(f"BROWSE '{_for_dm(address)}'"):
        raise ShellError('not running under the IdaiOS Display Manager')
    return OK


@command('LINK', 'LINK', 'add a link to the window that LINKS shows (a DM command)')
@command('LINKS', 'LINKS', 'a window with the links you use most (a DM command)')
def cmd_link(ctx: Ctx) -> int:
    if any(ord(c) < 32 for a in ctx.args for c in a):
        raise ShellError('a name has no control characters')
    # a word with an option in it stays as it is
    words = [a if a.startswith('-') else f"'{_for_dm(a)}'" for a in ctx.args]
    if not ctx.shell.dm_command(' '.join([ctx.name, *words])):
        raise ShellError('not running under the IdaiOS Display Manager')
    return OK


@command('CALC', 'CALCULATOR', 'a calculator in a window, with keys (a DM command)')
@command('CLOCK', 'CLOCK', 'show a clock in a small window (a DM command)')
@command('SAVER', 'SCREEN_SAVER', 'the screen saver, a moving line (a DM command)')
@command('KEYCARD', 'KEY_CARD', 'what the DM keys do, on the screen (a DM command)')
@command('STATUS', 'STATUS', 'the indicators at the lower right (a DM command)')
@command('SCALE', 'SCALE', 'change the text size (a DM command)')
@command('FONT', 'FONT', "change the screen's font (a DM command)")
def cmd_scale(ctx: Ctx) -> int:
    if not ctx.shell.dm_command(' '.join([ctx.name, *ctx.args])):
        raise ShellError('not running under the IdaiOS Display Manager')
    return OK


@command('LO', 'LOG_OFF', 'log off (a DM command)')
def cmd_lo(ctx: Ctx) -> int:
    if not ctx.shell.remote and ctx.shell.dm_command(' '.join(['LO', *ctx.args])):
        return OK
    raise ShellQuit(OK)


@command('SHUT', 'SHUT', 'leave IdaiOS for the Linux shell (a DM command)')
def cmd_shut(ctx: Ctx) -> int:
    if ctx.shell.remote and ctx.args:
        raise ShellError(
            "only from the node's own screen.  To turn this node off from here: sudo poweroff"
        )
    if not ctx.shell.remote and ctx.shell.dm_command(' '.join(['SHUT', *ctx.args])):
        return OK
    raise ShellQuit(OK)


@command('ASIDE', 'DESKTOP', 'put IdaiOS aside for the Linux desktop or Windows (a DM command)')
def cmd_aside(ctx: Ctx) -> int:
    if ctx.shell.remote:
        raise ShellError("only from the node's own screen")
    if not ctx.shell.dm_command(' '.join(['ASIDE', *ctx.args])):
        raise ShellError('not running under the IdaiOS Display Manager')
    return OK


@command('WIN', 'WIN', 'start a Windows program, on a PC where IdaiOS runs in Windows')
def cmd_win(ctx: Ctx) -> int:
    from ... import wsl

    sh = ctx.shell
    if not wsl.here():
        raise ShellError("this node doesn't run inside Windows")
    if sh.remote:
        raise ShellError("only from the node's own screen")
    try:
        if ctx.args and str(ctx.args[0]).upper() == '-COPY':
            return _copy_to_windows(ctx)
        programs = wsl.ask_programs()
        if not ctx.args or str(ctx.args[0]).upper() == '-L':
            for name in wsl.like(' '.join(str(a) for a in ctx.args[1:]), programs):
                ctx.stdout.write(name + '\n')
            return OK
        typed = str(ctx.args[0])
        name = wsl.match(typed, programs)
        if name is None:
            some = wsl.like(typed, programs)
            if len(some) != 1:
                raise ShellError(
                    f'"{typed}" - '
                    + (
                        'could be ' + ', '.join(some[:6])
                        if some
                        else 'Windows has no such program.  WIN -L lists them'
                    )
                )
            name = some[0]
        wsl.start(name, programs[name], sh.program_args(ctx.args[1:]), sh.cwd)
    except wsl.WindowsError as exc:
        raise ShellError(str(exc)) from None
    return OK


def _copy_to_windows(ctx: Ctx) -> int:
    """WIN -COPY [pathname ...]; without a name, the last picture CPSCR made."""
    from ... import screens, wsl

    paths = [m.path for a in ctx.args[1:] for m in ctx.expand(a)]
    if not ctx.args[1:]:
        last = screens.newest()
        if last is None:
            raise ShellError('there is no picture in ~/screens.  CPSCR makes one')
        paths = [last]
    for p in paths:
        if not os.path.isfile(p):
            why = 'is a directory' if os.path.isdir(p) else 'name not found'
            raise ShellError(f'"{ctx.show(p)}" - {why}')
    for name in wsl.copy_to_pictures(paths):
        ctx.stdout.write(name + '\n')
    return OK


@command('BORROW', 'BORROW_SCREEN', 'run a desktop program, such as a browser, on the whole screen')
def cmd_borrow(ctx: Ctx) -> int:
    sh = ctx.shell
    if not ctx.args:
        raise ShellError('say which program: BORROW firefox')
    if sh.remote:
        raise ShellError("only from the node's own screen")
    if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        return sh.run_program(ctx.args, ctx.stdin, ctx.stdout, ctx.stderr)
    if not sh.under_dm:
        raise ShellError('not running under the IdaiOS Display Manager')
    found = sh.find_program(ctx.args[0])
    if found is None:
        raise ShellError(f'"{ctx.args[0]}" - name not found')
    return sh.borrow_screen(found[0], sh.program_args(ctx.args[1:]))
