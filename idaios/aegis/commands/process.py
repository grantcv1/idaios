"""Process and clock commands: PST, SIGP, VERSION, SCRTO, DATE."""

from __future__ import annotations

import os
import pwd
import re
import signal
import time

from ... import DN_HOME, __version__
from ...dm import settings
from ..node import local_node
from ..opts import parse
from ..shell import ERROR, OK, Ctx, ShellError, _quote, command

_HZ = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100


def _procs() -> list[dict]:
    out = []
    for d in os.listdir('/proc'):
        if not d.isdigit():
            continue
        try:
            with open(f'/proc/{d}/stat') as f:
                raw = f.read()
            st = os.stat(f'/proc/{d}')
            with open(f'/proc/{d}/cmdline', 'rb') as f:
                cmdline = f.read().replace(b'\0', b' ').decode(errors='replace').strip()
        except OSError:
            continue
        name = raw[raw.index('(') + 1 : raw.rindex(')')]
        fields = raw[raw.rindex(')') + 2 :].split()
        try:
            user = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            user = str(st.st_uid)
        cpu = (int(fields[11]) + int(fields[12])) / _HZ
        out.append(
            {
                'pid': int(d),
                'name': name,
                'state': fields[0],
                'user': user,
                'cpu': cpu,
                'pri': int(fields[15]),
                'nice': int(fields[16]),
                'cmd': cmdline or f'[{name}]',
            }
        )
    out.sort(key=lambda p: p['pid'])
    return out


def _cpu(t: float) -> str:
    m, s = divmod(t, 60)
    h, m = divmod(int(m), 60)
    return f'{h:d}:{m:02d}:{s:05.2f}'


_STATES = {
    'R': 'running',
    'S': 'waiting',
    'D': 'waiting',
    'T': 'stopped',
    't': 'stopped',
    'Z': 'ended',
    'I': 'idle',
}


def _elsewhere(ctx: Ctx, p) -> int | None:
    """With ``-N node``, run the whole command on that node instead."""
    if p.get('N') is None:
        return None
    from .network import node_named, run_there

    node = node_named(p.get('N'))
    if node.id == local_node().id:
        return None
    args, skip = [], False
    for a in ctx.args:
        if skip or a.upper() == '-N':
            skip = not skip
        else:
            args.append(a)
    return run_there(ctx, node, ' '.join(_quote(a) for a in [ctx.name, *args]))


@command('PST', 'PROCESS_STATUS', 'list running processes')
def cmd_pst(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-N': 'value', '-LONG': 'flag', '-ALL': 'flag', '-U': 'value'},
        'PST [-N node] [-LONG] [-ALL] [-U user]',
    )
    st = _elsewhere(ctx, p)
    if st is not None:
        return st
    me = pwd.getpwuid(os.getuid()).pw_name
    want_user = p.get('U') or (None if p.has('ALL') else me)
    rows = [r for r in _procs() if want_user is None or r['user'] == want_user]
    ctx.stdout.write(f'Processes on {local_node().path}:\n\n')
    ctx.stdout.write(
        f'{"PID":>7}  {"User":<10} {"State":<8} {"CPU time":>11} {"Pri":>4}  Program\n'
    )
    for r in rows:
        prog = r['cmd'] if p.has('LONG') else r['name']
        ctx.stdout.write(
            f'{r["pid"]:>7}  {r["user"]:<10} {_STATES.get(r["state"], r["state"]):<8} '
            f'{_cpu(r["cpu"]):>11} {r["pri"]:>4}  {prog}\n'
        )
    ctx.stdout.write(f'\n{len(rows)} process{"es" if len(rows) != 1 else ""}.\n')
    return OK


#: -S asks a process to end; one that is paused must run again to hear it.
_SIGNALS = {
    'Q': (signal.SIGINT,),
    'S': (signal.SIGTERM, signal.SIGCONT),
    'B': (signal.SIGKILL,),
    'PAUSE': (signal.SIGSTOP,),
    'C': (signal.SIGCONT,),
}
_LONG = {'QUIT': 'Q', 'STOP': 'S', 'BLAST': 'B'}


@command('SIGP', 'SIGNAL_PROCESS', 'send a quit, stop or blast to a process')
def cmd_sigp(ctx: Ctx) -> int:
    spec = {'-N': 'value'} | {f'-{k}': 'flag' for k in (*_SIGNALS, *_LONG)}
    p = parse(ctx, spec, 'SIGP process ... [-Q | -S | -B | -PAUSE | -C] [-N node]')
    st = _elsewhere(ctx, p)
    if st is not None:
        return st
    if not p.rest:
        raise ShellError('needs a process id or name')
    signals = _SIGNALS['Q']
    for k in spec:
        if k != '-N' and p.has(k[1:]):
            signals = _SIGNALS[_LONG.get(k[1:], k[1:])]
    procs = None
    st = OK
    for a in p.rest:
        if a.isdigit():
            pids = [int(a)]
        else:
            procs = procs if procs is not None else _procs()
            pids = [r['pid'] for r in procs if r['name'] == a and r['pid'] != os.getpid()]
            if not pids:
                ctx.err(f'"{a}" - no process with that name')
                st = ERROR
                continue
        for pid in pids:
            try:
                os.kill(pid, signals[0])
                for sig in signals[1:]:
                    try:
                        os.kill(pid, sig)
                    except ProcessLookupError:
                        pass  # it has ended already
            except ProcessLookupError:
                ctx.err(f'"{a}" - no such process')
                st = ERROR
            except PermissionError:
                ctx.err(f'"{a}" - not allowed to signal that process')
                st = ERROR
    return st


