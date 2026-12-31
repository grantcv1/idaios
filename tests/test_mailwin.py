"""The mail window (MAIL -MENU): the boxes and keys, what is typed, and what
is drawn in which colour."""

import getpass
import itertools
import os
import time

import pygame
import pytest
from driver import CTRL, SHIFT, F, Mouse
from letters import put

from idaios.dm.mailwin import BOXES, MailWindow
from idaios.mail import box, words
from idaios.mail.menu import Menu
from idaios.net import peers


def opened(d):
    d.type('mail -menu\n')
    assert d.wait(
        lambda: (
            isinstance(d.dm.cur, MailWindow) and d.dm.cur.rows and d.dm.cur.inp.prompt == 'Mail> '
        )
    )
    return d.dm.cur


@pytest.fixture
def d(folder, start):
    return start()


def said(d, line, n=1):
    """Wait for a line in the transcript and the next prompt."""
    w = d.dm.cur
    assert d.wait(
        lambda: w.transcript.lines.count(line) >= n and w.inp.prompt == 'Mail> ' and not w.waiting
    ), w.transcript.lines
    return w


def test_arrows_choose_and_return_reads(d, folder):
    w = opened(d)
    assert w.transcript.lines[0] == '4 messages, 1 new.' and w.title() == 'MAIL'
    assert [n for n, _ in w.rows] == [4, 3, 2, 1] and w.selected == 4 and '*' in w.rows[0][1]
    d.key(pygame.K_DOWN)
    d.key(pygame.K_DOWN)
    assert w.selected == 2
    d.type('\n')
    said(d, 'Mail> REAd 2')
    assert d.wait(lambda: 'stabilizers first' in w.text_pad.lines)
    assert w.text_pad.lines[3] == 'Subject:  Parts list for the keypad' and w.new == 1
    d.key(pygame.K_UP)
    d.key(pygame.K_UP)
    d.key(pygame.K_UP)
    d.type('\n')
    said(d, 'Mail> REAd 4')
    assert (
        d.wait(lambda: w.new == 0) and not (folder / '.new/4').exists() and '*' not in w.rows[0][1]
    )


def test_soft_keys_become_typed_commands(d, folder):
    w = opened(d)
    d.key(F[1], CTRL)
    said(d, 'Mail> Next')
    assert 'It took 41 minutes.' in w.text_pad.lines
    d.key(F[1], CTRL)
    said(d, 'No more new mail.')
    d.key(pygame.K_DOWN)
    d.key(F[5], CTRL)
    said(d, 'Mail> DElete 3')
    assert (
        d.wait(lambda: w.rows[1][1].startswith('D')) and w.selected == 2 and (folder / '3').exists()
    )
    d.type('undelete 3\n')
    said(d, 'Mail> Undelete 3')
    assert d.wait(lambda: not w.rows[1][1].startswith('D'))
    d.key(F[6], CTRL)
    assert w.in_pad.lines == ['find ']
    d.type('KEYPAD\n')
    said(d, '1 message with KEYPAD.  LIST shows them all again.')
    assert d.wait(lambda: [n for n, _ in w.rows] == [2])
    d.key(F[7], CTRL)
    said(d, 'Mail> List -All')
    assert d.wait(lambda: len(w.rows) == 4)
    d.key(F[7], CTRL)
    said(d, 'No new mail.')
    d.key(F[8], CTRL)
    assert d.wait(lambda: w not in d.dm.windows) and len(box.Box(folder).numbers()) == 4


def test_a_command_with_no_number_is_about_the_selected_message(d, folder):
    w = opened(d)
    d.key(pygame.K_DOWN)
    d.type('delete\n')
    said(d, 'Mail> DElete 3')
    d.type('delete 1 2\n')
    said(d, 'Mail> DElete 1 2')
    d.type('quit\n')
    assert d.wait(lambda: w not in d.dm.windows)
    assert box.Box(folder).numbers() == {4} and not isinstance(d.dm.cur, MailWindow)


