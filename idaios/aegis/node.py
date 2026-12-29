"""Node identity and the node catalogue.

Every IdaiOS machine is a Domain node with a hex node ID.  The network path of
a node is ``//node_<id>`` with the ID in lower case (``//node_7ffa``).  Linux
host names cannot hold an underscore, so the matching host name is
``node-7ffa``.

Where the ID comes from, first match wins:

1. ``$IDAIOS_NODE_ID``
2. ``id = 7ffa`` in ``/etc/idaios/node.conf`` (written by the installer)
3. a host name of the form ``node-7ffa``
4. otherwise a stable ID made from ``/etc/machine-id``

The catalogue of other nodes is what ``CTNODE`` has introduced (see
:mod:`idaios.net.peers`), and any in ``/etc/idaios/nodes``: one node per line,
``<hex id>  <host name>  [model words...]``, ``#`` starts a comment.
"""

from __future__ import annotations

import hashlib
import os
import re
import socket
from dataclasses import dataclass
from pathlib import Path

from .. import wsl

CONF_DIR = Path(os.environ.get('IDAIOS_ETC') or '/etc/idaios')

_HEX = re.compile(r'^[0-9a-fA-F]{1,8}$')


@dataclass(frozen=True)
class Node:
    id: str  # lower-case hex, no leading zeros beyond one digit
    host: str  # Linux host name
    model: str = ''

    @property
    def name(self) -> str:
        return f'node_{self.id}'

    @property
    def path(self) -> str:
        return f'//node_{self.id}'


def normalise_id(text: str) -> str | None:
    t = text.strip().lower().removeprefix('0.')  # 0. is the local network
    if t.startswith('node_') or t.startswith('node-'):
        t = t[5:]
    if not _HEX.match(t):
        return None
    t = t.lstrip('0') or '0'
    return t


def _read_conf() -> dict[str, str]:
    conf: dict[str, str] = {}
    try:
        text = (CONF_DIR / 'node.conf').read_text()
    except OSError:
        return conf
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if '=' in line:
            k, v = line.split('=', 1)
            conf[k.strip().lower()] = v.strip()
    return conf


def _machine() -> str:
    """What the hardware calls itself, on boards that say (Pi, Jetson)."""
    try:
        return Path('/proc/device-tree/model').read_text(errors='replace').strip('\0 \n')
    except OSError:
        return 'Windows PC' if wsl.here() else ''


def local_node() -> Node:
    host = socket.gethostname().split('.')[0]
    env = os.environ.get('IDAIOS_NODE_ID')
    if env and normalise_id(env):
        return Node(normalise_id(env), host, _machine())  # type: ignore[arg-type]
    conf = _read_conf()
    if conf.get('id') and normalise_id(conf['id']):
        return Node(normalise_id(conf['id']), host, conf.get('model') or _machine())  # type: ignore[arg-type]
    m = re.match(r'^node-([0-9a-fA-F]{1,8})$', host)
    if m:
        return Node(normalise_id(m.group(1)), host)  # type: ignore[arg-type]
    try:
        seed = Path('/etc/machine-id').read_text().strip()
    except OSError:
        seed = host
    return Node(hashlib.sha1(seed.encode()).hexdigest()[:4].lstrip('0') or '0', host)


def catalogue() -> list[Node]:
    """All known nodes, the local node first."""
    me = local_node()
    nodes = [me]
    try:
        text = (CONF_DIR / 'nodes').read_text()
    except OSError:
        text = ''
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        nid = normalise_id(parts[0])
        if not nid or nid == me.id:
            continue
        host = parts[1] if len(parts) > 1 else f'node-{nid}'
        nodes.append(Node(nid, host, ' '.join(parts[2:])))
    from ..net import peers

    listed = {n.id for n in nodes}
    nodes += [
        Node(nid, r['host'], r['model'])
        for nid, r in peers.load()['nodes'].items()
        if nid not in listed
    ]
    return [me, *sorted(nodes[1:], key=lambda n: int(n.id, 16))]


def find_node(name: str) -> Node | None:
    """Look up ``node_7ffa``, ``7ffa`` or a host name in the catalogue."""
    nid = normalise_id(name)
    for node in catalogue():
        if nid is not None and node.id == nid:
            return node
        if node.host.lower() == name.lower():
            return node
    return None
