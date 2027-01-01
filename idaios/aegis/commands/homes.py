"""SYHDIR: make your homes on two nodes the same."""

from __future__ import annotations

import fcntl
import getpass
import os
import time
from contextlib import contextmanager

from ...homes import OWN, Home, HomesError, check, history, letters
from ...homes.carry import Carrier
from ...homes.look import look
from ...homes.plan import Plan, plan
from ...net import peers
from .. import names
from ..node import find_node, local_node
from ..opts import parse
from ..shell import OK, WARNING, Ctx, ShellError, command
from .backup import _count, _plain, _size, _when

_USAGE = 'SYHDIR [//node] [-L] [-NQ]'
_SHOWN = 10  # names of each kind, without -L
_EVERY = 10.0  # seconds between two signs of life
_MANY = 20  # deleted files that could be a mistake, if they are most of the home


@command('SYHDIR', 'SYNCHRONIZE_HOME_DIRECTORY', 'make your homes on two nodes the same')
def cmd_syhdir(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'flag', '-NQ': 'flag'}, _USAGE)
    if len(p.rest) > 1:
        raise ShellError(f'one node at a time.  Usage: {_USAGE}')
    here = _home_here()
    there = _home_there(ctx, _which(str(p.rest[0]) if p.rest else '', here))
    homes = [here, there]
    try:
        with _alone(here):
            return _run(ctx, homes, p.has('L'), not p.has('NQ'))
    except HomesError as exc:
        raise ShellError(
            f'{exc}.  No file is lost: type SYHDIR {there.name} again when that is over'
        ) from None
    except OSError as exc:
        try:
            check(homes, exc)
        except HomesError as why:
            raise ShellError(
                f'{why}.  No file is lost: type SYHDIR {there.name} again when that is over'
            ) from None
        raise


# ------------------------------------------------------------------ which homes
def _home_here() -> Home:
    """The home on this node, whether the account lives in it or not."""
    path = names.account_place()
    if path.startswith(f'{names.NET_MOUNTS}/'):
        path = os.path.expanduser('~')
    path = os.path.realpath(path)
    return Home(local_node().id, path, path)


def _which(typed: str, here: Home) -> str:
    """The ID of the other node."""
    nodes = peers.load()['nodes']
    if typed:
        bare = typed.strip('/')
        node = find_node(bare) if '/' not in bare else None
        if node is None or node.id not in nodes:
            raise ShellError(f'"{typed}" - no such node, or it is this one.  LCNODE lists them')
        return node.id
    if node_id := names.account_node():
        return node_id
    if (node_id := history.last_node(here.top)) in nodes:
        return node_id
    if len(nodes) == 1:
        return next(iter(nodes))
    if not nodes:
        raise ShellError('there is no other node.  CTNODE adds one')
    listed = ', '.join(f'//node_{n}' for n in sorted(nodes))
    raise ShellError(f'say which node the other home is on: {listed}')


def _home_there(ctx: Ctx, node_id: str) -> Home:
    data = peers.load()
    home = data['homes'].get(getpass.getuser())
    if home and home['id'] == node_id:
        path = home['path']
    else:
        path = f'{peers.HOME_ROOT}/{data["nodes"][node_id]["user"]}'
    ctx.path(f'//node_{node_id}/')  # makes its files appear, or says that it is off
    top = f'{names.NET_MOUNTS / peers.alias(node_id)}{path}'
    if not os.path.isdir(top):
        raise ShellError(f'there is no {names.local_name(path)} on //node_{node_id}')
    return Home(node_id, top, path, far=True)


