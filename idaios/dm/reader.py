"""The commands that work in a window on a formatted Markdown or AsciiDoc file, or a web page.

An extension, like the windows themselves (see ``formatted.py`` and ``webwin.py``).
Return goes where a link leads.
"""

from __future__ import annotations

import os
import re
from urllib.parse import unquote

import pygame

from . import browser
from .commands import DMError
from .document import AT_ONCE
from .formatted import FormattedWindow, format_of, needs
from .script import Command
from .web import address_at, is_address
from .webwin import WebWindow
from .window import EditWindow


class Reading:
    # Mixed into the DisplayManager, like Commands.

    @property
    def formatted_window(self) -> FormattedWindow | None:
        """The one the cursor is in."""
        win = self.cur
        here = isinstance(win, FormattedWindow) and self.focus == 'pad' and win.on_screen
        return win if here else None

    def open_formatted(self, path: str, region: pygame.Rect | None, anchor: str = '') -> str:
        """Returns '', or why it can't be, and then there is no window."""
        if problem := needs(format_of(path)):
            return problem
        win = FormattedWindow(path, self._wake)
        win.anchor = anchor
        win.doc.opened.wait(AT_ONCE)
        if win.doc.problem:
            win.close()
            return f'Not formatted: it {win.doc.problem}.'
        self.add_window(win, region)
        win.news()
        return ''

    def formatted_news(self) -> None:
        for win in [w for w in self.windows if isinstance(w, FormattedWindow)]:
            if not win.news():
                continue
            self.dirty = True
            if isinstance(win, WebWindow) and win.doc.file:
                self.show_web_file(win)
            else:
                self.fit(win)

    def saved(self, path: str) -> None:
        """A window that shows this file formatted goes along with it."""
        for win in self.windows:
            if isinstance(win, FormattedWindow) and win.pad.path and _same(win.pad.path, path):
                win.read_again()

    def formatted_command(self, cmd: Command) -> bool:
        """A command while the cursor is in such a window.  True if it was for that."""
        win = self.formatted_window
        if win is None:
            return False
        link = win.link()
        if (cmd.name == 'EN' and link) or (
            cmd.name == 'CV' and '-HERE' in cmd.options and link and not win.file_of(link)
        ):
            self.follow(win, link)
        elif cmd.name == 'EN':
            raise DMError('There is no link under the cursor.')
        elif cmd.name in ('PN', 'RO'):
            raise DMError(win.fixed)
        elif cmd.name == 'CC' and isinstance(win, WebWindow):
            self.new_web_window(win.address, self.region_for(cmd), run=win.run)
            self.cur.start = win.here()
        elif cmd.name == 'CC':
            self.open_formatted(win.pad.path, self.region_for(cmd))
            new = self.cur
            new.start = win.here()
            if new.doc.opened.is_set():
                new.go_line(new.places.row(new.start))
                new.start = None
        else:
            return False
        self.dirty = True
        return True

    def follow(self, win: FormattedWindow, link: str) -> None:
        """Where the link leads: a place here, or a file, formatted if it can be."""
        path, _, anchor = link.partition('#')
        if not path:
            self.dm_output = '' if win.go_anchor(anchor) else f'There is no "{anchor}" here.'
            return
        file = win.file_of(link)
        if file:
            self.open_file(unquote(path), file, readonly=True, formatted=True, anchor=anchor)
        elif is_address(link):
            self.open_web(link, run=isinstance(win, WebWindow) and win.run)
        else:
            self.dm_output = f'It leads to {link}'

    # -------------------------------------------------------------- the web
    def address_for(self, cmd: Command) -> str:
        """The web address that CV or CE is about, or ''."""
        if '-HERE' in cmd.options:
            return address_at(self.v.pad.line(self.v.line), self.v.col)
        name = ' '.join(cmd.args)
        return name if is_address(name) else ''

    def open_web(
        self,
        address: str,
        region: pygame.Rect | None = None,
        again: bool = False,
        run: bool = False,
    ) -> None:
        """``again`` is to fetch a page anew that is in a window already.  A link only
        goes back to it.  ``run`` is to run its programs."""
        if run and not browser.found():
            raise DMError(browser.NEEDS)
        page, _, anchor = address.partition('#')
        for win in self.windows:
            if isinstance(win, EditWindow) and page in win.addresses:
                self.open_window(win)
                self.dm_output = 'This page was already open.'
                if not isinstance(win, WebWindow):
                    return
                if again:
                    win.run = run
                    win.start, win.anchor = None if anchor else win.here(), anchor
                    win.read_again()
                    self.dm_output = 'Reading it again ...'
                elif anchor and not win.go_anchor(anchor):
                    self.dm_output = f'There is no "{anchor}" here.'
                return
        self.new_web_window(page, region, anchor, run)

    def cmd_browse(self, cmd: Command) -> None:
        """BROWSE [address | -HERE]: like CV, but the page's programs run first.
        Alone it is for the page in this window."""
        win = self.cur
        if cmd.options not in ([], ['-HERE']) or (cmd.options and cmd.args):
            raise DMError('say BROWSE, BROWSE -HERE or BROWSE and an address')
        if cmd.options:
            link = win.link() if isinstance(win, WebWindow) else ''
            address = link if is_address(link) else self.address_for(cmd)
            if not address:
                raise DMError('There is no web address under the cursor.')
        elif cmd.args:
            address = ' '.join(cmd.args)
            if not re.match(r'[a-z][a-z0-9+.-]*://', address, re.I):
                address = f'https://{address}'
            if not is_address(address):
                raise DMError(f'"{address}" - is not a web address')
        elif isinstance(win, WebWindow):
            address = win.address
        else:
            raise DMError('BROWSE needs a web address')
        self.open_web(address, self.region_for(cmd), again=not cmd.options, run=True)

    def new_web_window(
        self, page: str, region: pygame.Rect | None, anchor: str = '', run: bool = False
    ) -> None:
        win = WebWindow(page, self._wake, run)
        win.anchor = anchor
        win.asked_for = region
        win.doc.opened.wait(AT_ONCE)
        if win.doc.problem:
            win.close()
            raise DMError(f'"{page}" - {win.doc.problem}')
        self.dm_output = ''
        if win.doc.file:
            self.show_web_file(win)
            return
        self.add_window(win, region)
        win.news()

    def show_web_file(self, win: WebWindow) -> None:
        """It isn't a page but a picture or a PDF, which has a window of another kind."""
        file, page = win.doc.file, win.address
        before = self.cur if win in self.windows else win
        if win in self.windows:
            self.remove_window(win)
        else:
            win.close()
        try:
            self.open_picture(file.path, file.kind, page, win.asked_for)
        except DMError as exc:
            self.complain(exc)
            return
        new = self.cur
        new.pad.title, new.addresses, new.folder = page, win.addresses, file.folder
        if before is not win and before in self.windows:
            self.show(before)  # you went on with something else meanwhile


def _same(a: str, b: str) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)
