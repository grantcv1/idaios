"""DSPST: the statistics display, a bar chart of what the node is doing.

This half counts.  Every few seconds it hands the DM the figures as a note
(``stats``), and the DM draws them over the window the command was typed in
(``dm/statistics.py``).  Anywhere else it writes them once, as text.

``-DATA`` is for ``-N``: on the other node it writes the figures a line at a
time, for the DSPST on this one to pass on.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

from ..node import local_node
from ..opts import parse
from ..shell import ERROR, OK, Ctx, ShellError, command

_KTHREAD = 0x00200000
#: Whole disks: not their partitions, nor memory and loop devices.
_DISK = re.compile(r'(sd[a-z]+|hd[a-z]+|vd[a-z]+|xvd[a-z]+|mmcblk\d+|nvme\d+n\d+)$')
MOST = 150  # rows


class Sample:
    """The kernel's counters at one moment."""

    def __init__(self, proc: str = '/proc') -> None:
        self.when = time.monotonic()
        with open(f'{proc}/stat') as f:
            ticks = [int(n) for n in f.readline().split()[1:9]]
        self.total = sum(ticks)
        self.idle = ticks[3] + ticks[4]
        # (pid, start): name, OS?, ticks
        self.procs: dict[tuple[int, int], tuple[str, bool, int]] = {}
        for d in os.listdir(proc):
            if not d.isdigit():
                continue
            try:
                with open(f'{proc}/{d}/stat', errors='replace') as f:
                    raw = f.read()
            except OSError:
                continue
            end = raw.rindex(')')
            fields = raw[end + 2 :].split()
            name = raw[raw.index('(') + 1 : end]
            self.procs[int(d), int(fields[19])] = (
                name,
                bool(int(fields[6]) & _KTHREAD),
                int(fields[11]) + int(fields[12]),
            )
        self.disk = self.got = self.sent = self.local = 0
        try:
            with open(f'{proc}/diskstats') as f:
                for line in f:
                    n = line.split()
                    if _DISK.match(n[2]):
                        self.disk += int(n[3]) + int(n[7])
        except OSError:
            pass
        try:
            with open(f'{proc}/net/dev') as f:
                for line in f.readlines()[2:]:
                    name, _, rest = line.partition(':')
                    n = rest.split()
                    if name.strip() == 'lo':
                        self.local += int(n[1])
                    elif not re.match(r'(docker|veth|br-|virbr)', name.strip()):
                        # counted once already
                        self.got += int(n[1])
                        self.sent += int(n[9])
        except OSError:
            pass


class Statistics:
    """The figures between one sample and the next."""

    def __init__(self, each_os: bool = False, missing: bool = False, proc: str = '/proc') -> None:
        self.each_os, self.missing, self.proc = each_os, missing, proc
        self.last = Sample(proc)
        self.busy: dict[str, float] = {}  # how busy each program has been lately
        self.names: dict[tuple[int, int], str] = {}

    def name(self, key: tuple[int, int], comm: str) -> str:
        """Shells go by the names of their windows, as on the Apollo."""
        if key in self.names:
            return self.names[key]
        pid, name = key[0], comm
        if pid == os.getpid() and self.proc == '/proc':
            name = '(dspst)'
        elif pid == 1:
            name = 'init'
        else:
            try:
                with open(f'{self.proc}/{pid}/cmdline', 'rb') as f:
                    words = f.read().decode(errors='replace').split('\0')
                if 'idaios.aegis.main' in words or any(w.endswith('/aegis') for w in words[:2]):
                    with open(f'{self.proc}/{pid}/environ', 'rb') as f:
                        m = re.search(rb'(?:^|\0)IDAIOS_PAD=([^\0]+)', f.read())
                    name = m[1].decode(errors='replace') if m else 'aegis'
                elif 'idaios.dm.main' in words or any(w.endswith('/dm') for w in words[:2]):
                    name = 'display_manager'
            except OSError:
                pass
        self.names[key] = name
        return name

    def next(self) -> list[dict]:
        old, new = self.last, Sample(self.proc)
        self.last = new
        ticks = max(1, new.total - old.total)
        seconds = max(0.001, new.when - old.when)

        def percent(n: float) -> float:
            return round(min(100.0, max(0.0, 100 * n / ticks)), 1)

        idle = new.idle - old.idle
        used: dict[str, int] = {}
        system: dict[str, int] = {}
        for key, (comm, is_os, n) in new.procs.items():
            n -= old.procs[key][2] if key in old.procs else 0
            if is_os:
                name = re.split(r'[/:]', comm)[0]
                system[name] = system.get(name, 0) + n
            else:
                name = self.name(key, comm)
                used[name] = used.get(name, 0) + n
        self.names = {k: v for k, v in self.names.items() if k in new.procs}
        rows: list[tuple[str, float]] = [('Null Process', percent(idle))]
        if self.missing:
            rows.append(
                ('Missing time', percent(ticks - idle - sum(used.values()) - sum(system.values())))
            )
        if self.each_os:
            rows += [
                (n, percent(v)) for n, v in sorted(system.items(), key=lambda r: (-r[1], r[0]))
            ]
        else:
            rows.append(('OS processes', percent(sum(system.values()))))
        # Ours first, then whatever has been busy lately, so that rows don't
        # jump about with every sample; the DM and init last, as they were.
        self.busy = {n: 0.7 * self.busy.get(n, 0.0) + v for n, v in used.items()}
        pads = sorted((n for n in used if re.fullmatch(r'pad\d{4}', n)), reverse=True)
        ends = [n for n in ('display_manager', 'init') if n in used]
        others = sorted(
            set(used) - {'(dspst)', *pads, *ends},
            key=lambda n: (-round(100 * self.busy[n] / ticks, 1), n.lower()),
        )
        order = [n for n in ('(dspst)', *pads) if n in used]
        rows += [(n, percent(used[n])) for n in [*order, *others[:MOST], *ends]]

        def rate(before: float, now: float) -> int:
            return max(0, round((now - before) / seconds))

        got, sent = rate(old.got, new.got), rate(old.sent, new.sent)
        return [
            {'name': 'Process Name', 'axis': 'CPU Percentage', 'max': 100, 'rows': rows},
            {
                'name': 'IO Type',
                'axis': 'IO per second',
                'rows': [('Network', got + sent), ('Winchester', rate(old.disk, new.disk))],
            },
            {
                'name': 'Network IO Type',
                'axis': 'Network IO per second',
                'rows': [
                    ('Packets In', got),
                    ('Packets Out', sent),
                    ('Within the node', rate(old.local, new.local)),
                ],
            },
        ]


