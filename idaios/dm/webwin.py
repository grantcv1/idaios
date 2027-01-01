"""Windows on web pages.

An extension.  CV, and so READ, opens one when it is given a web address, and so does
following a link.  A page is shown like a formatted file (see ``formatted.py``): as text
in a pad, with its links and pictures.  An address of a picture or a PDF opens the window
that a file of that kind has.
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import pygame

from . import markup, web, webpage
from .cssvalue import Screen
from .document import HEAD as FIRST_BYTES
from .document import SVG, DocumentError, Picture, kind_in, size_in_head
from .dressed import from_home, from_web
from .formatted import Formatted, FormattedWindow, format_of, needs
from .markup import Node, Row

MOST_PICTURES = 80  # in one page
MOST_DOTS = 40_000_000  # of a picture that a stranger has put there
MOST_BYTES = 16 << 20  # of one, before it is unpacked
MOST_TOGETHER = 100 << 20  # of a page's pictures; /tmp may be in memory
AT_A_TIME = 4  # pictures that are fetched together
KEPT = 5  # pages each way that a window goes to without fetching them again
EVERY = 1.0  # seconds between laying the text out anew while pictures come in

PLAIN = ('application/json', 'application/xml', 'application/javascript', 'application/x-sh')


@dataclass
class File:
    """A picture or a PDF from the web.  It is gone when nobody has its folder any more."""

    folder: tempfile.TemporaryDirectory
    path: str
    kind: str


def keep(data: bytes, kind: str) -> File:
    folder = tempfile.TemporaryDirectory(prefix='idaios-web-', ignore_cleanup_errors=True)
    path = os.path.join(folder.name, 'file')
    with open(path, 'wb') as f:
        f.write(data)
    return File(folder, path, kind)


def size_of(data: bytes, kind: str) -> tuple[int, int] | None:
    """A picture's size, or None if it is one that we don't show from the web: a small
    file can unpack to more than the memory there is."""
    size = size_in_head(data[:FIRST_BYTES]) if kind == 'picture' else None
    return size if size and 0 < size[0] * size[1] <= MOST_DOTS else None


class WebPage(Formatted):
    """What is at an address, fetched and read in the document's thread.  With ``run``, a
    browser runs the page's programs first."""

    def __init__(
        self,
        address: str,
        wake: Callable[[], object],
        run: bool = False,
        screen: Screen | None = None,
    ) -> None:
        self.address = address
        self.inside = False
        self.file: File | None = None  # if it isn't a page but one of these
        super().__init__(address, wake, screen, run)

    def _open(self) -> None:
        try:
            reply = web.fetch(self.address, lambda: self._closed)
        except web.Refused as exc:
            if not self.run:
                raise DocumentError(str(exc)) from None
            self._show_page(self._after_running(web.as_sent(self.address)))
            return
        except web.WebError as exc:
            raise DocumentError(str(exc)) from None
        self.address, self.inside = reply.address, reply.inside
        text = reply.kind.startswith('text/') or 'html' in reply.kind or reply.kind in PLAIN
        kind = None if text else kind_in(reply.data[:8192])
        if kind:
            if kind == 'picture' and not size_of(reply.data, kind):
                raise DocumentError('is a picture too large to show, or of an unusual kind')
            self.file = keep(reply.data, kind)
            return
        if b'\0' in reply.data[:8192] and not text:
            what = reply.kind or 'of an unknown kind'
            raise DocumentError(f'is a file to download, not a page ({what})')
        said = reply.text()
        if 'html' in reply.kind or said[:1024].lstrip().lower().startswith(
            ('<!doctype html', '<html')
        ):
            # fetched first all the same: a browser doesn't say where it was passed on to
            if self.run:
                said = self._after_running(web.as_sent(self.address))
            self._show_page(said)
        else:
            self.tree = webpage.tidy(self._from_text(reply, said), self.address)

    def _show_page(self, html: str) -> None:
        self._show(html, self.address, self.run, from_home if self.inside else from_web)

    def _from_text(self, reply: web.Reply, said: str) -> Node:
        # Not AsciiDoc: a page of it could ask for the files here.
        name = reply.address.partition('?')[0]
        if format_of(name) == 'Markdown' and not needs('Markdown'):
            return markup.tree_of(self._markdown(said).decode('utf-8', 'replace'))
        return webpage.listing(said)


