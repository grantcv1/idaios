"""Nodes introducing each other.

``CTNODE`` on one node logs in to the new one with the owner's password, once.
The two exchange records (see :mod:`.peers`), and each passes the newcomer on
to the nodes it already knew, so that every node can reach every other.  The
new node's host key is shown as a short code first, to compare with the one on
its own screen, because the password is about to go to whoever holds that key.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile

from . import away, connect, peers, wire
from .peers import NetError
from .remote import answer, ask_all, pack


def letter() -> str:
    """What this node tells another: itself, everyone it trusts, and where accounts
    live.  ``home`` is empty for nodes of version 0.14.2 or before, which would
    make a link of it that is not in the form used now."""
    me, data = peers.this_node(), peers.load()
    return pack(
        {
            'from': me['id'],
            'nodes': [me, *data['nodes'].values()],
            'gone': data['gone'],
            'home': None,
            'homes': data['homes'],
            'places': connect.addresses(),
        }
    )


def find(node_id: str, at: str | None = None) -> tuple[str, int, str]:
    """Where a new node is, and its host key: ``(address, port, key)``."""
    if at:
        host, _, port = at.partition(':') if at.count(':') == 1 else (at, '', '')
        places = [(host, int(port) if port.isdigit() else 22)]
    else:
        places = [(wire.address(node_id), 22)] if wire.answers(node_id) else []
        places += [tuple(a) for a in connect.browse().get(node_id, {}).get('addresses', [])]
        places.append((peers.alias(node_id), 22))
    for address, port in places:
        try:
            r = subprocess.run(
                ['ssh-keyscan', '-T', '4', '-t', 'ed25519', '-p', str(port), '--', address],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] == 'ssh-ed25519':
                return address, port, ' '.join(parts[1:3])
    if at:
        raise NetError(f'no ssh server answers at {at}')
    raise NetError(
        f'//node_{node_id} is not to be seen on this network.  Is it on, with IdaiOS 0.5 installed?  '
        f'If it is, give its address: CTNODE node_{node_id} -AT 192.168.1.20'
    )


def join(node_id: str, address: str, port: int, hostkey: str, user: str) -> tuple[dict, list[str]]:
    """Introduce this node and that one.  ssh asks for the password itself.
    Returns the new node's record and the IDs of nodes that could not be told."""
    me = peers.this_node()
    peers.first_home(me['id'], me['user'], os.path.expanduser('~'))
    before = list(peers.load()['nodes'])
    with tempfile.NamedTemporaryFile('w', prefix='idaios-', suffix='.hosts') as hosts:
        hosts.write(f'{peers.alias(node_id)} {hostkey}\n')
        hosts.flush()
        try:
            r = subprocess.run(
                [
                    'ssh',
                    '-F',
                    'none',
                    '-T',
                    '-e',
                    'none',
                    '-p',
                    str(port),
                    '-l',
                    user,
                    '-o',
                    f'HostKeyAlias={peers.alias(node_id)}',
                    '-o',
                    f'UserKnownHostsFile={hosts.name}',
                    '-o',
                    'StrictHostKeyChecking=yes',
                    '-o',
                    'HostKeyAlgorithms=ssh-ed25519',
                    '-i',
                    str(peers.ssh_dir() / 'id_ed25519'),
                    '-o',
                    'LogLevel=ERROR',
                    '-o',
                    'ConnectTimeout=10',
                    '--',
                    address,
                    shlex.join(['aegis', '--net-join', letter()]),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise NetError(f'cannot run ssh: {exc.strerror}') from None
    if r.returncode == 255:
        raise NetError(
            f"could not log in to //node_{node_id} as {user}.  If it doesn't take passwords, "
            f'type CTNODE node_{me["id"]} on that node instead; it works from either end'
        )
    reply = answer(node_id, r.returncode, r.stdout)
    new = next(
        (c for c in map(peers.clean, reply['nodes']) if c and c['id'] == reply['from']), None
    )
    if new is None or new['id'] != node_id:
        raise NetError(f'that machine is //node_{reply["from"]}, not //node_{node_id}')
    if new['hostkey'] != hostkey:
        raise NetError('that machine gave a different host key from the one it answered with')
    peers.merge(reply['nodes'], reply['gone'], me['id'], reply.get('homes'))
    connect.remember(node_id, address, port)
    connect.heard(reply.get('places'))
    return new, sorted(
        set(tell([n for n in before if n != node_id])) | set(reply.get('untold', []))
    )


def tell(node_ids: list[str]) -> list[str]:
    """Pass on everything this node knows, and take in what they know.
    Returns the IDs that did not answer.  The DM tells those when they are back."""
    me = peers.this_node()['id']
    untold = []
    for nid, reply in ask_all(node_ids, ['--net-join', letter(), '--quiet']).items():
        if isinstance(reply, NetError):
            untold.append(nid)
            if 'does not answer' in str(reply):
                away.went(nid)
        else:
            peers.merge(reply['nodes'], reply['gone'], me, reply.get('homes'))
            connect.heard(reply.get('places'))
            away.told_all(nid)
    return untold


def pass_on() -> list[str]:
    """Tell every node, but don't wait for those that are known to be off."""
    nodes = list(peers.load()['nodes'])
    off = [n for n in nodes if away.is_off(n) and not away.may_be_back(n)]
    return sorted(off + tell([n for n in nodes if n not in off]))


def joined(data: dict, quiet: bool) -> dict:
    """The other side of :func:`join` and :func:`tell`, run by ``aegis --net-join``.
    ``quiet`` means don't pass the news on again."""
    me = peers.this_node()
    before = [n for n in peers.load()['nodes'] if n != data['from']]
    peers.merge(data['nodes'], data['gone'], me['id'], data.get('homes'))
    if not any(r.get('id') == data['from'] and r.get('user') == me['user'] for r in data['nodes']):
        # an account of another name
        peers.first_home(me['id'], me['user'], os.path.expanduser('~'))
    came_from = os.environ.get('SSH_CONNECTION', '').split()
    connect.heard(
        {k: v for k, v in dict(data.get('places') or {}).items() if k != me['id']}
        | ({data['from']: [came_from[0], 22]} if came_from else {})
    )
    untold = [] if quiet else tell(before)
    now = peers.load()
    if data['from'] in now['nodes']:
        away.came(data['from'])
        away.told_all(data['from'])
    return {
        'from': me['id'],
        'nodes': [me, *now['nodes'].values()],
        'gone': now['gone'],
        'homes': now['homes'],
        'untold': untold,
        'places': connect.addresses(),
    }


def part(node_id: str) -> list[str]:
    """UCTNODE: take a node out, here and on every other node.  The node itself,
    if it answers, forgets the network.  Returns the IDs that did not answer."""
    from . import mount

    others = [n for n in peers.load()['nodes'] if n != node_id]
    if node_id in peers.load()['nodes']:
        ask_all([node_id], ['--net-leave'], 6)
    mount.unmount(node_id)
    peers.drop(node_id)
    try:
        os.unlink(peers.ssh_dir() / 'addresses.json')
    except OSError:
        pass
    return tell(others)