@contextmanager
def _alone(here: Home):
    os.makedirs(here.at(OWN), mode=0o700, exist_ok=True)
    with open(here.at(f'{OWN}/lock'), 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ShellError('SYHDIR is running already, in another window') from None
        yield


# ------------------------------------------------------------------ the run
def _run(ctx: Ctx, homes: list[Home], every: bool, ask: bool) -> int:
    say = ctx.stdout.write
    say(f'Comparing your homes on {homes[0].name} and {homes[1].name} ...\n')
    ctx.stdout.flush()
    for home in homes:
        history.prepare(home)
    old = history.load(*homes)
    for home in homes:
        look(home)
    todo = plan(homes, old)
    mail = letters.look(homes, old.mail if old else set())

    say(
        f'They were last made the same on {_when(old.date)}.\n'
        if old
        else 'This is the first time for these two, so nothing is deleted.\n'
    )
    work = _show(ctx, todo, mail, every)
    _room(todo)
    if work:
        doubt = _doubt(todo)
        if doubt:
            say(f'\n{doubt}\n')
            if not ask:
                raise ShellError('not done: that needs a yes, so leave -NQ out')
        ctx.stdout.flush()
        if ask and ctx.query('\nGo on ?') not in ('y', 'g'):
            say('Nothing was changed.\n')
            return WARNING
    troubles = _do(ctx, todo, mail)
    if troubles or todo.left:
        n = len(todo.left) + troubles
        say(f'Done, but {_count(n, "name")} {"is" if n == 1 else "are"} not the same yet.\n')
        return WARNING
    say('Done.  The two homes are the same.\n' if work else 'The two homes are the same.\n')
    return OK


def _do(ctx: Ctx, todo: Plan, mail: letters.Letters) -> int:
    total = sum(map(len, (todo.copies, todo.deletes, todo.empties, todo.both)))
    count, troubles, said = 0, 0, time.monotonic()

    def done() -> None:
        nonlocal count, said
        count += 1
        if time.monotonic() - said > _EVERY:
            said = time.monotonic()
            ctx.stdout.write(f'  {count} of {total} done ...\n')
            ctx.stdout.flush()

    def trouble(rel: str, why: str) -> None:
        nonlocal troubles
        troubles += 1
        ctx.err(f'"{_plain(rel)}" - {why}')

    Carrier(todo, done, trouble).run()
    both = letters.carry(todo.homes, mail)
    history.save(*todo.homes, history.History(things=todo.things, mail=both))
    return troubles


def _room(todo: Plan) -> None:
    for side, home in enumerate(todo.homes):
        disk = os.statvfs(home.top)
        free = disk.f_bavail * disk.f_frsize
        if disk.f_blocks and todo.size(side) > free:
            raise HomesError(
                f'{home.name} has {_size(free)} free, and {_size(todo.size(side))} are to go there'
            )


def _doubt(todo: Plan) -> str:
    """What to say if so much was deleted that it may not have been meant."""
    for side, home in enumerate(todo.homes):
        n = sum(1 for _, where in todo.deletes if where == side)
        had = sum(1 for thing in home.things.values() if thing.kind != 'd')
        if n > _MANY and n * 2 > had:
            gone_from = todo.homes[1 - side].name
            return (
                f'CAUTION: more than half of your files are gone from {gone_from}.  If you did\n'
                f'not delete them, answer no.  A yes deletes them on {home.name} too.'
            )
    return ''


# ------------------------------------------------------------------ what is to be done
def _show(ctx: Ctx, todo: Plan, mail: letters.Letters, every: bool) -> bool:
    """Say what there is to do.  Returns False if that is nothing."""
    say = ctx.stdout.write
    lines = []
    for side, home in enumerate(todo.homes):
        names_ = [rel for rel, src in todo.copies if src != side]
        old = sum(1 for rel in names_ if todo.thing(rel, side))
        if names_:
            change = f', {old} of them in place of older ones' if old else ''
            files = f'{_count(len(names_), "file")}, {_size(todo.size(side))}{change}'
            lines.append((f'Copy to {home.name}', files, names_ if every else []))
        if n := sum(1 for _, src in todo.folders if src != side):
            what = 'directory' if n == 1 else 'directories'
            lines.append((f'Make on {home.name}', f'{n} {what}', []))
        if n := sum(1 for _, src in mail.copies if src != side):
            lines.append((f'Copy to {home.name}', f'{_count(n, "message")} of your mail', []))
    for side, home in enumerate(todo.homes):
        gone = [rel for rel, where in (*todo.deletes, *todo.empties) if where == side]
        if gone:
            lines.append((f'Delete on {home.name}', _count(len(gone), 'name'), gone))
        if n := sum(1 for _, where in mail.deletes if where == side):
            lines.append((f'Delete on {home.name}', f'{_count(n, "message")} of your mail', []))
    if todo.both:
        pairs = [f'{rel}  (the older one becomes {name})' for rel, _, name in todo.both]
        lines.append(('Changed on both', f'{_count(len(pairs), "file")}.  Both are kept', pairs))
    if todo.left:
        why = [f'{rel}  ({reason})' for rel, reason in sorted(todo.left.items())]
        lines.append(('Left alone', _count(len(why), 'name'), why))
    if lines:
        say('\n')
    width = max((len(head) for head, _, _ in lines), default=0)
    for head, what, which in lines:
        say(f'  {head:<{width}}  {what}\n')
        shown = which if every or len(which) <= _SHOWN + 1 else which[:_SHOWN]
        for text in shown:
            say(f'      {_plain(text)}\n')
        if len(shown) < len(which):
            say(f'      and {len(which) - len(shown)} more: SYHDIR -L shows them all\n')
    moves = (todo.copies, todo.folders, todo.deletes, todo.empties, todo.both)
    return any(moves) or bool(mail.copies or mail.deletes)