class Gallery:
    """The pictures of one page, fetched a few at a time, the first ones first."""

    def __init__(self, inside: bool, wake: Callable[[], object]) -> None:
        self.inside = inside
        self.wake = wake
        self.got: dict[str, tuple[File, tuple[int, int] | None] | None] = {}  # None: not to be had
        self.asked: dict[str, None] = {}
        self.waiting: list[str] = []
        self.closed = False
        self.room = MOST_TOGETHER
        self._lock = threading.Lock()
        self._workers = 0

    @property
    def busy(self) -> bool:
        return len(self.got) < len(self.asked)

    def ask(self, address: str) -> None:
        with self._lock:
            if address in self.asked or len(self.asked) >= MOST_PICTURES:
                return
            self.asked[address] = None
            self.waiting.append(address)
            if self._workers < AT_A_TIME:
                self._workers += 1
                threading.Thread(target=self._work, name='web pictures', daemon=True).start()

    def close(self) -> None:
        self.closed = True

    def _work(self) -> None:
        while True:
            with self._lock:
                if not self.waiting or self.closed:
                    self._workers -= 1
                    return
                address = self.waiting.pop(0)
            try:
                got = self._fetch(address)
            except (web.WebError, OSError, MemoryError):
                got = None  # its description is in the text
            self.got[address] = got
            self.wake()

    def _fetch(self, address: str) -> tuple[File, tuple[int, int] | None] | None:
        if self.room <= 0:
            return None
        data = web.fetch(address, lambda: self.closed, MOST_BYTES, self.inside).data
        self.room -= len(data)
        kind = kind_in(data[:8192])
        if kind == 'svg' and SVG.can():
            return keep(data, kind), None  # its size takes a program to find out
        size = size_of(data, kind or '')
        if not size or max(size) < webpage.SMALL:
            return None
        return keep(data, 'picture'), size


@dataclass
class Visit:
    """A page that a window has shown, and where you were in it."""

    addresses: set[str]
    address: str
    run: bool
    anchor: str = ''  # if the page hasn't come yet
    top: tuple[int, int] | None = None
    spot: tuple[tuple[int, int], int] | None = None
    doc: WebPage | None = None  # unless there are KEPT nearer ones
    gallery: Gallery | None = None
    rows: list[Row] = field(default_factory=list)
    drawings: dict[str, SVG] = field(default_factory=dict)  # the rows depend on their sizes

    def drop(self) -> None:
        if self.doc and self.gallery:
            self.doc.close()
            self.gallery.close()
        for drawing in self.drawings.values():
            drawing.close()
        self.doc = self.gallery = None
        self.rows, self.drawings = [], {}


