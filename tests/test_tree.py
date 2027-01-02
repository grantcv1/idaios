"""The directory on top of a shell's window: OPD, SEL, and the mouse in it.

What the mouse does has to be in the transcript as commands, and running those again has
to end the same way."""

import os
import subprocess
import sys
import time

import driver
import pygame
import pytest
from far import far  # noqa: F401

from idaios.aegis import names as aegis_names
from idaios.aegis.tree import Tree, as_typed, way_down
from idaios.dm.session import ShellSession
from idaios.dm.treewin import Row, TreePane, everywhere


@pytest.fixture
def dm(tmp_path, monkeypatch):
    for name in ('box/a.txt', 'box/b.txt', 'box/deep/c.txt', 'other/x', "it's here", 'z.txt'):
        file = tmp_path / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(name + '\n')
    d = driver.make(tmp_path, monkeypatch)
    d.home = tmp_path
    d.prompt()
    d.type('opd\n')
    assert d.wait(lambda: d.dm.cur.tree)
    d.prompt()
    d.dm.draw()
    yield d
    d.dm.close_all() if hasattr(d.dm, 'close_all') else None


def names(d):
    return [r.name for r in d.dm.cur.tree.rows]


def place(d, name, dx=4, win=None):
    """Where a name is on the screen."""
    d.dm.draw()
    win = win or d.dm.cur
    tree, area, font = win.tree, d.dm.parts(win)[1], d.dm.font
    i = next(i for i, r in enumerate(tree.rows) if r.name == name)
    y = area.y + tree.head(font.h) + (i - tree.top) * font.h + font.h // 2
    return tree.name_x(tree.rows[i], area, font.w) + dx, y


def mouse(d, *events):
    kinds = {'down': pygame.MOUSEBUTTONDOWN, 'up': pygame.MOUSEBUTTONUP}
    for what, at, *button in events:
        if what == 'move':
            ev = pygame.event.Event(pygame.MOUSEMOTION, pos=at, rel=(0, 0), buttons=(1, 0, 0))
        else:
            ev = pygame.event.Event(kinds[what], pos=at, button=(button or [1])[0])
        d.dm.handle(ev)
    d.dm.draw()


def click(d, name, dx=4, button=1):
    at = place(d, name, dx)
    mouse(d, ('move', at), ('down', at, button), ('up', at, button))


def drag(d, start, end):
    mid = (start[0] + 20, start[1])
    mouse(d, ('move', start), ('down', start), ('move', mid), ('move', end), ('up', end))


def said(d, line):
    return d.wait(lambda: 'OPD> ' + line in d.dm.transcript.lines) and d.prompt()


def chosen(d):
    return [r.name for r in d.dm.cur.tree.selected]


def at_prompt(d):
    return d.dm.cur.in_pad.lines[-1]


def test_opd_shows_the_directory_and_opens_others_in_it(dm):
    assert names(dm)[0] == '~' or names(dm)[0].startswith('/')
    assert 'box' in names(dm) and 'a.txt' not in names(dm)
    dm.type('opd box/deep\n')
    assert dm.wait(lambda: 'c.txt' in names(dm))
    assert 'a.txt' in names(dm)  # box had to be opened on the way
    dm.prompt()
    dm.type('opd box -off\n')
    assert dm.wait(lambda: 'c.txt' not in names(dm))
    dm.prompt()
    dm.type('opd -off\n')
    assert dm.wait(lambda: dm.dm.cur.tree is None)


def test_a_click_is_a_command_in_the_transcript(dm):
    click(dm, 'box', dx=-8)  # its box
    assert said(dm, 'wd box')
    click(dm, 'a.txt')
    assert said(dm, 'sel a.txt') and chosen(dm) == ['a.txt']
    click(dm, "it's here")
    assert said(dm, 'sel ~/"it\'s here"') and chosen(dm) == ["it's here"]
    click(dm, 'box', dx=-8)
    assert said(dm, 'opd ~/box -off') and 'a.txt' not in names(dm)


