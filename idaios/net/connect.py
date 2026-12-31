"""Finding a node on the wire, and connecting ssh to it.

ssh runs this as its ``ProxyCommand``: it works out where the node is right
now, connects, hands the open connection to ssh and ends.  A node is looked for

1. behind its door, if it keeps one here (see :mod:`.doors`),
2. on the cable (see :mod:`.wire`),
3. where it answered a few minutes ago,
4. by mDNS, where every node says ``_idaios._tcp`` with its ID,
5. by host name: ``node-7ffa`` (in ``/etc/hosts``, say), then its own name,
6. where it last answered, however long ago.

Finding the wrong machine does no harm: ssh checks the host key.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .. import wsl
from . import doors, peers, wire

SERVICE = '_idaios._tcp'
FRESH = 600
SILENT = 30  # seconds before a node that was not found is looked for everywhere again


def _split(line: str) -> list[str]:
    """avahi-browse -p: fields between semicolons, odd characters as \\DDD."""
    return [re.sub(r'\\(\d{3})', lambda m: chr(int(m.group(1))), f) for f in line.split(';', 9)]


def parse_browse(text: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for line in text.splitlines():
        f = _split(line)
        if len(f) < 10 or f[0] != '=':
            continue
        m = re.search(r'"id=([0-9a-f]{1,8})"', f[9])
        if not m or f[7].lower().startswith(('fe80:', '127.', '::1')):
            continue
        rec = found.setdefault(m.group(1), {'host': f[6], 'addresses': []})
        a = [f[7], int(f[8])]
        if a not in rec['addresses']:
            rec['addresses'].append(a)
    for rec in found.values():
        rec['addresses'].sort(key=lambda a: ':' in a[0])  # IPv4 first
    return found


def browse() -> dict[str, dict]:
    """Every IdaiOS node that mDNS can see: ``{id: {host, addresses}}``."""
    try:
        out = subprocess.run(
            ['avahi-browse', '-rpt', SERVICE],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or b''
        out = out.decode(errors='replace') if isinstance(out, bytes) else out
    except OSError:
        return {}
    return parse_browse(out)


def _addresses_file():
    return peers.ssh_dir() / 'addresses.json'


def _remembered() -> dict:
    try:
        return json.loads(_addresses_file().read_text())
    except (OSError, ValueError):
        return {}


def remember(node_id: str, address: str, port: int) -> None:
    if wire.inside(address):
        return  # it can be worked out, and the other one is needed without the cable
    known = _remembered()
    known[node_id] = [address, port, time.time()]
    try:
        peers._write(_addresses_file(), json.dumps(known))
    except OSError:
        pass  # only a shortcut for next time


def _look_up(names: list[str], wait: float = 2) -> list[str]:
    """Addresses of host names, giving up on slow answers: away from the
    internet, each name could otherwise take ten seconds to fail."""
    found: dict[str, list[str]] = {}

    def one(name: str) -> None:
        try:
            found[name] = [a[4][0] for a in socket.getaddrinfo(name, 22, type=socket.SOCK_STREAM)]
        except OSError:
            pass  # no such name on this network

    threads = [threading.Thread(target=one, args=(n,), daemon=True) for n in names]
    for t in threads:
        t.start()
    end = time.monotonic() + wait
    for t in threads:
        t.join(max(0, end - time.monotonic()))
    return [a for n in names for a in found.get(n, []) if not a.startswith('127.')]


def addresses() -> dict:
    """Where this node last found the others, to pass on."""
    return {nid: a[:2] for nid, a in _remembered().items()}


def heard(places: object) -> None:
    """Another node's word on where nodes are, for those not found from here yet.
    Kept as old news, so that anything seen directly comes first."""
    known = _remembered()
    for nid, a in (places if isinstance(places, dict) else {}).items():
        if (
            nid not in known
            and isinstance(a, list)
            and len(a) == 2
            and isinstance(a[0], str)
            and isinstance(a[1], int)
            and not wire.inside(a[0])
            and not a[0].startswith(('127.', '::1'))  # it came through a door
        ):
            known[nid] = [*a, 0]
    try:
        peers._write(_addresses_file(), json.dumps(known))
    except OSError:
        pass  # only a shortcut for next time


def _silence_file():
    return peers.ssh_dir() / 'silent.json'


def _silences() -> dict:
    try:
        d = json.loads(_silence_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _was_silent(node_id: str) -> bool:
    """Did any program here look for it in vain just now?"""
    when = _silences().get(node_id, 0)
    last = _remembered().get(node_id)
    return (not last or last[2] < when) and 0 <= time.time() - when < SILENT


def _silent(node_id: str) -> None:
    try:
        peers._write(_silence_file(), json.dumps(_silences() | {node_id: time.time()}))
    except OSError:
        pass  # only a shortcut for next time


def own_address() -> str:
    """This node's address on the local network ("" when it is offline)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))  # sends nothing; picks the way out
            return s.getsockname()[0]
        except OSError:
            return ''


