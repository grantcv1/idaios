"""What a node says about itself, and the Docker containers on it."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass

from .. import DN_HOME, __version__
from . import connect, peers
from .peers import NetError
from .remote import ask_all


def _run(*argv: str) -> tuple[int, str, str]:
    try:
        r = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            env={**os.environ, 'LC_ALL': 'C'},
        )
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return 127, '', ''
    except (OSError, subprocess.TimeoutExpired):
        return 1, '', ''


def _users() -> list[dict]:
    _, out, _ = _run('who')
    rows = [line.split() for line in out.splitlines()]
    users = [{'user': r[0], 'tty': r[1], 'since': ' '.join(r[2:4])} for r in rows if len(r) >= 4]
    if users:
        return users
    _, out, _ = _run('loginctl', 'list-sessions', '--output=json')  # systems without utmp
    try:
        return [
            {'user': s['user'], 'tty': s['tty'], 'since': ''}
            for s in json.loads(out)
            if s.get('tty')
        ]
    except (ValueError, KeyError, TypeError):
        return []


def containers() -> tuple[str, list[dict]]:
    """``("ok" | "none" | "denied" | "down", running containers)`` on this node."""
    code, out, err = _run(
        'docker', 'ps', '--no-trunc', '--format', '{{.ID}}\t{{.Names}}\t{{.Image}}'
    )
    if code == 127:
        return 'none', []
    if code:
        return ('denied' if 'permission denied' in err.lower() else 'down'), []
    rows = [line.split('\t') for line in out.splitlines()]
    return 'ok', [{'id': r[0], 'name': r[1], 'image': r[2]} for r in rows if len(r) == 3]


def built() -> float | None:
    """When this IdaiOS was made: nothing is compiled, so the time of its last commit."""
    code, out, _ = _run('git', '-C', str(DN_HOME), 'log', '-1', '--format=%ct')
    return float(out) if code == 0 and out.strip().isdigit() else None


def this() -> dict:
    """This node's answer to ``aegis --net-info``."""
    from ..aegis.node import local_node

    me = local_node()
    try:
        with open('/proc/uptime') as f:
            boot = time.time() - float(f.read().split()[0])
    except OSError:
        boot = 0
    docker, running = containers()
    return {
        'id': me.id,
        'host': me.host,
        'model': me.model,
        'version': __version__,
        'built': built(),
        'boot': boot,
        'now': time.time(),
        'users': _users(),
        'docker': docker,
        'containers': running,
        'net': connect.own_network(),
        'kind': connect.own_kind(),
    }


def survey(timeout: float = 8) -> dict:
    """Ask every trusted node: ``{id: info or NetError}``, this node first."""
    me = this()
    return {me['id']: me} | ask_all(sorted(peers.load()['nodes']), ['--net-info'], timeout)


@dataclass(frozen=True)
class Container:
    name: str  # docker_5dc4
    id: str  # Docker's full ID
    label: str  # the name Docker or its owner gave it
    image: str
    node: str  # the ID of the node it runs on

    @property
    def path(self) -> str:
        return f'//{self.name}'


def containers_in(found: dict) -> list[Container]:
    """Every container of a survey, named by as much of its ID as tells them apart."""
    rows = [
        (c, nid)
        for nid, info in found.items()
        if isinstance(info, dict)
        for c in info['containers']
    ]
    ids = [c['id'] for c, _ in rows]
    out = []
    for c, nid in rows:
        n = 4
        while n < len(c['id']) and sum(i.startswith(c['id'][:n]) for i in ids) > 1:
            n += 1
        out.append(Container(f'docker_{c["id"][:n]}', c['id'], c['name'], c['image'], nid))
    return out


def find_container(name: str) -> Container:
    """``docker_5dc4``: by the start of its ID, or by its Docker name."""
    want = name.lstrip('/')[len('docker_') :]
    found = survey()
    every = containers_in(found)
    hits = [c for c in every if c.label == want] or [
        c for c in every if want and c.id.startswith(want.lower())
    ]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise NetError(f'"{name}" fits {len(hits)} containers: ' + ', '.join(c.path for c in hits))
    silent = [f'//node_{n}' for n, i in found.items() if isinstance(i, NetError)]
    raise NetError(
        f'"{name}" - no running container by that name'
        + (f' ({", ".join(silent)} did not answer)' if silent else '')
    )
