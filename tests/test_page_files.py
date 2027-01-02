"""Pages in files here: addresses that begin with file:, a directory with an index.html,
and the style sheets that belong to a page, here and on the web."""

import json
import os

import pygame
import pytest
from driver import SHIFT, F, Mouse
from test_formatted import find, needs_asciidoctor, needs_cmark, reading
from test_web_pages import chrome, site  # noqa: F401  (fixtures)

from idaios.aegis import names
from idaios.dm import dressed, web
from idaios.dm.formatted import FormattedWindow
from idaios.dm.markup import ink_of
from idaios.dm.window import EditWindow, ShellWindow

INDEX = """<!doctype html><title>Kits</title><link rel="stylesheet" href="look/main.css">
<h1>Kits</h1><p class="red">See <a href="two.html#end">two</a> or <a href="{}">far</a>.</p>"""


@pytest.fixture
def kits(tmp_path):
    folder = tmp_path / 'my kits'
    (folder / 'look').mkdir(parents=True)
    (folder / 'index.html').write_text(INDEX.replace('{}', f'file://{tmp_path}/notes.txt'))
    (folder / 'two.html').write_text('<p>Second</p>' * 90 + '<h2 id="end">The end</h2>')
    (folder / 'look' / 'main.css').write_text('.red { color: #c00 }')
    (tmp_path / 'notes.txt').write_text('a note\n')
    return folder


def inks(win):
    return {ink_of(s.style) for r in win.shown for s in r.spans} - {None}


# ------------------------------------------------------------------ names
@pytest.mark.parametrize(
    'address, name',
    [
        ('file:///etc/hosts', '/etc/hosts'),
        ('FILE:/etc/hosts', '/etc/hosts'),
        ('file://localhost/etc/hosts', '/etc/hosts'),
        ('file:///a%20b/50%25#part', '/a b/50%'),
        ('file://node_7ffa/user/x', '//node_7ffa/user/x'),
        ('file:///C:/Users/x', '/mnt/c/Users/x'),
        ('file:///a%0ab', ''),
        ('file:x', ''),
        ('/etc/file:/x', ''),
        ('http://x/y', ''),
    ],
)
def test_the_name_in_an_address(address, name):
    assert names.file_name(address) == name


def test_a_path_becomes_an_address_and_a_path_again():
    path = '/a b/50% #1?/é'
    assert names.file_name(names.file_address(path)) == path


def test_commands_take_an_address_for_a_name(sh, tmp_path):
    (tmp_path / 'a b').write_text('text\n')
    at = f'file://{tmp_path}'
    assert sh(f'catf {at}/a%20b') == 'text\n'
    sh(f'cpf {at}/a%20b {at}/copy; crl link {at}/a%20b')
    assert (tmp_path / 'copy').read_text() == 'text\n'
    assert os.readlink(tmp_path / 'link') == f'{tmp_path}/a b'


# ------------------------------------------------------------------ in windows
def test_cv_takes_the_address_of_a_file_and_a_place_in_it(start, kits):
    d = start()
    at = names.file_address(str(kits))
    d.type(f'xdmc cv {at}/two.html#end\n')
    assert d.wait(lambda: d.dm.formatted_window)
    reading(d)
    assert d.lines[d.at[0]] == 'The end'
    d.key(F[9])
    d.type(f'{at}/index.html\n')
    assert reading(d).pad.path == str(kits / 'index.html')
    d.cmd(f'ce {at}/two.html')
    assert type(d.dm.cur) is EditWindow and not d.dm.cur.pad.readonly
    d.cmd(f'cv {at}/none.html')
    assert 'name not found' in d.dm.dm_output


def test_an_address_in_text_opens_the_page(start, kits, tmp_path):
    d = start()
    (tmp_path / 'list').write_text(f'My kits: file://{tmp_path}/my%20kits/two.html#end.\n')
    d.cmd('cv ~/list')
    find(d, 'file:')
    Mouse(d).click(d.dm.cursor_pixel(d.dm.cur.active), 3)
    assert reading(d).pad.path == str(kits / 'two.html') and d.lines[d.at[0]] == 'The end'


def test_links_from_file_to_file(start, kits, tmp_path):
    d = start()
    d.cmd("cv '~/my kits/index.html'")
    win = reading(d)
    assert inks(win) == {(0xCC, 0, 0)}  # so the sheet beside it was read
    find(d, 'far')
    d.key(pygame.K_RETURN)
    assert d.lines == ['a note'] and d.dm.cur.pad.path == str(tmp_path / 'notes.txt')