def test_two_quick_clicks_open_a_name(dm):
    click(dm, 'box')
    click(dm, 'box')
    assert said(dm, 'wd box')
    assert 'OPD> sel box' in dm.dm.transcript.lines
    click(dm, 'z.txt')
    click(dm, 'z.txt')
    assert dm.wait(lambda: dm.dm.cur.active.pad.lines[:1] == ['z.txt'])


def test_two_quick_clicks_open_a_link_to_a_web_page(dm, monkeypatch):
    opened = []
    monkeypatch.setattr(dm.dm, 'open_web', lambda address, *a, **kw: opened.append(address))
    dm.type('crl page https://x.y/z\n')
    name = 'page -> https://x.y/z'
    assert dm.wait(lambda: name in names(dm)) and dm.prompt()
    assert next(r for r in dm.dm.cur.tree.rows if r.name == name).kind == 'file'
    click(dm, name)
    click(dm, name)
    assert said(dm, 'xdmc cv page') and dm.wait(lambda: opened == ['https://x.y/z'])


def test_a_click_types_nothing_into_a_program(dm):
    dm.type('sh -c "read x; echo got $x"\n')
    dm.wait(lambda: not dm.dm.cur.at_prompt)
    click(dm, 'z.txt')
    assert 'still running' in dm.dm.dm_output and dm.dm.cur.in_pad.lines == ['']
    dm.type('me\n')
    assert dm.prompt() and not any('sel' in x for x in dm.dm.transcript.lines)


def test_shift_adds_to_the_selection_and_takes_from_it(dm, monkeypatch):
    click(dm, 'z.txt')
    said(dm, 'sel z.txt')
    monkeypatch.setattr(pygame.key, 'get_mods', lambda: pygame.KMOD_SHIFT)
    click(dm, "it's here")
    assert said(dm, 'sel "it\'s here" -add') and chosen(dm) == ["it's here", 'z.txt']
    click(dm, 'z.txt')
    assert said(dm, 'sel z.txt -off') and chosen(dm) == ["it's here"]


def test_a_drag_beside_the_names_selects_all_of_them(dm):
    dm.type('opd box\n')
    said(dm, 'opd box')
    drag(dm, place(dm, 'a.txt', 200), place(dm, 'b.txt', 200))
    assert said(dm, 'sel box/a.txt box/b.txt') and chosen(dm) == ['a.txt', 'b.txt']


def test_a_name_dragged_to_a_directory_waits_for_return(dm):
    drag(dm, place(dm, 'z.txt'), place(dm, 'other'))
    assert at_prompt(dm) == 'mvf z.txt other/='
    assert (dm.home / 'z.txt').exists()
    dm.type('\n')
    assert said(dm, 'mvf z.txt other/=')
    assert (dm.home / 'other/z.txt').read_text() == 'z.txt\n' and not (dm.home / 'z.txt').exists()
    assert dm.wait(lambda: 'z.txt' not in names(dm))


def test_all_the_selected_names_go_along(dm):
    dm.type('opd box; sel box/a.txt box/b.txt\n')
    assert dm.wait(lambda: len(chosen(dm)) == 2) and dm.prompt()
    drag(dm, place(dm, 'b.txt'), place(dm, 'other'))
    assert at_prompt(dm) == 'mvf (box/a.txt box/b.txt) other/='
    dm.type('\n')
    dm.prompt()
    assert sorted(os.listdir(dm.home / 'other')) == ['a.txt', 'b.txt', 'x']


def test_a_drag_leaves_a_half_typed_command_alone(dm):
    dm.type('ld ')
    drag(dm, place(dm, 'z.txt'), place(dm, 'other'))
    assert at_prompt(dm) == 'ld '
    click(dm, 'z.txt')
    assert at_prompt(dm) == 'ld z.txt'