class WebWindow(FormattedWindow):
    fixed = "A web page can't be changed.  MARK, COPY and PASTE take text from it."

    def __init__(
        self,
        address: str,
        wake: Callable[[], object],
        run: bool = False,
        screen: Screen | None = None,
    ) -> None:
        self.addresses = {address}
        self.gallery = Gallery(False, wake)
        self.laid_at = self.took = 0.0
        self.asked_for: pygame.Rect | None = None  # the region given for it
        self.called = ''  # by a link's target, which later links to the same one look for
        self.behind: list[Visit] = []  # the pages before this one, the last one nearest
        self.ahead: list[Visit] = []  # those that BACK has left, likewise
        super().__init__('', wake, address, run, screen)

    @property
    def address(self) -> str:
        return self.pad.title

    def read(self) -> None:
        self.doc = WebPage(self.address, self.wake, self.run, self.screen)

    def read_again(self) -> bool:
        """The page may have changed: there is no telling without asking."""
        self._forget()
        self.read()
        return True

    def close(self) -> None:
        super().close()
        for visit in self.behind + self.ahead:
            visit.drop()

    # -------------------------------------------------------------- from page to page
    def go_on(self, address: str, anchor: str, run: bool) -> None:
        """Show another page in this window."""
        self._leave_to(self.behind)
        for visit in self.ahead:
            visit.drop()
        self.ahead = []
        self._show(Visit({address}, address, run, anchor))

    def go_back(self, keep: bool = True) -> bool:
        """``keep`` the page that is left for FORWARD."""
        if not self.behind:
            return False
        if keep:
            self._leave_to(self.ahead)
        else:
            self._forget()
        self._show(self.behind.pop())
        return True

    def go_forward(self) -> bool:
        if not self.ahead:
            return False
        self._leave_to(self.behind)
        self._show(self.ahead.pop())
        return True

    def _leave_to(self, visits: list[Visit]) -> None:
        """Put this page with those, to be shown again at the same place."""
        v = self.active
        # a page that hasn't come yet still has its place to go to
        top, spot = self.start or self.here(), self.spot or (self.places.of(v.line), v.col)
        visit = Visit(self.addresses, self.address, self.run, self.anchor, top, spot)
        if self.doc.opened.is_set() and not self.doc.problem:
            visit.doc, visit.gallery, visit.rows = self.doc, self.gallery, self.shown
            visit.drawings = {k: p for k, p in self.pictures.items() if isinstance(p, SVG)}
            for src in visit.drawings:
                del self.pictures[src]  # or they are closed
            self._put_down()
        else:
            self._forget()
        visits.append(visit)
        for far in visits[:-KEPT]:
            far.drop()

    def _show(self, visit: Visit) -> None:
        self.addresses, self.run = visit.addresses, visit.run
        self.pad.title = visit.address
        self.anchor, self.start, self.spot = '', None, None
        self.show_rows([Row('Reading ...')])
        self.start, self.spot = visit.top, visit.spot
        if visit.doc and visit.gallery:
            self.doc, self.gallery = visit.doc, visit.gallery
            self.pictures.update(visit.drawings)
            self.show_rows(visit.rows)
        else:
            self.gallery = Gallery(False, self.wake)
            self.read()
        self.anchor = visit.anchor

    def _forget(self) -> None:
        super()._forget()
        self.gallery.close()
        self.gallery = Gallery(False, self.wake)

    def title(self) -> str:
        return self.name()

    def icon_label(self) -> str:
        return 'WEB'

    def news(self) -> bool:
        if self.doc.opened.is_set() and self.doc.address not in self.addresses:
            self.addresses.add(self.doc.address)  # it was passed on to another
            self.pad.title = self.doc.address
        return super().news()

    # -------------------------------------------------------------- the rows
    def measure(self, dm) -> None:
        if not (self.doc.opened.is_set() and self.doc.file):  # that gets another window soon
            super().measure(dm)

    def _count(self) -> int:
        return super()._count() + len(self.gallery.got)

    def show_rows(self, rows: list[Row]) -> None:
        super().show_rows(rows)
        now = time.monotonic()
        self.laid_at, self.took = now, now - self.laid_at

    def layout_for(self, cell: tuple[int, int]) -> markup.Layout:
        self.laid_at = time.monotonic()
        return super().layout_for(cell) if self.doc.paper else webpage.WebLayout(self.size_of, cell)

    def ready(self) -> int:
        return super().ready() + len(self.gallery.got)

    def can_wait(self) -> bool:
        return self.gallery.busy and time.monotonic() < self.laid_at + max(EVERY, 5 * self.took)

    def says(self, problem: str) -> str:
        return f'This page {problem}.'

    # -------------------------------------------------------------- pictures
    def file_of(self, src: str) -> str:
        """A page can't lead to the files on this node."""
        return ''

    def size_of(self, src: str) -> tuple[int, int] | None:
        """From its first bytes, so that a picture is only unpacked when it is in view."""
        self.gallery.inside = self.doc.inside
        self.gallery.ask(src)
        got = self.gallery.got.get(src)
        return (got[1] or super().size_of(src)) if got else None

    def file_for(self, src: str) -> str:
        got = self.gallery.got.get(src)
        return got[0].path if got else ''

    def drawing(self, src: str) -> Picture | SVG | None:
        got = self.gallery.got.get(src)
        if src not in self.pictures and got:
            self.pictures[src] = Picture(got[0].path, self.wake)
        return self.pictures.get(src)