def test_a_link_to_another_node_does_not_hold_up_drawing(start, far, tmp_path):
    nodes = tmp_path / 'ssh' / 'nodes.json'  # the home is here: CV looks there for types
    nodes.write_text(json.dumps(json.loads(nodes.read_text()) | {'homes': {}}))
    (tmp_path / 'a.html').write_text(
        '<p>See <a href="//node_32d8/home/grant/b.html">b</a> and '
        '<a href="//node_9999/x">c</a><img src="file://node_32d8/home/grant/x.png" alt="x">'
    )
    (far.home / 'b.html').write_text('<p>Far off')
    d = start()
    d.cmd(f'cv {tmp_path}/a.html')
    win = d.dm.cur
    assert d.wait(lambda: 'See b' in d.lines[0])
    d.dm.draw()
    far.answers.set()
    win.active.go(0, d.lines[0].index('b and'))
    d.key(pygame.K_RETURN)
    assert d.wait(lambda: d.dm.cur is not win)
    reading(d)
    assert d.lines == ['Far off']


# ------------------------------------------------------------------ a directory's page
def test_a_directory_with_an_index_is_shown_as_its_page(start, kits, tmp_path):
    d = start()
    d.type("xdmc cv 'my kits'\n")
    assert d.wait(lambda: d.dm.formatted_window)
    win = reading(d)
    assert win.pad.path == str(kits / 'index.html') and d.lines[0] == 'Kits'
    assert 'OPD shows the files' in d.dm.dm_output
    find(d, 'two')
    d.key(pygame.K_RETURN)
    assert reading(d).pad.path == str(kits / 'two.html')
    d.cmd(f'cv {tmp_path}/my kits/look')  # there is none in this one
    assert not d.dm.formatted_window


@needs_cmark
@needs_asciidoctor
def test_a_directory_can_have_its_page_in_markdown_or_asciidoc(start, tmp_path):
    d = start()
    notes = tmp_path / 'notes'
    notes.mkdir()
    for name, text in [
        ('index.adoc', '= From AsciiDoc'),
        ('index.md', '# From *Markdown*'),
        ('index.html', '<h1>From HTML</h1>'),
    ]:  # each comes before those written so far
        (notes / name).write_text(text)
        d.cmd('cv ~/notes')
        assert reading(d).pad.path == str(notes / name)
        assert d.lines[0].startswith('From') and 'OPD shows the files' in d.dm.dm_output


def test_the_page_of_a_directory_without_the_program_for_it(start, tmp_path, monkeypatch):
    (tmp_path / 'index.md').write_text('# Notes')
    monkeypatch.setenv('PATH', str(tmp_path))
    d = start()
    d.cmd('cv ~')
    assert d.lines == ['# Notes'] and 'cmark-gfm' in d.dm.dm_output


def test_browse_needs_html_in_a_directory(start, tmp_path, chrome):  # noqa: F811
    (tmp_path / 'index.md').write_text('# Notes')
    d = start()
    d.cmd('browse ~')
    assert 'not a web page' in d.dm.dm_output and not d.dm.formatted_window


def test_the_right_button_on_a_directory_shows_its_files(start, kits, tmp_path):
    d = start()
    (tmp_path / 'list').write_text("'my kits'\n")
    d.cmd('cv ~/list')
    d.dm.cur.active.go(0, 3)
    Mouse(d).click(d.dm.cursor_pixel(d.dm.cur.active), 3)
    assert not d.dm.formatted_window
    assert isinstance(d.dm.cur, ShellWindow) or d.dm.cur.pad.path != str(kits / 'index.html')


# ------------------------------------------------------------------ BROWSE
def test_browse_runs_the_programs_of_a_file(start, kits, chrome):  # noqa: F811
    d = start()
    d.type("xdmc browse 'my kits'\n")
    assert d.wait(lambda: d.dm.formatted_window)
    win = reading(d)
    assert win.run and d.lines[-1] == 'Made next'
    assert chrome.read_text().split()[-1] == names.file_address(str(kits / 'index.html'))
    d.cmd(f'cv {kits}/index.html')  # the same window, without them
    assert reading(d) is win and d.lines[0] == 'Kits' and not win.run
    d.cmd('browse')
    assert reading(d) is win and d.lines[-1] == 'Made next'
    d.cmd('browse file:///etc/passwd')
    assert 'not a web page' in d.dm.dm_output
    d.cmd('browse file:///etc/none.html')
    assert 'name not found' in d.dm.dm_output
    d.cmd('wsave')
    kept = (kits.parent / 'user_data/windows_dm').read_text()
    assert 'browse' in kept and 'my kits/index.html' in kept