def test_a_directory_is_not_put_in_itself(dm):
    dm.type('opd box\n')
    said(dm, 'opd box')
    drag(dm, place(dm, 'box'), place(dm, 'deep'))
    assert at_prompt(dm) == '' and 'itself' in dm.dm.dm_output


def test_dlf_without_a_name_writes_it_out_before_it_deletes(dm):
    click(dm, 'z.txt')
    said(dm, 'sel z.txt')
    dm.type('dlf\n')
    assert at_prompt(dm) == 'dlf z.txt' and (dm.home / 'z.txt').exists()
    dm.type('\n')
    assert dm.wait(lambda: not (dm.home / 'z.txt').exists())
    assert dm.wait(lambda: 'z.txt' not in names(dm))


def test_commands_that_change_nothing_take_the_names_at_once(dm):
    click(dm, 'z.txt')
    said(dm, 'sel z.txt')
    dm.type('catf\n')
    assert said(dm, 'catf z.txt') and 'z.txt' in dm.dm.transcript.lines


def test_the_names_are_filled_in_for_a_move(dm):
    click(dm, 'z.txt')
    said(dm, 'sel z.txt')
    dm.type('mvf other/=\n')
    assert at_prompt(dm) == 'mvf z.txt other/='


def test_the_arrows_steer_on_an_empty_line(dm):
    tree = dm.dm.cur.tree
    dm.key(pygame.K_DOWN)
    assert tree.rows[tree.here].name == 'box'
    dm.key(pygame.K_RIGHT)
    assert said(dm, 'wd box')
    dm.key(pygame.K_LEFT)
    assert said(dm, 'opd ~/box -off')
    before = tree.here
    dm.type('ld')
    dm.key(pygame.K_DOWN)
    assert tree.here == before


def test_a_wildcard_lights_the_names_it_stands_for(dm):
    dm.type('opd box/deep\n')
    said(dm, 'opd box/deep')
    tree = dm.dm.cur.tree
    lit = lambda line: {tree.rows[i].name for i in tree.matching(line)}
    assert lit('dlf box/?*.txt') == {'a.txt', 'b.txt'}
    assert lit('dlf .../?*.txt') == {'a.txt', 'b.txt', 'c.txt', 'z.txt'}
    assert lit('dlf z.txt') == set() and lit('dlf [') == set()


def test_cv_and_the_right_button_open_a_directory(dm):
    first = dm.dm.cur
    dm.cmd('cv box')
    win = dm.dm.cur
    assert win is not first and dm.wait(lambda: win.tree and 'a.txt' in names(dm))
    assert dm.dm.transcript.lines[-2].startswith('$ wd ')
    assert dm.dm.transcript.lines[-1] == '$ opd'
    assert win.icon_label() == 'DIR'


def test_the_right_button_reads_a_file(dm):
    click(dm, 'z.txt', button=3)
    assert dm.wait(lambda: dm.dm.cur.active.pad.lines[:1] == ['z.txt'])


def test_the_right_button_opens_a_directory_in_a_window_of_its_own(dm):
    first = dm.dm.cur
    click(dm, 'box', button=3)
    assert dm.wait(lambda: dm.dm.cur is not first and dm.dm.cur.tree and 'a.txt' in names(dm))
    assert 'OPD> xdmc cv box' in first.transcript.lines


def test_edit_and_read_take_the_selected_name(dm):
    shell = dm.dm.cur
    click(dm, 'z.txt')
    said(dm, 'sel z.txt')
    dm.key(driver.F[10])
    assert dm.wait(lambda: dm.dm.cur is not shell and dm.lines[:1] == ['z.txt'])
    assert 'OPD> xdmc ce z.txt' in shell.transcript.lines and not dm.dm.cur.pad.readonly


def test_edit_asks_for_a_name_when_none_is_selected(dm):
    dm.key(driver.F[10])
    assert dm.dm.focus == 'dm' and dm.dm.cur.in_pad.lines == ['']


