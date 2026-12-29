"""Who is on which network, for NETMAP to show.

A map is plain data, so that it can go to the DM as a note::

    {"networks": [{"name": "192.168.1.0/24", "nodes": [NODE, ...]}, ...],
     "silent": [ID, ...],     # did not answer, and it isn't known where they are
     "new": [ID, ...]}        # to be seen on this network, but not catalogued

NODE is ``{"id", "state": "here" | "up" | "silent", "containers": [[name, label], ...]}``.
"""

from __future__ import annotations

import ipaddress
from concurrent.futures import ThreadPoolExecutor

from . import connect, info, peers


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

    def _place(self, nid: str, name: str, mine: str, address: str) -> tuple[bool, str]:
        """Two networks can have the same numbers (a home and an office, say),
        so the name alone won't do: a node is on this node's network if that
        is where it was reached."""
        here = _inside(address, mine) if mine else False
        if here is None:  # by IPv6, or not known how
            here = name == mine
        return (True, mine) if here else (False, name)

    def make(self, found: dict, seen: dict, addresses: dict) -> dict:
        me = next(iter(found))  # a survey starts with this node
        mine = found[me].get('net', '')
        boxes: dict[str, list] = {}
        for c in info.containers_in(found):
            boxes.setdefault(c.node, []).append([c.name, c.label])
        lines: dict[tuple[bool, str], list] = {(True, mine): []}
        silent = []
        for nid in sorted(found, key=lambda n: int(n, 16)):
            up = isinstance(found[nid], dict)
            if nid == me:
                self.places[nid] = (True, mine)
            elif up:
                self.places[nid] = self._place(
                    nid, str(found[nid].get('net', '')), mine, addresses.get(nid, [''])[0]
                )
            if nid not in self.places:
                silent.append(nid)
                continue
            lines.setdefault(self.places[nid], []).append(
                {
                    'id': nid,
                    'state': 'here' if nid == me else 'up' if up else 'silent',
                    'containers': boxes.get(nid, []),
                }
            )
        known = set(found) | set(peers.load()['nodes'])
        return {
            'networks': [
                {'name': name, 'nodes': nodes} for (_, name), nodes in lines.items() if nodes
            ],
            'silent': silent,
            'new': sorted(set(seen) - known, key=lambda n: int(n, 16)),
        }

    def look(self) -> dict:
        """Ask every node, and look round for ones not catalogued yet."""
        with ThreadPoolExecutor(1) as pool:
            looking = pool.submit(connect.browse)
            found = info.survey()
            seen = looking.result()
        return self.make(found, seen, connect.addresses())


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
    if m['new']:
        out += ['Not in the catalogue (CTNODE adds them)', *(f'  //node_{n}' for n in m['new']), '']
    return '\n'.join(out)
