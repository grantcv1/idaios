"""SEND_ALARM: a line of text on somebody's screen."""

from __future__ import annotations

import getpass
import json
import re

from ... import alarm
from ...net import peers
from ...net.peers import NetError
from ...net.remote import ask_all
from ..node import local_node
from ..opts import parse
from ..shell import ERROR, OK, WARNING, Ctx, ShellError, command
from .network import node_named

_USAGE = 'SEND_ALARM text ... {-USER name ... | -ME | -NODE node ... | -MYNODE | -ALLNODE} [-L]'

#: Each may be shortened to what is in front of the [.
_OPTIONS = ('-U[SER]', '-N[ODE]', '-ME', '-MYU[SER]', '-MYN[ODE]', '-ALLN[ODE]', '-L')


def _option(word: str) -> str:
    """The option in full, or '' for a word that isn't one."""
    up = word.upper()
    if not re.fullmatch('-[A-Z]+', up):
        return ''
    for o in _OPTIONS:
        short, _, more = o.rstrip(']').partition('[')
        if up.startswith(short) and (short + more).startswith(up):
            return short + more
    raise ShellError(f'"{word}" - unknown option.  Usage: {_USAGE}')


def _sort(words: list[str]) -> tuple[list[str], set[str], list[str], set[str]]:
    """The text, the users, the nodes and the other options."""
    text: list[str] = []
    users: set[str] = set()
    nodes: list[str] = []
    flags: set[str] = set()
    into = text.append
    for w in words:
        option = _option(w)
        if not option:
            into(w)
        elif option == '-USER':
            into = users.add
        elif option == '-NODE':
            into = nodes.append
        else:
            flags.add(option)
            into = text.append
    return text, users, nodes, flags


@command('SEND_ALARM', 'SEND_ALARM', "put a line of text on somebody's screen")
def cmd_send_alarm(ctx: Ctx) -> int:
    if len(ctx.args) == 1 and ctx.args[0].upper() in ('-HELP', '-USAGE', '-VERSION'):
        parse(ctx, {}, _USAGE)
    text, users, named, flags = _sort([str(a) for a in ctx.args])
    if not text:
        raise ShellError(f'say what to send.  Usage: {_USAGE}')
    if flags & {'-ME', '-MYUSER'}:
        users.add(getpass.getuser())
    me = local_node().id
    known = [me, *sorted(peers.load()['nodes'])]
    nodes = {node_named(n).id for n in named}
    if '-MYNODE' in flags:
        nodes.add(me)
    everywhere = '-ALLNODE' in flags
    if everywhere:
        nodes.update(known)
    if not nodes and not users:
        raise ShellError(f'say who is to get it, for instance -ME.  Usage: {_USAGE}')
    message = {
        'text': ' '.join(text)[: alarm.LONGEST],
        'by': getpass.getuser(),
        'node': local_node().path,
    }

    shown: dict[str, str] = {}  # node -> the user there
    failed = False
    for nid, answer in _send(nodes, message | {'to': None}, me).items():
        if 'shown' in answer:
            shown[nid] = answer['shown']
        elif not everywhere:
            ctx.err(f'//node_{nid}: not delivered, {answer["why"]}')
            failed = True
    if users:
        rest = set(known) - set(shown)
        for nid, answer in _send(rest, message | {'to': sorted(users)}, me).items():
            if 'shown' in answer:
                shown[nid] = answer['shown']
        for user in sorted(users - set(shown.values())):
            ctx.err(f'{user}: not delivered, not logged in at any screen that answers')
            failed = True
    if everywhere and not shown:
        ctx.err('not delivered, nobody is logged in at any screen that answers')
        failed = True
    if '-L' in flags:
        for nid, user in sorted(shown.items()):
            ctx.stdout.write(f'//node_{nid}  {user}\n')
    return OK if not failed else WARNING if shown else ERROR


def _send(nodes: set[str], message: dict, me: str) -> dict[str, dict]:
    """Take the message to each node.  ``{node: its answer}``"""
    out = {me: alarm.arrives(message)} if me in nodes else {}
    others = sorted(nodes - {me})
    answers = ask_all(others, ['--net-alarm'], data=json.dumps(message), since='0.34')
    for nid, answer in answers.items():
        if isinstance(answer, NetError):
            answer = {'why': str(answer).removeprefix(f'//node_{nid} ')}
        out[nid] = answer
    return out