def test_exit_quits_and_abort_deletes_nothing(d, folder):
    w = opened(d)
    d.type('delete 1\n')
    said(d, 'Mail> DElete 1')
    d.key(F[11], SHIFT)
    assert d.wait(lambda: w not in d.dm.windows) and (folder / '1').exists()
    w = opened(d)
    d.type('delete 1\n')
    said(d, 'Mail> DElete 1')
    d.key(F[11])
    assert d.wait(lambda: w not in d.dm.windows) and not (folder / '1').exists()


def test_a_command_needs_only_as_many_letters_as_tell_it_from_the_others(d):
    w = opened(d)
    d.type('rea 2\n')
    said(d, 'Mail> REAd 2')
    assert d.wait(lambda: 'stabilizers first' in w.text_pad.lines)
    d.type('DEL\n')
    said(d, 'Mail> DElete 2')
    d.type('f ribbon\n')
    said(d, 'Mail> f ribbon')
    said(d, '?(mail) "f" can be FOrward or FInd')
    d.type('li -n\n')
    said(d, 'Mail> List -New')
    d.type('q -k\n')
    assert d.wait(lambda: w not in d.dm.windows)


def test_a_file_of_short_commands_is_shown_in_full(d, tmp_path):
    w = opened(d)
    (tmp_path / 'short.do').write_text('de 1\nu 1\n')
    d.type('do short.do\n')
    said(d, 'Mail> DO short.do')
    said(d, 'Mail> DElete 1')
    said(d, 'Mail> Undelete 1')
    assert not any(line.startswith('D') for _, line in w.rows)


def test_ctrl_shift_writes_out_what_is_typed(d):
    w = opened(d)
    d.type('qu -k')
    d.key(pygame.K_LCTRL, CTRL)
    assert w.in_pad.lines == ['qu -k']
    d.key(pygame.K_LSHIFT, CTRL | SHIFT)
    assert w.in_pad.lines == ['Quit -Keep'] and w.inp.col == 10 and w in d.dm.windows
    d.key(pygame.K_F6)  # LINE DEL
    d.type('fo 2 gr')
    d.key(pygame.K_LEFT, times=3)
    d.key(pygame.K_LSHIFT, SHIFT)
    d.key(pygame.K_LCTRL, CTRL | SHIFT)
    assert w.in_pad.lines == ['FOrward 2 gr'] and w.inp.col == 9


def test_ctrl_shift_says_what_an_unclear_command_can_be(d):
    w = opened(d)
    d.type('d 3')
    d.key(pygame.K_LSHIFT, CTRL | SHIFT)
    assert w.in_pad.lines == ['d 3'] and d.dm.dm_output == '"d" can be DElete or DO'


def test_ctrl_shift_does_nothing_in_a_shell(d):
    d.type('ld -a')
    d.key(pygame.K_LSHIFT, CTRL | SHIFT)
    assert d.dm.cur.in_pad.lines == ['ld -a']


def test_every_command_can_be_told_from_the_others():
    assert [words.spelled(w, words.COMMANDS) for w in words.COMMANDS] == [
        'REAd', 'Next', 'REPly', 'Write', 'FOrward', 'DElete',
        'Undelete', 'FInd', 'List', 'DO', 'Help', 'Quit',
    ]  # fmt: skip
    assert all(hasattr(Menu, f'do_{w}') for w in words.COMMANDS)


def test_a_pick_leaves_what_is_half_typed(d):
    w = opened(d)
    d.type('find ri')
    d.key(F[1], CTRL)
    said(d, 'Mail> Next')
    assert w.in_pad.lines == ['find ri'] and w.inp.col == 7
    d.type('bbon\n')
    said(d, '1 message with ribbon.  LIST shows them all again.')


