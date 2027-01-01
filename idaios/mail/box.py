"""The mailbox: ``user_data/mail`` in the home where the account lives.

Every message is a text file whose name is its number.  An empty file of the
same name in ``.new`` says that it hasn't been read, so that any node can mark
one read by removing a file.  Only the node the mailbox is on files messages,
which keeps the numbers in order.
"""

from __future__ import annotations

import errno
import fcntl
import getpass
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from ..aegis import names
from ..aegis.node import local_node
from ..dm.editpad import write_text
from ..net import peers
from . import MailError

LONGEST = 1_000_000  # characters in a message
_HEAD = re.compile(r'(From|To|Date|Subject|Node):[ \t]*(.*)', re.I)
_DATE = '%A, %B %d, %Y %I:%M %p'
_DRAFT = re.compile(r'draft(\d*)')


@dataclass
class Message:
    number: int
    sender: str  # "grant"; version 0.19 wrote "grant  (//node_32d8)"
    subject: str
    when: float

    @property
    def who(self) -> str:
        """The user it is from."""
        return re.sub(r'\s+\(//\S+\)$', '', self.sender)


def one_line(text: str) -> str:
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in text).split())


def parse(text: str) -> tuple[dict[str, str], str]:
    """The lines at the top, by name in small letters, and what follows them."""
    head: dict[str, str] = {}
    lines = text.split('\n')
    i = 0
    while i < len(lines) and (m := _HEAD.fullmatch(lines[i].rstrip())):
        head.setdefault(m[1].lower(), m[2].strip())
        i += 1
    if i < len(lines) and not lines[i].strip():
        i += 1
    return head, '\n'.join(lines[i:])


def long_date(when: float) -> str:
    t = time.localtime(when)
    return time.strftime(f'%A, %B {t.tm_mday}, %Y  {t.tm_hour % 12 or 12}:%M %p', t)


def short_date(when: float) -> str:
    """Sat  9:41 PM; without the time when it is a week old or more."""
    t, age = time.localtime(when), time.time() - when
    if -86400 < age < 6 * 86400:
        return time.strftime(f'%a {t.tm_hour % 12 or 12:>2}:%M %p', t)
    return time.strftime(f'%b {t.tm_mday:>2}, %Y', t)


class Box:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.new = path / '.new'

    def make(self) -> None:
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.new.mkdir(mode=0o700, exist_ok=True)

    # -------------------------------------------------------------- looking
    @staticmethod
    def _numbers(folder: Path) -> set[int]:
        try:
            return {int(n) for n in os.listdir(folder) if n.isascii() and n.isdecimal()}
        except FileNotFoundError:
            return set()

    def numbers(self) -> set[int]:
        return self._numbers(self.path)

    def unread(self) -> set[int]:
        waiting = self._numbers(self.new)
        return waiting & self.numbers() if waiting else waiting

    def message(self, number: int) -> Message:
        path = self.path / str(number)
        with open(path, encoding='utf-8', errors='replace') as f:
            head, _ = parse(''.join(f.readline(2000) for _ in range(5)))
        try:
            when = time.mktime(time.strptime(' '.join(head.get('date', '').split()), _DATE))
        except (ValueError, OverflowError):
            when = path.stat().st_mtime
        return Message(number, head.get('from', '?'), head.get('subject', ''), when)

    def text(self, number: int) -> str:
        return (self.path / str(number)).read_text(encoding='utf-8', errors='replace')

    def drafts(self) -> list[Path]:
        try:
            found = [n for n in os.listdir(self.path) if _DRAFT.fullmatch(n)]
        except FileNotFoundError:
            return []
        return [
            self.path / n for n in sorted(found, key=lambda n: int(_DRAFT.fullmatch(n)[1] or 1))
        ]

    # -------------------------------------------------------------- changing
    def seen(self, number: int) -> None:
        (self.new / str(number)).unlink(missing_ok=True)

    def delete(self, number: int) -> None:
        (self.path / str(number)).unlink()
        (self.path / f'{number}.bak').unlink(missing_ok=True)
        self.seen(number)

    def _state(self) -> tuple[int, dict]:
        """The last number given, and the numbers of the latest messages by their IDs."""
        try:
            state = json.loads((self.path / '.state').read_text())
            return int(state['last']), dict(state['got'])
        except (OSError, ValueError, KeyError, TypeError):
            return 0, {}

    def next_number(self) -> int:
        return max(self._state()[0], 0, *self.numbers()) + 1

    def file(self, item: dict) -> int:
        """Put a message in, and return its number.  One that is here already,
        because the answer to the first try got lost, is not put in twice."""
        self.make()
        with open(self.path / '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            _, got = self._state()
            if item['id'] in got:
                return got[item['id']]
            number = self.next_number()
            write_text(
                str(self.path / str(number)),
                f'From:     {getpass.getuser()}\n'
                f'To:       {item["to"]}\n'
                f'Date:     {long_date(item["date"])}\n'
                f'Subject:  {item["subject"]}\n'
                f'Node:     //node_{item["node"]}\n\n{item["body"]}',
            )
            (self.new / str(number)).touch(mode=0o600)
            got[item['id']] = number
            write_text(
                str(self.path / '.state'),
                json.dumps({'last': number, 'got': dict(list(got.items())[-200:])}),
            )
            return number


def home_node() -> str:
    """The ID of the node your mailbox is on."""
    home = peers.load()['homes'].get(getpass.getuser())
    return home['id'] if home else local_node().id


def mine() -> Box:
    """Your mailbox, wherever it is.  Raises OSError if its node doesn't answer."""
    return Box(Path(names.account_home()) / 'user_data' / 'mail')


def gone(exc: OSError) -> str:
    """What to say when the mailbox's node went away while a file was read ("" if
    it is something else)."""
    if home_node() != local_node().id and exc.errno in (
        errno.EIO,
        errno.ENOTCONN,
        errno.ECONNABORTED,
    ):
        return f'your mail is on //node_{home_node()}, which does not answer'
    return ''


def desk() -> Box:
    """Where drafts go: the mailbox, or a folder here while its node is off."""
    try:
        box = mine()
    except OSError:
        box = local()
    box.make()
    return box


def local() -> Box:
    return Box(Path(os.path.expanduser('~')) / 'user_data' / 'mail')


def arrived(item: object) -> int:
    """File a message that another node brought (``aegis --net-mail``).  Whoever
    brings it has logged in to this account, so it is from this account."""
    if not (
        isinstance(item, dict)
        and all(isinstance(item.get(k), str) for k in ('id', 'node', 'to', 'subject', 'body'))
        and isinstance(item.get('date'), (int, float))
        and re.fullmatch('[0-9a-f]{1,8}', item['node'])
        and 0 <= item['date'] < 1e11
        and len(item['body']) <= LONGEST
    ):
        raise MailError('that is not a message')
    if item['to'] != getpass.getuser():
        raise MailError(f'{item["to"]} has no mailbox here')
    if home_node() != local_node().id:
        raise MailError(f'the mailbox has moved to //node_{home_node()}')
    return mine().file({**item, 'subject': one_line(item['subject'])})
