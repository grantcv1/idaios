"""COMPLETE, which is on Tab: finish the name that is being typed.

An extension.  Tab was the next tab stop on the Apollo, and still is in a file,
after a blank and on an empty line.  In a shell's input pad and on the DM line,
with a name in front of the cursor, it types the rest of the name, as far as there
is only one way to go on.  The names it can still be are in the DM's output area,
and Tab again shows more of them.

The names are looked up in a thread of its own: the directory may be on another
node, and one that is off keeps whoever asks waiting.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass

from ..aegis.complete import ANSWER, DM_LINE, Completion, Place, complete, word_at
from ..net.peers import NetError
from .editpad import Pad
from .script import Command
from .window import ShellWindow, View

#: Seconds that Tab waits for the names.  After that they come when they come.
AT_ONCE = 0.2


class Search:
    """One word being looked up, and the place in the pad that it is for."""

    def __init__(self, view: View, place: Place, found: Callable[[], None]) -> None:
        self.view = view
        self.place = place
        self.spot = _spot(view)
        self.result: Completion | None = None
        self.problem: Exception | None = None
        self.done = False
        self.told = False  # that it takes a while
        self._found = found
        self.thread = threading.Thread(target=self._look, name='complete', daemon=True)
        self.thread.start()

    def _look(self) -> None:
        _, _, line, col = self.spot
        try:
            self.result = complete(line, col, self.place)
        except (OSError, NetError) as exc:
            self.problem = exc
        self.done = True
        self._found()


@dataclass
class Choices:
    """The names on show, while the line stays as it is."""

    spot: tuple[Pad, int, str, int]
    names: list[str]
    shown: int = 0


def _spot(v: View) -> tuple[Pad, int, str, int]:
    return v.pad, v.line, v.pad.line(v.line), v.col


class Completing:
    # Mixed into the DisplayManager, like Commands.

    def cmd_complete(self, cmd: Command) -> None:
        v = self.v
        place = self.place_of(v)
        line = v.pad.line(v.line)
        word = word_at(line[: v.col], place.syntax) if place and v.col <= len(line) else None
        if word is None or not word.text:
            self.cmd_th(cmd)
            return
        spot = _spot(v)
        if self.choices and self.choices.spot == spot:
            self.show_choices()
            return
        self.choices = None
        if self.search is None or self.search.spot != spot:  # else it is on its way
            self.search = Search(v, place, self._wake)
            self.search.thread.join(AT_ONCE)
        self.names_found()

    def place_of(self, v: View) -> Place | None:
        """What a name typed in this view is relative to.  None where Tab is a tab stop."""
        if v is self.dm_view:
            if self.mask_dm:
                return None
            return Place(
                self.working_directory() or os.path.expanduser('~'),
                syntax=ANSWER if self.asking else DM_LINE,
                commands=not self.asking,
            )
        win = v.win
        if not isinstance(win, ShellWindow) or v is not win.inp or not win.session or win.hiding():
            return None
        cwd = win.session.where or win.session.cwd()
        if not cwd or cwd.startswith('//docker_') or win.node.startswith('//docker_'):
            return None  # a container's files can't be seen from here
        home, search = win.directories
        # a line typed ahead, while a command runs, is most likely for the shell
        ahead = win.command is None and not win.transcript.partial_text
        return Place(cwd, home, win.node, search, commands=win.at_prompt or ahead)

    def names_found(self) -> None:
        """Type what the search has found, unless the line is no longer the same."""
        s = self.search
        if s is None:
            return
        if not s.done:
            if not s.told:
                s.told = True
                self.dm_output = 'Looking for names ...'
            return
        self.search = None
        v, found = s.view, s.result
        self.dirty = True
        if s.told:
            self.dm_output = ''
        if _spot(v) != s.spot or v not in (
            self.dm_view,
            *(p for w in self.windows for p in w.panes),
        ):
            return
        if s.problem:
            self.complain(s.problem)
        elif found is None:
            return
        elif found.looked_for:
            self.dm_output = f'No name begins with "{found.looked_for}".'
        else:
            self.group += 1
            where = v.pad.replace(
                v.line, found.start, v.line, v.col, found.text, self.group, (v.line, v.col)
            )
            v.go(*where)
            self.typed(v)
            self.dm_output = ''
            if found.choices:
                self.choices = Choices(_spot(v), found.choices)
                self.show_choices()

    def show_choices(self) -> None:
        """As many names as there is room for, from where the last look stopped."""
        c = self.choices
        room = self.message_room()
        rest = c.names[c.shown :]
        n = 1
        while n <= len(rest) and len(_listed(rest[:n], len(rest) - n)) <= room:
            n += 1
        n = max(1, n - 1)
        self.dm_output = _listed(rest[:n], len(rest) - n)
        c.shown = (c.shown + n) % len(c.names)


def _listed(names: list[str], more: int) -> str:
    return '  '.join(names) + (f'  ({more} more)' if more else '')
