"""LINKS and LINK: a directory of links as the shortcuts of the desktop.

An extension.  There is nothing here but ``~/user_data/links``, a shell window with that
directory on top (see ``treewin.py``), and links as CRL makes them, which may lead to web pages.
LINKS shows the window and puts it away; LINK makes a link to what the cursor is in.
"""

from __future__ import annotations

import os
from urllib.parse import unquote, urlsplit

from .. import moved
from ..aegis import names
from .commands import Ask, DMError
from .script import Command
from .typed import TypeWindow
from .webwin import WebWindow
from .window import EditWindow, ShellWindow

FOLDER = '~/user_data/links'
LONGEST = 60  # letters of a page's title


def name_from(title: str) -> str:
    """A title as the name of a file."""
    plain = ''.join(c if c.isprintable() else ' ' for c in title.replace('/', '-'))
    name = ' '.join(plain.split()).lstrip('.')  # a name with a point in front isn't shown
    if len(name) > LONGEST:
        name = name[: LONGEST + 1].rpartition(' ')[0] or name[:LONGEST]
    return name.strip()


def name_for(address: str) -> str:
    """For a page without a title: the last part of its address, or its site."""
    parts = urlsplit(address)
    return name_from(unquote(parts.path.rstrip('/').rpartition('/')[2])) or parts.netloc


class Links:
    # Mixed into the DisplayManager, like Commands.
    links_moved = ''  # what to say if the last look at the links moved them

    def links_window(self) -> ShellWindow | None:
        return next(
            (w for w in self.windows if isinstance(w, ShellWindow) and w.links and w.session), None
        )

    def links_folder(self) -> str:
        """The Linux path of the directory.  Links in the place they used to have are moved."""
        folder = self.path(FOLDER)
        self.links_moved = moved.bring(folder[: -len(FOLDER[1:])], 'links')
        return folder

    def tidy_home(self) -> str:
        """At log-in: move what used to be in the home itself, if that is on this node.  Log-in
        waits for no other."""
        home = names.account_place()
        if names.leads_away(home):
            return ''
        try:
            return moved.bring(home)
        except OSError as exc:
            what = names.to_aegis(exc.filename or home)
            return f'?(dm) "{what}" could not be moved to ~/user_data: {exc.strerror}'

    def cmd_links(self, cmd: Command) -> None:
        """[region] LINKS: the window with your links in it, or away with it if you are there.
        LINKS -MENU: the same links as a menu."""
        if cmd.options == ['-MENU'] and len(cmd.words) == 1 and self.region_for(cmd) is None:
            if not (self.key_held or self.standing_in):
                self.show_link_menu()
            return
        if cmd.words:
            raise DMError('LINKS takes nothing after it but -MENU.  LINK makes a link')
        if self.key_held:  # once for each press, or it would come and go
            return
        win, region = self.links_window(), self.region_for(cmd)
        said = ''
        if self.missing is None and not self.standing_in:
            folder = self.links_folder()
            said = self.links_moved
            os.makedirs(folder, exist_ok=True)
        if win is None:
            cwd, wd = self.start_directory(FOLDER, shell=True)
            self.start_shell(region, 'links', cwd=cwd, wd=wd)
            win = self.cur
            win.links = True
            win.in_pad.lines[:] = ['opd', '']
            win.inp.go(1, 0)
        elif win is self.cur and win.on_screen and region is None and not self.covered(win):
            win.hidden = True
            self.dirty = True
            self.cursor_leaves(win)
        else:
            self.open_window(win)
            win.show_graphics(True)  # a window of links without them would be no answer
            self.go_view(win.inp)
            if region is not None:
                self.set_rect(win, region)
        self.dm_output = said

    def cmd_link(self, cmd: Command) -> None:
        """LINK [name] [address] [-R]: a link among yours to that web address, or to the page,
        file or directory in this window."""
        if cmd.options not in ([], ['-R']):
            raise DMError('say LINK, LINK and a name, or both and a web address; -R replaces')
        words = list(cmd.args)
        if words and (target := names.web_address(words[-1])):
            words.pop()
            title = name_for(target)
        else:
            target, title = self._to_link()
        name = ' '.join(words)
        if name:
            self._make_link(name, target, bool(cmd.options))
            return

        def answered(answer: str) -> None:
            if not answer.strip():
                raise DMError('Nothing done.')
            self._make_link(answer.strip(), target, bool(cmd.options))

        raise Ask('Name of the link: ', answered, said=title)

    def _to_link(self) -> tuple[str, str]:
        """What a link to this window says, and a name for it."""
        win = self.cur
        if isinstance(win, EditWindow) and win.addresses:
            tree = getattr(win.doc, 'tree', None) if isinstance(win, WebWindow) else None
            title = tree.attrs.get('title', '') if tree else ''
            return win.pad.title, name_from(title) or name_for(win.pad.title)
        path = None
        if isinstance(win, TypeWindow) and win.words:
            raise DMError('This page goes with the one that led to it.')
        if isinstance(win, EditWindow) and win.folder and not isinstance(win, TypeWindow):
            raise DMError('This file goes with the page that it was made for.')
        if isinstance(win, EditWindow) and not (win.pad.new_file or win.pad.mail):
            path = win.pad.path
        elif isinstance(win, ShellWindow) and win.session:
            # names that are out of sight, by Ctrl+E or under EDFONT's drawing, aren't meant
            chosen = win.tree.selected if win.tree and win.on_top() is win.tree else []
            if len(chosen) > 1:
                raise DMError('LINK is for one name at a time')
            if chosen:
                path = self.path(chosen[0].full)
            elif not win.links:
                path = win.session.cwd()
        if not path:
            raise DMError(
                'LINK is for a web page, a file or a directory: go to its window first, '
                'or say LINK name address'
            )
        # by way of /user, the link still leads there when the home moves to another node
        name = os.path.basename(path.rstrip('/')) or 'root'
        return names.web_link(path) or names.through_user(path) or path, name

    def _make_link(self, name: str, target: str, replace: bool) -> None:
        folder = self.links_folder()
        path = os.path.join(folder, name)
        if os.path.normpath(path) != path or not path.startswith(folder + '/'):
            raise DMError(f'"{name}" - is not a name in {FOLDER}')
        os.makedirs(os.path.dirname(path), exist_ok=True)  # LINK news/bbc: a directory in it
        if os.path.lexists(path):
            if not (replace and os.path.islink(path)):
                how = '.  LINK -R replaces it' if os.path.islink(path) else ''
                raise DMError(f'"{name}" - name already exists{how}')
            os.unlink(path)
        os.symlink(target, path)
        self.dm_output = f'"{name}" is in {FOLDER}.  LINKS (Ctrl+D) shows it.'