def _own_link() -> tuple[str, str]:
    """The device that holds this node's address, and the network it is on."""
    me = own_address()
    try:
        r = subprocess.run(
            ['ip', '-j', '-4', 'addr', 'show'],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        for link in json.loads(r.stdout):
            for a in link.get('addr_info', []):
                if me and a.get('local') == me:
                    net = ipaddress.ip_network(f'{me}/{a["prefixlen"]}', strict=False)
                    return link.get('ifname', ''), str(net)
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError):
        pass  # then it isn't known
    return '', ''


def own_network() -> str:
    """The local network this node is on, as 192.168.1.0/24 ("" if that isn't known)."""
    if not own_address() and wire.ports():
        return wire.NETWORK
    return _own_link()[1]


def own_kind() -> str:
    """What that network is to this node: "wifi", "wired", "windows" for the one
    that Windows makes for the Ubuntu inside it, or "" if that isn't known."""
    if wsl.here():
        return 'windows' if wsl.hidden() else ''
    device = _own_link()[0]
    if not device:
        return ''
    about = wire.SYS / 'class/net' / device
    return 'wifi' if any((about / w).exists() for w in ('wireless', 'phy80211')) else 'wired'


def candidates(node_id: str):
    """Places to try, best first, each looked up only when it is needed."""
    if wire.answers(node_id):
        yield wire.address(node_id), 22
    last = _remembered().get(node_id)
    if last and time.time() - last[2] < FRESH:
        yield last[0], last[1]
    yield from (tuple(a) for a in browse().get(node_id, {}).get('addresses', []))
    host = peers.load()['nodes'].get(node_id, {}).get('host', '')
    yield from (
        (a, 22)
        for a in _look_up([peers.alias(node_id), *([host, f'{host}.local'] if host else [])])
    )
    if last:
        yield last[0], last[1]


def connect(node_id: str) -> socket.socket | None:
    door = doors.enter(node_id)
    if door:
        return door[0]
    tried = set()
    for where in candidates(node_id):
        if where in tried:
            continue
        tried.add(where)
        try:
            s = socket.create_connection(where, timeout=2)
        except OSError:
            continue
        s.settimeout(None)
        remember(node_id, *s.getpeername()[:2])
        return s
    return None


_answered: dict[str, float] = {}


def answered_lately(node_id: str) -> bool:
    return time.monotonic() - _answered.get(node_id, -99) < 30


def _ping_where_it_was(node_id: str, wait: int = 2) -> bool:
    last = _remembered().get(node_id)
    if not last:
        return False
    try:
        r = subprocess.run(
            ['ping', '-n', '-q', '-c', '1', '-W', str(wait), last[0]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=wait + 2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def glance(node_id: str) -> bool:
    """Has a node come back that was off?  A second's look where it was last."""
    ways = (doors.is_open, wire.answers, lambda n: _ping_where_it_was(n, 1))
    with ThreadPoolExecutor(len(ways)) as pool:
        return any(pool.map(lambda way: way(node_id), ways))


def alive(node_id: str) -> bool:
    """Is the node there?  Asked before touching its files, since Linux waits
    much longer for a file on a node that has gone.  A ping where it last was;
    only if that fails, a look round for it (each try at ssh's own port is a
    visit the other sshd counts).  The look round takes some ten seconds when the
    node is off, so it is not done again right away: then the ping has to do."""
    if doors.is_open(node_id) or wire.answers(node_id):
        return True
    if time.monotonic() - _answered.get(node_id, -99) < 10:
        return True
    ok = _ping_where_it_was(node_id)
    if not ok:
        if _was_silent(node_id):
            return False
        s = connect(node_id)
        if s is None:
            _silent(node_id)
            return False
        s.close()
    _answered[node_id] = time.monotonic()
    return True


def main() -> int:
    node_id = sys.argv[1].removeprefix('node-')
    s = connect(node_id)
    if s is None:
        sys.stderr.write(f'//node_{node_id} does not answer\n')
        return 1
    by_wire = s.family != socket.AF_UNIX and wire.inside(s.getpeername()[0])
    wire.connected(node_id, by_wire)
    # ssh's end of standard output is a socket that takes the connection itself.
    with socket.socket(fileno=os.dup(1)) as ssh:
        socket.send_fds(ssh, [b'\0'], [s.fileno()])
    return 0


if __name__ == '__main__':
    sys.exit(main())