# ------------------------------------------------------------------ pages from the web
def test_the_sheets_of_a_page_are_fetched(start, site):  # noqa: F811
    d = start()
    site.add('/p', '<link rel=stylesheet href=/s/a.css><p class=a>One</p><p class=b>Two</p>Three')
    site.add('/s/a.css', '@import "b.css"; .a { color: #00c }', 'text/css')
    site.add('/s/b.css', '.b { display: none }', 'text/css')
    d.cmd(f'cv {site.at}/p')
    win = reading(d)
    assert [s for s in d.lines if s] == ['One', 'Three'] and inks(win) == {(0, 0, 0xCC)}
    assert [p for p, _ in site.asked] == ['/p', '/s/a.css', '/s/b.css']


def test_a_sheet_that_does_not_come_is_not_waited_for_long(start, site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(dressed, 'PATIENCE', 0.2)
    d = start()
    site.add('/p', '<link rel=stylesheet href=/gone.css><style>p{color:#00c}</style><p>One')
    real = web.fetch

    def fetch(address, stopped, *more):
        while address.endswith('.css') and not stopped():
            pass
        return real(address, stopped, *more)

    monkeypatch.setattr(web, 'fetch', fetch)
    d.cmd(f'cv {site.at}/p')
    assert inks(reading(d)) == {(0, 0, 0xCC)} and d.lines == ['One']


def test_a_page_from_the_web_gets_nothing_from_here(start, site, kits):  # noqa: F811
    d = start()
    at = names.file_address(str(kits))
    site.add(
        '/p',
        f'<link rel=stylesheet href="{at}/look/main.css"><style>@import "{at}/look/main.css";'
        f'</style><p class=red>One <a href="{at}/two.html">two</a> '
        f'{at}/two.html</p><img src="{at}/x.png" alt="x">',
    )
    d.cmd(f'cv {site.at}/p')
    win = reading(d)
    assert not inks(win)
    find(d, 'two')
    for act in (
        lambda: d.key(pygame.K_RETURN),
        lambda: d.key(F[9], SHIFT),
        lambda: Mouse(d).click(d.dm.cursor_pixel(win.active)),
        lambda: Mouse(d).click(d.dm.cursor_pixel(win.active), 3),
    ):
        act()
        assert d.dm.cur is win and 'leads to' in d.dm.dm_output
        d.dm.dm_output = ''
    find(d, 'file:')
    Mouse(d).click(d.dm.cursor_pixel(win.active), 3)
    assert d.dm.cur is win
    with pytest.raises(web.WebError):
        dressed.from_web(f'{at}/look/main.css', lambda: False)


def test_a_file_fetches_nothing_from_the_web(start, site, tmp_path):  # noqa: F811
    (tmp_path / 'a.html').write_text(f'<link rel=stylesheet href="{site.at}/a.css"><p>One')
    d = start()
    d.cmd('cv ~/a.html')
    reading(d)
    assert d.lines == ['One'] and not site.asked


def test_other_rules_for_another_width_and_for_black_and_white(start, tmp_path):
    (tmp_path / 'a.html').write_text(
        '<style>.wide, .mono {display: none} @media (min-width: 500px) {.wide {display: block}}'
        '@media (monochrome) {.mono {display: block}}</style>'
        '<p>One</p><p class=wide>Wide</p><p class=mono>Mono</p>'
    )
    d = start()
    d.cmd('cv ~/a.html')
    win = reading(d)
    assert [s for s in d.lines if s] == ['One', 'Wide']
    d.cmd('mono')
    assert d.wait(lambda: d.dm.draw() or [s for s in d.lines if s] == ['One', 'Wide', 'Mono'])
    d.dm.set_rect(win, pygame.Rect(win.rect.topleft, (300, win.rect.h)))
    assert d.wait(lambda: d.dm.draw() or [s for s in d.lines if s] == ['One', 'Mono'])
    assert isinstance(d.dm.cur, FormattedWindow)