def test_what_others_make_appears_by_itself(dm):
    (dm.home / 'new.txt').write_text('')
    assert dm.wait(lambda: 'new.txt' in names(dm), 6)


def test_wd_opens_the_directory(dm):
    dm.type('wd box\n')
    assert dm.wait(lambda: 'a.txt' in names(dm)) and dm.prompt()
    click(dm, 'a.txt')
    assert said(dm, 'sel a.txt')


def test_opening_a_directory_goes_there_and_shift_only_looks(dm, monkeypatch):
    click(dm, 'box', dx=-8)
    assert said(dm, 'wd box') and dm.dm.cur.tree.wd.endswith('/box')
    monkeypatch.setattr(pygame.key, 'get_mods', lambda: pygame.KMOD_SHIFT)
    click(dm, 'other', dx=-8)
    assert said(dm, 'opd ~/other') and 'x' in names(dm)
    assert dm.dm.cur.tree.wd.endswith('/box')


def test_a_click_behind_a_wd_means_the_right_file(dm):
    dm.type('opd box\n')
    said(dm, 'opd box')
    click(dm, 'deep', dx=-8)  # and at once, before the shell has moved
    click(dm, 'a.txt')
    assert dm.wait(lambda: chosen(dm) == ['a.txt'])
    line = next(x for x in dm.dm.transcript.lines if x.startswith('OPD> sel'))
    assert line.startswith('OPD> sel /') and line.endswith('/box/a.txt')


def test_the_transcript_can_be_run_again_as_a_script(dm):
    """Look around and move files with the mouse, undo it by hand, and replay."""
    click(dm, 'box', dx=-8)
    said(dm, 'wd box')
    click(dm, 'a.txt')
    said(dm, 'sel a.txt')
    drag(dm, place(dm, 'a.txt'), place(dm, 'other'))
    dm.type('\n')
    said(dm, 'mvf a.txt ~/other/=')
    lines = [x[5:] for x in dm.dm.transcript.lines if x.startswith('OPD> ')]
    assert lines == ['wd box', 'sel a.txt', 'mvf a.txt ~/other/=']
    dm.type('wd ~\n')
    said(dm, 'wd ~')
    (dm.home / 'other/a.txt').rename(dm.home / 'box/a.txt')
    (dm.home / 'again').write_text('\n'.join(['opd', *lines[:2], 'opd ~/other', lines[2]]) + '\n')
    dm.type('again\n')
    assert dm.wait((dm.home / 'other/a.txt').exists)
    assert dm.wait(lambda: 'x' in names(dm))  # the script's OPD holds in this window


def test_wsave_brings_the_directory_back(dm):
    dm.cmd('wsave')
    saved = [p for p in (dm.home / 'user_data').rglob('*') if p.is_file()]
    assert any("es 'opd'; en" in p.read_text(errors='replace') for p in saved)


def test_copy_takes_the_selected_names(dm):
    click(dm, 'z.txt')
    said(dm, 'sel z.txt')
    assert dm.dm.tree_names().endswith('/z.txt')


def test_a_window_too_low_for_much_still_works(dm):
    win = dm.dm.cur
    for rows in range(1, 30):
        win.layout(20, rows)
        assert win.out.rows >= 1 and win.tree.lines >= 1
    dm.dm.draw()


def test_a_shell_without_the_dm_says_so(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != 'IDAIOS_DM'}
    run = subprocess.run(
        [sys.executable, '-m', 'idaios.aegis.main', '-c', 'sel x'],
        capture_output=True,
        text=True,
        env=env,
    )
    assert 'OPD puts it there' in run.stdout + run.stderr


