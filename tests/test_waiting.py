"""The DM never stands still for another node: commands wait by themselves, and you go on."""

import getpass
import os
import shutil
import threading
import time

import pygame
import pytest
from driver import SHIFT, F, Mouse, make

from idaios.aegis import names
from idaios.aegis.shell import Shell
from idaios.dm import cpscr
from idaios.dm.window import ShellWindow
from idaios.net import away, mount, peers

OFF = '//node_32d8 does not answer'


@pytest.fixture
def d(tmp_path, monkeypatch, far):
    drv = make(tmp_path, monkeypatch)
    yield drv
    drv.dm.end_session()
    # SAVE's versions are kept in a thread, which asks the node too: not in the next test
    far.answers.set()
    drv.dm.kept_versions.finish(10)
    pygame.quit()


def quick(d, line):
    """Type a command.  Whatever it needs, the DM is back at once."""
    began = time.monotonic()
    d.cmd(line)
    d.dm.draw()
    assert time.monotonic() - began < 2, line


def shoot(d, line):
    d.dm.dm_output = ''
    quick(d, 'cpo ' + line)
    assert d.wait(lambda: d.dm.dm_output and not d.dm.jobs)


def answer(far, d, off=False):
    far.off = off
    far.answers.set()
    assert d.wait(lambda: not d.dm.held)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def opened(far, d, name='notes', text='one\n'):
    """A window on a file in the home on the other node, which then says nothing more."""
    f = write(far.home / name, text)
    far.answers.set()
    d.cmd(f'ce ~/{name}')
    assert d.dm.cur.pad.path == str(f)
    far.answers.clear()
    mount._said.clear()
    return f


# ------------------------------------------------------------------ CPSCR
def test_cpscr_does_not_stop_the_screen(d, far, tmp_path):
    shoot(d, 'cpscr')
    assert 'Waiting for //node_32d8' in d.dm.dm_output
    d.type('ld')  # you go on
    assert d.dm.cur.inp.pad.lines[-1] == 'ld'
    answer(far, d)
    (made,) = (far.home / 'user_data/screens').iterdir()
    assert d.dm.dm_output == f'Screen copied to ~/user_data/screens/{made.name}'
    assert not (tmp_path / 'user_data/screens').exists()


def test_cpscr_has_the_screen_as_it_was_when_you_asked(d, far):
    assert d.prompt()
    d.dm.dm_output = ''
    before = pygame.image.tobytes(cpscr.picture(d.dm), 'RGB')
    shoot(d, 'cpscr')
    d.cmd('cp')
    answer(far, d)
    (made,) = (far.home / 'user_data/screens').iterdir()
    assert pygame.image.tobytes(pygame.image.load(made), 'RGB') == before


def test_cpscr_says_where_the_picture_went_if_the_home_is_off(d, far, tmp_path):
    shoot(d, 'cpscr')
    answer(far, d, off=True)
    (made,) = (tmp_path / 'user_data/screens').iterdir()
    assert d.dm.dm_output == f'Screen copied to {made}  ({OFF})'
    shoot(d, 'cpscr ~/desk')
    assert d.dm.dm_output == f'Screen copied to {tmp_path}/desk.png  ({OFF})'


def test_a_picture_that_still_waits_at_the_end_is_kept_here(d, far, tmp_path):
    shoot(d, 'cpscr')
    d.cmd('lo')
    (made,) = (tmp_path / 'user_data/screens').iterdir()
    assert made.read_bytes().startswith(b'\x89PNG') and not d.dm.held


# ------------------------------------------------------------------ files
def test_a_file_opens_when_its_node_answers_and_the_cursor_stays_with_you(d, far, tmp_path):
    write(far.home / 'notes', 'far away\n')
    near = write(tmp_path / 'near', 'near\n')
    quick(d, 'cv ~/notes')
    quick(d, f'ce {near}')
    d.type('x')
    answer(far, d)
    assert any(w.name().endswith('/notes') for w in d.dm.windows)
    assert d.dm.cur.pad.path == str(near)


