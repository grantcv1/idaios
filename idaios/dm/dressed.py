"""A web page's text, kept so that its style sheets can be asked again.

A sheet can have other rules for a narrow window than for a wide one, and for black and
white.  ``Page`` gets the sheets once, and makes the tree anew when other rules hold.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from . import css, markup, styling, web, webpage
from .cssvalue import Color, Screen, color, matches
from .markup import Node, Source

MOST_SHEETS = 40
MOST_BYTES = 4 << 20  # of one; and all of them may have four times that
AT_A_TIME = 6
PATIENCE = 8.0  # seconds for all sheets of a page: it can be read without them
KEPT = 60  # sheets, since the pages of a site have the same ones
FRESH = 600  # seconds

Fetch = Callable[[str, Callable[[], bool]], str]  # raises WebError or OSError


@dataclass(frozen=True)
class Look:
    """What a page's sheets asked about the screen, and the answers."""

    answers: tuple[bool, ...]
    screen: Screen = field(compare=False)


@dataclass
class Made:
    tree: Node
    paper: Color | None = None  # the page's own; None if there is no CSS in it


class Page:
    def __init__(
        self, html: str, address: str, ran: bool, fetch: Fetch, stopped: Callable[[], bool]
    ) -> None:
        self.html, self.address, self.ran = html, address, ran
        self.tree: Node | None = None
        self.tree, sources = markup.page_of(html)
        self.styled = bool(sources) or any('style' in n.attrs for n in self.tree.walk())
        base = web.joined(address, self.tree.attrs.get('base', '')) or address
        self.sheets = _Loader(fetch, stopped).load(sources, base)
        self.asked = styling.queries(self.sheets)

    def look(self, screen: Screen) -> Look:
        return Look(tuple(matches(q, screen) for q in self.asked), screen)

    def made(self, screen: Screen) -> Made:
        tree, self.tree = self.tree or markup.tree_of(self.html), None
        paper = None
        if self.styled:
            if styling.dress(tree, self.sheets, screen):
                paper = color(tree.attrs.get('paper', '')) or (255, 255, 255, 1.0)
            else:
                tree = markup.tree_of(self.html)
        return Made(webpage.tidy(tree, self.address, self.ran), paper[:3] if paper else None)


# ------------------------------------------------------------------ getting the sheets
_kept: OrderedDict[tuple, tuple[float, css.Sheet]] = OrderedDict()
_lock = threading.Lock()


class _Loader:
    def __init__(self, fetch: Fetch, stopped: Callable[[], bool]) -> None:
        self.fetch, self.stopped = fetch, stopped
        self.until = time.monotonic() + PATIENCE
        self.room = 4 * MOST_BYTES
        self.count = 0

    def load(self, sources: list[Source], base: str, depth: int = 0) -> list[css.Sheet]:
        """The sheets in their order, each after those that it brings in."""
        found: dict[int, css.Sheet] = {}
        wanted: list[tuple[int, str]] = []
        for i, s in enumerate(sources):
            if s.media and _only_for_paper(s.media):
                continue
            if s.address:
                address = web.joined(base, s.address)
                if address and self.count < MOST_SHEETS:
                    self.count += 1
                    wanted.append((i, address))
            elif s.text:
                found[i] = css.sheet_of(s.text[:MOST_BYTES])
        where = dict(wanted)
        self._all(wanted, found)
        out = []
        for i, sheet in sorted(found.items()):
            media = sources[i].media
            if sheet.imports and depth < 4:
                more = [Source(address=a, media=m) for a, m in sheet.imports]
                out += [_when(s, media) for s in self.load(more, where.get(i, base), depth + 1)]
            out.append(_when(sheet, media))
        return out

    def _all(self, wanted: list[tuple[int, str]], found: dict[int, css.Sheet]) -> None:
        """Some at a time, and without those that don't come soon."""
        left = list(wanted)
        done = threading.Semaphore(0)

        def work() -> None:
            while True:
                try:
                    i, address = left.pop(0)
                except IndexError:
                    return
                sheet = self._one(address)
                if sheet:
                    found[i] = sheet
                done.release()

        for _ in range(min(AT_A_TIME, len(wanted))):
            threading.Thread(target=work, name='style sheets', daemon=True).start()
        for _ in wanted:
            if not done.acquire(timeout=max(0.0, self.until - time.monotonic())):
                left.clear()
                break

    def _one(self, address: str) -> css.Sheet | None:
        key = address, self.fetch.__name__
        with _lock:
            if key in _kept and time.monotonic() - _kept[key][0] < FRESH:
                _kept.move_to_end(key)
                return _kept[key][1]
        try:
            text = self.fetch(address, lambda: self.stopped() or time.monotonic() > self.until)
        except (web.WebError, OSError):
            return None  # the page can be read without it
        self.room -= len(text)
        if self.room < 0:
            return None
        sheet = css.sheet_of(text)
        if web.is_address(address):  # a file may have changed
            with _lock:
                _kept[key] = time.monotonic(), sheet
                while len(_kept) > KEPT:
                    _kept.popitem(last=False)
        return sheet


def _only_for_paper(media: str) -> bool:
    return re.fullmatch(r'\s*(only\s+)?(print|speech|aural)\s*', media, re.I) is not None


def _when(sheet: css.Sheet, media: str) -> css.Sheet:
    """All of it under what the page asks for it."""
    if not media.strip():
        return sheet
    rules = [css.Rule(r.selectors, r.says, (media, *r.when), r.layer) for r in sheet.rules]
    return css.Sheet(rules, [], sheet.layers)


def from_web(address: str, stopped: Callable[[], bool]) -> str:
    """For a page of a site out there: not from the network at home."""
    return _from_web(address, stopped, False)


def from_home(address: str, stopped: Callable[[], bool]) -> str:
    """For a page of a machine at home, which can lead to others there."""
    return _from_web(address, stopped, True)


def _from_web(address: str, stopped: Callable[[], bool], inside: bool) -> str:
    if not web.is_address(address):  # never a file here
        raise web.WebError('is not a web address')
    return web.fetch(address, stopped, MOST_BYTES, inside).text()


def from_files(file_of: Callable[[str], str]) -> Fetch:
    """For a page in a file here.  What it wants from the web is not fetched."""

    def read(address: str, _: Callable[[], bool]) -> str:
        path = file_of(address)
        if not path or not os.path.isfile(path) or os.path.getsize(path) > MOST_BYTES:
            raise OSError(f'no style sheet: {address}')
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            return f.read()

    return read