def test_names_are_typed_as_short_as_they_can_be():
    assert as_typed('/user/g/box/a', '/user/g/box', '/user/g') == 'a'
    assert as_typed('/user/g/box/-a', '/user/g/box', '/user/g') == './-a'
    assert as_typed('/user/g/other', '/user/g/box', '/user/g') == '~/other'
    assert as_typed('/etc', '/user/g/box', '/user/g') == '/etc'
    assert as_typed('/user/g', '/', '/user/g') == 'user/g'
    assert way_down('/a/b', '/') == ['/', '/a', '/a/b'] and way_down('/a', '/a/b') is None


def test_another_node_is_never_waited_for_and_keeps_its_names(far):  # noqa: F811
    (far.home / 'plan').write_text('x')
    path = str(far.home)
    tree = Tree(aegis_names.NET_ROOT)
    tree.open_directory(path)
    tree.rows(aegis_names.to_aegis)  # its node has not answered yet
    far.answers.set()

    def seen():
        rows = tree.rows(aegis_names.to_aegis)
        return [r for r in rows if r[2] == 'plan']

    end = time.monotonic() + 5
    while not seen() and time.monotonic() < end:
        time.sleep(0.02)
    (row,) = seen()
    assert row[3] == '//node_32d8/home/grant/plan' and row[7] == '32d8'


