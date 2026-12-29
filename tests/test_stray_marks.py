"""Clicking and typing never select text by accident; dragging does."""

import pytest

pygame = pytest.importorskip("pygame")

from test_pads import F, d, make  # noqa: E402,F401
from test_windows import uc  # noqa: E402,F401


class Hand:
    """The console's mouse: relative movement, drawn by IdaiOS itself."""

    def __init__(self, drv):
        self.d, self.dm = drv, drv.dm
        self.dm.pointer = [0.0, 0.0]

    def ev(self, kind, **kw):
        self.dm.handle(pygame.event.Event(kind, pos=(0, 0), **kw))
        self.dm.draw()

    def on_input(self, col):
        dm = self.dm
        r = dm.pane_rects(dm.cur)[1][1]
        dm.pointer = [r.x + dm.pad_x + (2 + col) * dm.font.w + 2.0, r.centery]

    def down(self):
        self.ev(pygame.MOUSEBUTTONDOWN, button=1)

    def up(self):
        self.ev(pygame.MOUSEBUTTONUP, button=1)

    def move(self, dx, held=1):
        self.ev(pygame.MOUSEMOTION, rel=(dx * self.dm.scale, 0), buttons=(held, 0, 0))


@pytest.fixture
def hand(uc):  # noqa: F811
    assert uc.prompt()
    return Hand(uc)


def test_an_unsteady_click_does_not_mark(hand):
    d, dm = hand.d, hand.dm                                   # noqa: F811
    hand.on_input(40)
    hand.down()
    hand.move(1)
    hand.up()
    assert not dm.marks and dm.echo is None and d.at == (0, 0)
    d.type("grep")
    assert not dm.marks and dm.echo is None and d.lines == ["grep"]


def test_a_release_that_never_came_does_not_mark(hand):
    hand.on_input(40)
    hand.down()
    hand.move(30, held=0)
    assert not hand.dm.marks and hand.dm.drag is None


def test_a_drag_stays_in_the_text_and_goes_when_you_type(hand):
    d, dm = hand.d, hand.dm                                   # noqa: F811
    d.type("one two")
    hand.on_input(4)
    hand.down()
    hand.move(200)
    hand.up()
    assert d.at == (0, 7) and dm.echo
    d.key(F[2])
    assert dm.buffers[""] == "two" and not dm.marks
    for undo in (lambda: d.type("x"), lambda: (hand.on_input(1), hand.down(), hand.up())):
        hand.on_input(4)
        hand.down()
        hand.move(200)
        hand.up()
        assert dm.echo
        undo()
        assert not dm.marks and dm.echo is None


def test_the_mark_key_still_lasts_while_typing(hand):
    hand.d.key(F[5])
    hand.d.type("abc")
    hand.d.key(F[2])
    assert hand.dm.buffers[""] == "abc"
