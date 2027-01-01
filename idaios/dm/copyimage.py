"""XI, COPY_IMAGE: a window, or a marked part of one, as a picture.

CPSCR is its neighbour in the shell, for the whole screen.  Aegis's XI wrote a GMF file,
in `node_data/paste_buffers when it was given no name.  Here that is the paste buffer that
other programs share, and the picture is a PNG.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pygame

from . import editpad
from .calcwin import CalcWindow
from .pictures import ClockWindow
from .picturewin import PictureWindow, picture_area
from .script import Command
from .viewer import enlarged
from .window import DMError, ShellWindow, View, Window

WINDOW = 'Window'


@contextmanager
def _put(dm, **values: object) -> Iterator[None]:
    """The DM with other values while the picture is drawn."""
    before = {name: getattr(dm, name) for name in values}
    try:
        for name, value in values.items():
            setattr(dm, name, value)
        yield
    finally:
        for name, value in before.items():
            setattr(dm, name, value)


def _crop(dm, area: pygame.Rect) -> pygame.Surface:
    """A part of what is drawn now, dot for dot as on the display."""
    k = dm.scale
    pic = enlarged(dm)
    dots = pygame.Rect(area.x * k, area.y * k, area.w * k, area.h * k).clip(pic.get_rect())
    if not (dots.w and dots.h):
        raise DMError('there is nothing to copy there')
    return pic.subsurface(dots).copy()


def copy(dm, cmd: Command) -> tuple[pygame.Surface, str]:
    """The picture that XI asks for, and what it is of."""
    mark = dm.marks[-1] if dm.marks else None
    # The cursor and the range in reverse aren't part of what is copied.
    plain = {'focus': 'dm', 'echo': None, 'flash': None}
    try:
        if cmd.xy or dm.desk:
            return _of_screen(dm, cmd, plain), 'Part of the screen'
        win = dm.cur
        if win is None:
            raise DMError('there is no window to copy')
        textless = (
            PictureWindow,
            CalcWindow,
            ClockWindow,
        )  # as for XC, a mark elsewhere is no matter
        whole = mark is None or win.icon or isinstance(win, textless)
        area = dm.box(win) if whole else _range(dm, dm.v)
        if whole and isinstance(win, PictureWindow) and win.marked and win.marked.on(win.page):
            area, whole = _marked_words(dm, win), False
        with _unmarked(win), _put(dm, **plain, stack=[win]):
            # Alone, so that one in front of it is not in the picture.
            dm.screen.set_clip(None)
            if win.icon:
                dm.draw_icon(win, area)
            else:
                dm.draw_window(win)
            return _crop(dm, area), (WINDOW if whole else 'Marked part')
    finally:
        dm.dirty = True  # the display has yet to show its own picture again


def _of_screen(dm, cmd: Command, plain: dict) -> pygame.Surface:
    first, second = dm.points(cmd)
    if first is None:
        raise DMError('mark one corner of what you want, and go to the other')
    area = dm.region_rect(first, second)
    with _put(dm, **plain, desk=None, pointer_shown=False):
        dm.draw()
        return _crop(dm, area)


@contextmanager
def _unmarked(win: Window) -> Iterator[None]:
    """A page of a PDF without its marked words in reverse."""
    if not isinstance(win, PictureWindow):
        yield
        return
    with _put(win, marked=None, hit=None):
        yield


def _marked_words(dm, win: PictureWindow) -> pygame.Rect:
    places = win.places()
    area = places[0].unionall(places[1:])
    a, k = picture_area(dm, win), dm.scale
    left, top = a.x + area.x // k, a.y + area.y // k
    right, bottom = a.x - (-area.right // k), a.y - (-area.bottom // k)
    return pygame.Rect(left, top, right - left, bottom - top).clip(a)


def _range(dm, v: View) -> pygame.Rect:
    """The smallest rectangle around what of the marked range is in view."""
    dm.region()  # complains about a mark in another pad
    pane = next(r for view, r in dm.pane_rects(v.win) if view is v)
    hidden = isinstance(v.win, ShellWindow) and v is v.win.inp and v.win.hiding()
    top = v.first_line()
    rows, lefts, rights = [], [], []
    with _put(dm, echo=dm.marks[-1], echo_rect=bool(dm.echo and dm.echo_rect)):
        for i in range(top, min(v.pad.count, top + v.rows)):
            span = None if hidden else dm.marked(v, i)
            if span is None:
                continue
            raw = v.pad.line(i)
            rows.append(i - top)
            lefts.append(v.indent(i) + editpad.visual_col(raw, span[0]))
            rights.append(v.indent(i) + editpad.visual_col(raw, span[1]))
    if not rows:
        raise DMError('nothing that is marked is in view')
    left = min(max(0, min(lefts) - v.left), v.cols)
    right = min(max(0, max(rights) - v.left), v.cols)
    cw, ch = dm.font.w, dm.font.h
    return pygame.Rect(
        pane.x + dm.pad_x + left * cw,
        pane.y + dm.pane_pad(v) + rows[0] * ch,
        (right - left) * cw,
        (rows[-1] - rows[0] + 1) * ch,
    )
