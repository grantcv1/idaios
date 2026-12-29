"""Sending mail.

A message is first written to ``~/user_data/mail_waiting`` on this node, then
delivered, and only then removed, so that nothing is lost if either node goes
off in between.  :func:`keep_trying` starts a process that delivers what is
left, every few minutes, and ends when nothing is.
"""

from __future__ import annotations

import fcntl
import getpass
import json
import os
import secrets
import subprocess
import time
from pathlib import Path

from ..aegis.node import local_node
from ..aegis.shell import AEGIS
from ..dm.editpad import write_text
from ..net import connect, peers, remote
from ..net.peers import NetError
from . import MailError, box

PAUSES = (60, 300)  # seconds before the second try, and between the others


def folder() -> Path:
    return Path(os.path.expanduser('~/user_data/mail_waiting'))


# ------------------------------------------------------------------ who
def addressees() -> dict[str, str]:
    """Who can get mail from here, and the node each one's mailbox is on: this
    account, and the accounts by which this node logs in to the others."""
    data, me, user = peers.load(), local_node().id, getpass.getuser()
    found = {
        name: home['id']
        for name, home in data['homes'].items()
        if home['id'] != me and data['nodes'].get(home['id'], {}).get('user') == name
    }
    return found | {user: data['homes'].get(user, {}).get('id', me)}


def find(name: str) -> str:
    """The full name of an addressee.  The beginning of one is enough."""
    name = name.strip()
    known = addressees()
    if not name:
        raise MailError('say who it is for on the To line')
    if name in known:
        return name
    if '@' in name:
        raise MailError(f'"{name}" - mail goes to a user name here, such as {getpass.getuser()}')
    fits = [k for k in known if k.lower().startswith(name.lower())]
    if len(fits) == 1:
        return fits[0]
    raise MailError(
        f'"{name}" - '
        + (
            f'could be {" or ".join(sorted(fits))}'
            if fits
            else f'no such user.  Mail goes to {" or ".join(sorted(known))}'
        )
    )


# ------------------------------------------------------------------ writing
def draft(to: str, subject: str, body: str = '') -> str:
    return f'To:       {to}\nSubject:  {subject}\n\n{body}'


def read_draft(text: str) -> tuple[str, str, str]:
    """The addressee, subject and text of a message as it was written in a pad."""
    head, body = box.parse(text)
    return find(head.get('to', '')), box.one_line(head.get('subject', '')), body.strip('\n')


def answer(number: int, mailbox: box.Box) -> tuple[str, str, str]:
    """The start of an answer: the addressee, the subject, and what it answers."""
    head, body = box.parse(mailbox.text(number))
    subject = head.get('subject', '')
    if not subject.lower().startswith('re:'):
        subject = f'Re: {subject}'.strip()
    quoted = ''.join(f'> {line}'.rstrip() + '\n' for line in body.rstrip('\n').split('\n'))
    return find(head.get('from', '').split()[0] if head.get('from') else ''), subject, quoted


def passed_on(number: int, mailbox: box.Box) -> tuple[str, str]:
    """The subject and text for sending a message on to someone."""
    text = mailbox.text(number)
    subject = box.parse(text)[0].get('subject', '')
    if not subject.lower().startswith('fwd:'):
        subject = f'Fwd: {subject}'.strip()
    return subject, ''.join(f'> {line}'.rstrip() + '\n' for line in text.rstrip('\n').split('\n'))


# ------------------------------------------------------------------ sending
def put(to: str, subject: str, body: str) -> dict:
    """Write a message down to be sent."""
    if len(body) > box.LONGEST:
        raise MailError("that is too long to mail.  Keep it in a file and mail the file's name")
    if body and not body.endswith('\n'):
        body += '\n'
    body = body.encode('utf-8', 'replace').decode()
    item = {
        'id': f'{time.time_ns():x}-{secrets.token_hex(4)}',
        'node': local_node().id,
        'to': find(to),
        'subject': box.one_line(subject) or '(no subject)',
        'date': time.time(),
        'body': body,
    }
    folder().mkdir(mode=0o700, parents=True, exist_ok=True)
    write_text(str(folder() / item['id']), json.dumps(item))
    return item


def waiting() -> list[dict]:
    """What has not gone yet, oldest first.  ``why`` says what stopped it."""
    out = []
    try:
        found = sorted(n for n in os.listdir(folder()) if not n.startswith('.'))
    except FileNotFoundError:
        return []
    for name in found:
        try:
            item = json.loads((folder() / name).read_text())
            if item['id'] == name and {'to', 'subject', 'date', 'body', 'node'} <= item.keys():
                out.append(item)
        except (OSError, ValueError, TypeError, KeyError):
            continue  # sent meanwhile, or not ours
    return out


def _deliver(item: dict) -> None:
    node = addressees()[find(item['to'])]
    if node == local_node().id:
        box.arrived(item)
        return
    if not connect.alive(node):  # much sooner than ssh would say so
        raise NetError(f'//node_{node} does not answer')
    try:
        remote.ask(node, ['--net-mail'], timeout=30, data=json.dumps(item))
    except NetError as exc:
        # the message of ssh's far end when it has no such option
        raise NetError(str(exc).replace('IdaiOS 0.5', 'IdaiOS 0.19')) from None


def push() -> list[dict]:
    """Try to deliver everything that waits.  Returns what still does."""
    if not waiting():
        return []
    with open(folder() / '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        silent: dict[str, str] = {}  # nodes that didn't answer: once is enough
        for item in waiting():
            node = addressees().get(item['to'], '')
            why = silent.get(node, '')
            if not why:
                try:
                    _deliver(item)
                    (folder() / item['id']).unlink(missing_ok=True)
                    continue
                except (MailError, OSError, KeyError) as exc:
                    why = str(exc)
                except NetError as exc:
                    why = silent[node] = str(exc)
            if why != item.get('why'):
                write_text(str(folder() / item['id']), json.dumps({**item, 'why': why}))
        return waiting()


def send(to: str, subject: str, body: str) -> str:
    """Send a message now.  Returns what to tell the person."""
    return deliver(put(to, subject, body))


def deliver(item: dict) -> str:
    left = push()
    if left:
        keep_trying()
    stuck = next((i for i in left if i['id'] == item['id']), None)
    if stuck is None:
        return f'Sent to {item["to"]}.'
    return f'{stuck.get("why", "Not sent yet")}.  The mail waits here and goes by itself.'


def keep_trying() -> None:
    """Leave a process behind that delivers the rest."""
    env = {k: v for k, v in os.environ.items() if k not in ('IDAIOS_DM', 'IDAIOS_PAD')}
    subprocess.Popen(
        [*AEGIS, '--mail-wait'],
        cwd='/',
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def wait_and_send() -> None:
    """``aegis --mail-wait``: go on until everything is delivered.  Only one of
    these runs at a time."""
    if not waiting():
        return
    with open(folder() / '.trying', 'w') as lock:
        for _ in range(30):  # one that is just ending may have missed the newest message
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.1)
        else:
            return
        pauses = list(PAUSES)
        while push():
            time.sleep(pauses.pop(0) if len(pauses) > 1 else pauses[0])
