"""Mail: the mailbox, the MAIL command, waiting for a node that is off, and
what the DM does.  (Between simulated nodes: tests/two_nodes/nodes.sh.)"""

import io
import json
import os
import re
import time

import pytest

from test_network import KEY, net, record  # noqa: F401

from idaios.aegis import main
from idaios.mail import MailError, box, post, watch
from idaios.net import peers, remote


@pytest.fixture
def me(tmp_path, monkeypatch):
    """The account grant, with its home here."""
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('LOGNAME', 'grant')
    monkeypatch.setenv('IDAIOS_NODE_ID', '7ffa')
    monkeypatch.setenv('IDAIOS_ETC', str(tmp_path / 'etc'))
    monkeypatch.setenv('IDAIOS_SSH', str(tmp_path / '.ssh' / 'idaios'))
    tried = []
    monkeypatch.setattr(post, 'keep_trying', lambda: tried.append(1))
    return tried


@pytest.fixture
def away(me, net, tmp_path, monkeypatch):  # noqa: F811
    """grant's home is on 9e00.  ``away["error"]`` is why it doesn't take mail."""
    far = tmp_path / 'net/node-9e00/home/grant'
    far.mkdir(parents=True)
    (tmp_path / 'user').mkdir()
    peers.set_home('9e00', 'grant', '/home/grant')
    state = {'error': '', 'tried': me, 'calls': 0, 'home': far}

    def ask(nid, argv, timeout=10, data=''):
        assert (nid, argv) == ('9e00', ['--net-mail'])
        state['calls'] += 1
        if state['error']:
            raise remote.NetError(state['error'])
        return {'number': box.Box(far / 'user_data/mail').file(json.loads(data))}

    monkeypatch.setattr(remote, 'ask', ask)
    return state


def mailbox(tmp_path):
    return tmp_path / 'user_data/mail'


# ------------------------------------------------------------------ to yourself
def test_a_job_mails_its_result(me, sh, tmp_path):
    assert sh('args "3 files built" | mail grant -s "Build done"') == 'Sent to grant.\n'
    text = (mailbox(tmp_path) / '1').read_text()
    assert re.fullmatch(
        r'From:     grant\nTo:       grant\nDate:     \w+day, \w+ \d+, \d{4}  '
        r'\d+:\d\d [AP]M\nSubject:  Build done\nNode:     //node_7ffa\n\n3 files built\n',
        text,
    )
    assert os.stat(mailbox(tmp_path)).st_mode & 0o777 == 0o700
    assert not post.waiting() and not me


def test_listing_reading_and_deleting(me, sh, tmp_path):
    assert sh('mail') == 'No new mail.\n'
    assert sh('mail -all') == 'No mail.\n'
    for s in ('one', 'two', 'three'):
        sh(f'args {s} | mail grant -s {s}')
    out = sh('mail').splitlines()
    assert [ln.split()[0] for ln in out] == ['No', '3', '2', '1', '3']
    assert (
        out[1].split()[1] == 'grant'
        and 'node' not in out[1]
        and out[-1] == '3 new.  MAIL 3 reads one.'
    )
    assert sh('mail 2').endswith('Subject:  two\nNode:     //node_7ffa\n\ntwo\n')
    assert 'two' not in sh('mail')
    listing = sh('mail -all')
    assert '*  3' in listing and '   2 ' in listing and listing.endswith('3 in all, 2 new (*).\n')
    sh('mail -dl 3 -nq')
    assert not (mailbox(tmp_path) / '3').exists() and '1 new.' in sh('mail')
    sh('args x | mail grant -s four')
    assert (mailbox(tmp_path) / '4').exists()  # a number is not used again
    sh('mail 3')
    assert 'no message 3' in sh.errors
    # only the messages, not our own files
    assert sh('fpat ~/user_data/mail/?* -p four').count('four') == 1


