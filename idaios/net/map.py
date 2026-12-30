"""Who is on which network, for NETMAP to show.

A map is plain data, so that it can go to the DM as a note::

    {"networks": [{"name": "192.168.1.0/24", "nodes": [NODE, ...]}, ...],
     "silent": [ID, ...],     # did not answer, and it isn't known where they are
     "mute": [[ID, why], ...],  # there, but it couldn't be asked about itself
     "new": [ID, ...]}        # to be seen on this network, but not catalogued

The cable (see :mod:`.wire`) is a network of its own, and comes first.  A node
that is on it and on this node's other network is shown on both, with its
containers on the cable.

NODE is ``{"id", "state": "here" | "up" | "silent", "containers": [[name, label], ...]}``.
"""

from __future__ import annotations

import ipaddress
from concurrent.futures import ThreadPoolExecutor

from . import connect, doors, info, peers, remote, wire

PATIENT = 25  # seconds for a node that is there, but slow
LATE = 'gave no answer in time'
INSIDE = 'Inside Windows only'
CABLE = f'Cable, {wire.NETWORK}'


def ways(ids: list[str]) -> dict[str, str]:
    """How the nodes that are there are reached: by "wire", or for one that
    called this node (see :mod:`.doors`) also "other"."""
    if not ids:
        return {}
    with ThreadPoolExecutor(len(ids)) as pool:
        by = pool.map(lambda n: doors.is_open(n) or ('wire' if wire.answers(n) else ''), ids)
        return {nid: way for nid, way in zip(ids, by) if way}


def _why(nid: str, exc: peers.NetError) -> str:
    text = str(exc).removeprefix(f'//node_{nid}').lstrip(': ')
    return LATE if text == 'does not answer' else text


def _inside(address: str, net: str) -> bool | None:
    """Is the address in that network?  None if that can't be told."""
    try:
        a, n = ipaddress.ip_address(address), ipaddress.ip_network(net)
    except ValueError:
        return None
    return a in n if a.version == n.version else None


class Mapper:
    """Makes one map after another.  It remembers where nodes were, so that one
    that stops answering is shown missing from its place."""

    def __init__(self) -> None:
        self.places: dict[str, tuple[bool, str]] = {}  # node: (with this node?, the network's name)
        self.kinds: dict[str, str] = {}  # node: what that network is to it

    def _place(self, nid: str, name: str, mine: str, address: str) -> tuple[bool, str]:
        """Two networks can have the same numbers (a home and an office, say),
        so the name alone won't do: a node is on this node's network if that
        is where it was reached."""
        here = _inside(address, mine) if mine else False
        if here is None:  # by IPv6, or not known how
            here = name == mine
        return (True, mine) if here else (False, name)

    def _title(self, name: str, nodes: list[dict]) -> str:
        """The network's numbers, with a word for people."""
        kinds = {self.kinds.get(n['id'], '') for n in nodes} - {''}
        if not name or not kinds:
            return name
        if 'windows' in kinds:
            return f'{INSIDE}, {name}'
        return f'{"Wi-Fi" if kinds == {"wifi"} else "Local network"}, {name}'

    def make(self, found: dict, seen: dict, addresses: dict, reached: dict | None = None) -> dict:
        """The map, from a survey, what mDNS sees, where nodes were found, and
        :func:`ways`."""
        reached = reached or {}
        me = next(iter(found))  # a survey starts with this node
        mine = found[me].get('net', '')
        boxes: dict[str, list] = {}
        for c in info.containers_in(found):
            boxes.setdefault(c.node, []).append([c.name, c.label])
        cabled = {n for n, way in reached.items() if way == 'wire'}
        if cabled or wire.ports():
            cabled.add(me)
        cable: list[dict] = []
        lines: dict[tuple[bool, str], list] = {(True, mine): []}
        silent, mute = [], []
        for nid in sorted(found, key=lambda n: int(n, 16)):
            said = isinstance(found[nid], dict)
            up = said or nid in reached
            if said:
                self.kinds[nid] = str(found[nid].get('kind', ''))
            if not said and up:
                mute.append([nid, _why(nid, found[nid])])
            node = {
                'id': nid,
                'state': 'here' if nid == me else 'up' if up else 'silent',
                'containers': boxes.get(nid, []),
            }
            if nid in cabled:
                cable.append(node)
                net = str(found[nid].get('net', '')) if said else ''
                # Another PC's network inside Windows is nobody else's business.
                inside = nid != me and self.kinds.get(nid) == 'windows'
                if inside or net in ('', wire.NETWORK):
                    self.places.pop(nid, None)  # on the cable is all that is known now
                    continue
                node = node | {'containers': []}
            if nid == me:
                self.places[nid] = (True, mine)
            elif nid in cabled:
                self.places[nid] = (net == mine, net)
            elif reached.get(nid) == 'other':
                self.places[nid] = (True, mine)
            elif said:
                self.places[nid] = self._place(
                    nid, str(found[nid].get('net', '')), mine, addresses.get(nid, [''])[0]
                )
            if nid not in self.places:
                silent.append(nid)
                continue
            lines.setdefault(self.places[nid], []).append(node)
        known = set(found) | set(peers.load()['nodes'])
        return {
            'networks': ([{'name': CABLE, 'nodes': cable}] if cable else [])
            + [
                {'name': self._title(name, nodes), 'nodes': nodes}
                for (_, name), nodes in lines.items()
                if nodes
            ],
            'silent': silent,
            'mute': mute,
            'new': sorted(set(seen) - known, key=lambda n: int(n, 16)),
        }

    def look(self) -> dict:
        """Ask every node, and look round for ones not catalogued yet."""
        with ThreadPoolExecutor(1) as pool:
            looking = pool.submit(connect.browse)
            found = info.survey()
            seen = looking.result()
        reached = ways(list(found)[1:])
        # The first log-in can take a small machine longer than a survey waits, and
        # one cut short has to begin again next time.  These are there: be patient.
        slow = [
            n for n in reached if isinstance(found[n], peers.NetError) and _why(n, found[n]) == LATE
        ]
        found |= remote.ask_all(slow, ['--net-info'], PATIENT)
        return self.make(found, seen, connect.addresses(), reached)


MUTE = "There, but can't be asked about containers"


def network_name(name: str) -> str:
    return name or 'network not known'


def as_text(m: dict) -> str:
    out = []
    for net in m['networks']:
        out.append(network_name(net['name']))
        for n in net['nodes']:
            note = {'here': '  (this node)', 'silent': '  (does not answer)'}.get(n['state'], '')
            out.append(f'  //node_{n["id"]}{note}')
            out += [f'    //{name}  {label}' for name, label in n['containers']]
        out.append('')
    if m['silent']:
        out += ['Not answering', *(f'  //node_{n}' for n in m['silent']), '']
    if m.get('mute'):
        out += [MUTE, *(f'  //node_{n}  {why}' for n, why in m['mute']), '']
    if m['new']:
        out += ['Not in the catalogue (CTNODE adds them)', *(f'  //node_{n}' for n in m['new']), '']
    return '\n'.join(out)
