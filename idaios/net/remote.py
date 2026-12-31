"""Running things on another node over ssh."""

from __future__ import annotations

import base64
import json
import shlex
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import away, peers, wire
from .peers import NetError


def pack(data: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode()


def unpack(text: str):
    return json.loads(base64.urlsafe_b64decode(text))


def ssh(node_id: str, argv: list[str], *options: str, login: str = '') -> list[str]:
    """The command that runs ``argv`` on a node.  ``login`` is another user there,
    who gives a password; otherwise it is a matter of keys, and never asks."""
    if node_id not in peers.load()['nodes']:
        raise NetError(
            f"//node_{node_id} doesn't know this node yet: CTNODE node_{node_id} introduces them"
        )
    wire.settle_commands(node_id)
    who = (
        ['-l', login, '-o', 'PubkeyAuthentication=no', '-o', 'ControlPath=none']
        if login
        else ['-o', 'BatchMode=yes']
    )
    return [
        'ssh',
        '-F',
        peers.config(),
        '-e',
        'none',
        *who,
        *options,
        peers.alias(node_id),
        shlex.join(argv),
    ]


def through(node_id: str, host: str, port: int) -> list[str]:
    """The command whose input and output are a connection from that node to ``host:port``."""
    argv = ssh(node_id, [], '-W', f'{host}:{port}')
    return argv[:-1]  # -W takes no command


def ask(node_id: str, argv: list[str], timeout: float = 10, data: str = '', since: str = '0.5'):
    """Run one of IdaiOS's own ``aegis --net-...`` calls there, with ``data`` for it
    to read; returns its answer.  ``since`` is the version that first had the call."""
    try:
        r = subprocess.run(
            ssh(node_id, ['aegis', *argv]),
            input=data,
            capture_output=True,
            text=True,
            timeout=timeout,
            start_new_session=True,
        )
    except subprocess.TimeoutExpired:
        raise NetError(f'//node_{node_id} does not answer') from None
    except OSError as exc:
        raise NetError(f'cannot run ssh: {exc.strerror}') from None
    said = answer(node_id, r.returncode, r.stdout, r.stderr, since)
    away.came(node_id)
    return said


def answer(node_id: str, code: int, out: str, err: str = '', since: str = '0.5'):
    # Whatever a log-in script prints comes first; the answer is the last line.
    lines = out.strip().splitlines()
    if code == 0 and lines:
        try:
            return json.loads(lines[-1])
        except ValueError:
            pass  # no answer of ours: work out why below
    if code == 127 or 'unrecognized arguments' in err or (code == 0 and not lines):
        raise NetError(f'//node_{node_id} needs IdaiOS {since} or later')
    why = err.strip().splitlines()[-1] if err.strip() else ''
    if code == 255:
        refused = 'denied' in why or 'verification failed' in why
        raise NetError(f'//node_{node_id} does not answer' + (f' ({why})' if refused else ''))
    raise NetError(f'//node_{node_id}: {why or f"status {code}"}')


def ask_all(node_ids: list[str], argv: list[str], timeout: float = 10, **more: str) -> dict:
    """Ask several nodes at once: ``{id: answer or NetError}``.  ``more``: see :func:`ask`."""

    def one(nid: str):
        try:
            return ask(nid, argv, timeout, **more)
        except NetError as exc:
            return exc

    if not node_ids:
        return {}
    with ThreadPoolExecutor(len(node_ids)) as pool:
        return dict(zip(node_ids, pool.map(one, node_ids)))