def test_deleting_asks(me, sh, tmp_path):
    sh('args a | mail grant -s a; args b | mail grant -s b')
    sh.shell.tty_in = io.StringIO('n\ny\n')
    sh('mail -dl 1 2')
    assert 'Delete message 1, "a" ?' in sh.errors
    assert {p.name for p in mailbox(tmp_path).iterdir() if p.name[0] != '.'} == {'1'}


def test_who_can_be_written_to(me, sh):
    assert sh('args a | mail gra -s x') == 'Sent to grant.\n'  # the beginning will do
    sh('args a | mail rex -s x')
    assert '"rex" - no such user.  Mail goes to grant' in sh.errors
    sh('args a | mail sue@example.com')
    assert 'user name' in sh.errors
    sh('mail grant < /dev/null')
    assert 'nothing to send' in sh.errors
    sh('mail grant hello there')
    assert 'one user' in sh.errors
    sh('mail -all -waiting')
    assert 'one thing' in sh.errors


def test_a_subject_cannot_add_lines_at_the_top(me, tmp_path):
    post.send('grant', 'a\nFrom: rex', '\x07hi')
    head, body = box.parse((mailbox(tmp_path) / '1').read_text())
    assert head['from'] == 'grant' and head['subject'] == 'a From: rex'


def test_a_message_from_version_0_19(me, sh, tmp_path):
    """It gave the node after the user's name."""
    box.mine().make()
    (mailbox(tmp_path) / '1').write_text(
        'From:     grant  (//node_32d8)\nTo:       grant\n'
        'Date:     Sunday, December 6, 2026  9:04 PM\nSubject:  Job\n\ndone\n'
    )
    assert 'node' not in sh('mail -all').splitlines()[1]
    assert post.answer(1, box.mine())[0] == 'grant'


def test_too_long(me):
    with pytest.raises(MailError, match='too long'):
        post.put('grant', '', 'x' * (box.LONGEST + 1))


def test_dates():
    when = time.mktime((2026, 12, 6, 21, 4, 0, 0, 0, -1))
    assert box.long_date(when) == 'Sunday, December 6, 2026  9:04 PM'
    assert box.short_date(when - 9e7) == 'Dec  5, 2025' or box.short_date(1e9)[-4:] == '2001'
    assert re.fullmatch(r'\w{3} [ \d]\d:\d\d [AP]M', box.short_date(time.time()))


# ------------------------------------------------------------------ between nodes
def test_mail_goes_to_the_home_node(away, sh, tmp_path):
    assert sh('args done | mail grant -s Job') == 'Sent to grant.\n'
    assert 'Node:     //node_7ffa\n' in (away['home'] / 'user_data/mail/1').read_text()
    assert not (mailbox(tmp_path) / '1').exists()


def test_mail_waits_for_a_node_that_is_off(away, sh):
    away['error'] = '//node_9e00 does not answer'
    out = sh('args a | mail grant -s a; args b | mail grant -s b')
    assert out.count('//node_9e00 does not answer.  The mail waits here and goes by itself.') == 2
    assert away['tried'] == [1, 1] and away['calls'] == 2  # the second time, once for both
    out = sh('mail -waiting')
    assert out.count('//node_9e00 does not answer') == 1 and out.count('grant') == 2
    away['error'] = ''
    post.wait_and_send()
    assert not post.waiting() and 'No mail' in sh('mail -waiting')
    assert 'Subject:  a' in (away['home'] / 'user_data/mail/1').read_text()  # in the order written


def test_an_answer_that_got_lost_does_not_send_twice(away):
    item = post.put('grant', 'once', 'x')
    there = box.Box(away['home'] / 'user_data/mail')
    assert there.file(item) == 1
    post.push()
    assert there.numbers() == {1} and not post.waiting()


def test_an_older_version_there(away, sh):
    away['error'] = '//node_9e00 needs IdaiOS 0.5 or later'
    assert 'needs IdaiOS 0.19 or later' in sh('args a | mail grant -s a')


