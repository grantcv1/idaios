"""The printers, and what waits for them.

CUPS does the printing.  It finds printers on the local network by itself and
needs no setting up for them (``lpstat -e`` lists what it sees), so a node that
has moved sees the printers of the place it is in.  A printer that only another
node can see, on its USB port for instance, is reached by asking that node over
ssh (``aegis --net-print``), which does there what :func:`do` does here.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from ..aegis.node import local_node
from ..net import connect, peers, remote
from ..net.peers import NetError
from . import PrintError

LARGEST = 100_000_000


class Unclear(PrintError):
    """Several printers would do."""


def _run(*argv: str, data: bytes | None = None, timeout: float = 20) -> tuple[int, str, str]:
    try:
        r = subprocess.run(
            argv,
            input=data if data is not None else b'',
            capture_output=True,
            timeout=timeout,
            env={**os.environ, 'LC_ALL': 'C'},
        )
    except FileNotFoundError:
        raise PrintError(
            f"//node_{local_node().id} can't print yet: run install/install.sh again there"
        ) from None
    except subprocess.TimeoutExpired:
        raise PrintError('the printing system does not answer') from None
    except OSError as exc:
        raise PrintError(f'cannot run {argv[0]}: {exc.strerror}') from None
    return r.returncode, r.stdout.decode(errors='replace'), r.stderr.decode(errors='replace')


def _why(err: str) -> str:
    """What CUPS complained about, without the name of its program."""
    last = err.strip().splitlines()[-1] if err.strip() else 'the printing system refused'
    return re.sub(r'^\w+: *(Error - )?', '', last).rstrip('.')


# ------------------------------------------------------------------ on this node
def _printers() -> dict:
    _, out, _ = _run('lpstat', '-e')
    names = list(dict.fromkeys(line.strip() for line in out.splitlines() if line.strip()))
    if not names and 'not running' in _run('lpstat', '-r')[1]:
        raise PrintError('the printing system is not running: sudo systemctl start cups')
    _, out, _ = _run('lpstat', '-d')
    default = out.partition('destination: ')[2].strip()
    return {'printers': names, 'default': default if default in names else ''}


def _print(ask: dict) -> dict:
    argv = ['lp', '-d', ask['printer'], '-t', ask['title'], '-n', str(int(ask.get('copies') or 1))]
    if ask.get('media'):
        argv += ['-o', f'media={ask["media"]}']
    if ask.get('sides'):
        two = 'two-sided-short-edge' if ask.get('landscape') else 'two-sided-long-edge'
        argv += ['-o', 'sides=' + (two if ask['sides'] == 2 else 'one-sided')]
    if ask.get('banner') is not None:
        argv += ['-o', 'job-sheets=' + ('standard' if ask['banner'] else 'none')]
    if ask.get('picture'):
        argv += ['-o', 'print-scaling=fit']
        if ask.get('landscape'):
            argv += ['-o', 'orientation-requested=4']
    # CUPS may first have to ask the printer what it can do.
    data = base64.b64decode(ask['data'])
    code, out, err = _run(*argv, '-', data=data, timeout=90)
    if code and 'No such file' in err:
        # What lp says when looking up a printer it hasn't used before took too
        # long, on a network with no working DNS.  By now CUPS knows it.
        code, out, err = _run(*argv, '-', data=data, timeout=90)
    m = re.search(r'request id is \S+-(\d+)', out)
    if code or not m:
        raise PrintError(_why(err))
    return {'job': int(m[1])}


def _jobs() -> dict:
    """What is printing or waiting, in order, and what each printer says about itself."""
    _, out, _ = _run('lpstat', '-o')
    found = {}
    for line in out.splitlines():
        m = re.match(r'(\S+)-(\d+)\s+(\S+)\s+(\d+)\s+(.+)', line)
        if m:
            try:
                when = time.mktime(time.strptime(m[5].strip(), '%a %b %d %H:%M:%S %Y'))
            except ValueError:
                when = 0
            found[int(m[2])] = {
                'job': int(m[2]),
                'printer': m[1],
                'user': m[3],
                'when': when,
                'title': '',
                'now': False,
            }
    if not found:
        return {'jobs': [], 'says': {}}
    _, out, _ = _run('lpq', '-a')  # has the titles, which lpstat leaves out
    order = []
    for line in out.splitlines():
        m = re.match(r'(\S+)\s+\S+\s+(\d+)\s+(.*?)\s+\d+ bytes$', line)
        if m and int(m[2]) in found:
            found[int(m[2])].update(title=m[3], now=m[1] == 'active')
            order.append(int(m[2]))
    jobs = [found[n] for n in dict.fromkeys(order + sorted(found))]
    says = {}
    for name in {j['printer'] for j in jobs}:
        rows = _run('lpstat', '-p', name)[1].splitlines()
        text = ' '.join(r.strip() for r in rows[1:]).strip().rstrip('.')
        if rows and ' disabled since ' in rows[0]:
            text = text or 'stopped'
        if text and text != 'Printing' and 'cfFilterChain' not in text:  # its own bookkeeping
            says[name] = text
    return {'jobs': jobs, 'says': says}


def _cancel(job: int) -> dict:
    if job not in {j['job'] for j in _jobs()['jobs']}:
        raise PrintError(f'there is no job {job} waiting on //node_{local_node().id}')
    code, _, err = _run('cancel', str(job))
    if code:
        raise PrintError(f'job {job}: {_why(err)}')
    return {}


def do(ask: dict) -> dict:
    what = ask.get('do')
    if what == 'printers':
        return _printers()
    if what == 'print':
        return _print(ask)
    if what == 'jobs':
        return _jobs()
    if what == 'cancel':
        return _cancel(int(ask['job']))
    raise PrintError('this node needs a later version of IdaiOS for that')


# ------------------------------------------------------------------ on any node
def _newer(exc: NetError) -> NetError:
    # the message of ssh's far end when it has no such option
    return NetError(str(exc).replace('IdaiOS 0.5', 'IdaiOS 0.21'))


def at(node_id: str, ask: dict) -> dict:
    """Have a node do it."""
    if node_id == local_node().id:
        return do(ask)
    try:
        if not connect.alive(node_id):  # much sooner than ssh would say so
            raise NetError(f'//node_{node_id} does not answer')
        return remote.ask(
            node_id,
            ['--net-print'],
            timeout=120 if ask['do'] == 'print' else 20,
            data=json.dumps(ask),
        )
    except NetError as exc:
        raise PrintError(str(_newer(exc))) from None


def everywhere(what: str, others_only: bool = False) -> dict[str, dict | Exception]:
    """The answer of every node, this one first."""
    me = local_node().id
    ids = ([] if others_only else [me]) + sorted(peers.load()['nodes'])

    def one(nid: str):
        try:
            return at(nid, {'do': what})
        except PrintError as exc:
            return exc

    if not ids:
        return {}
    with ThreadPoolExecutor(len(ids)) as pool:
        return dict(zip(ids, pool.map(one, ids)))


def _fits(name: str, printers: list[str]) -> list[str]:
    """The printers that a name means: its own, else those it is a part of."""
    want = name.lower().replace(' ', '_')
    return (
        [p for p in printers if p.lower() == want]
        or [p for p in printers if p.lower().startswith(want)]
        or [p for p in printers if want in p.lower()]
    )


def find(name: str = '', node_id: str = '') -> tuple[str, str]:
    """The node and the printer to use.  This node's own view comes first; only
    if it sees no such printer are the others asked."""

    def pick(nid: str, seen: dict) -> str:
        printers = seen['printers']
        fits = printers
        if name:
            fits = _fits(name, printers)
        elif seen['default']:
            fits = [seen['default']]
        if len(fits) > 1:
            raise Unclear(
                (f'"{name}" could be ' if name else 'say which printer, with -PR: ')
                + ' or '.join(fits)
            )
        return fits[0] if fits else ''

    here = node_id or local_node().id
    trouble = ''
    try:
        got = pick(here, at(here, {'do': 'printers'}))
        if got:
            return here, got
    except PrintError as exc:
        if node_id or isinstance(exc, Unclear):
            raise
        trouble = str(exc)
    if not node_id:
        found = [
            (nid, p)
            for nid, seen in everywhere('printers', others_only=True).items()
            if isinstance(seen, dict) and (p := pick(nid, seen))
        ]
        if len({p for _, p in found}) > 1:
            raise Unclear(
                'say which printer, with -PR: '
                + ' or '.join(f'{p} on //node_{n}' for n, p in found)
            )
        if found:
            return found[0]
    if trouble:
        raise PrintError(trouble)
    where = f'//node_{here} sees' if node_id else 'this node and the others see'
    raise PrintError(
        f'{where} no printer'
        + (
            f' called "{name}".  PRF -LIST_PRINTERS shows what there is'
            if name
            else '.  Is it on, and on the same network?'
        )
    )