def test_a_region_is_kept_for_the_window_that_waits(d, far):
    write(far.home / 'notes', 'far away\n')
    quick(d, '(100,100)dr; (700,500) cv ~/notes; [1,5]')
    assert not d.dm.marks
    answer(far, d)
    assert d.dm.cur.pad.lines == ['far away'] and d.dm.cur.rect.topleft == (100, 100)
    assert d.dm.cur.active.col == 4 and not d.dm.marks


def test_a_file_that_cannot_be_reached_names_the_node(d, far, tmp_path):
    quick(d, 'cv ~/notes')
    answer(far, d, off=True)
    assert OFF in d.dm.dm_output and len(d.dm.windows) == 1
    quick(d, 'ce ~/notes')
    assert d.dm.dm_output == f'New file: {tmp_path}/notes  ({OFF})'


def test_the_answer_to_a_question_is_used_once(d, far):
    write(far.home / 'notes', 'far away\n')
    d.key(F[10])
    d.type('~/notes\n')
    assert d.dm.held
    answer(far, d)
    assert d.dm.cur.pad.lines == ['far away']


def test_save_waits_with_the_changes_and_you_can_work_in_another_window(d, far):
    f = opened(far, d)
    pad = d.dm.cur.pad
    d.type('two ')
    began = time.monotonic()
    d.cmd('pw')
    assert time.monotonic() - began < 2 and pad.modified
    d.cmd('cp')
    here = d.dm.cur
    answer(far, d)
    assert f.read_text() == 'two one\n' and not pad.modified and d.dm.cur is here


def test_save_keeps_the_changes_if_the_node_is_off(d, far):
    f = opened(far, d)
    d.type('two ')
    quick(d, 'pw')
    answer(far, d, off=True)
    assert OFF in d.dm.dm_output and d.dm.cur.pad.modified and f.read_text() == 'one\n'


def test_exit_closes_only_what_is_saved(d, far):
    f = opened(far, d)
    d.type('two ')
    win = d.dm.cur
    d.key(F[11])
    assert win in d.dm.windows
    answer(far, d, off=True)
    assert win in d.dm.windows and OFF in d.dm.dm_output
    far.off = False
    away.came('32d8')
    mount._said.clear()
    d.key(F[11])
    assert d.wait(lambda: win not in d.dm.windows) and f.read_text() == 'two one\n'


def test_files_here_do_not_wait_for_a_window_on_a_node_that_is_off(d, far, tmp_path):
    opened(far, d)
    far.asked = 0
    quick(d, f'ce {write(tmp_path / "near", "near")}')
    assert d.dm.cur.pad.path == str(tmp_path / 'near') and not d.dm.held and not far.asked


def test_a_link_to_another_node_counts_as_that_node(d, far, tmp_path):
    write(far.home / 'notes', 'far away\n')
    (tmp_path / 'link').symlink_to(far.home / 'notes')
    quick(d, f'cv {tmp_path}/link')
    assert d.dm.held
    answer(far, d)
    assert d.dm.cur.pad.lines == ['far away']


def test_cut_and_paste_with_a_file(d, far, tmp_path):
    write(far.home / 'in', 'pasted')
    d.cmd(f'ce {write(tmp_path / "near", "near")}')
    quick(d, 'xp -f ~/in')
    answer(far, d)
    assert d.lines == ['pastednear']
    far.answers.clear()
    mount._said.clear()
    d.cmd('[1,1]dr; [1,7] xd -f ~/out')
    answer(far, d)
    assert (far.home / 'out').read_text() == 'pasted\n' and d.lines == ['near']


