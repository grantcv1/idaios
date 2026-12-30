"""WIRE: who is on the cable.  An extension to Aegis."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from ... import wsl
from ...dm import settings
from ...net import connect, doors, peers, wire
from ..node import local_node
from ..opts import parse
from ..shell import OK, WARNING, Ctx, ShellError, command


def _cable(ctx: Ctx, me) -> bool:
    """Say how this node's own cable is.  Is there any use in asking the others?"""
    out = ctx.stdout.write
    ports = wire.ports()
    if wsl.here():
        out(f'This node is {me.path}.  Its cable, if it has one, is in the care of Windows.\n')
        return True
    if not ports:
        out(f'This node is {me.path}.  It has no cable in, or nothing at the other end is on.\n')
        out(f'With one, its address there is {wire.address(me.id)}.\n')
        return False
    if not wire.has_address(me.id):
        out(f'This node is {me.path}.  It has a cable in, but not its address there.\n')
        out('To set that up, run install/install.sh again.\n')
        return False
    speeds = [f'{p}{f", {n} Mb/s" if (n := wire.speed(p)) else ""}' for p in ports]
    out(f'This node is {me.path}, {wire.address(me.id)} on the cable ({"; ".join(speeds)}).\n')
    return True


def _way(node_id: str, cable: bool) -> tuple[str, str, str]:
    """How a node is reached, the time it took, and its address on the cable."""
    door = doors.is_open(node_id)
    if door:  # it called this node, and has an address of Windows's choosing
        return ('cable' if door == 'wire' else 'Wi-Fi or router'), '', ''
    there = wire.address(node_id)
    took = wire.ask(node_id) if cable else None
    if took is not None:
        return 'cable', f'{took:.1f} ms', there
    return ('Wi-Fi or router' if connect.alive(node_id) else 'does not answer'), '', there


@command('WIRE', 'WIRE', 'show which nodes are reached by cable')
def cmd_wire(ctx: Ctx) -> int:
    usage = 'WIRE [-MSG ON | OFF]'
    p = parse(ctx, {'-MSG': 'value'}, usage)
    say = (p.get('MSG') or '').upper()
    if p.rest or ('MSG' in p.values and say not in ('ON', 'OFF')):
        raise ShellError(f'Usage: {usage}')
    if say:
        settings.save(cable=say.lower())
        return OK
    cable = _cable(ctx, local_node())
    ids = sorted(peers.load()['nodes'], key=lambda n: int(n, 16))
    if not ids:
        ctx.stdout.write('It knows no other nodes yet.  CTNODE adds one.\n')
        return OK if cable else WARNING
    with ThreadPoolExecutor(len(ids)) as pool:
        ways = list(pool.map(lambda n: _way(n, cable), ids))
    ctx.stdout.write(f'\n  {"Node":<16}  {"Reached by":<15}  {"Time":>7}  On the cable it is\n')
    for nid, (way, took, there) in zip(ids, ways):
        row = f'  {"//node_" + nid:<16}  {way:<15}  {took:>7}  {there}'
        ctx.stdout.write(row.rstrip() + '\n')
    if not settings.cable_messages():
        ctx.stdout.write(
            '\nThe DM does not say who leaves the cable.  WIRE -MSG ON changes that.\n'
        )
    return OK if cable else WARNING
