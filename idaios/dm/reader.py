"""The commands that work in a window on a formatted Markdown or AsciiDoc file.

An extension, like the window itself (see ``formatted.py``).  Return goes where a link
leads.
"""

from __future__ import annotations

import os
from urllib.parse import unquote

import pygame

from .commands import DMError
from .document import AT_ONCE
from .formatted import NOT_THE_TEXT, FormattedWindow, format_of, needs
from .script import Command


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
        for win in self.windows:
            if isinstance(win, FormattedWindow) and win.news():
                self.fit(win)
                self.dirty = True

    def saved(self, path: str) -> None:
        """A window that shows this file formatted goes along with it."""
        for win in self.windows:
            if isinstance(win, FormattedWindow) and _same(win.pad.path, path):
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
        elif cmd.name in ('PN', 'RO'):
            raise DMError(NOT_THE_TEXT)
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
        else:
            self.dm_output = f'It leads to {link}'


def _same(a: str, b: str) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)
