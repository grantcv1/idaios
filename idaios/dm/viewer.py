"""Windows on pictures, SVG drawings and PDF files, and the commands that work in them.

An extension.  CV, and so READ and Shift+F9, opens such a window by itself when
the file is one of these.  The DM commands that move a pad move the page here:
PP, PV and PH scroll, a line number goes to a page, and /text/ searches a PDF.
Dragging the mouse over the words of a PDF marks them for COPY.
ZOOM and TURN are new.
"""

from __future__ import annotations

from collections.abc import Callable

import pygame

from ..aegis import names, regex
from .commands import DMError
from .document import AT_ONCE, NEEDS_POPPLER, NEEDS_RSVG, PDF, PDF_DPI, SVG
from .formatted import FormattedWindow
from .look import HOLE
from .marking import NEAR, Marked, Spot, same_line, spot_at
from .picturewin import ZOOMS, PictureWindow, dither, picture_area
from .script import Command, Point

#: A page fewer dots wide than this can't be read.
TOO_NARROW = 640

#: Single keys, each short for a command.
LETTERS = {
    '+': 'zoom +',
    '=': 'zoom +',  # the same key without Shift
    '-': 'zoom -',
    'f': 'zoom fit',
    'w': 'zoom width',
    't': 'turn',
    ' ': 'pp 1',
}


#: Commands that act on the window, or lead out of it.  The rest are about text.
AS_USUAL = frozenset(
    'WP WC WGE WME WG WM WI WSAVE ICON TN TNI TLW TDM TI PW AA AP CE CV CP CPO HELP CALC CLOCK '
    'STATUS LINKS LINK SAVER KEYCARD SCALE FONT MONO INV BGC PAPER CPSCR XI MAIL ASIDE LO SHUT KD CMDF ENV MSG RS '
    'WDF BORROW CMS ABRT SQ SC'.split()
)