def test_answering_and_passing_on(d, folder):
    w = opened(d)
    d.type('reply 2\n')
    assert d.wait(lambda: getattr(d.dm.cur, 'pad', None) and d.dm.cur.pad.mail)
    assert d.dm.cur.pad.lines[:2] == ['To:       grant', 'Subject:  Re: Parts list for the keypad']
    assert w in d.dm.windows and w.on_screen
    d.key(F[11], SHIFT)
    d.dm.show(w)
    d.type('forward 2 grant\n')
    assert d.wait(lambda: getattr(d.dm.cur, 'pad', None) and d.dm.cur.pad.mail)
    lines = d.dm.cur.pad.lines
    assert (
        lines[1] == 'Subject:  Fwd: Parts list for the keypad'
        and '> Node:     //node_32d8' in lines
    )
    d.key(F[11])
    d.type('y\n')
    assert d.wait((folder / '5').exists)
    assert d.wait(lambda: len(w.rows) == 5 and w.new == 2, 8)  # it comes into the list by itself


def test_do_runs_a_piece_of_a_transcript(d, folder, tmp_path):
    w = opened(d)
    (tmp_path / 'cleanup.do').write_text('4 messages, 1 new.\nMail> delete 1\nMail> delete 3\n')
    (tmp_path / 'plain.do').write_text('# no prompts\nundelete 1\nread 99\ndelete 2\n')
    d.type('do cleanup.do\n')
    said(d, 'Mail> DElete 3')
    d.type('do ~/plain.do\n')
    said(d, '?(mail) ~/plain.do stopped there')
    assert '?(mail) there is no message 99' in w.transcript.lines
    assert d.wait(lambda: [n for n, s in w.rows if s.startswith('D')] == [3])
    (tmp_path / 'loop.do').write_text('do loop.do\n')
    d.type('do loop.do\n')
    said(d, '?(mail) the DO files call each other')


def test_what_goes_wrong_is_said(d):
    opened(d)
    d.type('frobnicate\n')
    said(d, '?(mail) "frobnicate" - not a mail command.  HELP lists them')
    d.type('undelete 2\n')
    said(d, '?(mail) message 2 is not marked D')
    d.type('write nobody\n')
    said(d, '?(mail) "nobody" - no such user.  Mail goes to grant')
    d.type('do nosuch.do\n')
    w = said(d, 'Mail> DO nosuch.do')
    assert any('No such file' in s for s in w.transcript.lines)
    d.key(pygame.K_q, CTRL)
    assert d.wait(lambda: w.inp.prompt == 'Mail> ') and w.session


def test_the_message_can_be_searched_copied_and_not_changed(d):
    w = opened(d)
    d.type('read 2\n')
    said(d, 'Mail> REAd 2')
    d.cmd('/stabil/')
    assert w.active is w.text and w.text_pad.line(w.text.line) == 'stabilizers first'
    d.cmd('dr; tr; echo')
    d.key(pygame.K_c, CTRL)
    assert d.dm.buffers[''] == 'stabilizers first'
    d.type('x')
    assert (
        "can't be changed" in d.dm.dm_output and w.text_pad.line(w.text.line) == 'stabilizers first'
    )
    d.key(pygame.K_TAB)
    assert w.active is w.out
    d.key(pygame.K_TAB)
    assert w.active is w.inp


def test_the_mouse(d, tmp_path):
    w, m = opened(d), Mouse(d)
    area = d.dm.parts(w)[1]
    row = lambda i: (area.x + 60, area.y + w.list_y + i * w.ch + 3)
    m.click(row(2))
    assert w.selected == 2 and 'Mail> REAd 2' not in w.transcript.lines
    m.click(row(2))
    said(d, 'Mail> REAd 2')
    m.click(w.box_rects(area)[BOXES.index('delete')].center)
    said(d, 'Mail> DElete 2')
    with open('/tmp/parts.txt', 'w') as f:
        f.write('40 stabilizers\n')
    try:
        at = next(r for v, r in d.dm.pane_rects(w) if v is w.text)
        m.click((at.x + 20, at.y + 4 + 7 * w.ch + 3), 3)
        assert d.dm.cur is not w and d.dm.cur.pad.lines[0] == '40 stabilizers'
    finally:
        os.unlink('/tmp/parts.txt')
    assert w.active is w.inp


