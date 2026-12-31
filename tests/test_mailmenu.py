"""The Mail> prompt without its window: what each command says, and what it
tells the DM to show."""

import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from letters import put

from idaios.aegis import names
from idaios.mail import box
from idaios.mail.menu import PROMPT, Menu


class Prompt:
    """The menu, with this test as its pad and its DM."""

    def __init__(self, folder):
        self.notes, self.commands = [], []
        shell = SimpleNamespace(
            dm_note=self.note,
            dm_command=self.commands.append,
            run_toplevel=self.commands.append,
        )
        self.stdout = io.StringIO()
        self.ctx = SimpleNamespace(
            shell=shell,
            stdout=self.stdout,
            stdin=io.StringIO(),
            path=lambda name: str(folder / name),
        )
        self.menu = Menu(self.ctx)

    def note(self, kind, text):
        if kind == 'mailmenu':  # it names a file
            text = Path(names.to_linux(text, '/', '/')).read_text() if '\n' not in text else text
        self.notes.append((kind, json.loads(text)))

    def __call__(self, line):
        """What it says to a line."""
        before = len(self.stdout.getvalue())
        self.menu.command(line)
        return self.stdout.getvalue()[before:].strip()

    def shown(self):
        """What the DM was last told of the list."""
        return next(what for kind, what in reversed(self.notes) if kind == 'mailmenu')

    def numbers(self):
        return [n for n, _ in self.shown()['rows']]

    def run(self, typed):
        self.ctx.stdin = io.StringIO(typed)
        self.menu.run()
        return self.stdout.getvalue()


@pytest.fixture
def mail(folder, tmp_path):
    p = Prompt(tmp_path)
    yield p
    p.menu.over.set()


def test_find(mail):
    assert mail('find STABILIZERS') == '1 message with STABILIZERS.  LIST shows them all again.'
    assert mail.numbers() == [2] and mail.shown()['what'] == 'find'
    assert mail('find no such words') == 'No messages with no such words.'
    assert mail.numbers() == [4, 3, 2, 1] and mail.shown()['what'] == 'all'
    assert mail('find') == '?(mail) find needs a word to look for'


def test_list(mail):
    assert mail('list -new') == ''
    (new,) = mail.numbers()
    assert mail('next') == '' and mail.shown()['new'] == 0
    assert mail.numbers() == [new]  # it stays until the next command
    assert mail('list -new') == 'No new mail.' and mail.shown()['what'] == 'all'
    assert mail('next') == 'No more new mail.'
    assert mail('list -old').startswith('?(mail) ')
    assert mail('list -all -new') == '?(mail) say list -all or list -new'


def test_what_a_command_needs(mail):
    assert mail('read') == '?(mail) read needs the number of a message'
    assert mail('delete one') == '?(mail) delete needs the number of a message'
    assert mail('reply ²') == '?(mail) reply needs the number of a message'
    assert mail('forward 2') == '?(mail) forward needs a number and the name of a user'
    assert mail('write') == '?(mail) write needs the name of a user'
    assert mail('do') == '?(mail) do needs the name of a file'
    assert mail('quit now') == '?(mail) say quit, or quit -keep to keep the mail marked D'
    assert mail('   ') == '' and not mail.notes


def test_writing(mail):
    mail('write grant Two words')
    mail('reply 2')
    mail('forward 2 grant')
    one, two, three = (what for kind, what in mail.notes if kind == 'mail')
    assert (one['to'], one['subject'], one['ready']) == ('grant', 'Two words', False)
    assert two['subject'].startswith('Re: ') and not two['ready']
    assert three['subject'].startswith('Fwd: ') and three['ready']


def test_marks_go_at_quit(mail, folder):
    mail('delete 1 3')
    mail('undelete 1')
    assert mail('delete 4 99') == '?(mail) there is no message 99'
    assert mail('undelete 2') == '?(mail) message 2 is not marked D'
    (folder / '4').unlink()  # in another window, meanwhile
    mail.run('quit\n')
    assert box.mine().numbers() == {1, 2}


def test_marks_that_are_kept(mail, folder):
    mail.run('delete 1\nquit -keep\n')
    assert (folder / '1').exists()


def test_the_start_and_ctrl_z(mail, folder):
    said = mail.run('help\n')
    assert said.startswith('4 messages, 1 new.\n') and said.count(PROMPT) == 2
    assert mail.shown()['at'] == 4 and mail.commands == ['help mail']
    assert (folder / '1').exists()


def test_no_mail_and_one_message(me, tmp_path):
    assert Prompt(tmp_path).run('').startswith('No messages, 0 new.\n')
    put(tmp_path / 'user_data/mail', 1, 'One', 'text', False, 0)
    assert Prompt(tmp_path).run('').startswith('1 message, 0 new.\n')


def test_the_list_is_only_sent_when_it_changes(mail):
    mail.menu.tell()
    mail.menu.tell()
    assert len(mail.notes) == 1


def test_a_message_that_goes_while_it_is_listed(mail, monkeypatch):
    real = box.Box.message

    def gone(self, number):
        if number == 3:
            raise FileNotFoundError
        return real(self, number)

    monkeypatch.setattr(box.Box, 'message', gone)
    mail.menu.tell()
    assert mail.numbers() == [4, 2, 1]


def test_the_home_node_goes_away_and_comes_back(mail, monkeypatch):
    real = box.mine

    def off():
        raise OSError(107, 'not connected')

    monkeypatch.setattr(box, 'mine', off)
    monkeypatch.setattr(box, 'home_node', lambda: '9e00')
    off_said = 'your mail is on //node_9e00, which does not answer'
    assert mail('read 2') == f'?(mail) {off_said}'
    mail.run('')
    assert f'?(mail) {off_said}' in mail.stdout.getvalue()
    shown = mail.shown()
    assert shown['rows'] == [] and shown['text'].startswith('Your mail is on //node_9e00')
    monkeypatch.setattr(box, 'local', real)
    assert mail('write grant') == ''  # that works without the list
    monkeypatch.setattr(box, 'mine', real)
    mail.menu.over.clear()
    mail.menu.tell()
    assert mail.numbers() == [4, 3, 2, 1] and mail.shown()['text'] == ''
