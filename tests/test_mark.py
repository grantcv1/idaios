"""The IdaiOS symbol in the DM's output window, and the name in pictures of the screen."""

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
    return pygame.image.tobytes(d.dm.screen.subsurface(rect or d.dm.mark_box()), 'RGB')


def test_it_stays_with_and_without_a_message_and_the_indicators(d):
    box, looks = d.dm.mark_box(), dots(d)
    assert len({looks[i : i + 3] for i in range(0, len(looks), 3)}) == 6  # three peaks
    d.dm.dm_output = 'A message.'
    assert d.dm.mark_box() == box and dots(d) == looks
    d.cmd('status -off')
    d.dm.dm_output = ''
    assert dots(d) == looks


def test_a_message_that_needs_the_room_gets_it_but_not_in_a_picture(d):
    d.dm.dm_output = 'x' * d.dm.message_room()
    assert d.dm.mark_box() is None
    d.dm.draw()
    d.dm.signed = True
    assert d.dm.mark_box()


def test_a_click_says_what_this_is_and_leaves_the_cursor(d):
    at = d.dm.mark_box().center
    focus = d.dm.focus
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        d.dm.handle(pygame.event.Event(kind, pos=at, button=1))
    assert d.dm.dm_output == f'IdaiOS {__version__}   {d.dm.node.path}' and d.dm.focus == focus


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
    cpscr.save(pic, str(path))
    assert f'tEXtSoftware\0IdaiOS {__version__}'.encode() in path.read_bytes()
    assert pygame.image.load(path).get_size() == pic.get_size()