def test_there_is_one_mail_window(d):
    w = opened(d)
    d.cmd('icon')
    shell = next(x for x in d.dm.windows if x is not w)
    d.dm.show(shell)
    d.type('mail -menu\n')
    assert d.wait(lambda: d.dm.cur is w and w.on_screen)
    assert sum(isinstance(x, MailWindow) for x in d.dm.windows) == 1


def colors(s, r):
    r = r.clip(s.get_rect())
    return {tuple(s.get_at((x, y)))[:3] for x in range(r.x, r.right) for y in range(r.y, r.bottom)}


def test_the_list_is_in_the_edges_colour_and_the_text_is_black(d):
    w = opened(d)
    d.type('read 2\n')
    said(d, 'Mail> REAd 2')
    dm = d.dm
    dm.dm_output = ''
    dm.draw()
    ink, paper = dm.colors_of(w)
    area = dm.parts(w)[1]
    black = tuple(dm.pal.text)[:3]
    ink, paper = tuple(ink)[:3], tuple(paper)[:3]
    top = pygame.Rect(area.x, area.y, area.w, w.list_y + w.lines * w.ch)
    assert colors(dm.screen, top) == {ink, paper} and ink != black
    line = pygame.Rect(area.x + 3, area.y + w.list_y + (w.at - w.top) * w.ch, area.w - 8, w.ch)
    pixels = [
        tuple(dm.screen.get_at((x, y)))[:3]
        for x in range(line.x, line.right)
        for y in range(line.y, line.bottom)
    ]
    assert pixels.count(ink) > pixels.count(paper)  # the selected line is the other way round
    for _v, r in dm.pane_rects(w)[:2]:
        assert colors(dm.screen, r.inflate(-2, -2)) == {black, paper}


def test_the_icons_flag(d):
    w = opened(d)
    d.cmd('icon')
    dm = d.dm
    pic = lambda: pygame.image.tobytes(dm.screen.subsurface(dm.box(w)), 'RGB')
    dm.draw()
    up = pic()
    assert w.icon_label() == 'MAIL' and w.new == 1
    w.new = 0
    dm.draw()
    assert pic() != up


def test_it_fills_the_uconsoles_screen(folder, start):
    d = start(size=(640, 360))
    w = opened(d)
    assert w.rect == d.dm.win and w.out.rows == 1 and w.text.rows >= 12 and w.lines == 4
    rects = [r for _, r in d.dm.pane_rects(w)]
    assert (
        all(a.bottom <= b.y for a, b in itertools.pairwise(rects))
        and rects[-1].bottom <= w.rect.bottom
    )
    d.dm.draw()


def test_the_smallest_window_and_many_messages(d, folder):
    for n in range(5, 60):
        put(folder, n, f'Number {n}', 'x')
    w = opened(d)
    w.rect = d.dm.clamp(w, pygame.Rect(0, 0, 10, 10))
    d.dm.fit(w)
    d.dm.draw()
    assert w.text.rows >= 1
    for _ in range(40):
        d.key(pygame.K_DOWN)
    assert w.top <= w.at < w.top + w.lines
    d.dm.draw()
    at = w.selected
    put(folder, 60, 'Number 60', 'x', True)
    # the selection stays on its message
    assert d.wait(lambda: w.rows[0][0] == 60, 8) and w.selected == at


def test_no_mail(start):
    d = start()
    d.type('mail -menu\n')
    assert d.wait(
        lambda: (
            isinstance(d.dm.cur, MailWindow) and d.dm.cur.inp.prompt == 'Mail> ' and d.dm.cur.head
        )
    )
    w = d.dm.cur
    for k in (F[2], F[5], pygame.K_DOWN, pygame.K_RETURN):
        d.key(k, CTRL if k in (F[2], F[5]) else 0)
    assert w.selected is None and w.transcript.lines[0] == 'No messages, 0 new.'
    d.dm.draw()