def full_scale(rows) -> int:
    """The right end of a scale that these figures fit on: 100, 200, 500, 1000 ..."""
    most, n = max((v for _, v in rows), default=0), 100
    while n < most:
        n = n * 5 // 2 if str(n)[0] == '2' else n * 2
    return n


def as_text(sections: list[dict], width: int = 40) -> str:
    out = []
    for s in sections:
        cpu = s.get('max') == 100
        top = s.get('max') or full_scale(s['rows'])
        out.append(
            f'{s["name"]:<18}{"":>8}  0{"%" if cpu else ""} {s["axis"]} {top}{"%" if cpu else ""}'
        )
        for name, v in s['rows']:
            bar = '*' * round(width * min(v, top) / top)
            out.append(f'  {name[:16]:<16}{f"{v:.1f}%" if cpu else v:>8}  {bar}'.rstrip())
        out.append('')
    return '\n'.join(out)


@command('DSPST', 'DISPLAY_PROCESS_STATUS', 'show how busy the node is, as bar charts')
def cmd_dspst(ctx: Ctx) -> int:
    usage = 'DSPST [-Rn] [-P] [-LI | -OS] [-M] [-IO] [-A] [-N node] [-LARGE | -SMALL]'
    p = parse(
        ctx,
        {
            '-R': 'num',
            '-P': 'flag',
            '-LI': 'flag',
            '-OS': 'flag',
            '-M': 'flag',
            '-IO': 'flag',
            '-A': 'flag',
            '-N': 'value',
            '-LARGE': 'flag',
            '-SMALL': 'flag',
            '-DATA': 'flag',
        },
        usage,
    )
    if p.rest:
        raise ShellError(f'"{p.rest[0]}" - not an option.  Usage: {usage}')
    every = p.int('R', 4)
    if not 1 <= every <= 3600:
        raise ShellError('-R takes 1 to 3600 seconds')
    everything = p.has('A')
    wanted = {'P', 'LI', 'OS', 'M'}
    processes = everything or any(p.has(w) for w in wanted) or not p.has('IO')
    io = everything or p.has('IO') or not any(p.has(w) for w in wanted)
    size = 'large' if p.has('LARGE') else 'small' if p.has('SMALL') else 'auto'
    try:
        pad = ctx.shell.under_dm and ctx.stdout.isatty()
    except ValueError:
        pad = False
    node, other = local_node(), None
    if p.get('N') is not None:
        from .network import node_named

        node = node_named(p.get('N'))
        if node.id != local_node().id:
            line = f'dspst -data -r{every if pad else 1}' + ''.join(
                f' -{o}' for o in ('LI', 'M', 'A') if p.has(o)
            )
            other = _from_there(ctx, node, line)
    counts = None if other else Statistics(p.has('LI') or everything, p.has('M') or everything)

    def choose(s: list) -> list:
        return (s[:1] if processes else []) + (s[1:] if io else [])

    try:
        wait = 0.5 if pad or p.has('DATA') else 1.0
        while True:
            if other:
                line = other.stdout.readline()
                if not line:
                    ctx.err(f'lost touch with {node.path}, or it needs IdaiOS 0.11 or later')
                    return ERROR
                sections = json.loads(line)
            else:
                time.sleep(wait)
                sections = counts.next()
                wait = every
            if p.has('DATA'):  # the other end chooses what to show
                ctx.stdout.write(json.dumps(sections) + '\n')
                ctx.stdout.flush()
            elif pad:
                title = 'Statistics Display' + (f'  {node.path}' if other else '')
                ctx.shell.dm_note(
                    'stats',
                    json.dumps(
                        {'title': title, 'font': size, 'every': every, 'sections': choose(sections)}
                    ),
                )
            else:
                ctx.stdout.write(as_text(choose(sections)))
                return OK
    except KeyboardInterrupt:
        if pad:
            ctx.stdout.write('\r  \r')  # over the terminal's ^C, so the prompt is on a clean line
        return OK
    except (ValueError, KeyError) as exc:
        raise ShellError(f"can't make sense of the figures ({exc})") from None
    finally:
        if pad:
            ctx.shell.dm_note('stats', '')
        if other:
            other.kill()
            other.wait()


def _from_there(ctx: Ctx, node, line: str) -> subprocess.Popen:
    from ...net import remote
    from .network import NetError, _there

    try:
        _there(node)
        cmd = remote.ssh(
            node.id,
            ['aegis', '--crp', remote.pack({'command': line, 'stay': True})],
            '-T',
            '-o',
            'ControlMaster=no',
        )
    except NetError as exc:
        raise ShellError(str(exc)) from None
    ctx.stdout.flush()
    return subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
        stderr=None if sys.stderr is ctx.stderr else subprocess.DEVNULL,
    )
