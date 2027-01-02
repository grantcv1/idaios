"""LINKS -MENU: the menu of links that rises from the symbol on the DM line."""

import driver
import pygame
import pytest
from driver import F

from idaios import __version__
from idaios.dm import linkmenu
from idaios.dm.window import EditWindow


@pytest.fixture(params=[(1280, 1024), (640, 360)])
def d(tmp_path, monkeypatch, request):
    links = tmp_path / 'user_data/links'
    (links / 'work' / 'deeper').mkdir(parents=True)
    (links / 'empty').mkdir()
    (links / '.hidden').write_text('')
    (links / 'Zebra').symlink_to('https://example.org/z')
    (links / "it's a note").symlink_to(tmp_path / 'note')
    (links / 'home').symlink_to(tmp_path)
    (links / 'gone').symlink_to(tmp_path / 'nothing')
    (links / 'work' / 'plan').symlink_to(tmp_path / 'plan')
    (tmp_path / 'note').write_text('the note\n')
    (tmp_path / 'plan').write_text('the plan\n')
    d = driver.make(tmp_path, monkeypatch, size=request.param)
    assert d.prompt()
    d.mouse = driver.Mouse(d)
    return d


def names(d, n=0):
    return [i.name for i in d.dm.link_menu.panels[n].items]


def row(d, name, n=0):
    return d.dm.link_menu.row_rect(n, names(d, n).index(name)).center


def shows(d, name):
    return isinstance(d.dm.cur, EditWindow) and d.dm.cur.pad.path.endswith('/' + name)


def test_a_click_on_the_symbol_shows_it_and_another_puts_it_away(d):
    at, cur, focus = d.dm.button().center, d.dm.cur, d.dm.focus
    d.mouse.click(at)
    assert names(d) == [
        'empty',
        'work',
        'gone',
        'home',
        "it's a note",
        'Zebra',
        'Documentation',
        'Open links',
    ]
    items = {i.name: i.icon for i in d.dm.link_menu.panels[0].items}
    assert items['Zebra'] is linkmenu.PAGE and items['home'] is linkmenu.DIRECTORY
    assert items['gone'] is items["it's a note"] is linkmenu.FILE
    assert d.dm.link_menu.panels[0].rect.bottomleft == d.dm.cmd_rect.topleft
    assert d.dm.dm_output == f'IdaiOS {__version__}   {d.dm.node.path}'
    d.mouse.click(at)
    assert d.dm.link_menu is None and d.dm.cur is cur and d.dm.focus == focus


def test_a_click_on_a_name_is_the_command_as_typed(d):
    d.mouse.click(d.dm.button().center)
    d.mouse.click(row(d, "it's a note"))
    assert d.dm.link_menu is None and shows(d, "it's a note")
    assert d.dm.dm_view.history[-1] == "cv ~/user_data/links/'it@'s a note'"