@pytest.fixture
def cut_off(me, tmp_path, monkeypatch):
    """Moves grant's home to 9e00, which can't be reached.  Looking for that node
    takes as many seconds as it is told."""

    def go(seconds):
        user = getpass.getuser()
        for name in ('user', 'net', 'bin'):
            (tmp_path / name).mkdir()
        monkeypatch.setattr(peers, 'USER_ROOT', tmp_path / 'user')  # here, and in what is started
        monkeypatch.setattr(peers, 'NET_MOUNTS', tmp_path / 'net')
        monkeypatch.setenv('IDAIOS_USER_ROOT', str(tmp_path / 'user'))
        monkeypatch.setenv('IDAIOS_NET', str(tmp_path / 'net'))
        monkeypatch.setenv('PATH', f'{tmp_path}/bin:{os.environ["PATH"]}')
        # A real sshfs would look for the node too.  It is missing on some machines.
        for name in ('avahi-browse', 'sshfs'):
            program = tmp_path / 'bin' / name
            program.write_text(f'#!/bin/sh\nsleep {seconds} >&- 2>&-\nexit 1\n')
            program.chmod(0o755)
        with peers.changing() as data:
            data['nodes']['9e00'] = {
                'user': user,
                'host': '',
                'model': '',
                'hostkey': 'ssh-ed25519 AAAA',
                'userkey': 'ssh-ed25519 AAAA',
            }
            data['homes'][user] = {'id': '9e00', 'path': '/home/grant', 'since': 1}

    return go


def test_the_window_works_when_its_node_does_not_answer(cut_off, start):
    d = start(size=(640, 360))
    cut_off(0)
    d.type('mail -menu\n')
    assert d.wait(
        lambda: isinstance(d.dm.cur, MailWindow) and d.dm.cur.inp.prompt == 'Mail> ', 20
    ), '\n'.join(d.dm.cur.transcript.lines)
    w = said(d, '?(mail) your mail is on //node_9e00, which does not answer')
    assert 'Ctrl+Z closes this window.' in w.text_pad.lines and not w.rows
    d.type('write grant\n')
    assert d.wait(lambda: d.dm.cur is not w)  # a pad to write in
    d.dm.cur = w
    d.key(pygame.K_z, CTRL)
    assert w not in d.dm.windows


def test_ctrl_z_does_not_wait_for_the_program(cut_off, start):
    d = start()
    cut_off(30)
    d.type('mail -menu\n')
    assert d.wait(
        lambda: (
            isinstance(d.dm.cur, MailWindow)
            and d.dm.cur.transcript.lines == ['Your mail is on //node_9e00.']
        )
    ), d.dm.cur.transcript.lines
    w = d.dm.cur
    began = time.monotonic()
    d.key(pygame.K_z, CTRL)
    assert w not in d.dm.windows and time.monotonic() - began < 3


def test_ctrl_z_closes_a_window_whose_program_has_ended(start):
    d = start()
    d.dm.execute('cp /bin/false')
    w = d.dm.cur
    assert d.wait(lambda: w.session is None)
    assert w in d.dm.windows
    d.key(pygame.K_z, CTRL)
    assert w not in d.dm.windows


def test_only_in_a_pad(me, sh):
    sh('mail -menu')
    assert '-MENU is an IdaiOS window' in sh.errors


def test_ctrl_e_leaves_the_transcript_and_return_brings_the_mail_back(d):
    w = opened(d)
    panes, rows = list(w.panes), w.out.rows
    d.ctrl('e')
    assert w.bare and w.out.rows > rows and w.active is w.inp and w.text not in w.panes
    d.type('read\n')  # no message is in sight, so it needs a number
    said(d, 'Mail> REAd')
    assert any('needs the number' in line for line in w.transcript.lines)
    d.type('read 2\n')
    said(d, 'Mail> REAd 2')
    n = len(w.transcript.lines)
    assert w.bare
    d.type('\n')
    assert not w.bare and w.panes == panes and w.out.rows == rows
    assert len(w.transcript.lines) == n and w.selected == 2