def test_pn_and_what_is_written_when_the_window_closes(d, far, tmp_path):
    win = d.dm.cur
    quick(d, 'pn ~/log')
    answer(far, d)
    assert 'Transcript kept in' in d.dm.dm_output and (far.home / 'log').exists()
    far.answers.clear()
    mount._said.clear()
    win.feed('the end\n')
    quick(d, 'wc -f')
    assert win not in d.dm.windows
    far.answers.set()
    assert d.wait(lambda: not d.dm.last_writes)
    assert 'the end' in (far.home / 'log').read_text()


def test_a_transcript_whose_node_is_off_is_kept_here(d, far, tmp_path, capsys):
    d.dm.cur.out_pad.path = str(far.home / 'log')
    d.dm.cur.feed('the end\n')
    d.dm.end_session()
    began = time.monotonic()
    d.dm.finish_writes()
    assert time.monotonic() - began < 4
    (kept,) = (tmp_path / 'user_data/dm/recover').iterdir()
    assert 'the end' in kept.read_text() and kept.name in capsys.readouterr().err


def test_the_program_of_cp_and_command_files(d, far):
    prog = write(far.home / 'prog', '#!/bin/sh\nsleep 9\n')
    prog.chmod(0o755)
    write(far.home / 'keys', 'kd ^F5 pt ke\n')
    quick(d, 'cp ~/prog')
    quick(d, 'cmdf ~/keys')
    assert len(d.dm.held) == 2
    answer(far, d)
    assert any(isinstance(w, ShellWindow) and w.program == ['~/prog'] for w in d.dm.windows)
    assert d.dm.keys.get('^F5') == 'pt'


def test_a_command_whose_window_is_closed_is_left_undone(d, far):
    opened(far, d)
    d.type('two ')
    quick(d, 'pw')
    d.cmd('wc -q')
    d.type('y\n')
    answer(far, d)
    assert 'closed' in d.dm.dm_output and (far.home / 'notes').read_text() == 'one\n'


def test_nothing_happens_while_you_answer_a_question_or_type_to_the_dm(d, far):
    write(far.home / 'notes', 'far away\n')
    quick(d, 'cv ~/notes')
    d.key(F[1])
    d.type('half a comm')
    far.answers.set()
    time.sleep(0.2)
    d.dm.pump()
    assert d.dm.held and d.dm.dm_input == 'half a comm'
    d.key(pygame.K_ESCAPE)
    d.dm.pump()
    assert not d.dm.held and d.dm.cur.pad.lines == ['far away']


def test_a_command_for_two_nodes_and_two_for_one(d, far):
    write(far.home / 'a', 'a\n')
    write(far.home / 'b', 'b\n')
    quick(d, 'cv ~/a; cv ~/b')
    quick(d, 'cv ~/a')
    assert d.dm.held[0].question is d.dm.held[1].question
    answer(far, d)
    assert sorted(w.name().rsplit('/')[-1] for w in d.dm.windows)[:2] == ['a', 'b']
    assert len(d.dm.windows) == 3


@pytest.mark.skipif(not shutil.which('cmark-gfm'), reason='needs cmark-gfm')
def test_a_click_on_a_link_does_not_wait(d, far):
    write(far.home / 'b.md', '# Second\n')
    opened(far, d, 'a.md', '[second](b.md)\n')
    far.answers.set()
    d.cmd('cv ~/a.md')
    win = d.dm.cur
    assert d.wait(lambda: 'second' in win.pad.lines[0])
    far.answers.clear()
    mount._said.clear()
    win.active.go(0, 1)
    d.dm.draw()
    x, y = d.dm.cursor_pixel(win.active)
    began = time.monotonic()
    Mouse(d).click((x + 2, y + 2))
    assert time.monotonic() - began < 2 and d.dm.held
    answer(far, d)
    assert d.dm.cur.pad.path.endswith('/b.md')