def test_the_open_menu_has_a_frame_of_two_dots_around_the_symbol(d):
    r = d.dm.button()
    d.mouse.click(r.center)
    ink, *rest = [d.dm.screen.get_at((r.x + x, r.centery - r.h // 4))[:3] for x in range(4)]
    assert rest[0] == ink and ink not in rest[1:]


def test_the_button_can_be_held_from_the_symbol_to_the_name(d):
    d.mouse.down(d.dm.button().center)
    d.mouse.move(row(d, 'work'))
    assert names(d, 1) == ['deeper', 'plan']
    d.mouse.move(row(d, 'plan', 1))
    d.mouse.up(row(d, 'plan', 1))
    assert d.dm.link_menu is None and shows(d, 'plan')


def test_directories_open_beside_their_name_and_close_again(d):
    d.mouse.click(d.dm.button().center)
    d.mouse.move(row(d, 'work'))
    d.mouse.click(row(d, 'work'))
    first, second = d.dm.link_menu.panels
    assert d.dm.screen.get_rect().contains(second.rect)
    assert second.rect.x > first.rect.centerx
    d.mouse.move(row(d, 'deeper', 1))
    assert names(d, 2) == ['(empty)'] and d.dm.screen.get_rect().contains(
        d.dm.link_menu.panels[2].rect
    )
    d.mouse.click(row(d, '(empty)', 2))
    assert d.dm.link_menu
    d.mouse.move(row(d, 'Zebra'))
    assert len(d.dm.link_menu.panels) == 1


def test_a_click_beside_it_puts_it_away_and_does_its_work(d):
    d.mouse.click(d.dm.button().center)
    d.mouse.click((d.dm.prompt_x + 2, d.dm.cmd_rect.centery))
    assert d.dm.link_menu is None and d.dm.focus == 'dm'


def test_the_arrows_return_and_letters(d):
    d.cmd('links -menu')
    d.key(pygame.K_DOWN, times=2)
    assert names(d, 1) == ['deeper', 'plan']
    d.key(pygame.K_RIGHT)
    d.key(pygame.K_DOWN)
    d.key(pygame.K_LEFT)
    assert d.dm.link_menu.deepest == 0
    d.type('')
    d.key(pygame.K_RETURN)  # into the directory again
    assert d.dm.link_menu.deepest == 1
    d.type('p')
    d.type('')
    d.key(pygame.K_RETURN)
    assert shows(d, 'plan')
    d.cmd('links -menu')
    d.key(pygame.K_UP)
    assert d.dm.link_menu.panels[0].item.command == 'links'
    d.key(pygame.K_UP, times=2)
    assert d.dm.link_menu.panels[0].item.name == 'Zebra'
    d.type('')
    d.key(pygame.K_ESCAPE)
    assert d.dm.link_menu is None and shows(d, 'plan')


def test_another_key_puts_it_away_and_does_its_work(d):
    d.mouse.click(d.dm.button().center)
    d.type('')
    d.key(F[1])
    assert d.dm.link_menu is None and d.dm.focus == 'dm'


def test_a_key_of_its_own_that_is_held_does_not_make_it_flicker(d):
    d.cmd('kd ^l links -menu ke')
    d.type('')
    d.key(pygame.K_l, pygame.KMOD_CTRL, times=4)
    assert d.dm.link_menu
    d.type('')
    d.key(pygame.K_l, pygame.KMOD_CTRL)
    assert d.dm.link_menu is None


def test_the_last_line_opens_the_window(d):
    d.mouse.click(d.dm.button().center)
    d.mouse.click(row(d, 'Open links'))
    assert d.dm.cur.links


def test_it_works_from_a_picture_and_the_calculator(d, tmp_path):
    pygame.image.save(pygame.Surface((40, 40)), str(tmp_path / 'p.png'))
    for line in ('cv ~/p.png', 'calc'):
        d.cmd(line)
        d.mouse.click(d.dm.button().center)
        assert d.dm.link_menu, line
        d.mouse.click(d.dm.button().center)
        win = d.dm.cur
        d.cmd('links')
        assert d.dm.cur.links, line
        d.cmd('links')
        assert d.dm.cur is win


def test_more_links_than_fit(d, tmp_path):
    for n in range(80):
        (tmp_path / 'user_data/links' / f'n{n:02}').symlink_to('https://example.org/' + str(n))
    d.mouse.click(d.dm.button().center)
    menu = d.dm.link_menu
    p = menu.panels[0]
    assert p.rows < len(p.items) and p.rect.y >= 0
    d.mouse.move(p.rect.center)
    d.dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-1, x=0))
    assert p.top == 1
    d.key(pygame.K_END)
    d.dm.draw()
    assert p.item.command == 'links' and menu.row_rect(0, p.here).bottom <= d.dm.cmd_rect.y


def test_nothing_there_yet_and_nothing_during_a_question(d, tmp_path):
    (tmp_path / 'user_data/links').rename(tmp_path / 'old')
    d.mouse.click(d.dm.button().center)
    assert names(d) == ['No links yet. LINK makes one.', 'Documentation', 'Open links']
    d.type('')
    d.key(pygame.K_ESCAPE)
    d.cmd('link')
    assert d.dm.asking
    d.mouse.click(d.dm.button().center)
    assert d.dm.link_menu is None and d.dm.asking


def test_the_lock_and_a_new_size_put_it_away(d):
    d.mouse.click(d.dm.button().center)
    d.dm.layout()
    assert d.dm.link_menu is None
    d.mouse.click(d.dm.button().center)
    d.dm.lock()
    assert d.dm.link_menu is None


def test_wrong_words(d):
    for line in ('links -menu x', 'links x', '(10,10) links -menu'):
        d.cmd(line)
        assert d.dm.dm_output.startswith('?(dm) LINKS takes nothing') and d.dm.link_menu is None


@pytest.mark.parametrize('count', [0, 1, 2, 3])
def test_the_name_up_the_side_fits_however_few_links_there_are(d, tmp_path, count):
    (tmp_path / 'user_data/links').rename(tmp_path / 'old')
    (tmp_path / 'user_data/links').mkdir()
    for n in range(count):
        (tmp_path / 'user_data/links' / f'n{n}').symlink_to('https://example.org/')
    d.mouse.click(d.dm.button().center)
    menu, pal = d.dm.link_menu, d.dm.pal
    d.mouse.move(row(d, 'Documentation'))  # nothing moves when a second menu comes
    d.dm.draw()
    rect, edge = menu.panels[0].rect, menu.edge
    lit = [
        y
        for y in range(rect.y, rect.bottom)
        for x in range(rect.x + 1, rect.x + edge)
        if d.dm.screen.get_at((x, y))[:3] == pal.legend_text
    ]
    assert max(lit) - min(lit) > 9 * d.dm.font.w  # twice the size of the other letters
    assert rect.y + 2 < min(lit) and max(lit) < rect.bottom - 2
    assert menu.row_rect(0, len(menu.panels[0].items) - 1).bottom == rect.bottom - 2


def test_the_documentation_is_there_and_opens(d):
    d.mouse.click(d.dm.button().center)
    d.mouse.move(row(d, 'Documentation'))
    items = d.dm.link_menu.panels[1].items
    assert names(d, 1) == [
        'Tutorial',
        'Getting Started',
        'All help pages',
        'DM commands',
        'Extensions to Aegis',
        'Features',
        'Keys',
        'What is new',
        'Windows',
    ]
    assert items[0].command == 'cpo /SYS/LINKS/Documentation/Tutorial'  # tried in test_tutorial
    for item in items[1:]:
        before = d.dm.cur
        d.dm.pick_link(item)
        assert d.dm.cur is not before, (item.name, d.dm.dm_output)
        assert not d.dm.dm_output.startswith('?'), (item.name, d.dm.dm_output)
        assert not getattr(d.dm.cur.active.pad, 'new_file', False), item.name


def test_a_directory_of_your_own_takes_its_place(d, tmp_path):
    (tmp_path / 'user_data/links' / 'Documentation').mkdir()
    d.mouse.click(d.dm.button().center)
    assert names(d).count('Documentation') == 1
    d.mouse.move(row(d, 'Documentation'))
    assert names(d, 1) == ['(empty)']


def test_a_link_to_a_command_runs_it_and_one_to_a_layout_opens_its_windows(d, tmp_path):
    (tmp_path / 'com').mkdir()
    (tmp_path / 'com' / 'my notes').write_text('xdmc ce ~/fresh\n')
    w, h = d.dm.win.size
    layout = f'# mine\n\nwsave -for {2 * w} {2 * h}\n(200,200)dr; (1000,600) cv ~/plan\n'
    (tmp_path / 'layout').write_text(layout)
    (tmp_path / 'about').write_text('How to:\n  wsave -for 1280 994\n')
    for name, to in {'start': 'com/my notes', 'desk': 'layout', 'help': 'about'}.items():
        (tmp_path / 'user_data/links' / name).symlink_to(tmp_path / to)
    (tmp_path / 'user_data/links' / 'itself').write_text(layout)
    d.mouse.click(d.dm.button().center)
    does = {i.name: i for i in d.dm.link_menu.panels[0].items}
    assert does['desk'].icon is does['start'].icon is linkmenu.ACTION
    assert does['help'].command == 'cv ~/user_data/links/help'
    assert does['itself'].command == 'cv ~/user_data/links/itself'  # only links do it
    d.dm.pick_link(does['desk'])
    assert shows(d, 'plan') and tuple(d.dm.cur.rect) == (100, 100, 400, 200)
    d.dm.pick_link(does['start'])
    assert d.wait(lambda: shows(d, 'fresh'))


def test_the_window_of_links_runs_them_too(d, tmp_path):
    (tmp_path / 'com').mkdir()
    (tmp_path / 'com' / 'my notes').write_text('xdmc ce ~/fresh\n')
    (tmp_path / 'com' / 'start now').symlink_to('my notes')
    d.cmd('cp')
    assert d.prompt()
    d.type('wd ~/com; opd\n')
    win = d.dm.cur
    assert d.wait(lambda: win.tree and len(win.tree.rows) > 2) and d.prompt()
    at = {r.full.rpartition('/')[2]: i for i, r in enumerate(win.tree.rows)}
    assert [win.tree.rows[at[n]].type == 'action' for n in ('my notes', 'start now')] == [0, 1]
    assert win.tree.open_or_read(at['my notes']).startswith('xdmc cv ')
    win.tree.go(at['start now'])
    d.type('\n')
    assert d.wait(lambda: shows(d, 'fresh'))


def test_windows_kept_by_name_come_back_from_the_menu(d, tmp_path):
    d.cmd('cv ~/plan')
    place = tuple(d.dm.cur.rect)
    d.cmd('wsave ~/desk')
    assert d.dm.dm_output == '2 windows kept in ~/desk.'
    assert not (tmp_path / 'user_data' / 'windows_dm').exists()  # log-in stays as it was
    d.cmd('wc')
    d.cmd('cv ~/desk')
    d.cmd('link Desk')
    d.cmd('wc')
    d.cmd('wsave ~/note')
    assert 'no windows in it' in d.dm.dm_output and (tmp_path / 'note').read_text() == 'the note\n'
    d.mouse.click(d.dm.button().center)
    d.dm.pick_link(next(i for i in d.dm.link_menu.panels[0].items if i.name == 'Desk'))
    assert shows(d, 'plan') and tuple(d.dm.cur.rect) == place


def test_an_action_link_can_open_a_page_with_browse(d, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(d.dm, 'open_web', lambda address, *a, **kw: opened.append((address, kw)))
    (tmp_path / 'com').mkdir()
    (tmp_path / 'com' / 'boeing').write_text('xdmc browse www.boeing.com\n')
    (tmp_path / 'user_data/links' / 'Boeing').symlink_to(tmp_path / 'com' / 'boeing')
    d.mouse.click(d.dm.button().center)
    d.dm.pick_link(next(i for i in d.dm.link_menu.panels[0].items if i.name == 'Boeing'))
    assert d.wait(lambda: opened)
    assert opened[0][0] == 'https://www.boeing.com' and opened[0][1]['run']
