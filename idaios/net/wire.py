"""The cable: nodes joined by a network switch, with or without a router.

An extension to Aegis.  Without a router nobody hands out addresses, so each node
takes one that follows from its node ID, ``169.254.127.250`` for 7FFA.  Every node
can work out every other's, and nothing has to be set up when one is added.
``install/wire.sh`` gives the node that address on whatever cable is plugged in.
Addresses that begin with 169.254 are kept for networks without a router, and
Windows takes one there by itself, so a PC can reach the nodes too.

A node that answers at that address is reached by cable, and otherwise as before
(see :mod:`.connect`).  Connections that last, those for files and the shared one
for commands, change over when a cable is plugged in or pulled out.
"""

from __future__ import annotations

import errno
import hashlib
import os
import signal
import socket
import subprocess
import time
from pathlib import Path

from .. import wsl
from . import peers

NETWORK = '169.254.0.0/16'
PROC, SYS = Path('/proc'), Path('/sys')
SILENT = 30  # seconds before a node that isn't on the cable is asked again
SILENT_WSL = 300  # the same on a PC, which can't tell if it has a cable at all
GOOD = 3.0  # and for how long its answer is good
PURPOSE = 'IDAIOS_CONNECTS'  # tells ssh's ProxyCommand what the connection is for

_answered: dict[str, float] = {}


def address(node_id: str) -> str:
    """A node's address on the cable."""
    n = int(node_id, 16)
    if not 0x100 <= n < 0xFF00:  # too long, or in the parts of the network that are reserved
        n = 0x100 + int(hashlib.sha256(f'{n:x}'.encode()).hexdigest(), 16) % 0xFE00
    return f'169.254.{n >> 8}.{n & 255}'


def inside(place: str) -> bool:
    """Is that an address on a cable without a router?"""
    return place.startswith('169.254.')


def ports() -> list[str]:
    """The network devices that carry such addresses and have a live cable in them."""
    try:
        rows = [line.split() for line in (PROC / 'net/route').read_text().splitlines()[1:]]
    except OSError:
        return []
    # Linux writes the four bytes back to front.
    names = {r[0] for r in rows if len(r) > 7 and r[1] == '0000FEA9' and r[7] == '0000FFFF'}
    return sorted(name for name in names if _about(name, 'carrier') == '1')


def _about(port: str, what: str) -> str:
    try:
        return (SYS / 'class/net' / port / what).read_text().strip()
    except OSError:
        return ''  # a port that is off gives an error here


def speed(port: str) -> int | None:
    """Megabits a second, if the device says."""
    n = _about(port, 'speed')
    return int(n) if n.isdecimal() and int(n) else None


def has_address(node_id: str) -> bool:
    """Has this node, with that ID, taken its address?"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind((address(node_id), 0))
        except OSError:
            return False
    return True


def up() -> bool:
    """Can there be anybody on a cable?  In WSL the cable is Windows's, and only
    asking the other node will tell."""
    return bool(ports()) or wsl.here()


# ------------------------------------------------------------------ who is there
def ping(node_id: str, wait: float = 0.4) -> float | None:
    """How long a node takes to answer by cable, in milliseconds."""
    for _ in range(2):  # one may get lost while the switch finds its feet
        try:
            r = subprocess.run(
                ['ping', '-n', '-c', '1', '-W', str(wait), address(node_id)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=wait + 3,
                start_new_session=True,  # or the DM takes it for one that asks something
                env=os.environ | {'LC_ALL': 'C'},
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode == 0:
            _, _, rest = r.stdout.partition('time=')
            try:
                return float(rest.split()[0])
            except (IndexError, ValueError):
                return 0.0
    return None


def _note(node_id: str, what: str) -> Path:
    return peers.ssh_dir() / f'wire-{node_id}-{what}'


def answers(node_id: str) -> bool:
    """Is that node to be reached by cable now?"""
    if not up():
        return False
    if time.monotonic() - _answered.get(node_id, -99) < GOOD:
        return True
    silent = _note(node_id, 'silent')
    try:
        if 0 <= time.time() - silent.stat().st_mtime < (SILENT if ports() else SILENT_WSL):
            return False
    except OSError:
        pass  # it was never silent
    return ask(node_id) is not None


def ask(node_id: str) -> float | None:
    """The same, without going by what was found a moment ago; gives the time it took."""
    took = ping(node_id)
    silent = _note(node_id, 'silent')
    try:
        if took is None:
            _answered.pop(node_id, None)
            silent.touch(mode=0o600)
        else:
            _answered[node_id] = time.monotonic()
            silent.unlink(missing_ok=True)
    except OSError:
        pass  # only a shortcut for next time
    return took


# ------------------------------------------------------------------ changing over
def connected(node_id: str, by_wire: bool) -> None:
    """Called for ssh, by its ProxyCommand: keep which way this connection went."""
    purpose = os.environ.get(PURPOSE, 'commands')
    way = 'wire' if by_wire else 'other'
    try:
        peers._write(_note(node_id, purpose), f'{way} {os.getppid()}')
    except OSError:
        pass  # then it stays the way it is


def way(node_id: str, purpose: str) -> tuple[str, int]:
    """Which way the last connection went, and the ssh that has it."""
    try:
        by, pid = _note(node_id, purpose).read_text().split()
        return by, int(pid)
    except (OSError, ValueError):
        return '', 0


def wanted(node_id: str, purpose: str) -> bool:
    """Should this kind of connection go by cable now?  One that does is not given up
    for a slow answer, since a long copy can keep the line busy."""
    return answers(node_id) or (
        way(node_id, purpose)[0] == 'wire' and up() and ping(node_id, 2) is not None
    )


def drop_files_connection(node_id: str) -> None:
    """The cable is gone, but ssh would wait ten seconds for it to come back.  Ended
    now, sshfs connects again at once, and finds another way."""
    _, pid = way(node_id, 'files')
    try:
        argv = (PROC / str(pid) / 'cmdline').read_bytes().split(b'\0')
        if os.path.basename(argv[0]) == b'ssh' and peers.alias(node_id).encode() in argv:
            os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        if exc.errno not in (errno.ENOENT, errno.ESRCH):
            raise


def settle_commands(node_id: str) -> None:
    """The connection that commands share stays open for a while after each one.
    Give it up when the cable it goes by is gone, or when there now is one."""
    by, _ = way(node_id, 'commands')
    if not by:
        return
    by_wire = wanted(node_id, 'commands')
    if by_wire == (by == 'wire'):
        return
    _note(node_id, 'commands').unlink(missing_ok=True)
    try:
        subprocess.run(
            # "stop" lets whatever still runs there finish.
            [
                'ssh',
                '-F',
                peers.config(),
                '-O',
                'stop' if by_wire else 'exit',
                peers.alias(node_id),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass  # ssh finds out by itself, some seconds later