def test_a_login_name_that_differs(me, net, monkeypatch):  # noqa: F811
    """On the Jetson the account may be called something else."""
    peers.merge(
        [record('32d8', user='grantcv1')],
        homes={
            'grantcv1': {'id': '32d8', 'path': '/home/grantcv1'},
            'rex': {'id': '32d8', 'path': '/home/rex'},
        },
    )
    assert post.addressees() == {'grant': '7ffa', 'grantcv1': '32d8'}  # not rex: that is step two
    assert post.find('grantc') == 'grantcv1' and post.find('grant') == 'grant'
    with pytest.raises(MailError, match='could be grant or grantcv1'):
        post.find('gran')


def test_what_another_node_may_bring(me, monkeypatch, capsys, tmp_path):
    good = {
        'id': '1-a',
        'node': '32d8',
        'to': 'grant',
        'subject': 'a\nb',
        'date': time.time(),
        'body': 'x\n',
    }

    def bring(item):
        monkeypatch.setattr(
            'sys.stdin', io.StringIO(item if isinstance(item, str) else json.dumps(item))
        )
        return main.main(['--net-mail'])

    assert bring(good) == 0 and json.loads(capsys.readouterr().out) == {'number': 1}
    assert 'Subject:  a b\n' in (mailbox(tmp_path) / '1').read_text()
    for bad in (
        'nonsense',
        [],
        good | {'node': 'x)\nFrom: y'},
        good | {'to': 'rex'},
        good | {'date': 'now'},
        {k: v for k, v in good.items() if k != 'body'},
    ):
        assert bring(bad) == 3
    peers.merge([record('9e00')])
    peers.set_home('9e00', 'grant', '/home/grant')
    assert bring(good | {'id': '2'}) == 3 and 'moved to //node_9e00' in capsys.readouterr().err
    assert box.Box(mailbox(tmp_path)).numbers() == {1}


# ------------------------------------------------------------------ watching
def test_the_watch(me, tmp_path, monkeypatch):
    post.send('grant', 'before', 'x')
    w = watch.Watch()
    w.look()
    assert w.unread == 1 and w.news.empty()  # there already at log-in: only the sign
    post.send('grant', 'Lunch?', 'x')
    w.look()
    assert w.unread == 2 and w.news.get_nowait() == 'Mail from grant: Lunch?'
    for _ in range(5):
        post.send('grant', '', 'x')
    w.look()
    assert w.news.get_nowait() == '5 new messages.' and w.news.empty()
    monkeypatch.setattr(box, 'mine', lambda: (_ for _ in ()).throw(OSError()))
    w.look()
    assert w.unread == 0


# ------------------------------------------------------------------ on the screen
pygame = pytest.importorskip('pygame')
from test_pads import SHIFT, F, make  # noqa: E402
from test_status import ink, later  # noqa: E402


@pytest.fixture
def d(me, tmp_path, monkeypatch):
    drv = make(tmp_path, monkeypatch)
    assert drv.prompt()
    yield drv
    drv.dm.end_session()
    pygame.quit()


def pad(d):
    p = getattr(d.dm.cur, 'pad', None)
    return p if p is not None and p.mail else None


def test_write_send_and_read(d, tmp_path):
    d.type('mail grant\n')
    assert d.wait(lambda: pad(d))
    assert d.lines == ['To:       grant', 'Subject:  ', '', ''] and d.at == (1, 10)
    d.type('Lunch?\n\nAt noon.')
    d.key(F[11])
    assert d.dm.dm_prompt == 'Send this? (y/n) '
    d.type('n\n')
    assert pad(d) and 'still open' in d.dm.dm_output
    d.key(F[11])
    d.type('y\n')
    assert pad(d) is None
    assert d.wait(lambda: d.dm.dm_output == 'Sent to grant.')
    names = {p.name for p in mailbox(tmp_path).iterdir()}
    assert '1' in names and not any(n.startswith('draft') for n in names)
    assert (
        (mailbox(tmp_path) / '1')
        .read_text()
        .endswith('Subject:  Lunch?\nNode:     //node_4e0\n\nAt noon.\n')
    )
    d.dm.mail.known = set()
    d.dm.mail.look()
    later(d.dm)
    assert d.dm.dm_output == 'Mail from grant: Lunch?' and d.dm.status.mail == 1
    d.type('mail 1\n')
    assert d.wait(lambda: d.dm.cur.title().endswith('user_data/mail/1'))
    assert d.dm.cur.pad.readonly
    d.key(F[11])
    d.dm.mail.look()
    d.dm.pump()
    assert d.dm.status.mail == 0


