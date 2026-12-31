"""LINKS and LINK: the directory of links that stands for shortcuts."""

import os

import pygame
import pytest
from driver import F
from test_savewin import login, saved  # noqa: F401  (a fixture)
from test_web_pages import reading, site  # noqa: F401  (a fixture)

from idaios.aegis.names import web_link
from idaios.dm.links import name_for, name_from


def shown(d):
    """The window of LINKS, once its tree is there."""
    assert d.wait(lambda: d.dm.cur and getattr(d.dm.cur, 'links', False) and d.dm.cur.tree)
    d.prompt()
    return d.dm.cur


def press(d):
    """Ctrl+D, having let go of it before."""
    d.type('')
    d.ctrl('d')


def names(win):
    return [r.name for r in win.tree.rows]


def test_the_key_shows_the_window_and_puts_it_away(start, tmp_path):
    d = start()
    first = d.dm.cur
    press(d)
    win = shown(d)
    assert win is not first and win.transcript.lines == ['$ opd']
    assert (tmp_path / 'links').is_dir() and win.tree.rows[0].full == str(tmp_path / 'links')
    press(d)
    assert win.hidden and d.dm.cur is first
    press(d)
    assert d.dm.cur is win and not win.hidden and len(d.dm.windows) == 2
    d.dm.show(first)
    d.dm.pop(first)
    d.cmd('links')  # it is there, but not where the cursor is
    assert d.dm.cur is win and not win.hidden
    d.key(pygame.K_z, pygame.KMOD_CTRL)
    assert d.wait(lambda: win not in d.dm.windows)
    press(d)
    assert shown(d) is not win


def test_it_is_a_place_to_open_things_from(start, site, tmp_path):  # noqa: F811
    d = start()
    (tmp_path / 'links').mkdir()
    (tmp_path / 'links/news').symlink_to(f'{site.at}/two.html')
    press(d)
    win = shown(d)
    d.key(pygame.K_UP)
    assert names(win)[1] == f'news -> {site.at}/two.html'
    win.tree.go(1)
    d.type('\n')
    assert reading(d).address == f'{site.at}/two.html'


def test_link_takes_the_title_of_a_page(start, site, tmp_path):  # noqa: F811
    site.add('/t', '<title>One / two\n three</title><main><p>' + 'word ' * 60 + '</main>')
    d = start()
    d.cmd(f'cv {site.at}/t')
    reading(d)
    d.cmd('link')
    assert d.dm.dm_prompt == 'Name of the link: ' and d.dm.dm_input == 'One - two three'
    d.type('!\n')
    assert os.readlink(tmp_path / 'links/One - two three!') == f'{site.at}/t'
    assert d.dm.dm_output == '"One - two three!" is in ~/links.  LINKS (Ctrl+D) shows it.'
    d.cmd('link')
    d.key(pygame.K_ESCAPE)
    assert len(os.listdir(tmp_path / 'links')) == 1


def test_link_to_files_and_directories(start, tmp_path):
    d = start()
    (tmp_path / 'notes').write_text('one\n')
    (tmp_path / 'work').mkdir()
    d.type('wd work\n')
    d.prompt()
    d.cmd('link')
    d.type('\n')
    assert os.readlink(tmp_path / 'links/work') == str(tmp_path / 'work')
    d.cmd('ce ~/notes')
    d.cmd('link my notes')
    assert os.readlink(tmp_path / 'links/my notes') == str(tmp_path / 'notes')
    d.cmd('link work')
    assert '"work" - name already exists.  LINK -R replaces it' in d.dm.dm_output
    d.cmd('link work -r')
    assert os.readlink(tmp_path / 'links/work') == str(tmp_path / 'notes')
    d.cmd('link other/notes')
    assert os.path.islink(tmp_path / 'links/other/notes')
    d.cmd('link other -r')
    assert d.dm.dm_output == '?(dm) "other" - name already exists'
    for name in ('../out', '/tmp/out', '..'):
        d.cmd(f"link '{name}'")
        assert 'is not a name in ~/links' in d.dm.dm_output
    assert not (tmp_path / 'out').exists()


