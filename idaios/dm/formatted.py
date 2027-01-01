"""Windows on Markdown, AsciiDoc and HTML files as they are meant to be read.

An extension.  CV, and so READ, opens a .md, .adoc or .html file in such a window; everything
else, EDIT and CV -HERE among it, opens it as the text that it is.  The pad in the
window has what is shown (see ``markup.py``) and not what is in the file, so it can
never be changed or saved.  The commands for it are in ``reader.py``.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Iterator
from dataclasses import replace
from itertools import pairwise
from urllib.parse import unquote

import pygame

from ..aegis import names
from . import browser, markup, web, webpage
from .boxes import StyledLayout
from .cssvalue import Color, Screen, lightness, readable
from .document import SVG, Document, DocumentError, Job, Picture, kind_of
from .dressed import Look, Made, Page, from_files
from .editpad import Pad, PadError, read_text, stamp_of
from .look import HOLE
from .markup import (
    BOLD,
    CODE,
    HEAD,
    ITALIC,
    STRIKE,
    UNDERLINE,
    WIDEST,
    Node,
    Places,
    Row,
    Span,
    ink_of,
    paper_of,
)
from .picturewin import dither, on_paper
from .window import EditWindow, View

ENDINGS = {
    '.md': 'Markdown',
    '.markdown': 'Markdown',
    '.adoc': 'AsciiDoc',
    '.asciidoc': 'AsciiDoc',
    '.html': 'HTML',
    '.htm': 'HTML',
    '.xhtml': 'HTML',
}
NOT_THE_TEXT = 'This is how the file reads.  EDIT (F10) opens its text.'
PROGRAMS = {'Markdown': 'cmark-gfm', 'AsciiDoc': 'asciidoctor'}  # and the Ubuntu packages

_FRONT_MATTER = re.compile(r'\A---[ \t]*\n(.*?\n)---[ \t]*(?:\n|\Z)', re.S)
INDEXES = ('index.html', 'index.htm', 'index.md', 'index.adoc')  # the first of these
DARK = 0.18  # how light a paper is at most to be drawn black where there are no colors
LIGHT = 0.5  # and at least for a drawing's black lines to be seen on it

_ELSEWHERE = re.compile(r'[A-Za-z][A-Za-z0-9+.-]*:')  # https:, mailto:


def white_paper() -> bool:
    """Documents on white instead of the pad's color, to compare the two: a trial, which
    goes once one of them is chosen."""
    return os.environ.get('IDAIOS_PAPER') == 'white'


def format_of(path: str) -> str | None:
    """'Markdown', 'AsciiDoc', 'HTML' or None.  Unlike a picture they can only be told by name."""
    return ENDINGS.get(os.path.splitext(path)[1].lower())


def needs(what: str) -> str:
    """What to say when its program is missing, or ''."""
    program = PROGRAMS.get(what)
    return (
        ''
        if not program or shutil.which(program)
        else f'To see it formatted: sudo apt install {program}'
    )


def index_in(path: str) -> str:
    """The page that a directory has for those who come to read, or ''."""
    found = (os.path.join(path, name) for name in INDEXES)
    return next((f for f in found if os.path.isfile(f)), '')


def file_from(page: str, link: str, ask: bool = True) -> str:
    """Where a link in the file ``page`` leads on our nodes, or ''.  Raises NameError_ if
    it names a node that isn't there.  Without ``ask`` that node isn't asked."""
    file = names.file_name(link)
    link = link.partition('#')[0].partition('?')[0]
    if names.node_name(link):  # or it is a page of the web without its https:
        file = unquote(link)
    if file:
        return names.to_linux(file, '/', '/') if ask else names.unasked(file)
    if not link or link.startswith('//') or _ELSEWHERE.match(link):
        return ''
    return os.path.join(os.path.dirname(os.path.abspath(page)), unquote(link))


class Formatted(Document):
    """The file as a tree of headings, paragraphs and so on.  With ``run``, a browser runs
    the programs of an HTML page first."""

    def __init__(
        self,
        path: str,
        wake: Callable[[], object],
        screen: Screen | None = None,
        run: bool = False,
    ) -> None:
        self.run = run
        self.screen = replace(screen or Screen(), scripts=run)
        self.tree = Node('body')
        self.paper: Color | None = None  # that of a page with style sheets
        self.page: Page | None = None
        self.look: Look | None = None
        super().__init__(path, wake)

    def _open(self) -> None:
        try:
            text = read_text(self.path).replace('\r\n', '\n')
        except PadError as exc:
            raise DocumentError(str(exc)) from None
        kind = format_of(self.path)
        if kind == 'HTML':
            # its letters by the rules for a page from the web, which sent no word on them
            data = text.encode('utf-8', 'surrogateescape')
            said = web.Reply('', 'text/html', '', data, False).text()
            if self.run:
                said = self._after_running(browser.file_address(self.path))
            self._show(said, '', self.run, from_files(self._sheet_at))
            return
        asciidoc = kind == 'AsciiDoc'
        html = self._asciidoc() if asciidoc else self._markdown(text)
        self.tree = markup.tree_of(html.decode('utf-8', 'replace'))

    def _sheet_at(self, link: str) -> str:
        path = file_from(self.path, link)
        return names.reach(path) if path else ''

    # -------------------------------------------------------------- pages of HTML
    def _show(self, html: str, address: str, ran: bool, fetch: Callable) -> None:
        self.page = Page(html, address, ran, fetch, lambda: self._closed)
        look = self.page.look(self.screen)
        self.wear(look, self.page.made(self.screen))

    def wear(self, look: Look, made: Made) -> None:
        self.look, self.tree, self.paper = look, made.tree, made.paper

    def fits(self, screen: Screen) -> bool:
        """Do the same rules hold there?  If not, they are looked at in the thread."""
        if self.page is None or self.look is None:
            return True
        look = self.page.look(replace(screen, scripts=self.run))
        if look == self.look:
            return True
        made = dict(self.drawn).get(look)
        if made is None:
            self.ask(look)
            return False
        self.wear(look, made)
        return True

    def _draw(self, job: Look) -> Made:
        return self.page.made(job.screen)

    def _after_running(self, address: str) -> str:
        with browser.profile() as folder:
            out = self._program(*browser.command(address, folder))
        if len(out) > web.MOST_PAGE:
            raise DocumentError('is too large to show')
        return out.decode('utf-8', 'replace')

    # -------------------------------------------------------------- Markdown and AsciiDoc
    def _markdown(self, text: str) -> bytes:
        # GitHub's own program.  --unsafe is for the HTML in the file; nothing here runs it.
        text = _FRONT_MATTER.sub(lambda m: f'~~~~~~\n{m[1]}~~~~~~\n', text)
        extensions = ('footnotes', 'table', 'strikethrough', 'autolink', 'tasklist')
        # a blank line, because an empty file would look like a failure
        return self._program(
            *('cmark-gfm', '--unsafe', *(w for e in extensions for w in ('-e', e))),
            given=(text + '\n\n<!-- -->\n').encode('utf-8', 'replace'),
        )

    def _asciidoc(self) -> bytes:
        # Safe mode: include:: reads only files at or below the document's own directory.
        settings = ('showtitle', 'source-highlighter!', 'icons!', 'relfilesuffix=.adoc')
        return self._program(
            *('asciidoctor', '-S', 'safe', '-s', '-o', '-'),
            *(w for a in settings for w in ('-a', a)),
            *('--', os.path.abspath(self.path)),
        )

    def _fault(self, said: str) -> str:
        if self.run:
            last = said.strip().splitlines()[-1:]
            return 'cannot be read: the browser failed' + (f' ({last[0][:200]})' if last else '')
        return 'cannot be formatted' + (f': {said.strip().splitlines()[-1]}' if said else '')


class FormattedWindow(EditWindow):
    fixed = NOT_THE_TEXT  # to say when someone tries to change it

    run = False  # the page's programs, and those of pages its links lead to

    def __init__(
        self,
        path: str,
        wake: Callable[[], object],
        title: str = '',
        run: bool = False,
        screen: Screen | None = None,
    ) -> None:
        self.run = run
        self.screen = screen  # what it will probably be shown on
        pad = Pad('formatted', ['Reading ...'], path=path or None, readonly=True, title=title)
        super().__init__(pad)
        self.wake = wake
        self.shown: list[Row] = [Row('Reading ...')]
        self.places = Places(self.shown)
        self.laid_for: tuple = ()  # what the rows were laid out for
        self.anchor = ''  # to go to when the file has been read
        self.start: tuple[int, int] | None = None  # likewise, a place
        self.spot: tuple[tuple[int, int], int] | None = None  # and the cursor's, with its column
        self.version = 0
        self.seen = -1
        self.pictures: dict[str, Picture | SVG | None] = {}  # None is one that can't be shown
        self.tinted: dict[tuple, tuple[pygame.Surface, pygame.Surface]] = {}
        self.read()

    @property
    def page(self) -> str:
        """The file that the text is from."""
        return self.pad.path or ''

    def read(self) -> None:
        self.pad.stamp = stamp_of(self.pad.path)
        self.doc = Formatted(self.pad.path, self.wake, self.screen, self.run)

    def read_again(self) -> bool:
        """If the file has changed.  It stays at the same place."""
        if not self.pad.changed_on_disk():
            return False
        self._forget()
        self.read()
        return True

    def show_run(self, run: bool) -> None:
        """The same page anew, with its programs run or without."""
        self.start, self.run = self.here(), run
        self._forget()
        self.read()

    def _forget(self) -> None:
        self.doc.close()
        self._put_down()

    def _put_down(self) -> None:
        """The document may be shown again, but not now."""
        for pic in self.pictures.values():
            if pic:
                pic.close()
        self.pictures, self.tinted, self.laid_for = {}, {}, ()
        self.seen = -1  # a new document counts from 0, and may be as far as the old one was

    def close(self) -> None:
        super().close()
        self._forget()

    def title(self) -> str:
        return self.name() + '  (formatted)'

    def look(self) -> tuple:
        """What it is drawn from, besides the text (see Drawing.look_of)."""
        return self.version, sum(p.news for p in self.pictures.values() if p)

    # -------------------------------------------------------------- pictures
    def file_of(self, src: str) -> str:
        """Where a picture or a link in the file leads on this node, or ''."""
        try:
            return file_from(self.page, src)
        except OSError:
            return ''  # a node that isn't there

    def file_for(self, src: str) -> str:
        """The file that a picture is in.  This is asked while the screen is drawn."""
        try:
            return file_from(self.page, src, ask=False)
        except OSError:
            return ''  # a node that isn't there

    def drawing(self, src: str) -> Picture | SVG | None:
        """One that is in view."""
        return self.pictures.get(src)

    def size_of(self, src: str) -> tuple[int, int] | None:
        """A picture's size, once it has been read.  They are read one after the other:
        a page of photos would otherwise need the memory for all of them at once."""
        if src not in self.pictures:
            if any(p and not p.opened.is_set() for p in self.pictures.values()):
                return None
            path = self.file_for(src)
            if path and names.leads_away(path):  # its thread may wait for that node, not this one
                kind = 'svg' if path.lower().endswith('.svg') else 'picture'
            else:
                kind = kind_of(path) if path else None
            if kind == 'picture':
                self.pictures[src] = Picture(path, self.wake)
            elif kind == 'svg' and SVG.can():
                self.pictures[src] = SVG(path, self.wake)
            else:
                self.pictures[src] = None
        pic = self.pictures[src]
        return pic.pages[0] if pic and pic.opened.is_set() and pic.pages else None

    # -------------------------------------------------------------- the rows
    def news(self) -> bool:
        """Has a thread done something since this was last asked?"""
        before = self.seen
        self.seen = self._count()
        return self.seen != before

    def _count(self) -> int:
        return self.doc.news + sum(p.news for p in self.pictures.values() if p)

    def ready(self) -> int:
        """How many pictures have been read, or can't be."""
        return sum(p is None or p.opened.is_set() for p in self.pictures.values())

    def can_wait(self) -> bool:
        """There will be more pictures soon, and then the text is laid out for all of them."""
        return False

    def layout_for(self, cell: tuple[int, int]) -> markup.Layout:
        if self.doc.paper:
            return StyledLayout(self.size_of, cell, self.doc.paper)
        html = format_of(self.page) == 'HTML'
        return (webpage.WebLayout if html else markup.Layout)(self.size_of, cell)

    def says(self, problem: str) -> str:
        return f'This file {problem}.'

    def measure(self, dm) -> None:
        """Lay the text out, if it isn't for this width and these pictures yet."""
        if not self.doc.opened.is_set():
            return
        cols = dm.size_in_text(self)[0]
        cell = dm.font.w * dm.scale, dm.font.h * dm.scale
        self.screen = Screen(min(cols, WIDEST), dm.mono)
        if not self.doc.problem and not self.doc.fits(self.screen) and not self.laid_for:
            return  # it is not worth while to show it in another shape for a moment
        now = (cols, cell, self.ready(), self.doc, self.doc.tree)
        same = self.laid_for[:2] == now[:2] and self.laid_for[3:] == now[3:]
        if now == self.laid_for or (same and self.can_wait()):
            return
        if self.doc.problem:
            rows = [Row(self.says(self.doc.problem))]
        else:
            try:
                rows = self.layout_for(cell).rows(self.doc.tree, cols)
            except RecursionError:  # boxes in boxes without end; the text is there all the same
                rows = webpage.WebLayout(self.size_of, cell).rows(self.doc.tree, cols)
        # not what is ready by now: a picture may have come in since its size was asked for
        self.laid_for = now
        self.show_rows(rows)

    def show_rows(self, rows: list[Row]) -> None:
        old, new = self.places, Places(rows)
        for f in self.pad.followers:  # the cursor, and marks
            f.line = new.row(old.of(f.line))
            if isinstance(f, View):
                f.top = new.row(old.of(f.top)) if f.top else 0
                f.top = min(f.top, max(0, len(rows) - f.rows))
                f.left = 0
        self.shown, self.places = rows, new
        self.pad.lines[:] = [r.text for r in rows]
        self.version += 1
        if self.start:
            self.go_line(new.row(self.start))
            self.start = None
        if self.spot:
            self.active.go(new.row(self.spot[0]), self.spot[1])
            self.spot = None
        if self.anchor and not self.doc.problem:
            self.go_anchor(self.anchor)
            self.anchor = ''

    def here(self) -> tuple[int, int]:
        """The place at the top of the window, whatever its width."""
        return self.places.of(self.active.top)

    def go_line(self, line: int) -> None:
        v = self.active
        v.go(line, 0)
        v.top, v.left = min(line, v.last_top), 0

    def go_anchor(self, name: str) -> bool:
        name = unquote(name)
        for want in (name, name.lower()):  # GitHub's links go by the small letters
            for i, row in enumerate(self.shown):
                if want in row.ids:
                    self.go_line(i)
                    return True
        return False

    def link(self) -> str:
        """The one under the cursor."""
        v = self.active
        return self.shown[v.line].link_at(v.col) if v.line < len(self.shown) else ''

    # -------------------------------------------------------------- drawing
    def papers(self, dm, row: Row) -> _Papers:
        return _Papers(row, dm.colors_of(self)[1], dm.pal.text, dm.mono)

    def draw_shades(self, dm, i: int, x0: int, y: int) -> None:
        """What is behind the pictures and the text of a row."""
        v, cw = self.active, dm.font.w
        for a, b, color in self.papers(dm, self.shown[i]).all:
            a, b = max(a, v.left), min(b, v.left + v.cols)
            if b > a:
                dm.screen.fill(color, (x0 + (a - v.left) * cw, y, (b - a) * cw, dm.font.h))

    def draw_row(self, dm, i: int, x0: int, y: int) -> None:
        """A row of the text, with bold letters, shades and so on."""
        row, v = self.shown[i], self.active
        ink, paper = dm.colors_of(self)
        if ink == paper:
            ink = dm.pal.text
        papers = self.papers(dm, row)
        shade = papers.shade
        cw, ch, s = dm.font.w, dm.font.h, dm.screen

        def visible(a: int, b: int) -> tuple[int, int, int]:
            a, b = max(a, v.left), min(b, v.left + v.cols)
            return x0 + (a - v.left) * cw, a, b

        at = 0
        for span in [*row.spans, Span(len(row.text), len(row.text), 0)]:
            for start, end in papers.pieces(at, span.start):
                x, a, b = visible(start, end)
                color = papers.ink_for(dm.pal.text, papers.at(start))
                dm.font.draw(s, x, y, row.text[a:b], color)
            at = span.end
            x, a, b = visible(span.start, span.end)
            text = row.text[a:b]
            if not text:
                continue
            box = pygame.Rect(x, y, len(text) * cw, ch)
            style = span.style
            below = papers.at(span.start)
            if said := paper_of(style):
                below = papers.shown(said)
                s.fill(below, box)
            elif style & CODE:
                if dm.mono:  # there are no shades
                    pygame.draw.rect(s, readable(ink, below), box, 1)
                else:
                    below = shade
                    s.fill(shade, box)
            color = ink if style & HEAD or span.link else dm.pal.text
            if said := None if dm.mono else ink_of(style):
                color = readable(said, below)
            else:
                color = papers.ink_for(color, below)
            if style & HEAD and not dm.mono and dm.font_name != '7x13':
                style &= ~BOLD  # the colour will do: bold runs together in small letters
            draw_text(dm, x, y, text, color, style)
            if text.strip() and (span.link or style & UNDERLINE):  # not across a picture
                s.fill(color, (x, y + ch - 1, box.w, 1))
            if style & STRIKE:
                s.fill(color, (x, y + ch // 2, box.w, 1))

    def pictures_in_view(self, dm) -> Iterator[tuple[pygame.Surface | None, pygame.Rect, Color]]:
        """Each with its place, in the display's own dots, and the color behind it."""
        v = self.active
        rect = dm.pane_rects(self)[0][1]
        k, cw, ch = dm.scale, dm.font.w, dm.font.h
        jobs: dict[str, list[Job]] = {}
        tinted, self.tinted = self.tinted, {}  # those out of view are forgotten
        top = v.first_line()
        for i, row in enumerate(self.shown[: top + v.rows]):
            for p in row.pictures:
                x = rect.x + dm.pad_x + (p.col - v.left) * cw
                y = rect.y + dm.pane_pad(v) + (i - top) * ch
                place = pygame.Rect((x * k, y * k), p.size)
                doc = self.drawing(p.src) if place.bottom > rect.y * k else None
                if not doc:
                    continue
                job = Job(0, p.size)
                jobs.setdefault(p.src, []).append(job)
                pic = dict(doc.drawn).get(job)  # the thread may add to it meanwhile
                paper = self.papers(dm, row).at(p.col)
                if pic and not dm.mono and lightness(paper) >= LIGHT:
                    key = p.src, p.size, paper
                    known = tinted.get(key)
                    if not known or known[0] is not pic:
                        known = pic, on_paper(pic, paper)
                    self.tinted[key] = known
                    pic = known[1]
                yield pic, place, paper
        for src, wanted in jobs.items():
            self.pictures[src].ask(*dict.fromkeys(wanted))

    def draw_pictures(self, dm, onto: pygame.Surface) -> None:
        """On a surface with the display's own dots."""
        k, r = dm.scale, dm.pane_rects(self)[0][1]
        area = pygame.Rect(r.x * k, r.y * k, r.w * k, r.h * k)
        for pic, place, paper in self.pictures_in_view(dm):
            seen = place.clip(area)
            if not (seen.w and seen.h):
                continue
            hole = pygame.Rect(seen.x // k, seen.y // k, -(-seen.w // k), -(-seen.h // k))
            if onto is dm.screen and k > 1:  # not yet: it is about to be enlarged
                onto.fill(HOLE, hole)
                continue
            onto.fill(paper, (hole.x * k, hole.y * k, hole.w * k, hole.h * k))
            if pic:
                onto.blit(pic, seen, seen.move(-place.x, -place.y))
                if dm.mono:
                    dither(onto, seen)
            else:
                pygame.draw.rect(onto, dm.pal.text, seen, 1)


class _Papers:
    """What is behind a row of text: the window's own paper, and the shades on it."""

    def __init__(self, row: Row, paper: Color, text: Color, mono: bool) -> None:
        self.paper, self.text, self.mono = paper, text, mono
        self.shade = tuple((9 * p + t) // 10 for p, t in zip(paper, text))
        self.all = [
            (a, b, self.shown(color[0]) if color else self.shade)
            for a, b, *color in row.shades
            if color or not mono
        ]

    def shown(self, said: Color | None) -> Color:
        """A color from a style sheet as this screen has it: there is black and white on
        some, and nothing in between."""
        if said is None:
            return self.paper
        return (self.text if lightness(said) <= DARK else self.paper) if self.mono else said

    def at(self, col: int) -> Color:
        return next((c for a, b, c in reversed(self.all) if a <= col < b), self.paper)

    def ink_for(self, ink: Color, paper: Color) -> Color:
        if self.mono:
            return ink if paper == self.paper else self.paper
        return ink if paper in (self.paper, self.shade) else readable(ink, paper)

    def pieces(self, a: int, b: int) -> Iterator[tuple[int, int]]:
        """These columns, in parts that each have one color behind them."""
        cuts = {c for start, end, _ in self.all for c in (start, end) if a < c < b}
        yield from pairwise([a, *sorted(cuts), b])


def draw_text(dm, x: int, y: int, text: str, color: tuple, style: int) -> None:
    """In the pad's font, which comes in bold only in one size, and never slanted."""
    f = dm.font
    if not style & ITALIC:
        _draw_bold(dm, dm.screen, x, y, text, color) if style & BOLD else f.draw(
            dm.screen, x, y, text, color
        )
        return
    clear = (1, 2, 3)
    upright = pygame.Surface((len(text) * f.w + 2, f.h))
    upright.fill(clear)
    upright.set_colorkey(clear)
    if style & BOLD:
        _draw_bold(dm, upright, 0, 0, text, color)
    else:
        f.draw(upright, 0, 0, text, color)
    third = f.h // 3
    for n, by in enumerate((1, 0, -1)):
        h = third if n < 2 else f.h - 2 * third
        dm.screen.blit(upright, (x + by, y + n * third), (0, n * third, upright.get_width(), h))


def _draw_bold(dm, onto: pygame.Surface, x: int, y: int, text: str, color: tuple) -> None:
    if dm.bold.w == dm.font.w and dm.font_name == '7x13' and text.isascii():
        dm.bold.draw(onto, x, y, text, color)
    else:
        for by in (0, 1):
            dm.font.draw(onto, x + by, y, text, color)