def test_file_under_the_cursor_in_a_folder_on_another_node(d, far, monkeypatch):
    write(far.home / 'a file', 'text\n')
    monkeypatch.setattr(d.dm.session, 'cwd', lambda: str(far.home))
    d.dm.cur.feed('a file\n')
    d.dm.go_view(d.dm.cur.out)
    v = d.dm.v
    v.go(next(n for n, s in enumerate(v.pad.lines) if s.endswith('a file')), 1)
    began = time.monotonic()
    d.key(F[9], SHIFT)
    assert time.monotonic() - began < 2 and d.dm.held
    answer(far, d)
    assert d.dm.cur.pad.lines == ['text']


# ------------------------------------------------------------------ names
def test_real_does_not_look_at_another_node(tmp_path, far):
    me = getpass.getuser()
    assert names.real(f'{tmp_path}/user/{me}/a/../b') == str(far.home / 'b')
    (tmp_path / 'x').symlink_to('y')
    (tmp_path / 'y').symlink_to('x')
    assert names.real(f'{tmp_path}/x') == f'{tmp_path}/x'
    assert names.real('/usr/../etc/') == os.path.realpath('/etc')
    assert not far.asked


# ------------------------------------------------------------------ at the $
def slow(seconds, off=True):
    def ensure(node):
        time.sleep(seconds)
        if off:
            raise peers.NetError(f'//node_{node} does not answer')

    return ensure


def test_a_shell_says_what_it_waits_for_but_not_at_once(monkeypatch):
    said = []
    monkeypatch.setattr(mount, 'telling', said.append)
    monkeypatch.setattr(mount, 'TELL_AFTER', 0.1)
    monkeypatch.setattr(mount, 'ensure', slow(0, off=False))
    mount.reach('32d8')
    time.sleep(0.2)
    assert not said
    monkeypatch.setattr(mount, 'ensure', slow(0.3))
    with pytest.raises(peers.NetError):
        mount.reach('32d8')
    assert said == ['//node_32d8']


# what ends the thread is reported by pytest, and by nothing else
@pytest.mark.filterwarnings('ignore::pytest.PytestUnhandledThreadExceptionWarning')
def test_ctrl_q_ends_a_pipe_that_waits_for_a_node(sh, tmp_path, far, monkeypatch):
    from _thread import interrupt_main

    stop = threading.Timer(0.3, interrupt_main)
    stop.start()
    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        sh.shell.run_list(parsed(f'catf {tmp_path}/user/{getpass.getuser()}/a | catf'))
    assert time.monotonic() - began < 2
    stop.cancel()
    far.answers.set()


def parsed(text):
    from idaios.aegis.parser import parse

    return parse(text + '\n')


def test_a_shell_that_waits_for_the_home_can_start_without_it(tmp_path, monkeypatch):
    def quits(node):
        raise KeyboardInterrupt

    monkeypatch.setattr(names, 'account_home', lambda: quits('32d8'))
    sh = Shell()
    before = sh.cwd
    sh.go_home('sh')
    assert sh.cwd == before


@pytest.mark.parametrize('off', [False, True])
def test_the_right_button_on_a_link_to_another_node(d, far, tmp_path, off):
    write(far.home / 'plan', 'far away\n')
    (tmp_path / 'things').mkdir()
    (tmp_path / 'things/to_far').symlink_to(far.home / 'plan')
    assert d.prompt()
    d.type(f'ld {tmp_path}/things\n')
    assert d.prompt()
    first, out = d.dm.cur, d.dm.cur.out
    d.dm.go_view(out)
    out.go(out.pad.lines.index('to_far'), 2)
    d.dm.draw()
    x, y = d.dm.cursor_pixel(out)
    Mouse(d).click((x + 1, y + 1), 3)
    assert 'Waiting for //node_32d8' in d.dm.dm_output  # and the screen goes on
    answer(far, d, off=off)
    if off:
        assert d.dm.cur is first
        assert d.dm.dm_output.endswith('//node_32d8 does not answer'), d.dm.dm_output
    else:
        assert any(w is not first and w.panes[0].pad.lines == ['far away'] for w in d.dm.windows)