def test_what_is_typed_ahead_waits_while_the_shell_looks_for_the_home(
    far,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    """As WSAVE's windows do at log-in, while the node with the home is off."""
    sshfs = tmp_path / 'bin' / 'sshfs'
    sshfs.write_text('#!/bin/sh\nsleep 1\necho does not answer >&2; exit 1\n')
    d = driver.make(tmp_path, monkeypatch)
    d.dm.execute("(0,0)dr; (900,600) cp -wd /tmp; wc -s; es 'opd'; en")
    win = d.dm.cur
    assert d.wait(lambda: win.tree) and d.prompt()
    assert win.transcript.lines[-1] == '$ opd' and win.transcript.partial_text == 'OPD> '
    d.dm.end_session()


def test_what_goes_to_another_node_is_copied():
    pane = TreePane()
    pane.wd = pane.nd = '/user/g'
    file = Row(1, 'file', 'a', '/user/g/a', 'uasc', '1', '', '', True)
    folder = Row(1, 'dir', 'b c', '/user/g/b c', 'dir', '', '', '', True)
    line = pane.carry([file, folder], '//node_32d8/user/g/in', '32d8')
    assert line == "cpf a //node_32d8/user/g/in/=; cpt 'b c' //node_32d8/user/g/in/="
    assert pane.carry([file], '/', '') == 'mvf a /='


def test_a_name_from_a_window_here_means_the_same_in_a_shell_elsewhere(monkeypatch):
    here = type('Win', (), {'node': ''})()
    assert everywhere(here, '/tmp/x').startswith('//node_')
    assert everywhere(here, '//node_1/tmp') == '//node_1/tmp'


def test_programs_that_the_shell_runs_for_itself_get_nothing_typed(tmp_path, monkeypatch, far):  # noqa: F811
    """Not every program lets us see what it waits for: ping doesn't, unless you are root."""
    monkeypatch.setattr(ShellSession, 'program_reads', lambda self: True)
    sshfs = tmp_path / 'bin' / 'sshfs'
    sshfs.write_text('#!/bin/sh\nsleep 1\necho does not answer >&2; exit 1\n')
    d = driver.make(tmp_path, monkeypatch)
    d.dm.execute("(0,0)dr; (900,600) cp -wd /tmp; wc -s; es 'opd'; en")
    win = d.dm.cur
    assert d.wait(lambda: win.tree) and d.prompt()
    assert win.transcript.lines[-1] == '$ opd' and win.transcript.partial_text == 'OPD> '
    d.dm.end_session()


def test_a_command_does_not_wait_for_the_node_that_the_tree_asks(dm, monkeypatch):
    monkeypatch.setattr(ShellSession, 'shell_reads', lambda self, prompted: False)
    dm.type('args hello\n')
    assert dm.wait(lambda: 'hello' in dm.dm.transcript.lines, 3)


def box(d, name):
    click(d, name, dx=-8)


def twice(d, name):
    click(d, name)
    click(d, name)


def framed(key):
    def press(d, name):
        tree = d.dm.cur.tree
        tree.go(next(i for i, r in enumerate(tree.rows) if r.name == name))
        d.key(key)

    return press


def typed(verb, after=''):
    def enter(d, name):
        row = next(r for r in d.dm.cur.tree.rows if r.name == name)
        d.type(f"{verb} '{row.full}'{after}\n")

    return enter


@pytest.mark.parametrize(
    'opens, closes',
    [
        (box, box),
        (twice, twice),
        (framed(pygame.K_RETURN), framed(pygame.K_RETURN)),
        (framed(pygame.K_RIGHT), framed(pygame.K_LEFT)),
        (typed('wd'), typed('opd', ' -off')),
        (typed('opd'), typed('opd', ' -off')),
    ],
    ids=['box', 'two clicks', 'Return', 'arrows', 'wd', 'opd'],
)
@pytest.mark.parametrize('which', ['top', 'box', 'deep', 'road'])
def test_what_was_closed_opens_again(dm, which, opens, closes):
    """Also the directory that you are in, where WD goes nowhere new."""
    (dm.home / 'road').symlink_to('other')
    dm.type('opd box\n')
    assert dm.wait(lambda: 'deep' in names(dm) and any(n.startswith('road') for n in names(dm)))
    dm.prompt()
    rows = dm.dm.cur.tree.rows
    name = rows[0].name if which == 'top' else next(n for n in names(dm) if n.startswith(which))
    inside = {'top': 'box', 'box': 'a.txt', 'deep': 'c.txt', 'road': 'x'}[which]
    if which not in ('top', 'box'):
        opens(dm, name)
        assert dm.wait(lambda: inside in names(dm))
        dm.prompt()
    dm.type(f"wd '{next(r.full for r in dm.dm.cur.tree.rows if r.name == name)}'\n")
    dm.prompt()
    for _ in range(2):
        closes(dm, name)
        assert dm.wait(lambda: inside not in names(dm)), dm.dm.transcript.lines
        dm.prompt()
        opens(dm, name)
        assert dm.wait(lambda: inside in names(dm)), dm.dm.transcript.lines
        dm.prompt()


def test_ctrl_e_puts_the_tree_away_and_return_brings_it_back(dm):
    win = dm.dm.cur
    click(dm, 'z.txt')
    assert said(dm, 'sel z.txt')
    rows, at = win.out.rows, place(dm, 'box', dx=-8)
    dm.ctrl('e')
    assert win.bare and win.tree and win.out.rows > rows
    mouse(dm, ('move', at), ('down', at), ('up', at))  # there is no box there now
    dm.key(pygame.K_ESCAPE)
    dm.type('dlf\n')  # the selected name is out of sight, so it isn't meant
    assert said(dm, 'dlf') and (dm.home / 'z.txt').exists()
    n = len(win.transcript.lines)
    dm.type('\n')
    assert not win.bare and win.out.rows == rows and len(win.transcript.lines) == n
    dm.ctrl('e')
    dm.type('opd -off\n')
    assert dm.wait(lambda: win.tree is None) and not win.bare
    dm.prompt()
    dm.ctrl('e')
    assert 'no graphics' in dm.dm.dm_output


def test_return_still_answers_a_program_while_the_tree_is_away(dm):
    win = dm.dm.cur
    dm.ctrl('e')
    dm.type("/bin/sh -c 'read x; echo got it'\n")
    assert dm.wait(win.session.program_reads)
    dm.type('\n')
    assert dm.wait(lambda: 'got it' in win.transcript.lines) and win.bare


def last(d):
    return d.dm.transcript.partial_text


def test_the_prompt_says_that_a_directory_is_on_top(d):
    assert d.prompt() and last(d) == '$ '
    for command, prompt in (('opd', 'OPD> '), ('date', 'OPD> '), ('opd -off', '$ ')):
        d.type(command + '\n')
        assert d.prompt() and last(d) == prompt
    assert d.dm.cur.tree is None


def test_quit_takes_the_directory_away_and_leaves_the_shell(dm):
    win = dm.dm.cur
    dm.type('QUIT now\n')
    assert dm.prompt() and win.tree and 'Usage: QUIT' in '\n'.join(win.transcript.lines)
    dm.type('quit\n')
    assert dm.prompt() and last(dm) == '$ ' and win.tree is None
    assert win in dm.dm.windows and win.session
    dm.type('opd\n')  # and it can come back
    assert dm.prompt() and last(dm) == 'OPD> ' and win.tree


def test_quit_while_ctrl_e_has_the_directory_away(dm):
    win = dm.dm.cur
    dm.ctrl('e')
    dm.type('quit\n')
    assert dm.prompt() and last(dm) == '$ ' and win.tree is None and not win.bare


def test_quit_in_a_script_and_at_a_prompt_of_your_own(dm):
    (dm.home / 'again').write_text('quit\nopd box\nquit\n')
    dm.type('set -prompt1 "Yes? "\n')
    assert dm.wait(lambda: last(dm) == 'Yes? ')
    dm.type('sh again\n')
    assert dm.wait(lambda: dm.dm.cur.tree is None and last(dm) == 'Yes? ')


def test_no_quit_without_a_directory_on_top(d, tmp_path):
    d.type('quit\n')
    assert d.prompt() and '"quit" - name not found' in '\n'.join(d.dm.transcript.lines)
    (tmp_path / 'quit').write_text('args mine\n')  # so the name is free for your own
    d.type(f'csr -a {tmp_path}\n')
    assert d.prompt()
    d.type('quit\n')
    assert d.prompt() and 'mine' in d.dm.transcript.lines


def test_the_prompt_for_the_rest_of_a_command(d):
    for command, prompt in (('opd', 'OPD_> '), ('opd -off', '$_ ')):
        d.type(command + '\n')
        assert d.prompt()
        d.type('if eqs a a then\n')
        assert d.wait(lambda p=prompt: last(d) == p)
        d.type('endif\n')
        assert d.prompt()


def test_a_prompt_of_your_own_stays(dm):
    dm.type('set -prompt1 "Yes? "\n')
    assert dm.wait(lambda: last(dm) == 'Yes? ')
    dm.type('opd -off\n')
    assert dm.wait(lambda: dm.dm.cur.tree is None and last(dm) == 'Yes? ')


def test_a_shell_in_the_shell_has_the_same_directory_on_top(dm):
    dm.type('sh\n')
    assert dm.prompt() and last(dm) == 'OPD> '
    dm.type('sel z.txt\n')
    assert dm.wait(lambda: chosen(dm) == ['z.txt']) and dm.prompt()
    dm.type('opd -off\n')
    assert dm.prompt() and last(dm) == '$ ' and dm.dm.cur.tree is None
    dm.type('exit\n')
    assert dm.prompt() and last(dm) == '$ '


def test_the_prompt_stays_while_ctrl_e_has_the_directory_away(dm):
    dm.cmd('graphics -off')
    dm.type('date\n')
    assert dm.prompt() and last(dm) == 'OPD> '
    dm.type('\n')
    assert dm.wait(lambda: dm.dm.cur.on_top() is dm.dm.cur.tree)


def test_a_name_under_another_command_is_not_from_the_listing_before(dm):
    """The right button takes a name in LD's output from the directory that was listed."""
    dm.type('args \'Directory "/tmp":\'\n')  # one without the line that ends it
    assert dm.prompt()
    dm.type('args deep\n')
    assert dm.prompt()
    win = dm.dm.cur
    dm.dm.go_view(win.out)
    win.out.go(win.out.pad.lines.index('deep'), 1)
    assert dm.dm.listed_directory() is None