@command('VERSION', 'VERSION', 'show which version of IdaiOS this is')
def cmd_version(ctx: Ctx) -> int:
    parse(ctx, {}, 'VERSION')
    title = ''
    try:
        for line in (DN_HOME / 'VERSIONS').read_text().splitlines():
            number, _, rest = line.partition(' ')
            if __version__.startswith(number + '.'):
                title = '  ' + rest.strip()
    except OSError:
        pass
    ctx.stdout.write(f'IdaiOS {__version__}{title}\n')
    return OK


@command('SCRTO', 'SCREEN_TIMEOUT', 'show or set when the screen is turned off')
def cmd_scrto(ctx: Ctx) -> int:
    usage = 'SCRTO [n | -NONE]'
    p = parse(ctx, {'-NONE': 'flag'}, usage)
    if len(p.rest) + p.has('NONE') > 1:
        raise ShellError(f'Usage: {usage}')
    if p.has('NONE'):
        settings.save(timeout='none')
    elif p.rest:
        n = str(p.rest[0])
        if not re.fullmatch(r'0*[1-9][0-9]{0,4}', n):
            raise ShellError(f'"{n}" - say how many minutes, or -NONE for never')
        settings.save(timeout=str(int(n)))
    elif n := settings.timeout():
        ctx.stdout.write(f'The screen timeout is set to {n} minute{"s" * (n != 1)}\n')
    else:
        ctx.stdout.write('Screen timeout is currently turned off\n')
    return OK


@command('DATE', 'DATE', 'show the date and time')
def cmd_date(ctx: Ctx) -> int:
    p = parse(
        ctx, {'-D': 'flag', '-T': 'flag', '-Y': 'flag', '-UTC': 'flag'}, 'DATE [-D] [-T] [-UTC]'
    )
    now = time.gmtime() if p.has('UTC') else time.localtime()
    if p.has('D') and not p.has('T'):
        fmt = '%Y/%m/%d %A'
    elif p.has('T') and not p.has('D'):
        fmt = '%H:%M:%S %Z' if not p.has('UTC') else '%H:%M:%S UTC'
    else:
        fmt = '%Y/%m/%d %H:%M:%S ' + ('UTC' if p.has('UTC') else '%Z') + ' %A'
    ctx.stdout.write(time.strftime(fmt, now) + '\n')
    return OK


_ZONES = {
    'EST': -300,
    'EDT': -240,
    'CST': -360,
    'CDT': -300,
    'MST': -420,
    'MDT': -360,
    'PST': -480,
    'PDT': -420,
    'GMT': 0,
    'UTC': 0,
}


@command('TZ', 'TIMEZONE', "show or set this shell's time zone")
def cmd_tz(ctx: Ctx) -> int:
    usage = 'TZ [zone | [+|-]hh:mm [name]]'
    args = [str(a) for a in ctx.args]
    m = re.fullmatch(r'([-+]?)(\d{1,2}):(\d\d)', args[0]) if args else None
    if m is None:
        args = [str(a) for a in parse(ctx, {}, usage).rest]  # a minus sign is not an option there
    if not args:
        off = time.localtime().tm_gmtoff // 60
        ctx.stdout.write(
            f'{time.strftime("%Z")}  {"-" if off < 0 else ""}{abs(off) // 60}:{abs(off) % 60:02d}\n'
        )
        return OK
    if m:
        minutes = int(m[2]) * 60 + int(m[3])
        if minutes % 30 or int(m[3]) > 59 or minutes > 14 * 60:
            raise ShellError(f'"{args[0]}" - whole and half hours only, up to 14:00')
        minutes = -minutes if m[1] == '-' else minutes
        name = args[1].upper() if len(args) > 1 else 'LCL'
        if len(args) > 2 or not re.fullmatch(r'[A-Z]{3,6}', name):
            raise ShellError(f"a zone's name is 3 to 6 letters.  Usage: {usage}")
    else:
        name = args[0].upper()
        if len(args) > 1 or name not in _ZONES:
            raise ShellError(f'"{args[0]}" - not a zone TZ knows: {", ".join(_ZONES)}')
        minutes = _ZONES[name]
    # Unix counts the other way, west as plus
    os.environ['TZ'] = (
        f'{name}{"-" if minutes > 0 else ""}{abs(minutes) // 60}:{abs(minutes) % 60:02d}'
    )
    time.tzset()
    return OK
