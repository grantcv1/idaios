"""Windows and the views (panes) in them.

A :class:`View` is one look into a pad: a cursor and a scroll position.  An
edit window has one; a shell window has two, the transcript above and the
input pad below, joined to a shell on a pseudo-terminal.  Where windows are on
the screen, and which covers which, is the business of ``wm.py``.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import textwrap
import time
from collections.abc import Collection

import pygame

from ..aegis import names
from ..aegis.commands.help import write_handover
from ..aegis.node import local_node
from .editpad import Pad, char_col, visual_col
from .pad import Transcript
from .session import ShellSession

#: Variables that tell a shell which pad it is in.
OWN_ENV = {'IDAIOS_DM', 'IDAIOS_PAD'}


class DMError(Exception):
    """A command failed; the text goes to the DM output area."""


class View:
    def __init__(self, pad: Pad, win: Window | None = None) -> None:
        self.pad = pad
        self.win = win
        self.line = 0
        self.col = 0
        self.top = 0
        self.left = 0  # first screen column shown
        self.rows = 1
        self.cols = 80
        self.follow = False  # keep the end of the pad in view (transcripts)
        self.prompt = ''  # shown before the first line (input pads)
        self.history: list[str] = []
        self.hist_pos = 0
        self.half_typed = ''  # the line RECALL took away, for the way back
        pad.followers.append(self)

    def close(self) -> None:
        self.pad.followers.remove(self)

    @property
    def last_top(self) -> int:
        return max(0, self.pad.count - self.rows)

    def first_line(self) -> int:
        if self.follow:
            self.top = self.last_top
        return self.top

    def go(self, line: int, col: int) -> None:
        self.line = min(max(0, line), self.pad.count - 1)
        self.col = max(0, col)

    def indent(self, line: int) -> int:
        return len(self.prompt) if line == 0 else 0

    def cursor_x(self) -> int:
        return self.indent(self.line) + visual_col(self.pad.line(self.line), self.col)

    def show_cursor(self, context: bool = False) -> None:
        """Scroll just enough to have the cursor in view; ``context`` leaves
        some lines around it when it was off the screen (after a search)."""
        self.go(self.line, self.col)
        top = self.first_line()
        if not top <= self.line < top + self.rows:
            if context:
                top = self.line - self.rows // 3
            else:
                top = self.line if self.line < top else self.line - self.rows + 1
            self.follow = False
            self.top = max(0, top)
        x = self.cursor_x()
        if x < self.left:
            self.left = max(0, x - 8) if x >= self.cols else 0
        elif x >= self.left + self.cols:
            self.left = x - self.cols + 9

    def scroll(self, n: int, move_cursor: bool) -> None:
        """Move the pad under the window; the cursor stays where it is on the screen."""
        old = self.first_line()
        self.top = min(max(0, old + n), max(self.last_top, old if n > 0 else 0))
        self.follow = (
            self.pad.kind == 'transcript' and not move_cursor and self.top >= self.last_top
        )
        if move_cursor:
            at_edge = self.top == old
            self.go(self.line + (n if at_edge else self.top - old), self.col)
            self.line = min(max(self.line, self.top), self.top + self.rows - 1, self.pad.count - 1)

    def at(self, row: int, x: int) -> tuple[int, int]:
        """The place in the pad at a row and column of the window."""
        line = min(max(0, self.first_line() + row), self.pad.count - 1)
        return line, char_col(self.pad.line(line), max(0, self.left + x - self.indent(line)))


class Window:
    def __init__(self) -> None:
        self.panes: list[View] = []
        self.active: View = None  # type: ignore[assignment]
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.slot = 0  # the default position it was given, 0 for none
        self.was_in_slot = False  # still there, when the screen's size last changed
        self.color = 0
        self.icon = False
        self.icon_xy: tuple[int, int] | None = None
        self.icon_char = ''  # the picture that ICON -C chose for it
        self.hidden = False  # WI: neither a window nor an icon
        self.text_size = (0, 0)
        self.saved_as = -1  # the line for it in the file that WSAVE wrote
        self.picture: tuple[tuple, pygame.Surface] | None = None  # as last drawn without the cursor

    @property
    def on_screen(self) -> bool:
        return not self.icon and not self.hidden

    @property
    def main(self) -> View:
        """The pane that scrolls."""
        return self.panes[0]

    def title(self) -> str:
        return ''

    def name(self) -> str:
        """What commands such as WP and ICON call this window."""
        return self.title()

    def answers_to(self, name: str) -> bool:
        return name.lower() == self.name().lower()

    def icon_label(self) -> str:
        return ''

    def layout(self, cols: int, rows: int) -> None:
        for v in self.panes:
            v.cols = cols
        self.main.rows = rows

    def close(self) -> None:
        for v in self.panes:
            v.close()


class EditWindow(Window):
    addresses: Collection[str] = ()  # on the web, if it is from there
    # a TemporaryDirectory that the file is in, which lasts as long as the windows that have it
    folder: object = None

    def __init__(self, pad: Pad) -> None:
        super().__init__()
        self.active = View(pad, self)
        self.panes = [self.active]

    @property
    def pad(self) -> Pad:
        return self.active.pad

    def title(self) -> str:
        return self.name() + ('  (modified)' if self.pad.modified else '')

    def name(self) -> str:
        return self.pad.title or names.to_aegis(self.pad.path or '')

    def is_mail(self) -> bool:
        """A message being written, or one from the mailbox."""
        return self.pad.mail or re.search(r'/user_data/mail/\d+$', self.pad.path or '') is not None

    def answers_to(self, name: str) -> bool:
        full = self.name()
        return (
            name in (full, self.pad.path, os.path.basename(full))
            or name == local_node().path + full
            or name.lower() == self.pad.title.lower() != ''
        )

    def icon_label(self) -> str:
        return 'HELP' if self.pad.title else 'READ' if self.pad.readonly else 'EDIT'


class AlarmWindow(EditWindow):
    """What SEND_ALARM has brought, the newest last.  It comes up by itself, and
    never takes the cursor away from where you are typing."""

    COLS, ROWS = 60, 6

    def __init__(self) -> None:
        super().__init__(Pad('edit', [''], readonly=True, title='Alarm'))

    def icon_label(self) -> str:
        return 'ALARM'

    def add(self, head: str, text: str) -> None:
        lines = self.pad.lines
        if lines == ['']:
            lines.clear()
        lines += [
            head,
            *(
                textwrap.wrap(text, self.COLS - 4, initial_indent='  ', subsequent_indent='  ')
                or ['']
            ),
        ]
        self.active.top = max(0, len(lines) - self.active.rows)
        self.active.go(len(lines) - 1, 0)


def _directories(note: str) -> tuple[str, tuple[str, ...]]:
    """What a prompt note says; a shell before 0.42, on another node, says nothing."""
    try:
        said = json.loads(note or '{}')
        return str(said.get('nd', '')), tuple(map(str, said.get('csr', ())))
    except (ValueError, AttributeError, TypeError):
        return '', ()


class ShellWindow(Window):
    def __init__(self, number: int, name: str = '', command: list[str] | None = None) -> None:
        super().__init__()
        self.number = number
        self.process = name or f'pad{number - 1:04d}'  # the shell you log in to is pad0000
        self.command = command  # None is the Aegis shell
        self.program: list[str] = []  # what CP was given to run here, none for a shell
        self.token = 'idaios-' + secrets.token_hex(8)  # marks its shell's notes to the DM
        self.transcript = Transcript(token=self.token)
        self.out_pad = Pad('transcript', self.transcript.lines, readonly=True)
        self.in_pad = Pad('input')
        self.out = View(self.out_pad, self)
        self.out.follow = True
        self.inp = View(self.in_pad, self)
        self.panes = [self.out, self.inp]
        self.active = self.inp
        self.session: ShellSession | None = None
        self.hold = False
        self.autohold = False
        self.alarm = 0  # it wrote something while it was partly out of sight: which alarm that was
        self.figures = None  # what DSPST or NETMAP shows here while it runs (see pictures)
        self.tree = None  # the directory on top (see treewin)
        self.links = False  # it is the window of LINKS
        self.glyph = None  # the character that EDFONT is drawing (see glyphpane)
        self.bare = False  # GRAPHICS has put away what is on top, for the transcript alone
        self.dragged = ''  # the command that a drag in it, or a link on a page, has typed
        self.for_links = False  # a page has written a command here
        self.heads_for = ''  # the directory that it starts in, until it is there
        self.autoclose = command is None  # close when the shell ends (WC -A, WC -S)
        self.crp = self.arrived = False
        self.node = ''  # the node or container that CRP has this pad on
        self.asking = False  # ASK is running here
        self.held: list[str] = []
        self.new_output = True  # since the cursor was last in the transcript
        self._since_hold = 0  # lines shown since the last hold (autohold)
        self._trimmed = 0
        self._sent_at: tuple[int, float] | None = None
        # for each line in inp.history, where it is in the transcript
        self.line_places: list[int] = []
        self.at_prompt = False  # the next line goes to a shell, not to a program
        self.prompted = False  # it has come back to the prompt since the DM last looked
        self.programs = 0  # that the shell has lent the terminal to
        # the shell's naming directory and command search rules, for completing names
        self.directories: tuple[str, tuple[str, ...]] = _directories('')
        self.last_command: int | None = None  # where the last line for a shell is
        self.output_end: int | None = None  # where its output ends, once an empty line followed it
        self.secret = False  # a password is asked for, and may be in the input pad

    def title(self) -> str:
        if self.session and self.session.where:
            # A path on the node the shell is on needs no //node; which one it is stands before it.
            where, node = self.session.where, self.node
            if node and (where + '/').startswith(node + '/'):
                where = where[len(node) :] or ('' if 'docker_' in node else '/')
                return f'{self.process}   {node}   {where}'.rstrip()
            return '   '.join(filter(None, (self.process, node, where)))
        return self.process if self.session else f'{self.process}   (ended)'

    def answers_to(self, name: str) -> bool:
        # pad0001 was pad02 in 0.9 and Process_2 before that; scripts may still say so
        return super().answers_to(name) or (
            self.process == f'pad{self.number - 1:04d}'
            and name.lower() in (f'pad{self.number:02d}', f'process_{self.number}')
        )

    def for_command(self) -> None:
        """CP CRP closes like a shell once it has got there; until then, and if
        the connection is lost, it stays to show why.  CP NETMAP and CP DSPST
        do the same once there is a picture."""
        self.crp, self.autoclose = True, False

    def name(self) -> str:
        return self.process

    def icon_label(self) -> str:
        from .pictures import Figures, NetMap

        if isinstance(self.figures, Figures):
            return 'DSPST'
        if isinstance(self.figures, NetMap):
            return 'NETMAP'
        if self.chatting():
            return 'ASK'
        if self.session and self.node:  # by its ID: //node_32d8 doesn't fit
            kind, _, id = self.node.strip('/').rpartition('_')
            return ('DOC ' if kind == 'docker' else '') + id.upper()
        if self.command:
            return os.path.basename(self.command[0]).upper()
        return 'EDFONT' if self.glyph else 'DIR' if self.tree else 'SHELL'

    def has_graphics(self) -> bool:
        """Is there something that GRAPHICS can put away?"""
        return bool(self.glyph or self.tree)

    def on_top(self):
        """What is shown above the transcript: EDFONT's character, or OPD's directory."""
        return None if self.bare else self.glyph or self.tree

    def return_shows_graphics(self) -> bool:
        """They are put away, and Return on the empty line is not an answer to a program."""
        waits = self.transcript.partial_text == 'Edfont> ' if self.glyph else self.at_prompt
        return self.bare and self.in_pad.lines == [''] and waits

    def show_graphics(self, on: bool) -> None:
        self.bare = not on
        if self.text_size[1]:
            self.layout(*self.text_size)

    def chatting(self) -> bool:
        return self.asking and self.session is not None

    def layout(self, cols: int, rows: int) -> None:
        """``rows`` is for the transcript with a one-line input pad; more
        input lines take their room from it."""
        super().layout(cols, rows)
        self.inp.rows = max(1, min(self.in_pad.count, rows // 3))
        if top := self.on_top():
            rows = top.share(rows)
        self.out.rows = max(1, rows - (self.inp.rows - 1))

    def top_places(self, area: pygame.Rect, ch: int) -> tuple[pygame.Rect, int]:
        """The transcript's rectangle under what is on top.  ``area`` is what it has without one."""
        grown = (self.inp.rows - 1) * ch
        tall = self.out.rows * ch + 7
        return pygame.Rect(area.x, area.bottom - grown - tall, area.w, tall), grown

    def free_in(self, place: str) -> bool:
        """Is this a shell in that directory, with nothing typed at its prompt?"""
        return bool(
            self.at_prompt and not self.hold and not self.half_typed() and self.works_in(place)
        )

    def half_typed(self) -> bool:
        """Is there something of yours on the line that Return hasn't sent?"""
        return self.in_pad.lines[-1] not in ('', self.dragged)

    def takes_links(self, place: str) -> bool:
        """Has a page of that directory written here before, and can it again?  While a
        command runs, the next one waits below it.  But a program that asks for something
        would take it for the answer."""
        if not self.for_links or not self.works_in(place):
            return False
        asks = not self.at_prompt and (self.programs or self.transcript.partial)
        return not (asks and self.wants_line())

    def works_in(self, place: str) -> bool:
        """Is this a shell in that directory, or on its way there?"""
        if not self.session or not self.session.alive or self.node:
            return False
        if self.heads_for == place:
            return True
        try:
            return os.readlink(f'/proc/{self.session.proc.pid}/cwd') == place
        except OSError:
            return False  # it has just ended

    def enter(self, line: str) -> None:
        """Type a command and send it, in front of anything half typed."""
        if self.session is None:
            return
        at = self.in_pad.count - 1
        self.in_pad.lines.insert(at, line)
        self.inp.go(self.inp.line + 1, self.inp.col)
        self.out.follow = True
        self.new_output = True
        self.send_waiting()

    # -------------------------------------------------------------- output
    def feed(self, text: str) -> None:
        if self.hold:
            self.held.append(text)
            return
        if self.autohold:
            parts = text.split('\n')
            room = self.out.rows - 1 - self._since_hold
            if len(parts) - 1 > room:
                self._feed('\n'.join(parts[: max(0, room)]) + ('\n' if room > 0 else ''))
                self.hold = True
                self.held.append('\n'.join(parts[max(0, room) :]))
                return
            self._since_hold += len(parts) - 1
        self._feed(text)

    def _feed(self, text: str) -> None:
        self.transcript.feed(text)
        gone = self.transcript.trimmed - self._trimmed
        if gone:
            self._trimmed += gone
            self.out_pad.shift_up(gone)
        self.inp.prompt = self.transcript.partial_text
        notes, self.transcript.notes = self.transcript.notes, []
        for kind, what in notes:
            self.take_note(kind, what)

    def take_page(self, kind: str, what: str) -> None:
        """A help page to show, or the draft of a mail to write in."""
        try:
            if kind == 'mail':
                self.transcript.dm_commands.append(f"mail -file '{write_handover(what)}'")
                return
            title, _, page = what.partition(';')
            path = write_handover(base64.b64decode(page).decode('utf-8', 'replace'))
        except (OSError, ValueError):
            return
        self.transcript.dm_commands.append(f"help -file '{path}' '{title}'")

    def take_note(self, kind: str, what: str) -> None:
        """What a shell that CRP made on another node tells this DM."""
        if kind == 'prompt':
            self.at_prompt = self.prompted = True
            if not self.waiting:
                self.heads_for = ''
            if not self.node:
                self.programs = 0  # also if the end of one got lost
            self.directories = _directories(what)
        elif kind == 'program':
            self.programs = max(0, self.programs + (1 if what else -1))
        elif kind in ('help', 'mail'):
            self.take_page(kind, what)
        elif kind == 'mailmenu':  # only for the window MAIL -MENU is in (see mailwin)
            pass
        elif kind in ('stats', 'netmap'):
            from .pictures import Figures, NetMap

            shows = Figures if kind == 'stats' else NetMap
            old = self.figures
            try:
                self.figures = shows(what) if what else None
            except (ValueError, KeyError, TypeError, AttributeError):
                self.figures = None
            if type(old) is type(self.figures) and old:
                self.figures.top = old.top
            if self.figures and self.crp and not self.arrived:
                self.autoclose = self.arrived = True
        elif self.session is None:
            pass
        elif kind == 'tree':
            self.take_tree(what)
        elif kind == 'edfont':
            self.take_glyph(what)
        elif kind == 'node':  # CRP went there, or came back
            self.take_tree('')
            self.take_glyph('')
            self.node, self.asking = what, False
            self.directories = _directories('')
        elif kind == 'ask':
            self.asking = what == 'on'
        elif kind == 'where':
            self.session.where = what
            self.at_prompt = bool(what)  # all that a shell before 0.23 says
            if what and self.crp and not self.arrived:
                self.autoclose = self.arrived = True
        elif kind == 'lost' and self.crp:
            self.autoclose = False
        elif kind == 'echo':
            self.session.remote_echo = {'on': True, 'off': False}.get(what)

    def take_tree(self, what: str) -> None:
        """OPD put a directory on top, or it has changed, or it goes ('')."""
        from .treewin import TreePane

        had = self.tree is not None
        if what:
            tree = self.tree or TreePane(self)
            try:
                tree.take(what)
            except (ValueError, KeyError, TypeError, IndexError):
                return
            self.tree = tree
        else:
            self.tree = None
        if had != (self.tree is not None):
            self.show_graphics(True)

    def take_glyph(self, what: str) -> None:
        """EDFONT says what it is drawing, or that it has ended ('')."""
        from .glyphpane import GlyphPane

        had = self.glyph is not None
        if what:
            glyph = self.glyph or GlyphPane()
            try:
                glyph.take(what)
            except (ValueError, KeyError, TypeError, IndexError, OverflowError):
                return
            self.glyph = glyph
        else:
            self.glyph = None
        if had != (self.glyph is not None):
            self.show_graphics(True)

    def set_hold(self, on: bool) -> None:
        """Hold freezes the output, and lines typed meanwhile wait in the input pad."""
        self.hold = on
        self._since_hold = 0
        if not on:
            held, self.held = ''.join(self.held), []
            if held:
                self.feed(held)

    # -------------------------------------------------------------- input
    @property
    def waiting(self) -> bool:
        """Complete lines are in the input pad, for the program to read."""
        return self.in_pad.count > 1

    def hiding(self) -> bool:
        """The input pad doesn't show what is typed in it."""
        return self.secret or bool(self.session and not self.session.echo_on())

    def forget_secret(self) -> None:
        """When a password prompt is over, by an answer, an interrupt or a time
        limit, what is left of a password must not become a command, or be seen."""
        s = self.session
        if s and not s.echo_on():
            # sudo-rs takes the terminal out of its line mode, as line editors do
            if s.takes_lines() or re.search('pass(word|phrase|code)', self.inp.prompt, re.I):
                self.secret = True
        elif self.secret:
            self.secret = False
            self.in_pad.clear()

    def wants_line(self) -> bool:
        """Is somebody asking for a line?  Our shell says when it is at its prompt, and when
        it lends the terminal to a program.  In between it is at work itself, maybe with
        programs that nobody types to, such as the ssh that looks for another node.  Only
        a program has to be watched, or a shell on another node, behind ssh."""
        prompted = bool(self.transcript.partial)
        if self.at_prompt and prompted:
            return True
        if self.session.is_shell and not self.programs and not self.node:
            return self.session.shell_reads(prompted)
        # in a pipe, one of the shell's own commands may read beside a program
        return self.session.program_reads() or (
            self.session.is_shell and self.session.shell_reads(False)
        )

    def send_waiting(self) -> bool:
        """Give the program its next line, if it is asking for one."""
        if self.hold or not self.waiting or not self.session or not self.session.alive:
            return False
        if self._sent_at is not None:
            # wait for the last line to be echoed before looking for a new prompt
            total, when = self._sent_at
            if self.transcript.total == total and time.monotonic() - when < 0.5:
                return False
        if not self.wants_line():
            return False
        line = self.in_pad.lines[0]
        place = self.transcript.total  # the line it will be on, after the prompt
        if line.strip() and not self.hiding():
            if self.inp.history[-1:] == [line]:
                self.line_places[-1] = place
            else:
                self.inp.history.append(line)
                self.line_places.append(place)
        self.inp.hist_pos = len(self.inp.history)
        # Linux shells, in a container or from /bin/sh, only show their prompt
        if self.at_prompt or re.search(r'[$#%] $', self.transcript.partial_text):
            if line.strip():
                self.last_command, self.output_end = place, None
            elif self.output_end is None:
                self.output_end = place  # only Return: not a command
        self.at_prompt = False
        self.in_pad.drop_first_line()
        self._sent_at = (self.transcript.total, time.monotonic())
        self._since_hold = 0
        self.session.send_line(line)
        return True

    def last_output(self) -> list[str] | None:
        """What the last command has written so far; None before the first one."""
        if self.last_command is None:
            return None
        gone = self.transcript.trimmed
        end = None if self.output_end is None else max(0, self.output_end - gone)
        return self.transcript.lines[max(0, self.last_command + 1 - gone) : end]

    def show_line(self, n: int) -> bool:
        """Scroll the transcript to line ``n`` of ``inp.history``, with as much
        of what came after it as there is room for."""
        gone, out = self.transcript.trimmed, self.out
        line = self.line_places[n] - gone
        if not 0 <= line < out.pad.count:
            return False
        end = self.line_places[n + 1] - gone if n + 1 < len(self.line_places) else out.pad.count
        top = out.first_line()
        if line < top or min(end, line + out.rows) > top + out.rows:
            above = max(0, min(out.rows // 3, out.rows - (end - line)))
            out.top = min(max(0, line - above), out.last_top)
            out.follow = out.top >= out.last_top
        out.go(line, len(out.pad.line(line)) - len(self.inp.history[n]))
        self.new_output = False  # TOW goes to it
        return True

    def close(self) -> None:
        super().close()
        if self.session:
            self.session.close()
            self.session = None
