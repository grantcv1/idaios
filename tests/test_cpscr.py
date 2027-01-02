"""CPSCR: the screen as a picture in a file."""

import pygame
import pytest
from driver import CTRL, SHIFT, UCONSOLE, make

from idaios.dm import cpscr


@pytest.fixture
def start(tmp_path, monkeypatch):
    made = []

    def go(**kw):
        made.append(make(tmp_path, monkeypatch, **kw))
        assert made[-1].prompt()
        return made[-1]

    yield go
    for d in made:
        d.dm.end_session()
    pygame.quit()


def shoot(d, line):
    """On the DM line, by way of CPO.  Until the DM has said what came of it."""
    d.dm.dm_output = ''
    d.cmd('cpo ' + line)
    assert d.wait(lambda: d.dm.dm_output and not d.dm.jobs), line


def dots(surface):
    return pygame.image.tobytes(surface, 'RGB')


def test_cpo_gives_a_png_without_the_command_in_it(start, tmp_path):
    d = start()
    shoot(d, 'cpscr ~/shot')
    assert d.dm.dm_output == 'Screen copied to ~/shot.png'
    raw = (tmp_path / 'shot.png').read_bytes()
    assert raw.startswith(b'\x89PNG')
    pic = pygame.image.load(tmp_path / 'shot.png')
    assert pic.get_size() == (1280, 1024)
    d.dm.dm_output = ''
    d.dm.draw()
    strip = d.dm.out_rect  # all but the name, which only the picture has
    assert dots(pic.subsurface(strip)) != dots(d.dm.screen.subsurface(strip))
    for s in (pic, d.dm.screen):
        s.fill((0, 0, 0), strip)
    assert dots(pic) == dots(d.dm.screen)


def test_picture_is_never_written_over_unasked(start, tmp_path):
    d = start()
    (tmp_path / 'shot.png').write_text('mine')
    shoot(d, 'cpscr ~/shot.png')
    assert 'already exists' in d.dm.dm_output
    assert (tmp_path / 'shot.png').read_text() == 'mine'
    shoot(d, 'cpscr ~/shot.png -r')
    assert (tmp_path / 'shot.png').read_bytes().startswith(b'\x89PNG')
    assert [p.name for p in tmp_path.glob('shot*')] == ['shot.png']


def test_without_a_name_and_from_the_keys(start, tmp_path):
    d = start()
    shoot(d, 'cpscr')
    (made,) = (tmp_path / 'user_data/screens').iterdir()
    assert made.name.startswith('screen_4e0_') and made.suffix == '.png'
    for mod in (0, SHIFT, CTRL):
        made.unlink()
        d.key(pygame.K_PRINTSCREEN, mod)
        assert d.wait(lambda: any((tmp_path / 'user_data/screens').iterdir()))
        (made,) = (tmp_path / 'user_data/screens').iterdir()


def test_key_card_can_be_in_the_picture(start, tmp_path):
    d = start()
    d.dm.card.due = 0
    d.key(pygame.K_PRINTSCREEN, SHIFT)
    assert d.dm.card.shown


def test_uconsole_picture_is_upright_and_as_large_as_the_panel(start, tmp_path):
    d = start(**UCONSOLE)
    shoot(d, 'cpscr ~/shot')
    assert pygame.image.load(tmp_path / 'shot.png').get_size() == (1280, 720)


def test_it_is_not_a_command_of_the_dm(start, tmp_path):
    d = start()
    d.cmd('cpscr ~/shot')
    assert 'is a shell command' in d.dm.dm_output and not (tmp_path / 'shot.png').exists()


def test_inverse_is_for_black_and_white(start, tmp_path):
    d = start()
    shoot(d, 'cpscr ~/shot -inv')
    assert 'MONO -ON' in d.dm.dm_output and not (tmp_path / 'shot.png').exists()
    d.cmd('mono -on')
    plain, turned = dots(cpscr.picture(d.dm)), dots(cpscr.picture(d.dm, inverse=True))
    assert all(a + b == 255 for a, b in zip(plain[::101], turned[::101]))


def test_shell_waits_for_the_file(start, tmp_path):
    d = start()
    d.type("cpscr shot; existf shot.png; args 'there'\n")
    assert d.wait(lambda: 'there' in d.dm.transcript.lines)
    assert (tmp_path / 'shot.png').exists()
    assert d.prompt()
    d.type('cpscr shot\n')
    assert d.wait(lambda: any('already exists' in s for s in d.dm.transcript.lines))
    d.type("cpscr -r shot; args 'again'\n")
    assert d.wait(lambda: 'again' in d.dm.transcript.lines)
    assert d.prompt()
    d.type('cpscr nowhere/shot\n')
    assert d.wait(lambda: any('no such directory' in s for s in d.dm.transcript.lines))
    assert d.prompt()
    d.type('cpscr\n')
    assert d.wait(lambda: any('/screens/screen_4e0' in s for s in d.dm.transcript.lines))
