"""The tutorial: its windows, and that what it tells people to type does what it says."""

import re
import shutil

import pygame
import pytest
from driver import CTRL, UCONSOLE, F, make

from idaios import SYS_DIR
from idaios.dm.formatted import FormattedWindow
from idaios.dm.linkmenu import ACTION
from idaios.dm.typed import TypeWindow

TEXT = (SYS_DIR.parent / 'docs' / 'tutorial.md').read_text()
BLOCKS = [
    re.sub('^   ', '', b, flags=re.M)
    for b in re.findall(r'^ *```\n(.*?)^ *```$', TEXT, re.M | re.S)
]

pytestmark = pytest.mark.skipif(not shutil.which('cmark-gfm'), reason='cmark-gfm is missing')


def start(tmp_path, monkeypatch, **kw):
    drv = make(tmp_path, monkeypatch, **kw)
    assert drv.prompt()
    drv.type('tutorial\n')
    assert drv.wait(lambda: len(drv.dm.windows) == 3)
    assert drv.prompt()
    return drv


@pytest.fixture
def d(tmp_path, monkeypatch):
    drv = start(tmp_path, monkeypatch)
    yield drv
    drv.dm.end_session()
    pygame.quit()


@pytest.mark.parametrize('screen', [{}, {'size': (1024, 800)}, UCONSOLE])
def test_the_lessons_open_beside_a_shell_on_every_screen(tmp_path, monkeypatch, screen):
    d = start(tmp_path, monkeypatch, **screen)
    first, lessons, shell = d.dm.windows
    assert first.icon and isinstance(lessons, FormattedWindow) and d.dm.cur is shell
    assert not lessons.rect.colliderect(shell.rect)
    assert d.dm.win.contains(lessons.rect) and d.dm.win.contains(shell.rect)
    assert lessons.rect.h == shell.rect.h == d.dm.win.h
    d.key(pygame.K_TAB, CTRL)
    assert d.dm.cur is lessons
    d.dm.end_session()
    pygame.quit()


def pick(d):
    d.cmd('links -menu')
    d.dm.link_menu.choose(d.dm, 0, d.dm.link_menu.links)
    d.dm.pick_link(d.dm.link_menu.panels[1].items[0])


@pytest.mark.parametrize('windows', [1, 0])
def test_the_menu_of_links_opens_the_same_windows(tmp_path, monkeypatch, windows):
    d = start(tmp_path, monkeypatch)
    places = [tuple(w.rect) for w in d.dm.windows[1:]]
    d.dm.end_session()
    d = make(tmp_path, monkeypatch)
    assert d.prompt()
    if not windows:
        d.key(pygame.K_z, CTRL)
        assert d.wait(lambda: not d.dm.windows)
    pick(d)
    assert d.wait(lambda: len(d.dm.windows) == windows + 2) and d.prompt()
    assert [tuple(w.rect) for w in d.dm.windows[windows:]] == places
    assert all(w.icon for w in d.dm.windows[:windows]) and not d.dm.dm_output.startswith('?')
    assert d.dm.cur is d.dm.windows[-1]
    d.dm.end_session()
    pygame.quit()


def test_its_links_lead_somewhere(d):
    lessons = d.dm.windows[1]
    d.key(pygame.K_TAB, CTRL)
    assert d.wait(lambda: any('Path: Small tools' in s for s in lessons.active.pad.lines))
    for anchor in sorted(set(re.findall(r'\]\(#(.*?)\)', TEXT))):
        d.dm.dm_output = ''
        lessons.go_anchor(anchor)
        line = lessons.active.pad.line(lessons.active.line)
        assert re.sub(r'[^\w ]', '', line.strip()).lower().replace(' ', '-') == anchor


def answer(d, line):
    """What the shell says to a line from a lesson."""
    shown = d.dm.transcript
    assert d.prompt(), line  # what was written before may still be on its way
    before = len(shown.lines)
    d.type(line + '\n')
    assert d.wait(lambda: len(shown.lines) > before) and d.prompt(), line
    return shown.lines[before + 1 :]


def write(d, name, text):
    d.key(F[10])
    d.type(name + '\n')
    d.type(text)
    d.key(F[11])


def typed(starts):
    """The $ lines in the lessons that begin with one of these."""
    lines = [s[2:] for b in BLOCKS for s in b.splitlines() if s.startswith('$ ')]
    return [s for s in lines if s.startswith(starts)]


def test_the_albums(d, tmp_path):
    """Lessons 3 and 5 and two of the longer paths, as somebody goes through them."""
    albums = next(b for b in BLOCKS if b.startswith('Prince'))
    copied = re.findall(r'^(.*), (\d{4})(?:<br>)?$', TEXT[TEXT.index('Copy the rest') :], re.M)
    write(d, 'albums', albums + '\n'.join(f'{a}, {y}' for a, y in copied[:4]))
    for line in typed(('cpf', 'ld ?', 'fpat', 'srf', 'catf sorted', 'chpat')):
        assert not [s for s in answer(d, line) if s.startswith('?(')], line
    here = tmp_path / 'user_data/tutorial'
    assert (here / 'sorted').read_text().startswith('Bruce')
    assert len((here / 'sorted').read_text().splitlines()) == 7
    [line] = typed('chpat')
    assert '1984  Purple Rain (Prince)' in answer(d, line)

    answer(d, 'ld -c ?*.tape')
    d.ctrl('g')
    for command in next(b for b in BLOCKS if '1 dr' in b).splitlines():
        d.cmd(command.removeprefix('Command: '))
    d.key(F[12])
    mixes = ['friday.mix', 'monday.mix', 'party.mix']
    assert d.wait(lambda: sorted(p.name for p in here.glob('*.mix')) == mixes)

    write(d, 'year', next(b for b in BLOCKS if b.startswith('# year')))
    assert [answer(d, s)[0] for s in typed('year')] == [
        'Bruce Springsteen: Born in the U.S.A., 1984',
        'Duran Duran: Rio, 1982',
    ]


def test_the_first_line_of_a_command_file_can_say_which_screen_it_is_for(d, tmp_path):
    w, h = d.dm.win.size
    (tmp_path / 'places').write_text(f'wsave -for {2 * w} {2 * h}\n(200,200)dr; (1400,800) cp\n')
    d.cmd('cmdf ~/places')
    assert tuple(d.dm.cur.rect) == (100, 100, 600, 300)


def test_a_script_goes_in_the_menu(d, tmp_path):
    for line in typed(('crd ~', 'crl')):
        if line.startswith('crl'):
            write(d, '~/com/help_me', next(b for b in BLOCKS if b.startswith('xdmc cv')))
            assert d.wait((tmp_path / 'com/help_me').exists) and d.prompt()
        assert not [s for s in answer(d, line) if s.startswith('?(')], line
    d.cmd('links -menu')
    keys = d.dm.link_menu.panels[0].items[0]
    assert keys.name == 'Keys' and keys.icon is ACTION
    d.dm.pick_link(keys)
    assert d.wait(lambda: 'DM_KEYS.HLP' in d.dm.cur.title())


def test_the_directories_that_show_themselves(d):
    answer(d, 'cpf /SYS/HELP/LD.HLP plan; dlf plan')
    for page in ('cv notes', 'cv ~/user_data/deleted'):
        assert f'Command: {page}\n' in TEXT
    for start in ('crd notes', 'obty notes'):
        [line] = typed(start)
        answer(d, line)
    for page in ('cv ~/user_data/tutorial/notes', 'cv ~/user_data/deleted'):
        d.cmd(page)
        assert d.wait(lambda: isinstance(d.dm.cur, TypeWindow)), page
        d.key(F[11])