def test_answer(d, tmp_path):
    post.send('grant', 'Lunch?', 'At noon\n\nor one')
    d.type('mail -reply 1\n')
    assert d.wait(lambda: pad(d))
    assert d.lines == [
        'To:       grant',
        'Subject:  Re: Lunch?',
        '',
        '',
        '',
        '> At noon',
        '>',
        '> or one',
    ]
    assert d.at == (3, 0)
    d.key(F[11])  # nothing typed
    assert pad(d) is None and d.dm.dm_output == 'Nothing sent.'


def test_abort_and_drafts(d, tmp_path):
    d.type('mail grant -s One\n')
    assert d.wait(lambda: pad(d)) and d.at == (3, 0)
    d.type('half')
    d.key(F[11], SHIFT)
    assert d.dm.dm_prompt.startswith('Not sent.')
    d.type('n\n')
    d.key(F[10], SHIFT)
    assert d.dm.dm_output == 'Draft kept.  MAIL -DRAFT opens it.'
    d.key(F[11], SHIFT)  # saved a moment ago, but still ABORT
    assert pad(d) is None and 'MAIL -DRAFT' in d.dm.dm_output
    d.type('mail grant -s Two\n')
    assert d.wait(lambda: pad(d)) and pad(d).path.endswith('/draft2')
    d.type('x')
    d.key(F[10], SHIFT)
    d.key(F[11], SHIFT)
    d.type('mail -draft\n')
    assert d.wait(lambda: any('Two' in s for s in d.dm.transcript.lines[-3:]))
    d.type('mail -draft 1\n')
    assert d.wait(lambda: pad(d)) and d.lines[3] == 'half'
    d.key(F[11])
    d.type('y\n')
    assert d.wait(
        lambda: (mailbox(tmp_path) / '1').exists() and not (mailbox(tmp_path) / 'draft').exists()
    )
    assert (mailbox(tmp_path) / 'draft2').exists()


def test_two_new_messages_at_once_have_two_drafts(d):
    d.type('mail grant\n')
    assert d.wait(lambda: pad(d))
    first = pad(d).path
    d.cmd('tlw')
    d.type('mail grant\n')
    assert d.wait(lambda: pad(d) and pad(d).path != first)


def test_a_wrong_name_keeps_the_pad_open(d):
    d.type('mail grant -s x\n')
    assert d.wait(lambda: pad(d))
    d.cmd("1; tr; es 'xx'")
    d.key(F[11])
    assert pad(d) and '"grantxx" - no such user' in d.dm.dm_output and not d.dm.asking


def test_the_sign(d):
    dm = d.dm
    dm.dm_output = ''
    without = ink(dm)
    dm.mail.unread = 2
    dm.dirty = False
    dm.pump()
    assert dm.dirty and ink(dm) > without
    d.cmd('status')
    assert 'Mail 2' in dm.dm_output


def test_news_waits_its_turn(d):
    dm = d.dm
    dm.dm_output = 'something'
    dm.mail.news.put('Mail from rex: Hi')
    dm.pump()
    assert dm.dm_output == 'something'
    d.key(F[4], SHIFT)  # in the middle of a move
    dm.said_at -= 60
    dm.pump()
    assert dm.dm_output != 'Mail from rex: Hi'
    d.key(pygame.K_ESCAPE)
    dm.said_at -= 60
    dm.pump()
    assert dm.dm_output == 'Mail from rex: Hi'
