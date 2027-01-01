"""The IdaiOS symbol on the DM line, and the name in pictures of the screen."""

import driver
import pygame
import pytest

from idaios import __version__
from idaios.dm import cpscr


@pytest.fixture(params=[(1280, 1024), (640, 360)])
def d(tmp_path, monkeypatch, request):
    d = driver.make(tmp_path, monkeypatch, size=request.param)
    assert d.prompt()
    d.dm.dm_output = ''
    return d


def dots(d, rect=None):
    d.dm.draw()
    return pygame.image.tobytes(
        d.dm.screen.subsurface(rect or d.dm.button().inflate(-6, -6)), 'RGB'
    )


def test_it_stays_with_and_without_a_message_and_the_indicators(d):
    looks = dots(d)
    assert len({looks[i : i + 3] for i in range(0, len(looks), 3)}) == 6  # three peaks
    d.dm.dm_output = 'A message.'
    assert dots(d) == looks
    d.dm.dm_output = 'x' * d.dm.message_room()
    assert dots(d) == looks
    d.cmd('status -off')
    d.dm.dm_output = ''
    assert dots(d) == looks


def test_the_prompt_stands_beside_it_and_a_click_finds_the_letter(d):
    d.key(driver.F[1])
    d.type('abcdef')
    x, y = d.dm.cursor_pixel(d.dm.dm_view)
    prompt = len('Command: abcdef') * d.dm.font.w
    assert x - prompt == d.dm.prompt_x > d.dm.button().right
    driver.Mouse(d).click((x - 3 * d.dm.font.w + 1, y + 2))
    assert d.dm.dm_cursor == 3
    d.type('x' * 200)  # it scrolls, and stays off the I at the end
    d.dm.draw()
    assert d.dm.cursor_pixel(d.dm.dm_view)[0] < d.dm.strip_cells()[0].right - 3 * d.dm.font.w


def test_in_black_and_white_it_is_black_and_white(d):
    d.cmd('mono -on')
    d.dm.dm_output = ''
    looks = dots(d)
    assert {looks[i : i + 3] for i in range(0, len(looks), 3)} == {b'\0' * 3, b'\xff' * 3}


def test_a_picture_has_the_name_on_it_and_in_it(d, tmp_path):
    out = d.dm.out_rect
    plain = dots(d, out)
    pic = cpscr.picture(d.dm)
    assert pygame.image.tobytes(pic.subsurface(out), 'RGB') != plain and not d.dm.signed
    assert dots(d, out) == plain  # the screen hasn't
    path = tmp_path / 'p.png'
    cpscr.save(cpscr.as_png(pic), str(path))
    assert f'tEXtSoftware\0IdaiOS {__version__}'.encode() in path.read_bytes()
    assert pygame.image.load(path).get_size() == pic.get_size()
