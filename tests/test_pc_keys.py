"""The keys of a PC that the Apollo did not have: each does what the DM has a command for."""

import pygame
import pytest
from driver import CTRL, SHIFT, Mouse
from test_mailwin import opened, said
from test_pads import edit  # noqa: F401  (a fixture)
from test_tree import at_prompt, click, names
from test_tree import dm as tree  # noqa: F401  (a fixture)
from test_tree import said as done

from idaios import SYS_DIR
from idaios.dm import keys

DEL = pygame.K_DELETE


@pytest.mark.parametrize(
    'key, mod, does',
    [
        (pygame.K_PRINTSCREEN, 0, 'cpo cpscr'),
        ((1 << 30) | 154, 0, 'cpo cpscr'),  # on the console
        (pygame.K_SCROLLLOCK, 0, 'wh'),
        ((1 << 30) | 101, 0, 'cv -here'),
        (pygame.K_MENU, 0, 'cv -here'),
        (DEL, SHIFT, 'xd'),
        (pygame.K_INSERT, CTRL, 'xc'),
        (pygame.K_INSERT, SHIFT, 'xp'),
    ],
)
def test_keys_have_a_command(key, mod, does):
    table = keys.KeyTable()
    assert table.load() == '' and table.get(keys.key_name(key, mod)) == does


def test_ctrl_delete_is_ctrl_w():
    table = keys.KeyTable()
    table.load()
    assert table.get('^DEL') == table.get('^W')


def test_delete_takes_what_was_dragged_over(d, edit):  # noqa: F811
    edit('one two three\nfour\n')
    dm, mouse = d.dm, Mouse(d)
    x, y = (round(n) for n in dm.cursor_pixel(dm.v))
    wide = dm.font.w
    mouse.drag((x + 4 * wide + 2, y + 4), (x + 8 * wide + 2, y + 4))
    d.key(DEL)
    assert d.lines[0] == 'one three' and not dm.marks
    d.key(DEL)
    assert d.lines[0] == 'one hree'
    d.cmd('undo')
    d.cmd('undo')
    assert d.lines[0] == 'one two three'


def test_delete_on_a_mark_made_with_mark_is_char_del(d, edit):  # noqa: F811
    edit('abcdef\n')
    d.key(pygame.K_F5)
    d.key(pygame.K_RIGHT, times=3)
    d.key(DEL)
    assert d.lines[0] == 'abcef'


def test_delete_in_a_tree_types_the_command_and_waits(tree):  # noqa: F811
    click(tree, 'z.txt')
    done(tree, 'sel z.txt')
    tree.key(DEL, times=3)  # as when it is held down
    assert at_prompt(tree) == 'dlf z.txt' and (tree.home / 'z.txt').exists()
    tree.type('\n')
    assert tree.wait(lambda: not (tree.home / 'z.txt').exists() and 'z.txt' not in names(tree))


def test_each_kind_has_its_own_command(tree):  # noqa: F811
    (tree.home / 'ln').symlink_to(tree.home / 'box')
    assert tree.wait(lambda: any(n.startswith('ln') for n in names(tree)))
    pane = tree.dm.cur.tree
    pane.rows = [
        r._replace(selected=r.name.split()[0] in ('box', 'ln', 'z.txt')) for r in pane.rows
    ]
    assert pane.delete() == 'dlf z.txt; dll ln; dlt box'


def test_what_is_in_a_selected_directory_goes_with_it(tree):  # noqa: F811
    tree.type('opd box\n')
    assert tree.wait(lambda: 'a.txt' in names(tree))
    pane = tree.dm.cur.tree
    pane.rows = [r._replace(selected=r.name in ('box', 'a.txt')) for r in pane.rows]
    assert pane.delete() == 'dlt box'


def test_the_directory_that_the_tree_shows_is_left_alone(tree):  # noqa: F811
    assert tree.dm.cur.tree.here == 0
    tree.key(DEL)
    assert at_prompt(tree) == '' and 'not for the directory it shows' in tree.dm.dm_output


def test_delete_in_a_half_typed_command_is_char_del(tree):  # noqa: F811
    click(tree, 'z.txt')
    done(tree, 'sel z.txt')
    tree.type('ldx')
    tree.key(pygame.K_LEFT)
    tree.key(DEL)
    assert at_prompt(tree) == 'ld'


def test_a_definition_of_your_own_goes_first(tree):  # noqa: F811
    tree.cmd("kd DEL es 'x' ke")
    tree.key(DEL)
    assert at_prompt(tree) == 'x'


def test_delete_marks_a_message(folder, start):
    d = start()
    w = opened(d)
    d.key(pygame.K_DOWN)
    d.key(DEL)
    said(d, 'Mail> DElete 3')
    assert d.wait(lambda: w.rows[1][1].startswith('D')) and (folder / '3').exists()


def test_the_example_with_a_pcs_ctrl_keys(d, edit):  # noqa: F811
    """What HELP DM_KEYS says to type, and what it says to type to go back."""
    page = (SYS_DIR / 'HELP' / 'DM_KEYS.HLP').read_text()
    lines = [s.split('Command: ')[1] for s in page.splitlines() if 'Command: kd ^' in s]
    theirs, apollos = lines[:3], lines[3:]
    apollo = [d.dm.keys.get(k) for k in ('^X', '^V', '^Y')]
    edit('one\ntwo\n')
    for line in theirs:
        d.cmd(line)
    d.key(pygame.K_F5)
    d.key(pygame.K_RIGHT, times=3)
    d.ctrl('x')
    assert d.lines[0] == ''
    d.ctrl('v')
    assert d.lines[0] == 'one'
    d.cmd('undo')
    assert d.lines[0] == ''
    d.ctrl('y')
    assert d.lines[0] == 'one'
    for line in apollos:
        d.cmd(line)
    assert [d.dm.keys.get(k) for k in ('^X', '^V', '^Y')] == apollo
    d.key(pygame.K_F5)
    assert d.dm.marks
    d.cmd('abrt')
    assert not d.dm.marks
    d.cmd('kd ^V ke')
    assert d.dm.keys.get('^V') is None  # nothing at all, not the Apollo's
