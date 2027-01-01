"""A window on a picture or a PDF file: which part of which page is in view, how
large, and how it is drawn.  The commands for it are in ``viewer.py``, and the
reading of the file in ``document.py``.
"""

from __future__ import annotations

from collections.abc import Callable

import pygame

from .document import PDF, SVG, WHOLE_DOTS, Box, Job, Picture, Size
from .editpad import Pad, stamp_of
from .marking import Marked
from .window import EditWindow

NEARLY = 245  # white, after a picture has been saved as JPEG or made smaller
ZOOMS = (5, 10, 15, 25, 33, 50, 67, 75, 100, 125, 150, 200, 300, 400, 600, 800, 1200, 1600)


class PictureWindow(EditWindow):
    """To everything that isn't in this file, a read-only pad with nothing in it."""

    def __init__(self, path: str, kind: str, wake: Callable[[], object]) -> None:
        super().__init__(Pad('edit', [''], path=path, readonly=True))
        self.kind = kind
        self.wake = wake
        self.page = 0
        self.zoom: str | int = 'fit'  # 'fit', 'width', or percent
        self.turn = 0  # degrees clockwise
        self.left = self.top = 0  # of the part in view, in dots of the display
        self.room: Size = (1, 1)  # for the page, likewise
        self.hit: tuple[int, int, int] | None = None  # page, line, column of what was found
        self.boxes: list[Box] = []  # and where on the page that is
        self.marked: Marked | None = None  # by dragging over the text
        self.shaped = False  # it has the size that suits what is in it, or that the user gave
        self.given: pygame.Rect | None = None  # the first of these, while it is that
        self.then: Callable[[], None] | None = None  # to do when the text has been read
        self.seen = -1
        self.kept: tuple[tuple, pygame.Surface] | None = None  # what is in view, as last drawn
        self.blank = True  # there was nothing to draw it from
        self.small: tuple[tuple, pygame.Surface] | None = None  # for the icon
        self.read()

    def read(self) -> None:
        self.pad.stamp = stamp_of(self.pad.path)
        self.doc = {'pdf': PDF, 'svg': SVG}.get(self.kind, Picture)(self.pad.path, self.wake)

    def read_again(self) -> bool:
        """If the file has changed.  It stays on the same page."""
        if not self.pad.changed_on_disk():
            return False
        self.doc.close()
        self.hit, self.boxes, self.kept, self.then = None, [], None, None
        self.marked = None
        self.read()
        return True

    def close(self) -> None:
        super().close()
        self.doc.close()

    def icon_label(self) -> str:
        return 'PDF' if self.kind == 'pdf' else 'PICTURE'

    def place(self) -> str:
        """What the legend has at the right: the page, or a picture's size."""
        if not self.doc.pages:
            return ''
        if self.kind == 'pdf':
            return f'{self.page + 1}/{len(self.doc.pages)}'
        return f'{self.percent():.0f}%'

    def news(self) -> bool:
        """Has the document drawn something since this was last asked?"""
        before, self.seen = self.seen, self.doc.news
        if self.seen != before and self.doc.pages:
            self.page = min(self.page, len(self.doc.pages) - 1)
        return self.seen != before

    # -------------------------------------------------------------- sizes
    def natural(self) -> Size:
        w, h = self.doc.pages[self.page] if self.doc.pages else (1, 1)
        return (h, w) if self.turn % 180 else (w, h)

    def percent(self) -> float:
        (w, h), (rw, rh) = self.natural(), self.room
        if self.zoom == 'width':
            return 100 * rw / w
        if self.zoom == 'fit':
            fits = 100 * min(rw / w, rh / h)
            return fits if self.kind == 'pdf' else min(100, fits)  # small ones stay as they are
        return float(self.zoom)

    def size(self) -> Size:
        """Of the whole page, in dots of the display."""
        (w, h), k = self.natural(), self.percent() / 100
        return max(1, round(w * k)), max(1, round(h * k))

    def most(self) -> tuple[int, int]:
        (w, h), (rw, rh) = self.size(), self.room
        return max(0, w - rw), max(0, h - rh)

    def keep_in_view(self) -> None:
        x, y = self.most()
        self.left, self.top = min(max(0, self.left), x), min(max(0, self.top), y)

    def measure(self, dm) -> None:
        a = picture_area(dm, self)
        room = max(1, a.w * dm.scale), max(1, a.h * dm.scale)
        if room != self.room:
            centre, at_top = self.centre(), self.top <= 0
            self.room = room
            self.look_at(*centre)
            if at_top:
                self.top = 0

    def centre(self) -> tuple[float, float]:
        """The middle of the view, as parts of the page."""
        (w, h), (rw, rh) = self.size(), self.room
        return (self.left + min(w, rw) / 2) / w, (self.top + min(h, rh) / 2) / h

    def look_at(self, x: float, y: float) -> None:
        (w, h), (rw, rh) = self.size(), self.room
        self.left, self.top = round(x * w - min(w, rw) / 2), round(y * h - min(h, rh) / 2)
        self.keep_in_view()

    def corner(self) -> tuple[int, int]:
        """Where in the view the page begins: a small one is in the middle."""
        (w, h), (rw, rh) = self.size(), self.room
        return max(0, (rw - w) // 2) - self.left, max(0, (rh - h) // 2) - self.top

    def on_page(self, x: float, y: float) -> tuple[float, float]:
        """A point in the view, as parts of the page before it was turned."""
        (w, h), (left, top) = self.size(), self.corner()
        x, y = (x - left) / w, (y - top) / h
        return _turned((x, y, x, y), -self.turn % 360)[:2]

    # -------------------------------------------------------------- moving
    def go_page(self, n: int, end: bool = False) -> None:
        self.page = min(max(0, n), max(0, len(self.doc.pages) - 1))
        self.top = self.most()[1] if end else 0
        self.keep_in_view()

    def scroll(self, dx: int, dy: int) -> None:
        """At the end of a page, on to the next; at its top, back to the one before."""
        most = self.most()[1]
        if dy > 0 and self.top >= most:
            if self.page + 1 < len(self.doc.pages):
                self.go_page(self.page + 1)
        elif dy < 0 and self.top <= 0:
            if self.page:
                self.go_page(self.page - 1, end=True)
        else:
            self.top += dy
        self.left += dx
        self.keep_in_view()

    def set_zoom(self, zoom: str | int) -> None:
        x, y = self.centre()
        at_top = self.top <= 0
        self.zoom = zoom
        self.look_at(x, y)
        if at_top:
            self.top = 0

    def next_zoom(self, step: int) -> int:
        now = self.percent()
        if step > 0:
            return next((z for z in ZOOMS if z > now * 1.02), ZOOMS[-1])
        return next((z for z in reversed(ZOOMS) if z < now * 0.98), ZOOMS[0])

    def show_hit(self) -> None:
        """Bring what was found into view, a third of the way down."""
        x1, y1, x2, _ = _turned(self.boxes[0], self.turn)
        (w, h), (rw, rh) = self.size(), self.room
        if not self.top <= y1 * h < self.top + rh * 0.9:
            self.top = round(y1 * h - rh / 3)
        if not (self.left <= x1 * w and x2 * w <= self.left + rw):
            self.left = round(x1 * w - rw / 3)
        self.keep_in_view()

    # -------------------------------------------------------------- drawing
    def look(self) -> tuple:
        """What the picture is drawn from (see Drawing.look_of)."""
        return (
            self.doc.news,
            self.page,
            self.zoom,
            self.turn,
            self.left,
            self.top,
            self.room,
            tuple(self.boxes),
            self.marked,
        )

    def job(self, page: int) -> Job:
        """The page, or if it is very large the part around the view."""
        w, h = self.size()
        if w * h <= WHOLE_DOTS:
            return Job(page, (w, h), self.turn)
        rw, rh = self.room
        # twice the view each way, and the same one for a while as it scrolls
        x = max(0, self.left // (rw // 2 or 1) * (rw // 2) - rw // 4)
        y = max(0, self.top // (rh // 2 or 1) * (rh // 2) - rh // 4)
        return Job(page, (w, h), self.turn, (x, y, min(w - x, 2 * rw), min(h - y, 2 * rh)))

    def view(self, mono: bool, paper: tuple, ink: tuple) -> pygame.Surface:
        """What is in view, dot for dot as on the display."""
        key = (*self.look(), mono, paper)
        if self.kept and self.kept[0] == key:
            return self.kept[1]
        out = pygame.Surface(self.room)
        out.fill(paper)
        w, h = self.size()
        at = self.corner()
        shown = self.page_as_drawn(self.job(self.page))
        self.blank = shown is None
        if shown:
            pic, (x, y) = shown
            out.blit(pic, (at[0] + x, at[1] + y))
            if mono:
                dither(out, pygame.Rect(at, (w, h)).clip(out.get_rect()))
        if self.kind == 'pdf' and self.doc.pages:
            pygame.draw.rect(out, ink, pygame.Rect(at, (w, h)).inflate(2, 2), 1)
        if shown:
            reverse(out, self.places())
        self.kept = key, out
        return out

    def places(self) -> list[pygame.Rect]:
        """Where in the view that is which is shown in reverse."""
        (w, h), at, places = self.size(), self.corner(), []
        for box in self.in_reverse():
            x1, y1, x2, y2 = _turned(box, self.turn)
            r = pygame.Rect(at[0] + x1 * w, at[1] + y1 * h, (x2 - x1) * w, (y2 - y1) * h)
            places.append(r.inflate(4, 2))
        return places

    def in_reverse(self) -> list[Box]:
        """What was found on this page, and what is marked on it."""
        boxes = list(self.boxes) if self.hit and self.hit[0] == self.page else []
        if self.marked and self.marked.on(self.page):
            boxes += self.marked.boxes(self.doc.text[self.page], self.page)
        return boxes

    def page_as_drawn(self, job: Job) -> tuple[pygame.Surface, tuple[int, int]] | None:
        """What there is of this page, and where on the page it goes.  Until it is
        ready at this size it is stretched from another: rough, but in its place."""
        doc = self.doc
        if not doc.pages:
            return None
        drawn = dict(doc.drawn)  # the thread may add to it meanwhile
        ahead = [self.job(self.page + 1)] if self.page + 1 < len(doc.pages) else []
        doc.ask(job, *(ahead if job.part is None and ahead[:1] != [job] else []))
        if job in drawn:
            return drawn[job], (job.part or (0, 0))[:2]
        w, h = job.size
        for old, pic in reversed(drawn.items()):
            if (old.page, old.turn) != (job.page, job.turn):
                continue
            kx, ky = w / old.size[0], h / old.size[1]
            x0, y0 = (old.part or (0, 0))[:2]
            x, y = int(self.left / kx) - x0, int(self.top / ky) - y0
            r = pygame.Rect(x, y, int(self.room[0] / kx) + 2, int(self.room[1] / ky) + 2)
            r = r.clip(pic.get_rect())
            if r.w and r.h:
                near = pygame.transform.scale(
                    pic.subsurface(r), (max(1, round(r.w * kx)), max(1, round(r.h * ky)))
                )
                return near, (round((r.x + x0) * kx), round((r.y + y0) * ky))
        return None

    def says(self) -> str:
        """In place of a page: why there is none."""
        return f'This file {self.doc.problem}.' if self.doc.problem else 'Reading ...'


def _turned(box: Box, turn: int) -> Box:
    x1, y1, x2, y2 = box
    if turn == 90:
        return 1 - y2, x1, 1 - y1, x2
    if turn == 180:
        return 1 - x2, 1 - y2, 1 - x1, 1 - y1
    if turn == 270:
        return y1, 1 - x2, y2, 1 - x1
    return box


def reverse(pic: pygame.Surface, places: list[pygame.Rect]) -> None:
    """White for black and black for white, as marked text is in a pad.  Where
    places overlap, as lines close together do, it is done only once."""
    places = [r for r in (r.clip(pic.get_rect()) for r in places) if r.w and r.h]
    if places:
        whole = places[0].unionall(places[1:])
        turned = pygame.Surface(whole.size)
        turned.fill((255, 255, 255))
        turned.blit(pic, (0, 0), whole, special_flags=pygame.BLEND_RGB_SUB)
        for r in places:
            pic.blit(turned, r, r.move(-whole.x, -whole.y))


def made_for_white(pic: pygame.Surface) -> bool:
    """Is there white all around it?  A drawing is made for a white page, and so has that;
    a photo with a pale sky has it at the top only."""
    w, h = pic.get_size()
    edge = [(x, y) for x in range(0, w, 2) for y in (0, h - 1)]
    edge += [(x, y) for y in range(0, h, 2) for x in (0, w - 1)]
    return sum(min(pic.get_at(at)[:3]) >= NEARLY for at in edge) >= 0.9 * len(edge)


def on_paper(pic: pygame.Surface, paper: tuple) -> pygame.Surface:
    """A drawing as if its ink were on this paper and not on white."""
    if not made_for_white(pic):
        return pic
    out = pic.copy()
    # smoothscale() leaves white a little grey, and that would show as a box
    out.fill((255 - NEARLY,) * 3, special_flags=pygame.BLEND_RGB_ADD)
    out.fill(paper, special_flags=pygame.BLEND_RGB_MULT)
    return out


def dither(pic: pygame.Surface, r: pygame.Rect) -> None:
    """Greys out of black and white dots, for a screen that has been told MONO."""
    if not (r.w and r.h):
        return
    steps = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
    tile = pygame.Surface((4, 4))
    for y, row in enumerate(steps):
        for x, n in enumerate(row):
            tile.set_at((x, y), (n * 16 + 8,) * 3)
    screen = pygame.Surface(r.size)
    for x in range(0, r.w, 4):
        screen.blit(tile, (x, 0))
    done = 4
    while done < r.h:  # each time twice as much
        screen.blit(screen.copy(), (0, done), (0, 0, r.w, done))
        done *= 2
    # a copy, because grayscale() in pygame-ce 2.5.9 slants a part of a larger surface
    grey = pygame.transform.grayscale(pic.subsurface(r).copy())
    grey.blit(screen, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    grey.fill((254, 254, 254), special_flags=pygame.BLEND_RGB_SUB)  # white is 1 now
    grey.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MULT)
    for _ in range(8):
        grey.blit(grey.copy(), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    pic.blit(grey, r)


def picture_area(dm, win: PictureWindow) -> pygame.Rect:
    """The window below its legend."""
    legend = dm.parts(win)[0]
    return pygame.Rect(legend.x, legend.bottom, legend.w, win.rect.bottom - 2 - legend.bottom)