class Viewing:
    # Mixed into the DisplayManager, like Commands.

    @property
    def picture_window(self) -> PictureWindow | None:
        """The one the cursor is in."""
        win = self.cur
        here = isinstance(win, PictureWindow) and self.focus == 'pad' and win.on_screen
        return win if here else None

    def open_picture(self, path: str, kind: str, name: str, region: pygame.Rect | None) -> None:
        if kind == 'pdf' and not PDF.can():
            raise DMError(NEEDS_POPPLER)
        if kind == 'svg' and not SVG.can():
            raise DMError(NEEDS_RSVG)
        names.reach(path)
        win = PictureWindow(path, kind, self._wake)
        win.doc.opened.wait(AT_ONCE)
        if win.doc.problem:
            win.close()
            raise DMError(f'"{name}" - {win.doc.problem}')
        win.shaped = region is not None or bool(self.own_slots)  # those are the user's own
        if win.doc.pages and not win.shaped:
            region = self.shape_for(win)
        self.add_window(win, region)
        win.news()
        self.dm_output = '' if win.doc.pages else 'Reading ...'

    def shape_for(self, win: PictureWindow) -> pygame.Rect:
        """A window as large as its picture, if there is room, at the upper right.
        A page of a PDF gets the whole height, or if it couldn't be read then, the width."""
        win.shaped = True
        a = self.win
        room = a.w - self.icon_w - self.margin
        edge_w, edge_h = 4, 4 + self.legend_h
        w, h = (n / self.scale for n in win.natural())
        k = min((room - edge_w) / w, (a.h - edge_h) / h, 1.5 if win.kind == 'pdf' else 1)
        win.zoom = 'fit'
        if win.kind == 'pdf' and k * w * self.scale < TOO_NARROW:
            win.zoom = 'width'
            k = (room - edge_w) / w
        size = round(w * k) + edge_w, min(a.h, round(h * k) + edge_h)
        others = sum(isinstance(o, PictureWindow) and o.on_screen for o in self.windows)
        step = (self.legend_h + 4) * (max(0, others - (win in self.windows)) % 8)
        rect = pygame.Rect((0, 0), size)
        rect.topright = a.x + room - step // 2, a.y + step
        win.given = self.clamp(win, rect)
        return rect

    def pictures_news(self) -> None:
        """What the threads that read pictures and PDFs have done since the last time."""
        for win in [w for w in self.windows if isinstance(w, PictureWindow)]:
            if not win.news():
                continue
            self.dirty = True
            if win.doc.pages and not win.shaped:
                self.set_rect(win, self.shape_for(win))
                if self.dm_output == 'Reading ...':
                    self.dm_output = ''
            if win.then and win.doc.text is not None:
                then, win.then = win.then, None
                self.dm_output = ''
                try:
                    then()
                except (DMError, OSError) as exc:
                    self.complain(exc)

    # -------------------------------------------------------------- commands
    def picture_command(self, cmd: Command) -> bool:
        """A command while the cursor is in a picture.  True if it was for that."""
        win = self.picture_window
        if win and cmd.name in ('ABRT', 'SQ', 'CMS'):
            win.marked = None  # and then the marks in pads, as usual
        if win is None or cmd.name in AS_USUAL:
            return False
        line, name = 3 * self.font.h * self.scale, cmd.name
        far = 1 << 24
        moves = {
            'AU': (0, -line),
            'AD': (0, line),
            'EN': (0, line),
            'AL': (-line, 0),
            'AR': (line, 0),
            'TL': (-far, 0),
            'TR': (far, 0),
        }
        if name == '':
            self.picture_point(win, cmd.point)
        elif name in moves:
            win.scroll(*moves[name])
        elif name == 'PP':
            # a little of what was in view stays, unless the page fits
            win.scroll(0, round(self._number(cmd, 1) * max(1, win.room[1] - line // 3)))
        elif name == 'PV':
            win.scroll(0, round(self._number(cmd, 1) * line))
        elif name == 'PH':
            win.scroll(round(self._number(cmd, 10) * self.font.w * self.scale), 0)
        elif name in ('TT', 'TB'):
            win.go_page(win.page, end=name == 'TB')
        elif name in ('PT', 'PB'):
            win.go_page(0 if name == 'PT' else far)
        elif name == 'ZOOM':
            self.cmd_zoom(cmd)
        elif name == 'TURN':
            self.cmd_turn(cmd)
        elif name == '=':
            self.dm_output = self.picture_says(win)
        elif name == 'CC':
            self.second_view(win, self.region_for(cmd))
        elif name == 'XC':
            self.copy_page(win, cmd)
        elif name not in ('TH', 'THL', 'COMPLETE', 'ECHO', 'TOW'):
            if not hasattr(self, 'cmd_' + name.lower()):
                return False  # to be told that there is no such command
            what = 'PDF' if win.kind == 'pdf' else 'picture'
            raise DMError(f'{name} is for text, and this is a {what}')
        self.dirty = True
        return True

    def picture_point(self, win: PictureWindow, p: Point) -> None:
        if p.kind in ('fwd', 'back'):
            self.search_pages(win, p.pattern, p.kind == 'fwd')
        elif p.kind == 'last':
            win.go_page(len(win.doc.pages) - 1)
        elif p.kind in ('line', 'rel'):
            n = p.a - 1 if p.kind == 'line' else win.page + p.a
            count = len(win.doc.pages)
            if p.kind == 'line' and count and not 0 <= n < count:
                raise DMError(f'there are {count} pages' if count > 1 else 'there is one page')
            win.go_page(n)
        else:
            raise DMError('say a page number, $ for the last, or /text/ to search')

    def picture_says(self, win: PictureWindow) -> str:
        if not win.doc.pages:
            return win.says()
        w, h = win.doc.pages[win.page]
        if win.kind == 'pdf':
            size = f'{w / PDF_DPI:.1f} x {h / PDF_DPI:.1f} in'
            size = f'page {win.page + 1} of {len(win.doc.pages)}, {size}'
        else:
            size = f'{w} x {h} dots'
        return f'{size}, at {win.percent():.0f}%'

    def the_picture(self, name: str) -> PictureWindow:
        win = self.cur
        if not isinstance(win, PictureWindow) or not win.on_screen:
            raise DMError(f'{name} is for a window with a picture or a PDF')
        return win

    def cmd_zoom(self, cmd: Command) -> None:
        """ZOOM [+|-|FIT|WIDTH|percent]"""
        win = self.the_picture('ZOOM')
        # "-" alone is neither an option nor a number to the DM, so it is an argument
        want = cmd.words[0].lower().rstrip('%') if len(cmd.words) == 1 else ''
        if want in ('+', '-'):
            win.set_zoom(win.next_zoom(1 if want == '+' else -1))
        elif want in ('fit', 'width'):
            win.set_zoom(want)
        elif want.isdigit() and ZOOMS[0] <= int(want) <= ZOOMS[-1]:
            win.set_zoom(int(want))
        elif cmd.words:
            raise DMError(f'say ZOOM +, -, FIT, WIDTH or {ZOOMS[0]} to {ZOOMS[-1]} percent')
        self.dm_output = f'{win.percent():.0f}%'
        self.dirty = True

    def cmd_turn(self, cmd: Command) -> None:
        """TURN [90|180|270]: the page, clockwise."""
        win = self.the_picture('TURN')
        by = cmd.args[0] if cmd.args else '90'
        if by not in ('90', '180', '270') or len(cmd.words) > 1:
            raise DMError('say TURN 90, 180 or 270')
        win.turn = (win.turn + int(by)) % 360
        win.left = win.top = 0
        if win.rect == win.given and win.zoom in ('fit', 'width'):
            self.set_rect(win, self.shape_for(win))
        win.keep_in_view()
        self.dirty = True

    def second_view(self, old: PictureWindow, region: pygame.Rect | None) -> None:
        self.open_picture(old.pad.path, old.kind, old.name(), region)
        new = self.cur
        new.pad.title, new.addresses, new.folder = old.pad.title, old.addresses, old.folder
        if new.doc.pages:
            new.page, new.zoom, new.turn = old.page, old.zoom, old.turn
            new.go_page(old.page)

    # -------------------------------------------------------------- the text of a PDF
    def with_text(self, win: PictureWindow, then: Callable[[], None]) -> None:
        if not isinstance(win.doc, PDF):
            raise DMError('there is no text in a picture')
        win.then = None
        if win.doc.text is None:
            win.doc.read_text().join(AT_ONCE)
        if win.doc.text is None:
            win.then = then
            self.dm_output = 'Reading the text ...'
        else:
            then()

    def copy_page(self, win: PictureWindow, cmd: Command) -> None:
        """XC: what is marked on this page, or else all of it."""

        def copy() -> None:
            if win.marked and win.marked.on(page):
                self._store(cmd, win.marked.text(win.doc.text))
                self.dm_output = 'Copied the marked text.'
                return
            text = win.doc.text[page].lines if page < len(win.doc.text) else []
            if not text:
                raise DMError(win.doc.text_problem or no_text)
            self._store(cmd, '\n'.join(text) + '\n')
            self.dm_output = f'Copied the text of {what}.'

        page = win.page
        what = f'page {page + 1}' if win.kind == 'pdf' else 'the drawing'
        no_text = f'there is no text {"on" if win.kind == "pdf" else "in"} {what}'
        self.with_text(win, copy)

    def search_pages(self, win: PictureWindow, pattern: str, forward: bool) -> None:
        if pattern:
            self.last_search = pattern
        elif self.last_search is None:
            raise DMError('nothing to search for yet')
        source = self.last_search
        pat = regex.compile(source, ignore_case=not self.search_case)

        def search() -> None:
            pages = win.doc.text
            if not any(p.lines for p in pages):
                kind = 'PDF' if win.kind == 'pdf' else 'drawing'
                raise DMError(
                    win.doc.text_problem
                    or f'this {kind} has no text to search, only pictures of it'
                )
            here = win.hit if win.hit and win.hit[0] == win.page else None
            order = range(win.page, len(pages)) if forward else range(win.page, -1, -1)
            for n in order:
                found = [
                    ((n, i, m.start()), m.end())
                    for i, line in enumerate(pages[n].lines)
                    for m in pat.finditer(line)
                    if m.end() > m.start()
                ]
                if here and n == win.page:
                    found = [f for f in found if (f[0] > here if forward else f[0] < here)]
                if found:
                    win.hit, end = found[0 if forward else -1]
                    win.marked = None  # or it would look as if the match were part of it
                    if n != win.page:
                        win.go_page(n)
                    win.boxes = pages[n].boxes(win.hit[1], win.hit[2], end)
                    win.show_hit()
                    self.dirty = True
                    return
            raise DMError(f'No match for {source}.')

        self.with_text(win, search)

    # -------------------------------------------------------------- keys, mouse and screen
    def picture_letter(self, ch: str) -> bool:
        """The letters that zoom and turn.  True if the cursor is in a picture."""
        if self.picture_window is None:
            return False
        if ch.lower() in LETTERS:
            self.dm_output = ''
            self.execute(LETTERS[ch.lower()])
        else:
            self.dm_output = '+ - zoom, F fit, W width, T turn.  HELP PICTURES'
        return True

    def text_spot(self, win: PictureWindow) -> tuple[Spot, float] | None:
        """The place in the page's text nearest to the pointer, and how far that is."""
        text = getattr(win.doc, 'text', None)
        if not text or win.page >= len(text):
            return None
        a = picture_area(self, win)
        x, y = ((p - q) * self.scale for p, q in zip(self.pointer, a.topleft))
        x, y = win.on_page(x, y)
        page, size = text[win.page], win.doc.pages[win.page]
        found = spot_at(page, win.page, x, y, size)
        began = self.marking and self.marking[1]
        if found and found[1] and began and began.page == win.page:
            found = same_line(page, began, x, y) or found[0], found[1]
        return found

    def hold_page(self, win: PictureWindow) -> None:
        """The left button went down.  On text it marks, and elsewhere, or with
        Shift, it takes hold of the page."""
        win.marked = self.marking = self.panning = None
        found = None
        if isinstance(win.doc, PDF) and not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            win.doc.read_text().join(AT_ONCE)
            found = self.text_spot(win)
            if win.doc.text is None:
                self.dm_output = 'Reading the text ...  Then you can mark it.'
        at = tuple(self.pointer)
        if found and found[1] <= NEAR:
            self.marking = win, found[0], at
        else:
            self.panning = win, at, (win.left, win.top)

    def mark_page(self) -> None:
        """The mark goes along with the mouse, also on to another page."""
        win, began, at = self.marking
        if win is not self.cur or win.doc.text is None:
            self.marking = None
            return
        if at and max(abs(a - b) for a, b in zip(self.pointer, at)) < self.font.w:
            return  # a hand is never quite still in a click
        self.marking = win, began, None
        found = self.text_spot(win)
        if found:
            win.marked = Marked.between(began, found[0])
            win.boxes = []

    def pan(self) -> None:
        """The page goes along with the mouse."""
        win, (x, y), (left, top) = self.panning
        if win is not self.cur:
            self.panning = None
            return
        win.left = left - round((self.pointer[0] - x) * self.scale)
        win.top = top - round((self.pointer[1] - y) * self.scale)
        win.keep_in_view()

    def draw_picture(self, win: PictureWindow, ink: tuple, paper: tuple) -> None:
        s, area = self.screen, picture_area(self, win)
        pic = win.view(self.mono, paper, ink)
        if self.scale == 1:
            s.blit(pic, area)
        else:
            s.fill(HOLE, area)
        if win.blank:
            self.font.draw(s, area.x + 6, area.y + 4, win.says(), self.pal.text)
        if win is self.picture_window:
            pygame.draw.rect(s, self.pal.cursor, win.rect.inflate(-2, -2), 1)  # you are in it

    def draw_picture_icon(self, win: PictureWindow, frame: pygame.Rect, ink: tuple) -> None:
        """What was last in view, very small."""
        if win.kept and not win.blank and (win.small is None or win.small[0] != win.kept[0]):
            pic = win.kept[1]
            w, h = pic.get_size()
            k = min(frame.w / w, frame.h / h)
            small = pygame.transform.smoothscale(pic, (int(w * k) or 1, int(h * k) or 1))
            win.small = win.kept[0], small
        r = frame
        if win.small:
            r = win.small[1].get_rect(center=frame.center)
            self.screen.blit(win.small[1], r)
            if self.mono:
                dither(self.screen, r)
        pygame.draw.rect(self.screen, ink, r, 1)


def enlarged(dm) -> pygame.Surface:
    """The screen as large as the display.  Its dots are doubled where SCALE is 2,
    but pictures and PDFs are drawn in the display's own: a page is hard to read
    with half of them."""
    pic = dm.screen
    if dm.scale == 1:
        return pic
    w, h = pic.get_size()
    big = pygame.transform.scale(pic, (w * dm.scale, h * dm.scale))
    kinds = (PictureWindow, FormattedWindow)
    shown = [w for w in dm.stack if isinstance(w, kinds) and w.on_screen]
    if not shown or dm.state == 'locked':
        return big
    out = pygame.Surface(big.get_size())
    for win in shown:  # from the bottom of the pile to the top
        if isinstance(win, FormattedWindow):
            win.draw_pictures(dm, out)
            continue
        border, paper = dm.colors_of(win)
        a = picture_area(dm, win)
        ink = border if border != paper else dm.pal.text
        out.blit(win.view(dm.mono, paper, ink), (a.x * dm.scale, a.y * dm.scale))
    big.set_colorkey(HOLE)
    out.blit(big, (0, 0))
    return out
