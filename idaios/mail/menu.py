"""MAIL -MENU: the program in the mail window.

It reads commands at a ``Mail>`` prompt and tells the DM what to show, as a
note (``mailmenu``) that names a file with the list and the message in it.  The
DM's half, with the boxes, is ``dm/mailwin.py``.  A box that is picked there
arrives here as the command typed out, so the transcript has everything that
was done, and DO can do it again.

All of this is IdaiOS's own, not Aegis's.
"""

from __future__ import annotations

import errno
import getpass
import json
import threading

from ..aegis import names
from ..aegis.commands.help import write_handover
from ..aegis.node import local_node
from ..aegis.shell import Ctx
from ..net import mount
from . import MailError, box, post, watch
from .words import in_full, trouble

PROMPT = 'Mail> '
MOST = 1000  # messages in the list
DEEPEST = 5  # DO files that call each other


class Quit(Exception):
    pass


class Away(MailError):
    """The node the mailbox is on does not answer."""


class Menu:
    def __init__(self, ctx: Ctx) -> None:
        self.ctx = ctx
        self.out = ctx.stdout
        self.what, self.word = 'all', ''  # what is listed: all, new, or find with a word
        self.marked: set[int] = set()  # D: these go at QUIT
        self.reading: int | None = None
        self.at: int | None = None  # the line to go to, when a command chose one
        self.heads: dict[int, box.Message] = {}
        self.found: dict[int, bool] = {}  # has it the word that FIND looks for?
        self.told = ''
        self.explained = False  # the message pane says why there is no list
        self.lock = threading.RLock()
        self.over = threading.Event()

    # ------------------------------------------------------------------ the mailbox
    @staticmethod
    def mailbox() -> box.Box:
        try:
            return box.mine()
        except OSError:
            raise Away(f'your mail is on //node_{box.home_node()}, which does not answer') from None

    def having(self, number: int) -> box.Box:
        mailbox = self.mailbox()
        if number not in mailbox.numbers():
            raise MailError(f'there is no message {number}')
        return mailbox

    def listed(self, mailbox: box.Box, new: set[int]) -> list[box.Message]:
        """The messages to list, the latest first."""
        numbers = sorted(mailbox.numbers(), reverse=True)
        if self.what == 'new':  # the one just read stays until the next command
            numbers = [n for n in numbers if n in new or n == self.reading]
        out = []
        for n in numbers:
            try:
                if self.what == 'find':
                    if n not in self.found:
                        self.found[n] = self.word.lower() in mailbox.text(n).lower()
                    if not self.found[n]:
                        continue
                if n not in self.heads:
                    self.heads[n] = mailbox.message(n)
            except OSError:
                continue  # deleted this moment, in another window
            out.append(self.heads[n])
            if len(out) == MOST:
                break
        return out

    # ------------------------------------------------------------------ telling the DM
    def tell(self, text: str | None = None) -> None:
        """Send the list if it has changed, and ``text`` if a message was read."""
        with self.lock:
            if self.over.is_set():
                return
            mailbox = self.mailbox()
            new = mailbox.unread()
            rows = self.listed(mailbox, new)
            wide = max(7, *(len(m.who) for m in rows)) if rows else 7
            state = {
                'head': f'{"":4}{"No":>4}  {"From":<{wide}}  {"When":<12}  Subject',
                'rows': [
                    [
                        m.number,
                        f'{"D" if m.number in self.marked else " "}{"*" if m.number in new else " "}'
                        f'  {m.number:>4}  {m.who:<{wide}}  {box.short_date(m.when):<12}  '
                        f'{box.one_line(m.subject)}',
                    ]
                    for m in rows
                ],
                'new': len(new),
                'what': self.what,
                'user': getpass.getuser(),
            }
            if text is None and self.explained:
                text = ''  # it is back
            same = json.dumps(state)
            if same == self.told and text is None and self.at is None:
                return
            state['at'], self.at = self.at, None
            if text is not None:
                state['text'] = text
            try:
                self.ctx.shell.dm_note('mailmenu', write_handover(json.dumps(state)))
            except OSError as exc:
                raise MailError(f"the list can't be shown: {exc.strerror or exc}") from None
            self.told, self.explained = same, False

    def look(self) -> None:
        """Mail that comes meanwhile gets into the list."""
        while not self.over.wait(watch.HERE if box.home_node() == local_node().id else watch.AWAY):
            try:
                self.mailbox()  # may take a while: don't hold up the prompt for it
                self.tell()
            except Exception:  # one bad file, or a node that is off, must not end the watch
                pass

    def away(self, exc: OSError) -> None:
        """There is no list to show, but the window stays: mail can still be written."""
        why = box.gone(exc) or f"your mail can't be read: {exc.strerror or exc}"
        self.say(f'?(mail) {why}')
        # In the message pane, since the transcript is only a line or two on a small screen.
        text = (
            f'{why[0].upper()}{why[1:]}.\n\nThe list comes here by itself when it can be reached.\n'
            'You can write mail meanwhile.\n\nCtrl+Z closes this window.'
        )
        try:
            self.ctx.shell.dm_note(
                'mailmenu',
                write_handover(
                    json.dumps(
                        {
                            'head': '',
                            'rows': [],
                            'new': 0,
                            'what': 'all',
                            'user': getpass.getuser(),
                            'at': None,
                            'text': text,
                        }
                    )
                ),
            )
            self.explained = True
        except OSError:
            pass  # the same line comes up again with the next look

    # ------------------------------------------------------------------ commands
    def say(self, text: str) -> None:
        with self.lock:
            self.out.write(text + '\n')
            self.out.flush()

    def number(self, words: list[str], name: str) -> int:
        if not words or not (words[0].isascii() and words[0].isdecimal()):
            raise MailError(f'{name} needs the number of a message')
        return int(words[0])

    def do_read(self, words: list[str]) -> None:
        self.read(self.number(words, 'read'))

    def read(self, n: int) -> None:
        mailbox = self.having(n)
        text = mailbox.text(n)
        mailbox.seen(n)
        self.reading = self.at = n
        self.tell(text)

    def do_next(self, words: list[str]) -> None:
        new = self.mailbox().unread() - self.marked
        if not new:
            self.say('No more new mail.')
            return
        self.read(min(new))

    def write(self, to: str, subject: str = '', quoted: str = '', ready: bool = False) -> None:
        self.ctx.shell.dm_note(
            'mail',
            json.dumps(
                {
                    'folder': names.for_other_nodes(str(box.desk().path)),
                    'to': to,
                    'subject': subject,
                    'quoted': quoted,
                    'ready': ready,
                }
            ),
        )

    def do_write(self, words: list[str]) -> None:
        if not words:
            raise MailError('write needs the name of a user')
        self.write(post.find(words[0]), ' '.join(words[1:]))

    def do_reply(self, words: list[str]) -> None:
        n = self.number(words, 'reply')
        self.write(*post.answer(n, self.having(n)))

    def do_forward(self, words: list[str]) -> None:
        n = self.number(words, 'forward')
        if len(words) < 2:
            raise MailError('forward needs a number and the name of a user')
        to = post.find(words[1])
        self.write(to, *post.passed_on(n, self.having(n)), ready=True)

    def do_delete(self, words: list[str]) -> None:
        self.number(words, 'delete')
        for w in words:
            n = self.number([w], 'delete')
            self.having(n)
            self.marked.add(n)

    def do_undelete(self, words: list[str]) -> None:
        self.number(words, 'undelete')
        for w in words:
            n = self.number([w], 'undelete')
            if n not in self.marked:
                raise MailError(f'message {n} is not marked D')
            self.marked.discard(n)

    def do_find(self, words: list[str]) -> None:
        if not words:
            raise MailError('find needs a word to look for')
        self.what, self.word, self.found = 'find', ' '.join(words), {}
        n = len(self.listed(self.mailbox(), set()))
        self.say(
            f'{n or "No"} message{"" if n == 1 else "s"} with {self.word}.'
            + ('  LIST shows them all again.' if n else '')
        )
        if not n:
            self.what = 'all'

    def do_list(self, words: list[str]) -> None:
        option = words[0].lower() if words else '-all'
        if option not in ('-all', '-new') or len(words) > 1:
            raise MailError('say list -all or list -new')
        self.what = option[1:]
        if self.what == 'new' and not self.mailbox().unread():
            self.say('No new mail.')
            self.what = 'all'

    def do_do(self, words: list[str]) -> None:
        if not words:
            raise MailError('do needs the name of a file')
        with open(self.ctx.path(' '.join(words)), encoding='utf-8', errors='replace') as f:
            lines = f.read(1_000_000).split('\n')
        # in a piece cut out of a transcript, what has no prompt was said, not typed
        if any(line.startswith(PROMPT) for line in lines):
            lines = [line[len(PROMPT) :] for line in lines if line.startswith(PROMPT)]
        if self.deep >= DEEPEST:
            raise MailError('the DO files call each other')
        self.deep += 1
        try:
            for line in lines:
                if line.strip() and not line.lstrip().startswith('#'):
                    self.say(PROMPT + in_full(line))
                    if not self.command(line):
                        raise MailError(f'{" ".join(words)} stopped there')
        finally:
            self.deep -= 1

    deep = 0

    def do_help(self, words: list[str]) -> None:
        self.ctx.shell.run_toplevel('help mail')

    def do_quit(self, words: list[str]) -> None:
        if [w.lower() for w in words] not in ([], ['-keep']):
            raise MailError('say quit, or quit -keep to keep the mail marked D')
        if not words and self.marked:
            mailbox = self.mailbox()
            for n in sorted(self.marked & mailbox.numbers()):
                mailbox.delete(n)
        raise Quit

    def command(self, line: str) -> bool:
        """Do one line.  False if it didn't work."""
        name, *words = in_full(line).split() or ['']
        if not name:
            return True
        name = name.lower()
        try:
            if wrong := trouble(line):
                raise MailError(wrong)
            with self.lock:
                getattr(self, f'do_{name}')(words)
                try:
                    self.tell()
                except Away:
                    if name not in ('write', 'help'):  # those work without the list
                        raise
            return True
        except MailError as exc:
            self.say(f'?(mail) {exc}')
        except OSError as exc:
            self.say(
                f'?(mail) {box.gone(exc)}'
                if box.gone(exc)
                else f'?(mail) {exc.strerror or exc}'
                + (f': "{names.to_aegis(str(exc.filename))}"' if exc.filename else '')
            )
        return False

    # ------------------------------------------------------------------
    def run(self) -> None:
        mount.telling = None  # the window has its own way to say that a node is off
        if box.home_node() != local_node().id:
            self.say(f'Your mail is on //node_{box.home_node()}.')
        try:
            mailbox = self.mailbox()
            numbers, new = mailbox.numbers(), mailbox.unread()
            self.at = max(new or numbers, default=None)
            self.say(
                f'{len(numbers) or "No"} message{"" if len(numbers) == 1 else "s"}, {len(new)} new.'
            )
            self.tell()
        except Away:
            self.away(OSError(errno.ENOTCONN, ''))
        except OSError as exc:
            self.away(exc)
        threading.Thread(target=self.look, name='look', daemon=True).start()
        try:
            while True:
                try:
                    with self.lock:
                        self.out.write(PROMPT)
                        self.out.flush()
                    line = self.ctx.stdin.readline()
                    if not line:  # Ctrl+Z
                        return
                    self.command(line)
                except KeyboardInterrupt:
                    self.say('')
        except Quit:
            pass
        finally:
            self.over.set()
