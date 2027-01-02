"""The commands that work in a window on a formatted Markdown, AsciiDoc or HTML
file, or a web page.

An extension, like the windows themselves (see ``formatted.py`` and ``webwin.py``).
Return goes where a link leads.
"""

from __future__ import annotations

import functools
import os
import re
from urllib.parse import unquote

import pygame

from ..aegis import dirtypes, filetypes, names
from ..aegis.commands import help as pages
from ..aegis.dirtypes import MARK, DirectoryType
from . import browser
from .commands import DMError
from .cssvalue import Screen
from .document import AT_ONCE
from .formatted import FormattedWindow, format_of, index_in, needs
from .markup import WIDEST, Shown
from .script import Command
from .typed import TypeWindow
from .web import address_at, is_address
from .webwin import WebWindow
from .window import EditWindow, ShellWindow, View, Window

MADE = 'This page is made from the files here.  OPD shows them.'
MADE_OF_FILE = 'This page is made from the file.  EDIT (F10) opens its text.'


class Reading:
    # Mixed into the DisplayManager, like Commands.

    @property
    def formatted_window(self) -> FormattedWindow | None:
        """The one the cursor is in."""
        win = self.cur
        here = isinstance(win, FormattedWindow) and self.focus == 'pad' and win.on_screen
        return win if here else None

    def page_screen(self, region: pygame.Rect | None) -> Screen:
        """What a new page will be shown on.  If that is wrong, it takes a little longer."""
        win = self.formatted_window
        if win and win.screen and region is None:
            return win.screen
        across = region.w if region else self.win.w * 2 // 3
        return Screen(max(1, min(WIDEST, (across - 4 - 2 * self.pad_x) // self.font.w)), self.mono)

    def open_formatted(
        self,
        path: str,
        region: pygame.Rect | None,
        anchor: str = '',
        run: bool = False,
        form: str = '',
    ) -> str:
        """Returns '', or why it can't be, and then there is no window.  ``form`` is a format
        that was set for it, whatever its name says."""
        if problem := needs(form or format_of(path)):
            return problem
        names.reach(path)
        win = FormattedWindow(path, self._wake, run=run, screen=self.page_screen(region), form=form)
        win.anchor = anchor
        win.doc.opened.wait(AT_ONCE)
        if win.doc.problem:
            win.close()
            return f'Not formatted: it {win.doc.problem}.'
        self.add_window(win, region)
        win.news()
        return ''

    # -------------------------------------------------------------- directories of a type
    def show_directory(self, path: str, region: pygame.Rect | None) -> None:
        """The page that its type makes of it, or the files in it, and why."""
        kind, why = self.type_of(path)
        if kind:
            why = self.show_typed(path, kind, region)
            if not why:
                return
        self.open_directory(path, region)
        self.dm_output = why

    def show_typed(
        self, path: str, kind: DirectoryType, region: pygame.Rect | None, words: str = ''
    ) -> str:
        """The page, anew if a window has it already.  Returns '', or why there is none."""
        names.unpack([path], deep=True)  # there is no telling what its script reads
        place = names.real(path)
        for win in self.windows:
            if (
                isinstance(win, TypeWindow)
                and win.words == words
                and names.real(win.pad.path) == place
            ):
                win.kind = kind
                win.read_again()
                self.open_window(win)
                self.dm_output = 'Reading it again ...'
                return ''
        why = self.open_typed(path, kind, region, words)
        if not why:
            self.dm_output = MADE if os.path.isdir(path) else MADE_OF_FILE
        return why

    def show_typed_file(
        self, name: str, path: str, region: pygame.Rect | None, anchor: str, run: bool
    ) -> bool:
        """A file as its type has it.  False if it has none but those that are built in."""
        home, off = names.home_to_use()
        types, set_as = dirtypes.types_in(home), ''
        kinds: list[DirectoryType] = []
        for place in dict.fromkeys((path, names.real(path))):  # what a link leads to counts too
            kinds, set_as = filetypes.fitting(place, types)
            if kinds or set_as:
                break
        if len(kinds) == 1:
            why = self.show_typed(path, kinds[0], region)
            if not why:
                return True
        elif kinds:
            both = ' and '.join(k.name for k in kinds)
            why = f'It could be any of {both}.  OBTY with one of them settles it.'
        elif set_as in filetypes.SETTABLE:
            self.open_file(name, path, True, True, region, anchor, run, form=set_as)
            return True
        elif set_as:
            why = f'"{set_as[:40]}" in {MARK} - no such type{off and f": {off}"}'
        else:
            return False
        self.open_file(name, path, True, True, region, anchor, run, form='')
        self.dm_output = why
        return True

    def made_by_cv(self, path: str) -> bool:
        """Would CV show something else than the text, because of a type?"""
        kinds, set_as = filetypes.fitting(path, dirtypes.types_in(names.home_to_use()[0]))
        return bool(kinds) or set_as in filetypes.FORMATS

    def type_of(self, path: str) -> tuple[DirectoryType | None, str]:
        """A directory's type, or what to say if there is none though there might be."""
        home, off = names.home_to_use()
        try:
            found = os.listdir(path)
        except OSError:
            return None, ''  # the shell that opens there says what is wrong
        kinds, mark = dirtypes.fitting(path, found, dirtypes.types_in(home))
        if len(kinds) > 1:
            both = ' and '.join(k.name for k in kinds)
            return None, f'It could be any of {both}.  A file {MARK} with one of them settles it.'
        if mark and not kinds:
            return None, f'"{mark[:40]}" in {MARK} - no such type{off and f": {off}"}'
        return (kinds[0] if kinds else None), ''

    def open_typed(
        self, path: str, kind: DirectoryType, region: pygame.Rect | None, words: str = ''
    ) -> str:
        """Returns '', or why it can't be, and then there is no window."""
        win = TypeWindow(path, kind, self._wake, self.page_screen(region), words)
        if self.missing is None:  # at log-in, there are more windows to come
            win.doc.opened.wait(AT_ONCE)
        if win.doc.problem:
            win.close()
            return win.why_not()
        self.add_window(win, region)
        win.news()
        return ''

    def show_files_for(self, win: TypeWindow) -> None:
        """The script has failed after all, or took too long."""
        before, path = self.cur, win.pad.path
        self.remove_window(win)
        if os.path.isdir(path):
            self.open_directory(path, win.rect.copy())
        else:
            try:
                self.open_file(path, path, True, True, win.rect.copy(), form='')
            except DMError:  # it isn't text: then there is only the reason to show
                self.dm_output = win.why_not()
                return
        self._instead_of(win)
        if before is not win and before in self.windows:
            self.show(before)  # you went on with something else meanwhile
        self.dm_output = win.why_not()

    def _instead_of(self, win: Window) -> None:
        """The new window takes the place of one that is gone."""
        new = self.cur
        new.icon, new.hidden, new.saved_as = win.icon, win.hidden, win.saved_as
        if new.icon:
            self.place_icon(new)
        self.into_pile(new)

    def pages_keep_up(self) -> None:
        """A command may have changed what the pages of directories are made from."""
        shells = [w for w in self.windows if isinstance(w, ShellWindow)]
        ended = any(w.prompted for w in shells)
        for win in shells:
            win.prompted = False
        for win in self.windows:
            if isinstance(win, TypeWindow):
                win.stale = win.stale or (ended and not names.leads_away(win.pad.path))
                win.keep_up()

    def formatted_news(self) -> None:
        self.pages_keep_up()
        for win in [w for w in self.windows if isinstance(w, FormattedWindow)]:
            if not win.news():
                continue
            self.dirty = True
            if isinstance(win, WebWindow) and win.doc.file:
                self.show_web_file(win)
            elif isinstance(win, TypeWindow) and win.doc.problem and not win.words:
                self.show_files_for(win)
            else:
                self.fit(win)

    def saved(self, path: str) -> None:
        """A window that shows this file formatted goes along with it, and so do the pages
        of directories, which it may be in."""
        for win in self.windows:
            if isinstance(win, TypeWindow):
                win.stale = True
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
            self.follow(win, link, own=cmd.name == 'CV')
        elif cmd.name == 'EE' and isinstance(win, WebWindow):
            self.cmd_back(cmd)
        elif cmd.name == 'EN':
            raise DMError('There is no link under the cursor.')
        elif cmd.name in ('PN', 'RO'):
            raise DMError(win.fixed)
        elif cmd.name == 'CC' and isinstance(win, WebWindow):
            self.new_web_window(win.address, self.region_for(cmd), run=win.run)
            self.cur.start = win.here()
        elif cmd.name == 'CC':
            if isinstance(win, TypeWindow):
                where = self.region_for(cmd)
                if why := self.open_typed(win.pad.path, win.kind, where, win.words):
                    raise DMError(why)
            else:
                self.open_formatted(win.pad.path, self.region_for(cmd), run=win.run, form=win.form)
                self.cur.folder = win.folder
            new = self.cur
            new.start = win.here()
            if new.doc.opened.is_set():
                new.go_line(new.places.row(new.start))
                new.start = None
        else:
            return False
        self.dirty = True
        return True

    def click_link(self, view: View) -> None:
        """The left button was pressed and let go here, and nothing was marked."""
        win = self.formatted_window
        if win is None or win.active is not view:
            return
        link = win.link()
        below = self.pointer[1] - self.cursor_pixel(view)[1]
        if not link or isinstance(link, Shown) or not 0 <= below < self.font.h:
            return
        try:
            self.attempt(functools.partial(self.follow, win, link), lambda: None)
        except (DMError, OSError) as exc:
            self.complain(exc)
        self.dirty = True

    def follow(self, win: FormattedWindow, link: str, own: bool = False) -> None:
        """Where the link leads: a place here, or a file, formatted if it can be.  ``own``
        is for a window of its own, whatever a web page says."""
        path, _, anchor = link.partition('#')
        if isinstance(win, TypeWindow) and path.startswith('?'):
            words = unquote(path[1:], errors='surrogateescape').replace('\0', '')
            if why := self.show_typed(win.pad.path, win.kind, None, words):
                raise DMError(why)
            return
        if isinstance(win, TypeWindow) and link.startswith('sh:'):
            self.write_command(win.pad.path, unquote(link[3:], errors='surrogateescape'))
            return
        if isinstance(win, TypeWindow) and link.startswith('help:'):
            topic = unquote(link[5:])
            if (text := pages.page_text(topic)) is None:
                raise DMError(f'No help for "{topic}".')
            self.show_help_page(text, topic.upper())
            return
        if not path:
            self.dm_output = '' if win.go_anchor(anchor) else f'There is no "{anchor}" here.'
            return
        file = win.file_of(link)
        if file:
            run = win.run and format_of(file) in ('HTML', None)
            self.open_file(unquote(path), file, True, True, anchor=anchor, run=run)
            self.share_folder(win, file)
        elif is_address(link) and isinstance(win, WebWindow):
            self.follow_web(win, link, own or isinstance(link, Shown))
        elif is_address(link):
            self.open_web(link)
        else:
            self.dm_output = f'It leads to {link}'

    def write_command(self, folder: str, line: str) -> None:
        """Put a command at the prompt of a shell in this directory, or the one that this
        file is in.  It is never run from here: what a page offers is for you to read first.
        One window does for all the commands of a page, whatever you do in between."""
        if not line.isprintable():
            raise DMError('This link has a command that cannot be typed.')
        folder = folder if os.path.isdir(folder) else os.path.dirname(folder)
        place = names.real(folder)
        shells = [w for w in self.stack if isinstance(w, ShellWindow)]
        free = [w for w in shells if w.free_in(place)]
        if free := free or [w for w in shells if w.takes_links(place)]:
            self.open_window(free[-1])
        else:
            self.open_directory(folder, None)
        win = self.cur
        self.go_view(win.inp)
        if win.half_typed():
            self.dm_output = 'Return does this one first.  LINE DEL (F6) forgets it.'
            return
        win.for_links = True
        self.tree_suggest(win, line)
        if (at := line.find('""')) >= 0:  # something is left for you to say
            win.inp.go(win.in_pad.count - 1, at + 1)
            self.dm_output = 'Write between the quotes.  Return does it, LINE DEL (F6) forgets it.'

    def share_folder(self, win: FormattedWindow, file: str) -> None:
        """A file that was made with a page is needed until the last window on them closes."""
        new = self.cur
        made = win.folder and file.startswith(win.folder.name + '/')
        if made and isinstance(new, EditWindow) and new.pad.path == file:
            new.folder = win.folder

    def follow_web(self, win: WebWindow, link: str, own: bool) -> None:
        """In this window, a new one or the one of that name, as HTML has it."""
        target = getattr(link, 'target', '')
        if own or target.lower() == '_blank':
            self.open_web(link, run=win.run)
            return
        page, _, anchor = link.partition('#')
        into: WebWindow | None = win
        if target.lower() not in ('', '_self', '_parent', '_top'):  # there are no frames
            into = next(
                (w for w in self.windows if isinstance(w, WebWindow) and w.called == target), None
            )
        if win.run and not browser.found():
            raise DMError(browser.NEEDS)
        if into is None:
            into = self.new_web_window(page, None, anchor, win.run)
            into.called = target
            return
        if into is not win:
            self.open_window(into)
        self.forget_drag()
        if page in into.addresses:
            if not anchor:
                into.go_line(0)
            elif not into.go_anchor(anchor):
                self.dm_output = f'There is no "{anchor}" here.'
            return
        into.go_on(page, anchor, win.run)
        self.dm_output = ''
        into.doc.opened.wait(AT_ONCE)  # a short wait, rather than "Reading ..." for a moment
        if into.doc.file:
            self.show_web_file(into)

    def cmd_back(self, cmd: Command) -> None:
        """BACK: the page that this window showed before."""
        win = self.cur
        if not isinstance(win, WebWindow):
            raise DMError('BACK is for a window with a web page.')
        self.forget_drag()
        if not win.go_back():
            raise DMError('There is no page before this one.')
        self.dm_output = ''

    def cmd_forward(self, cmd: Command) -> None:
        """FORWARD: the page that BACK has left."""
        win = self.cur
        if not isinstance(win, WebWindow):
            raise DMError('FORWARD is for a window with a web page.')
        self.forget_drag()
        if not win.go_forward():
            raise DMError('There is no page after this one.')
        self.dm_output = ''

    def page_key(self, name: str, defn: str | None) -> str | None:
        """What a key does in a web page, where Shift+Backspace has nothing to delete."""
        here = name == 'BSS' and isinstance(self.formatted_window, WebWindow)
        return 'forward' if here and defn == self.keys.standard.get(name) else defn

    # -------------------------------------------------------------- the web
    def address_for(self, cmd: Command) -> str:
        """The web address that CV or CE is about, or that of a file under the cursor, or ''."""
        if '-HERE' in cmd.options:
            found = address_at(self.v.pad.line(self.v.line), self.v.col)
            # what a web page says about files here is for nobody to open by mistake
            stranger = isinstance(self.cur, WebWindow) and not is_address(found)
            return '' if stranger else found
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
        """BROWSE [address | file | -HERE]: like CV, but the page's programs run first.
        Alone it is for the page in this window."""
        win = self.cur
        if cmd.options not in ([], ['-HERE']) or (cmd.options and cmd.args):
            raise DMError('say BROWSE, BROWSE -HERE or BROWSE and an address')
        if cmd.options:
            link = win.link() if isinstance(win, WebWindow) else ''
            address = link if is_address(link) else self.address_for(cmd)
            path = '' if address else self.file_under_cursor()[1]
            address = address or names.web_link(path) or path
        elif cmd.args:
            address = ' '.join(cmd.args)
        elif isinstance(win, WebWindow):
            address = win.address
        elif isinstance(win, FormattedWindow) and format_of(win.pad.path) == 'HTML':
            address = win.pad.path
        else:
            raise DMError('BROWSE needs a web address')
        if self.browse_file(address, cmd):
            return
        if not re.match(r'[a-z][a-z0-9+.-]*:/', address, re.I):
            address = self._link_named(address) or f'https://{address}'
        if not is_address(address):
            raise DMError(f'"{address}" - is not a web address')
        self.open_web(address, self.region_for(cmd), again=not cmd.options, run=True)

    def browse_file(self, name: str, cmd: Command) -> bool:
        """A page in a file here, or that of a directory.  False if this names none."""
        if is_address(name):
            return False
        file = names.file_name(name)
        try:
            path = self.file(name)
        except (DMError, OSError):
            if file:
                raise
            return False
        page = index_in(path) if os.path.isdir(path) else path
        if format_of(page) != 'HTML' or not os.path.isfile(page):
            if file or os.path.exists(path):
                raise DMError(
                    f'"{name}" - is not a web page'
                    if os.path.exists(path)
                    else f'"{name}" - name not found'
                )
            return False
        if not browser.found():
            raise DMError(browser.NEEDS)
        anchor = name.partition('#')[2] if file else ''
        self.open_file(name, page, True, True, self.region_for(cmd), anchor, run=True)
        return True

    def _link_named(self, name: str) -> str:
        """The address in a link that CRL has made, or ''."""
        try:
            return names.web_link(self.path(name))
        except (DMError, OSError):
            return ''

    def new_web_window(
        self, page: str, region: pygame.Rect | None, anchor: str = '', run: bool = False
    ) -> WebWindow:
        win = WebWindow(page, self._wake, run, self.page_screen(region))
        win.anchor = anchor
        win.asked_for = region
        if self.missing is None:
            win.doc.opened.wait(AT_ONCE)
        if win.doc.problem and self.missing is None:  # at log-in, the window says it
            win.close()
            raise DMError(f'"{page}" - {win.doc.problem}')
        self.dm_output = ''
        if win.doc.file:
            self.show_web_file(win)
        else:
            self.add_window(win, region)
            win.news()
        return win

    def show_web_file(self, win: WebWindow) -> None:
        """It isn't a page but a picture or a PDF, which has a window of another kind."""
        file, page, addresses = win.doc.file, win.address, win.addresses
        region = win.asked_for
        before = self.cur if win in self.windows else win
        if win.go_back(keep=False):  # a link there led to it, so that page stays
            region = None
        elif win in self.windows:
            self.remove_window(win)
        else:
            win.close()
        try:
            self.open_picture(file.path, file.kind, page, region)
        except DMError as exc:
            self.complain(exc)
            return
        new = self.cur
        new.pad.title, new.addresses, new.folder = page, addresses, file.folder
        if win not in self.windows:
            self._instead_of(win)
        if before is not win and before in self.windows:
            self.show(before)  # you went on with something else meanwhile


def _same(a: str, b: str) -> bool:
    return names.real(a) == names.real(b)