def test_link_to_the_name_selected_in_a_tree(start, tmp_path):
    d = start()
    (tmp_path / 'a').write_text('a')
    (tmp_path / 'b').write_text('b')
    d.type('opd; sel b\n')
    assert d.wait(lambda: d.dm.cur.tree and d.dm.cur.tree.selected)
    d.cmd('link')
    assert d.dm.dm_input == 'b'
    d.type('\n')
    assert os.readlink(tmp_path / 'links/b') == str(tmp_path / 'b')
    d.type('sel a b\n')
    assert d.wait(lambda: len(d.dm.cur.tree.selected) == 2)
    d.cmd('link')
    assert 'one name at a time' in d.dm.dm_output


def test_what_link_can_not_do(start):
    d = start()
    assert d.prompt()
    d.type('help cv\n')
    assert d.wait(lambda: len(d.dm.windows) == 2)
    for line, said in (
        ('link', 'go to its window first'),
        ('link -x', 'say LINK'),
        ('links now', 'takes nothing after it'),
        ('ce ~/new', None),
        ('link', 'go to its window first'),
    ):
        d.cmd(line)
        assert said is None or said in d.dm.dm_output, line
    d.key(F[11])
    press(d)
    shown(d)
    d.cmd('link')
    assert 'go to its window first' in d.dm.dm_output


@pytest.mark.parametrize('hidden', [False, True])
def test_wsave_has_it_back(login, tmp_path, hidden):  # noqa: F811
    d = login()
    d.prompt()
    press(d)
    win = shown(d)
    if hidden:
        press(d)
    d.cmd('wsave')
    line = next(s for s in saved(tmp_path).split('\n') if ' links' in s)
    assert line.endswith('links; wi' if hidden else 'links')
    rect = tuple(win.rect)
    d = login()
    assert d.wait(d.dm.links_window)
    win = d.dm.links_window()
    assert win.hidden == hidden and tuple(win.rect) == rect
    assert d.wait(lambda: win.tree) and len(d.dm.windows) == 2


def test_names():
    assert name_from('..A/B\n\x07 c ') == 'A-B c'
    assert name_from('word ' * 30) == ' '.join(['word'] * 12)
    assert name_from('x' * 90) == 'x' * 60
    assert name_for('https://x.y/a/b%20c/?q=1') == 'b c'
    assert name_for('https://x.y/') == 'x.y'


def test_link_with_an_address(start, site, tmp_path):  # noqa: F811
    d = start()
    links = tmp_path / 'links'
    d.type(f'link two {site.at}/two.html\n')  # Linux has a LINK too
    assert d.wait(lambda: any(f'xdmc link two {site.at}' in s for s in d.dm.transcript.lines))
    assert not (links / 'two').is_symlink()
    d.type(f'xdmc link two {site.at}/two.html\n')
    assert d.wait((links / 'two').is_symlink)
    assert os.readlink(links / 'two') == f'{site.at}/two.html'
    d.cmd('link my site www.example.com/a')
    assert os.readlink(links / 'my site') == 'https://www.example.com/a'
    d.cmd('link https://example.com/news/')
    assert d.dm.dm_input == 'news'
    d.type('\n')
    assert os.readlink(links / 'news') == 'https://example.com/news/'
    first = d.dm.cur
    d.type('xdmc links\n')
    win = shown(d)
    assert 'two' in [n.partition(' ')[0] for n in names(win)] and win is not first


def test_a_link_that_leads_nowhere_says_so(start, tmp_path):
    d = start()
    d.type('crl https://a.org a; crl b boeing.com; crl c notes; xdmc cv b\n')
    assert d.wait(lambda: 'not there' in d.dm.dm_output)
    assert d.dm.dm_output == (
        '?(dm) "b" - leads to "boeing.com", which is not there.  A web address begins with https://'
    )
    assert any('the name of the link comes first' in s for s in d.dm.transcript.lines)
    d.cmd('cv ~/c')
    assert d.dm.dm_output.endswith('leads to "notes", which is not there')


def test_https_may_be_left_out_before_www(tmp_path):
    (tmp_path / 'a').symlink_to('www.boeing.com')
    (tmp_path / 'b').symlink_to('boeing.com')
    assert web_link(str(tmp_path / 'a')) == 'https://www.boeing.com'
    assert web_link(str(tmp_path / 'b')) == ''
    (tmp_path / 'www.boeing.com').write_text('a file')
    assert web_link(str(tmp_path / 'a')) == ''


def test_the_key_brings_the_links_back_after_ctrl_e(start):
    d = start()
    press(d)
    win = shown(d)
    d.ctrl('e')
    assert win.bare
    press(d)
    assert win.hidden
    press(d)
    assert d.dm.cur is win and not win.bare
