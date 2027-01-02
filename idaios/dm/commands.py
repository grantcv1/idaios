"""The Display Manager's commands.

:class:`Commands` is mixed into the DisplayManager.  Every key, every line on
the DM line and every XDMC from a shell comes through :meth:`execute`, which
runs a sequence of commands and stops at the first one that fails.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import os
import re
import shutil
import signal
import sys
from collections.abc import Callable

import pygame

from .. import borrow, screens, wsl
from ..aegis import archives, names, regex
from ..aegis.complete import SHELL, spell
from ..aegis.filetypes import FORMATS, TEXT
from ..aegis.shell import OPD_PROMPTS, PROMPTS
from ..mail import MailError, post
from ..net import mount
from . import clipboard, editpad, script, settings
from .document import kind_of
from .editpad import Mark, Pad, PadError
from .formatted import FormattedWindow, format_of, index_in
from .mailwin import MailWindow
from .picturewin import PictureWindow
from .script import Command, Point, ScriptError
from .session import ShellSession
from .typed import TypeWindow
from .web import is_address
from .window import OWN_ENV, DMError, EditWindow, ShellWindow, View


def _card_settings(words: list[str]) -> dict[str, str]:
    """What KEYCARD's options ask for, as settings."""
    wrong = DMError('say KEYCARD, or KEYCARD with -HOLD, -ON, -OFF, -WAIT, -PAD, -NPAD or -S')
    out: dict[str, str] = {}
    left = [w.upper() for w in words]
    while left:
        opt = left.pop(0)
        vals = []
        while left and not left[0].startswith('-'):
            vals.append(left.pop(0))
        if opt == '-HOLD' and vals and set(vals) <= {'CTRL', 'SHIFT', 'ALT'}:
            out['keycard'] = ' '.join(vals).lower()
        elif opt == '-WAIT' and len(vals) <= 1:
            out['keycardwait'] = _seconds(vals[0]) if vals else '0'
        elif opt == '-PAD' and vals in ([], ['K0']):
            out['keycardpad'] = 'k0' if vals else 'on'
        elif opt == '-NPAD' and not vals:
            out['keycardpad'] = 'none'
        elif opt in ('-ON', '-OFF') and not vals:
            out['keycard'] = 'ctrl shift' if opt == '-ON' else 'none'
        elif opt != '-S' or vals:
            raise wrong
    return out


def _seconds(word: str) -> str:
    try:
        n = float(word)
    except ValueError:
        n = 0.0
    if not 0.1 <= n <= 10:
        raise DMError('-WAIT takes seconds, from .1 to 10')
    return f'{n:g}'


def _on_or_off(cmd: Command, now: bool) -> bool:
    """What MONO, INV, BGC and PAPER take.  Alone they change from one to the other."""
    if cmd.args or cmd.options not in ([], ['-ON'], ['-OFF']):
        raise DMError(f'say {cmd.name}, {cmd.name} -ON or {cmd.name} -OFF')
    return cmd.options == ['-ON'] if cmd.options else not now


def _card_says(card) -> str:
    keys = ' or '.join(k.capitalize() for k in card.holds)
    wait = f' for {card.wait:g} s' if card.wait else ''
    pad = {'on': ', with the keypad', 'k0': ', with the K0 Max keypad'}.get(card.pad, '')
    how = f'when you hold {keys}{wait}' if keys else 'only by the KEYCARD command'
    return f'Key card {how}{pad}.'


#: Windows that show what is in a file in another way than as its text.
SHOWN = (PictureWindow, FormattedWindow)


class Ask(Exception):
    """A command needs an answer on the DM line before it can go on."""

    def __init__(
        self, prompt: str, then: Callable[[str], None], label: str = '', said: str = ''
    ) -> None:
        self.prompt, self.then, self.label = prompt, then, label
        self.said = said  # an answer to begin with, which can be changed


def confirmed(prompt: str, yes: Callable[[], None], no: str, label: str = 'confirm') -> Ask:
    def then(answer: str) -> None:
        if not answer.strip().lower().startswith('y'):
            raise DMError(no)
        yes()

    return Ask(prompt, then, label)


#: What LD writes above the names in a directory, and below them.
_LISTED = re.compile(r'Directory "(.+)":')
_LISTED_END = re.compile(r'\d+ entr(?:y|ies)\b.*\.')
LONGEST_LISTING = 5000  # lines to look back through for its heading


def name_in_line(line: str, col: int, names_: list[str]) -> str:
    """The longest of these names that the line has at this column."""
    best = ''
    for name in names_:
        at = line.find(name, max(0, col - len(name) + 1)) if len(name) > len(best) else -1
        if not 0 <= at <= col:
            continue
        before, after = line[:at][-1:], line[at + len(name) :][:1]
        if not (_NAME_CHARS.match(before) or _NAME_CHARS.match(after)):
            best = name  # not a part of a longer one
    return best


# Characters that can be part of a pathname under the cursor.
_NAME_CHARS = re.compile(r'[\w/.~+\-=,@%\\]')


#: Installed by install.sh on a machine that has a desktop.
DESKTOP_SWITCH = '/usr/local/bin/idaios-switch'


#: The Aegis shell as a program to run.
AEGIS = [sys.executable, '-m', 'idaios.aegis.main']

#: The shell's own commands that make sense in a window of their own (CP CRP -ON node).
IN_A_WINDOW = {'CRP', 'DSPST', 'NETMAP'}

#: The mail window's program (MAIL -MENU).
MENU = [*AEGIS, '-c', 'mail -menu -here']

#: Commands whose (x,y) point is a place on the screen, not in a pad.
SCREEN_POINT = {'BROWSE', 'CALC', 'CLOCK', 'CP', 'CE', 'CV', 'CC', 'LINKS', 'WDF', 'WG', 'WM', 'XI'}


#: What CP may be given for the Aegis shell.
SHELLS = ('/com/sh', 'sh', 'aegis')


def split_cp(words: list[str]) -> tuple[str, str, list[str]]:
    """What CP was given: the folder to start in, the window's name, and the
    program with its arguments, none for the Aegis shell."""
    folder = name = ''
    program: list[str] = []
    i = 0
    while i < len(words):
        option = words[i].upper() if i + 1 < len(words) else ''
        if option == '-N':
            name = words[i + 1]
            i += 1
        elif option == '-WD' and not program:  # after its name it is the program's own
            folder = words[i + 1]
            i += 1
        else:
            program.append(words[i])
        i += 1
    if len(program) == 1 and program[0].lower() in SHELLS:
        program = []
    return folder, name, program


def split_wdf(name: str) -> tuple[str, str] | None:
    """WDF3 is WDF 3; the manuals write it both ways."""
    return ('WDF', name[3]) if re.fullmatch('WDF[1-5]', name) else None


class Commands:
    # Provided by DisplayManager: windows, cur, last, focus, dm_view, marks, echo, ...

    #: Why the last pathname with ~ is in the home on this node, not in the usual one.
    instead = ''

    # -------------------------------------------------------------- running
    def execute(self, text: str, prompts: bool = False) -> bool:
        """Run a sequence of commands.  ``prompts``: an & asks for input
        (key definitions and scripts, not lines typed on the DM line)."""
        depth = len(self.marks)
        i = 0
        self.group += 1
        try:
            while True:
                cmd, i = script.next_command(text, i, prompts)
                if cmd is None:
                    return True
                rest = functools.partial(self.execute, text[i:], prompts)
                if not self.attempt(functools.partial(self.ask_or_do, cmd), rest):
                    return True
        except (DMError, ScriptError, PadError, regex.AegisRegexError, OSError) as exc:
            self.complain(exc)
            del self.marks[depth:]
            if not self.marks:
                self.echo = None
            return False

    def complain(self, exc: Exception) -> None:
        if isinstance(exc, OSError) and not isinstance(exc, names.NameError_):
            msg = f'{exc.strerror or exc}' + (
                f': "{names.to_aegis(exc.filename)}"' if exc.filename else ''
            )
        else:
            msg = str(exc)
        self.dm_output = msg if msg.endswith('.') else f'?(dm) {msg}'

    def ask_or_do(self, cmd: Command) -> None:
        """Do a command, once every & in it has its answer."""
        if cmd.asks:
            raise Ask(cmd.asks[0][0], lambda answer: self._answered(cmd, answer))
        self.do(cmd)

    def _answered(self, cmd: Command, answer: str) -> None:
        """Put the answer where the & stood.  It is one argument, so that a name
        may have blanks in it; a program (CP) gets it word by word."""
        answer = answer.strip()
        if not answer:
            raise DMError('Nothing done.')
        (_, arg, word), *rest = cmd.asks
        words = answer.split()
        # in a copy, since this is done again if the command has to wait for a node
        cmd = dataclasses.replace(
            cmd,
            args=[*cmd.args[:arg], answer, *cmd.args[arg:]],
            words=[*cmd.words[:word], *words, *cmd.words[word:]],
            asks=[(prompt, a + 1, w + len(words)) for prompt, a, w in rest],
        )
        self.ask_or_do(cmd)

    def do(self, cmd: Command) -> None:
        if self.band and self.band_command(cmd):
            return
        wdf = split_wdf(cmd.name)
        if wdf:
            cmd.name, number = wdf
            cmd.args.insert(0, number)
        if cmd.point is not None and cmd.point.kind == 'screen' and self.at_screen_point(cmd):
            return
        if self.picture_command(cmd) or self.formatted_command(cmd) or self.calc_command(cmd):
            return
        if cmd.name == '':
            if (
                isinstance(self.v.win, MailWindow)
                and not self.v.win.bare
                and self.v is self.v.win.inp
                and cmd.point.kind in ('fwd', 'back')
            ):
                self.go_view(self.v.win.text)  # from the prompt, a search is in the message
            self.v.go(*self.locate(cmd.point))
            self.v.show_cursor(context=cmd.point.kind in ('fwd', 'back'))
            return
        fn = getattr(self, 'cmd_' + (cmd.name.lower() if cmd.name != '=' else 'position'), None)
        if fn is None:
            from .cpo import not_here  # which needs this module

            raise DMError(not_here(cmd.name))
        back = None
        if cmd.point is not None:
            v = self.v
            place = self.locate(cmd.point)
            if cmd.name in ('DR', 'XC', 'XI', 'S', 'SO', 'CASE', 'BL'):
                back = (v, Mark(v.pad, v.line, v.col))
                v.pad.followers.append(back[1])
            v.go(*place)
        try:
            fn(cmd)
        finally:
            if back:
                v, m = back
                v.pad.followers.remove(m)
                v.go(m.line, m.col)

    def at_screen_point(self, cmd: Command) -> bool:
        """(x,y) on its own, for DR and for the window commands is a place on
        the whole screen.  True if that was all there was to do."""
        p = cmd.point
        x0, y0 = self.cursor_xy() or (0, 0)
        xy = (x0 if p.a is None else p.a, y0 if p.b is None else p.b)
        if cmd.name in SCREEN_POINT:
            cmd.xy, cmd.point = xy, None
            return False
        hit = self.view_at(*xy)
        if cmd.name == 'DR':
            if hit is None or self.focus != 'pad' or hit[0] is not self.cur.active:
                self.screen_mark(xy)
            else:
                view, line, col = hit
                m = Mark(view.pad, line, col, xy)
                view.pad.followers.append(m)
                self.marks.append(m)
            return True
        if cmd.name == '':
            win = self.window_at(*xy)
            if win is not None and win.icon:
                self.show(win)
            elif hit is None or hit[0] is self.dm_view:
                raise DMError('there is no window at that point')
            else:
                self.go_view(hit[0])
                hit[0].go(*hit[1:])
            return True
        return False

    # -------------------------------------------------------------- where
    @property
    def v(self) -> View:
        """The view the cursor is in."""
        if self.focus == 'dm':
            return self.dm_view
        if self.cur is None:
            raise DMError('There is no window.  SHELL, READ or EDIT opens one.')
        if self.focus == 'desk':
            raise DMError('The cursor is on the desktop.  Esc goes back to a window.')
        if self.cur.icon:
            raise DMError('The cursor is on an icon.  Return opens it.')
        return self.cur.active

    @property
    def scroller(self) -> View:
        """The view that scroll commands move: from an input line, the transcript."""
        if self.cur is None:
            raise DMError('There is no window.')
        if self.cur.icon:
            raise DMError('The cursor is on an icon.  Return opens it.')
        return self.cur.main

    def locate(self, p: Point) -> tuple[int, int]:
        v = self.v
        if p.kind == 'line':
            if p.a < 1:
                raise DMError('line numbers start at 1')
            return p.a - 1, 0
        if p.kind == 'last':
            return v.pad.count - 1, 0
        if p.kind == 'rel':
            return v.line + p.a, v.col
        if p.kind == 'pos':
            return (v.line if p.a is None else p.a - 1), (0 if p.b is None else p.b - 1)
        if p.kind == 'screen':
            x, y = self.cursor_pixel(v)
            x, y = (x if p.a is None else p.a), (y if p.b is None else p.b)
            hit = self.view_at(x, y)
            if hit is None or hit[0] is not v:
                raise DMError('that point is outside this pad')
            return hit[1], hit[2]
        return self.find(p.pattern, p.kind == 'fwd')

    def find(self, pattern: str, forward: bool) -> tuple[int, int]:
        v = self.v
        if pattern:
            self.last_search = pattern
        elif self.last_search is None:
            raise DMError('nothing to search for yet')
        source = self.last_search
        pat = regex.compile(source, ignore_case=not self.search_case)
        pad = v.pad
        if '@n' in source:
            hit = self._find_across(pat, pad, v, forward)
        elif forward:
            hit = None
            for i in range(v.line, pad.count):
                s = pad.line(i)
                start = v.col + 1 if i == v.line else 0
                if start > len(s):
                    continue
                m = pat.search(s, start)
                if m:
                    hit = (i, m.start())
                    break
        else:
            hit = None
            for i in range(min(v.line, pad.count - 1), -1, -1):
                limit = v.col if i == v.line else None
                for m in pat.finditer(pad.line(i)):
                    if limit is not None and m.start() >= limit:
                        break
                    hit = (i, m.start())
                if hit:
                    break
        if hit is None:
            raise DMError(f'No match for {source}.')
        return hit

    @staticmethod
    def _find_across(pat, pad: Pad, v: View, forward: bool) -> tuple[int, int] | None:
        """A pattern with a newline in it: search the pad as one text."""
        text = '\n'.join(pad.lines)
        line, col = pad.clip(v.line, v.col)
        here = sum(len(s) + 1 for s in pad.lines[:line]) + col
        found = None
        if forward:
            m = pat.search(text, here + 1) if here < len(text) else None
            found = m.start() if m else None
        else:
            for m in pat.finditer(text):
                if m.start() >= here:
                    break
                found = m.start()
        if found is None:
            return None
        line = text.count('\n', 0, found)
        return line, found - (text.rfind('\n', 0, found) + 1)

    def region(self, use_mark: bool = True) -> tuple[int, int, int, int]:
        """The marked range, or from the cursor through the end of the line.
        The character under the cursor at the far end is not part of it."""
        v = self.v
        pad = v.pad
        if use_mark and self.marks:
            m = self.marks[-1]
            if m.pad is not pad:
                raise DMError('the mark is in another pad.  Ctrl+X cancels it')
            a, b = sorted([pad.clip(m.line, m.col), pad.clip(v.line, v.col)])
            return (*a, *b)
        line, col = pad.clip(v.line, v.col)
        if line + 1 < pad.count:
            return line, col, line + 1, 0
        return line, col, line, len(pad.line(line))

    def rectangle(self) -> tuple[int, int, int, int]:
        """(first line, left column, last line, right column) of a -R region."""
        v = self.v
        if not self.marks:
            raise DMError('-R needs a marked region')
        m = self.marks[-1]
        if m.pad is not v.pad:
            raise DMError('the mark is in another pad.  Ctrl+X cancels it')
        l1, l2 = sorted((m.line, v.line))
        c1, c2 = sorted((m.col, v.col))
        return l1, c1, l2, c2

    def used_mark(self) -> None:
        if self.marks:
            self.pop_mark()
        self.echo = None

    def push_mark(self, v: View) -> Mark:
        m = Mark(v.pad, v.line, v.col, None if v is self.dm_view else self.cursor_pixel(v))
        v.pad.followers.append(m)
        self.marks.append(m)
        return m

    def pop_mark(self) -> Mark:
        m = self.marks.pop()
        m.pad.followers.remove(m)
        self.old_mark = m
        if self.echo is m:
            self.echo = None
        return m

    # -------------------------------------------------------------- changing
    def writable(self) -> View:
        v = self.v
        if v.pad.kind == 'transcript':
            raise DMError("A transcript can't be changed.  Esc goes back to the input line.")
        if v.pad.kind == 'message':
            raise DMError(
                "Mail that has come can't be changed.  Esc goes back to the Mail> prompt."
            )
        if isinstance(v.win, FormattedWindow):
            raise DMError(v.win.fixed)
        if v.pad.readonly:
            raise DMError('Read-only pad.  Ctrl+M (RO) lets you change it.')
        return v

    def change(self, l1: int, c1: int, l2: int, c2: int, new: str) -> tuple[int, int]:
        v = self.writable()
        if v is self.dm_view:
            new = new.rstrip('\n').replace('\n', ' ')  # the DM line is one line
        return v.pad.replace(l1, c1, l2, c2, new, self.group, (v.line, v.col))

    def insert_text(self, text: str) -> None:
        """Characters from the keyboard, or ES."""
        v = self.writable()
        if '\n' in text:
            self.paste_text(text)
            return
        v.go(*v.pad.type(v.line, v.col, text, self.group))
        self.typed(v)

    def paste_text(self, text: str) -> None:
        v = self.writable()
        gap = ' ' * max(0, v.col - len(v.pad.line(v.line)))
        line, col = v.pad.clip(v.line, v.col)
        v.go(*self.change(line, col, line, col, gap + text))
        self.typed(v)

    def typed(self, v: View) -> None:
        """After typing in a shell's input pad, show the end of its transcript."""
        if isinstance(v.win, ShellWindow) and v.hist_pos >= len(v.history):
            v.win.out.follow = True  # a line from RECALL keeps its output in view
        v.show_cursor()

    def cmd_es(self, cmd: Command) -> None:
        self.insert_text(' '.join(cmd.args))

    def cmd_er(self, cmd: Command) -> None:
        try:
            code = int(cmd.args[0], 16)
        except (IndexError, ValueError):
            raise DMError('ER needs a character code in hex, such as ER 09') from None
        if not 0 <= code <= 255:
            raise DMError('ER takes one byte, 00 to FF')
        v = self.v
        if isinstance(v.win, ShellWindow):
            if v.win.session:
                v.win.session.send_raw(bytes([code]))
        elif code:
            self.insert_text(chr(code))

    def cmd_en(self, cmd: Command) -> None:
        if self.focus == 'pad' and self.cur is not None and self.cur.icon:
            self.open_window(self.cur)
            return
        v = self.v
        if v is self.dm_view:
            line = v.pad.line(0)
            self.clear_dm_line()
            self.dm_line_entered(line)
            return
        if isinstance(v.win, ShellWindow) and v is v.win.inp:
            win = v.win
            if win.session is None and self.standing_in:
                return
            if win.session is None:
                raise DMError('No shell here.  SHELL (Shift+F1) starts a new one.')
            self.forget_drag()
            if win.return_shows_graphics():  # as it goes back to a program with BORROW
                win.show_graphics(True)
                self.dm_output = ''
                return
            if self.names_filled_in(win):
                return
            if not win.hold:
                v.line, v.col = v.pad.count - 1, len(v.pad.line(v.pad.count - 1))
            line, col = v.pad.clip(v.line, v.col)
            v.go(*self.change(line, col, line, col, '\n'))
            win.out.follow = True
            win.out.left = v.left = 0
            win.new_output = True
            if isinstance(win, MailWindow):
                win.complete()
            win.dragged = ''
            win.send_waiting()
            self.dm_output = 'Held: lines wait here until you press HOLD again.' if win.hold else ''
            return
        self.writable()
        line, col = v.pad.clip(v.line, v.col)
        if v.pad.insert or v.line == v.pad.count - 1:
            if not v.pad.insert:
                col = len(v.pad.line(line))
            v.go(*self.change(line, col, line, col, '\n'))
        else:
            v.go(v.line + 1, 0)
        v.left = 0

    def cmd_ed(self, cmd: Command) -> None:
        v = self.writable()
        line, col = v.line, v.col
        s = v.pad.line(line)
        if col < len(s):
            self.change(line, col, line, col + 1, '')
        elif line + 1 < v.pad.count:  # at the end of a line: join the next one on
            self.change(line, len(s), line + 1, 0, ' ' * (col - len(s)))
        v.go(line, col)

    def cmd_ee(self, cmd: Command) -> None:
        v = self.writable()
        line, col = v.line, v.col
        s = v.pad.line(line)
        if col > len(s):
            v.go(line, col - 1)
        elif col > 0:
            blank = '' if v.pad.insert or col == len(s) else ' '
            self.change(line, col - 1, line, col, blank)
            v.go(line, col - 1)
        elif line > 0:
            v.go(*self.change(line - 1, len(v.pad.line(line - 1)), line, 0, ''))

    def cmd_undo(self, cmd: Command) -> None:
        v = self.writable()
        where = v.pad.undo()
        if where is None:
            raise DMError('Nothing to undo.')
        v.go(*where)

    def cmd_redo(self, cmd: Command) -> None:
        v = self.writable()
        where = v.pad.redo()
        if where is None:
            raise DMError('Nothing to redo.')
        v.go(*where)

    def cmd_case(self, cmd: Command) -> None:
        l1, c1, l2, c2 = self.region()
        self.writable()
        text = self.v.pad.text(l1, c1, l2, c2)
        new = (
            text.upper()
            if '-U' in cmd.options
            else text.lower()
            if '-L' in cmd.options
            else text.swapcase()
        )
        self.change(l1, c1, l2, c2, new)
        self.used_mark()

    # -------------------------------------------------------------- marks
    def cmd_dr(self, cmd: Command) -> None:
        self.push_mark(self.v)

    def cmd_echo(self, cmd: Command) -> None:
        if self.marks:
            self.echo = self.marks[-1]
            self.echo_rect = '-R' in cmd.options

    def cmd_cms(self, cmd: Command) -> None:
        while self.marks:
            self.pop_mark()

    def cmd_abrt(self, cmd: Command) -> None:
        if self.marks:
            self.pop_mark()
            self.dm_output = 'Mark cancelled.'
        self.echo = None
        self.desk = None
        if self.focus == 'desk':
            self.focus = 'pad' if self.cur else 'dm'

    cmd_sq = cmd_abrt

    def cmd_rm(self, cmd: Command) -> None:
        if self.old_mark is None:
            raise DMError('no mark to put back')
        m = self.old_mark
        self.old_mark = None
        if m not in m.pad.followers:
            m.pad.followers.append(m)
        self.marks.append(m)

    def cmd_gm(self, cmd: Command) -> None:
        if not self.marks:
            raise DMError('nothing is marked')
        here = self.v
        m = self.pop_mark()
        if m.pad is not here.pad:
            view = next((v for w in self.windows for v in w.panes if v.pad is m.pad), None)
            if view is None:
                raise DMError('the marked pad is closed')
        else:
            view = here
        place = (m.line, m.col)
        self.push_mark(here)
        self.go_view(view)
        view.go(*place)
        view.show_cursor(context=True)

    # -------------------------------------------------------------- cut and paste
    def _store(self, cmd: Command, text: str) -> None:
        if isinstance(self.v.win, ShellWindow) and self.v is self.v.win.inp and self.v.win.secret:
            return  # LINE DEL and CUT delete a password, but don't keep it
        if '-F' in cmd.options:
            if not cmd.args:
                raise DMError('-F needs a pathname')
            path = self.path(cmd.args[0])
            editpad.write_text(path, text if text.endswith('\n') or not text else text + '\n')
            if self.instead:
                self.dm_output = f'Written to {self.stand_in(path)}'
        elif cmd.args:
            self.buffers[cmd.args[0].lower()] = text
        else:
            self.buffers[''] = text
            self.from_outside = False
            if text and '-HERE' not in cmd.options:
                self.clipboard.put(text)
            else:
                self.clipboard.pass_over()

    def _last_copied(self) -> str:
        """The paste buffer without a name, or what another program has copied since."""
        try:
            text = self.clipboard.newer()
        except clipboard.TooLong:
            raise DMError(
                f'What was copied is over {clipboard.LIMIT >> 20} MB.  Save it as a file instead.'
            ) from None
        if text is not None:
            self.buffers[''] = text
            self.from_outside = True
        if '' not in self.buffers:
            raise DMError('the paste buffer is empty')
        return self.buffers['']

    def offer_picture(self, png: bytes) -> None:
        """Let other programs paste this.  A pad can't, so PASTE goes on giving the last text,
        also if that is another program's and the picture now takes its place there."""
        try:
            self._last_copied()
        except DMError:
            pass  # there is no text

        def trouble(why: str) -> None:
            self.picture_news.put(f'Other programs cannot paste the picture: {why}')
            self._wake()

        self.clipboard.put_picture(png, trouble)

    def _not_yet(self, text: str) -> str:
        """Text from another program, on its way to a shell.  A web page can put more
        in what it has you copy than it shows, so nothing of it runs before you
        have seen it here."""
        if text.count('\n') == text.endswith('\n'):
            return text.rstrip('\n')
        win = self.v.win
        if not win.hold:
            win.set_hold(True)
        self.dm_output = 'On hold.  HOLD runs the lines.'
        return text

    def _copy(self, cmd: Command, cut: bool) -> None:
        v = self.v
        pad = v.pad
        if cut:
            self.writable()
        if '-R' in cmd.options:
            l1, c1, l2, c2 = self.rectangle()
            rows = [pad.line(i)[c1:c2].ljust(c2 - c1) for i in range(l1, l2 + 1)]
            self._store(cmd, '\n'.join(rows))
            if cut:
                old = [pad.line(i) for i in range(l1, l2 + 1)]
                self.change(l1, 0, l2, len(old[-1]), '\n'.join(s[:c1] + s[c2:] for s in old))
                v.go(l1, c1)
        else:
            chosen = '' if cut else self.tree_names()
            if chosen:
                self._store(cmd, chosen)
                return
            l1, c1, l2, c2 = self.region()
            text = pad.text(l1, c1, l2, c2)
            self._store(cmd, text)
            if cut:
                self.change(l1, c1, l2, c2, '')
                v.go(l1, c1)
        self.used_mark()

    def cmd_xc(self, cmd: Command) -> None:
        self._copy(cmd, cut=False)

    def cmd_xd(self, cmd: Command) -> None:
        self._copy(cmd, cut=True)

    def _to_paste(self, cmd: Command) -> str:
        """The file or the paste buffer that XP names."""
        if '-F' in cmd.options:
            if not cmd.args:
                raise DMError('-F needs a pathname')
            return editpad.read_text(self.file(cmd.args[0]))
        name = cmd.args[0].lower() if cmd.args else ''
        if name and name not in self.buffers:
            raise DMError(f'paste buffer "{name}" is empty')
        return self.buffers[name] if name else self._last_copied()

    def cmd_xp(self, cmd: Command) -> None:
        v = self.writable()
        text = self._to_paste(cmd)
        own = cmd.args or '-F' in cmd.options
        if not own and self.from_outside and isinstance(v.win, ShellWindow):
            text = self._not_yet(text)
        if '-R' in cmd.options and v is not self.dm_view:
            rows = text.split('\n')
            pad, col = v.pad, v.col
            last = min(v.line + len(rows), pad.count) - 1
            old = pad.lines[v.line : last + 1] + [''] * (v.line + len(rows) - 1 - last)
            new = [s[:col].ljust(col) + r + s[col:] for s, r in zip(old, rows)]
            line = v.line
            self.change(
                line,
                0,
                last,
                len(pad.line(last)),
                '\n'.join(s.rstrip() if not o.strip() else s for s, o in zip(new, old)),
            )
            v.go(line, col)
        else:
            self.paste_text(text)

    # -------------------------------------------------------------- search and substitute
    def cmd_sc(self, cmd: Command) -> None:
        self.search_case = self.switch(cmd, self.search_case)
        self.dm_output = (
            'Searches match upper and lower case exactly.'
            if self.search_case
            else 'Searches ignore case.'
        )

    def cmd_s(self, cmd: Command, once: bool = False) -> None:
        """Substitutions always respect case; the cursor does not move."""
        if cmd.new is None:
            if self.last_sub is None:
                raise DMError('no substitution to repeat')
            old, new = self.last_sub
        else:
            new = cmd.new
            old = cmd.old if cmd.old is not None else (self.last_sub or (None,))[0]
            if old == '':
                old = self.last_search
            if old is None:
                raise DMError('no pattern to substitute for yet')
        pat = regex.compile(old)
        self.last_sub = (old, new)
        l1, c1, l2, c2 = self.region(use_mark=cmd.new is not None)
        self.writable()
        pad = self.v.pad
        regex.check_replacement(new, pat)
        lines = pad.lines[l1 : l2 + 1]
        across = '@n' in old
        if across:
            pieces = [('\n'.join(lines), c1, sum(len(s) + 1 for s in lines[:-1]) + c2)]
        else:
            pieces = [
                (s, c1 if i == 0 else 0, c2 if i == len(lines) - 1 else len(s))
                for i, s in enumerate(lines)
            ]
        anchored = old.endswith('$') and not re.search(r'(?<!@)(?:@@)*@\$$', old)
        out, count = [], 0
        for k, (s, a, b) in enumerate(pieces):
            if l2 > l1 and not across and k == len(pieces) - 1 and b == 0:
                out.append(s)  # the range stops before this line
                continue
            done, pos = [], 0
            for m in pat.regex.finditer(s, a, b):
                if anchored and m.end() == b < len(s) and s[b] != '\n':
                    continue  # the end of the range is not the end of the line
                done += [s[pos : m.start()], regex.expand_replacement(new, m)]
                pos = m.end()
                count += 1
                if once and not across:
                    break
            out.append(''.join(done) + s[pos:])
        if not count:
            self.used_mark()
            raise DMError(f'No match for {old}.')
        v = self.v
        here = (v.line, v.col)
        self.change(l1, 0, l2, len(lines[-1]), '\n'.join(out))
        v.go(*here)
        self.used_mark()
        self.dm_output = f'{count} substitution{"s" if count != 1 else ""}.'

    def cmd_so(self, cmd: Command) -> None:
        self.cmd_s(cmd, once=True)

    def cmd_bl(self, cmd: Command) -> None:
        """BL [-I|-C] [left] [right]: check or complete a pair of delimiters."""
        a = cmd.args
        left = a[0] if a else '('
        right = a[1] if len(a) > 1 else {'(': ')', '[': ']', '{': '}', '<': '>'}.get(left, left)
        v = self.v
        pad = v.pad
        if '-C' in cmd.options:
            text = pad.text(*self.region())
            depth = extra = 0
            for ch in text:
                if ch == left:
                    depth += 1
                elif ch == right:
                    depth, extra = (depth - 1, extra) if depth else (depth, extra + 1)
            self.used_mark()
            self.dm_output = (
                'Balanced.'
                if not depth and not extra
                else f'Not balanced: {depth} "{left}" and {extra} "{right}" without a partner.'
            )
            return
        line, col = pad.clip(v.line, v.col)
        under = pad.line(line)[col : col + 1]
        if under in (left, right) and under:
            hit = self._partner(pad, line, col, left, right, under == left)
            if hit:
                self.dm_output = f'Balances line {hit[0] + 1}, column {hit[1] + 1}.'
                self.flash = (pad, *hit)
                v.go(line, col + 1)
                return
            if under == left:
                self.insert_text(right)
            raise DMError(f'"{under}" has no partner')
        hit = self._partner(pad, line, col, left, right, False)
        if hit is None:
            raise DMError(f'no open "{left}" before here')
        self.insert_text(right)
        self.dm_output = f'Closes line {hit[0] + 1}, column {hit[1] + 1}.'
        self.flash = (pad, *hit)

    @staticmethod
    def _partner(
        pad: Pad, line: int, col: int, left: str, right: str, forward: bool
    ) -> tuple[int, int] | None:
        depth = 1
        step = 1 if forward else -1
        deeper, shallower = (left, right) if forward else (right, left)
        i, c = line, col + step
        while 0 <= i < pad.count:
            s = pad.line(i)
            while 0 <= c < len(s):
                if s[c] == shallower:
                    depth -= 1
                    if not depth:
                        return i, c
                elif s[c] == deeper:
                    depth += 1
                c += step
            i += step
            c = 0 if forward else len(pad.line(i)) - 1
        return None

    # -------------------------------------------------------------- moving the cursor
    def cmd_au(self, cmd: Command) -> None:
        v = self.v
        if v is self.dm_view:
            self.leave_dm_line()
        elif v.line == 0 and isinstance(v.win, ShellWindow) and v is v.win.inp:
            out = v.win.out  # off the top of the input pad, into the transcript
            if out.pad.lines:
                top = out.first_line()
                x = v.cursor_x()
                self.go_view(out)
                out.go(min(top + out.rows, out.pad.count) - 1, x)
        else:
            v.go(v.line - 1, v.col)

    def cmd_ad(self, cmd: Command) -> None:
        v = self.v
        if v is self.dm_view:
            return
        if v.line >= v.pad.count - 1 and isinstance(v.win, ShellWindow) and v is v.win.out:
            self.go_view(v.win.inp)
        else:
            v.go(v.line + 1, v.col)

    def cmd_al(self, cmd: Command) -> None:
        self.v.go(self.v.line, self.v.col - 1)

    def cmd_ar(self, cmd: Command) -> None:
        v = self.v
        if v.pad.kind == 'input' and v.col >= len(v.pad.line(v.line)):
            return
        v.go(v.line, v.col + 1)

    def cmd_tl(self, cmd: Command) -> None:
        self.v.col = 0

    def cmd_tr(self, cmd: Command) -> None:
        self.v.col = len(self.v.pad.line(self.v.line))

    def cmd_tt(self, cmd: Command) -> None:
        self.v.go(self.v.first_line(), self.v.col)

    def cmd_tb(self, cmd: Command) -> None:
        self.v.go(self.v.first_line() + self.v.rows - 1, self.v.col)

    def _tab(self, col: int, step: int) -> int:
        """The next tab stop from ``col``, going right (1) or left (-1)."""
        last, every = self.tabs[-1], self.tab_repeat
        while True:
            col += step
            if (
                col <= 0
                or col in self.tabs
                or (col > last and (not every or (col - last) % every == 0))
            ):
                return max(0, col)

    def cmd_th(self, cmd: Command) -> None:
        v = self.v
        v.go(v.line, self._tab(v.col, 1))
        if v.pad.kind == 'input' and v.col > len(v.pad.line(v.line)) and not v.pad.readonly:
            self.insert_text('')  # the line has to reach the cursor to be sent

    def cmd_thl(self, cmd: Command) -> None:
        self.v.go(self.v.line, self._tab(self.v.col, -1))

    def cmd_ts(self, cmd: Command) -> None:
        try:
            stops = [int(a) - 1 for a in cmd.args]
        except ValueError:
            raise DMError('tab stops are column numbers') from None
        if any(b <= a for a, b in zip([-1, *stops], stops)):
            raise DMError('tab stops start at 1 and go up')
        if not stops:
            self.tabs, self.tab_repeat = [0], 1
        else:
            self.tabs = stops
            self.tab_repeat = (
                (stops[-1] - (stops[-2] if len(stops) > 1 else 0)) if '-R' in cmd.options else 0
            )

    def cmd_position(self, cmd: Command) -> None:
        v = self.v
        x, y = self.cursor_pixel(v)
        self.dm_output = f'Line {v.line + 1}, column {v.col + 1}, x {x}, y {y}.'

    def cmd_ti(self, cmd: Command) -> None:
        """To the input pad of this window, else of the next window with one."""
        if self.cur is not None:
            i = self.windows.index(self.cur)
            for w in self.windows[i:] + self.windows[:i]:
                if not w.on_screen:
                    continue
                if isinstance(w, ShellWindow) and w.session:
                    self.go_view(w.inp)
                    return
                if not w.active.pad.readonly:
                    self.go_view(w.active)
                    return
            if self.focus == 'desk':
                self.show(self.cur)

    def cmd_tdm(self, cmd: Command) -> None:
        if self.focus == 'dm':
            self.leave_dm_line()
        else:
            self.focus = 'dm'

    # -------------------------------------------------------------- scrolling
    def _scroll(self, n: int, v: View | None = None) -> None:
        v = v or self.scroller
        v.scroll(
            n, move_cursor=self.focus == 'pad' and self.cur is not None and v is self.cur.active
        )

    def _number(self, cmd: Command, default: float) -> float:
        try:
            return float(cmd.args[0]) if cmd.args else default
        except ValueError:
            raise DMError(f'"{cmd.args[0]}" is not a number') from None

    def cmd_pp(self, cmd: Command) -> None:
        n = self._number(cmd, 1) * max(1, self.scroller.rows - 1)
        self._scroll(int(n) or (1 if n > 0 else -1))

    def cmd_pv(self, cmd: Command) -> None:
        self._scroll(int(self._number(cmd, 1)))

    def cmd_ph(self, cmd: Command) -> None:
        v = self.scroller
        n = int(self._number(cmd, 10))
        old, v.left = v.left, max(0, v.left + n)
        if v is self.cur.active:
            v.col = max(0, v.col + v.left - old)

    def cmd_pt(self, cmd: Command) -> None:
        self._scroll(-self.scroller.first_line())

    def cmd_pb(self, cmd: Command) -> None:
        v = self.scroller
        self._scroll(v.last_top - v.first_line())
        if v is not self.cur.active:
            v.follow = v.pad.kind == 'transcript'

    # -------------------------------------------------------------- modes
    def switch(self, cmd: Command, now: bool) -> bool:
        return True if '-ON' in cmd.options else False if '-OFF' in cmd.options else not now

    def cmd_ei(self, cmd: Command) -> None:
        self.v.pad.insert = self.switch(cmd, self.v.pad.insert)

    def cmd_ro(self, cmd: Command) -> None:
        pad = self.v.pad
        if pad.kind != 'edit':
            raise DMError('RO is for edit pads')
        if not pad.path:
            raise DMError(
                'This pad is not a file.  PN gives it a name, and then you can change it.'
            )
        on = self.switch(cmd, pad.readonly)
        if not on:
            names.writable(pad.path)
        if on and pad.modified:
            raise DMError('Save the changes first (PW), then make it read-only.')
        pad.readonly = on
        if on or names.leads_away(pad.path):  # there, SAVE finds out
            return
        if os.path.exists(pad.path) and not os.access(pad.path, os.W_OK):
            self.dm_output = "You can't write to this file; PN gives the pad another name."

    def shell(self) -> ShellWindow:
        if not isinstance(self.cur, ShellWindow):
            raise DMError('this is not a shell window')
        return self.cur

    def cmd_wh(self, cmd: Command) -> None:
        win = self.shell()
        win.set_hold(self.switch(cmd, win.hold))

    def cmd_wa(self, cmd: Command) -> None:
        win = self.shell()
        win.autohold = self.switch(cmd, win.autohold)

    def cmd_dq(self, cmd: Command) -> None:
        win = self.shell()
        if win.session:
            win.session.interrupt()

    def cmd_ds(self, cmd: Command) -> None:
        self._signal(signal.SIGSTOP, 'Suspended.  DC continues it.')

    def cmd_dc(self, cmd: Command) -> None:
        self._signal(signal.SIGCONT, '')

    def _signal(self, number: int, said: str) -> None:
        win = self.shell()
        if win.session:
            try:
                win.session.send_signal(number)
            except PermissionError:
                raise DMError('That program runs as another user.') from None
            self.dm_output = said

    def cmd_graphics(self, cmd: Command) -> None:
        """GRAPHICS [-ON|-OFF]: put away what a program draws above the transcript, or
        bring it back."""
        win = self.cur
        if cmd.args or cmd.options not in ([], ['-ON'], ['-OFF']):
            raise DMError('say GRAPHICS, GRAPHICS -ON or GRAPHICS -OFF')
        if not isinstance(win, ShellWindow) or not win.on_screen or not win.has_graphics():
            raise DMError('There are no graphics above the transcript here.')
        on = cmd.options == ['-ON'] if cmd.options else win.bare
        if on == win.bare:
            self.forget_drag()
            win.show_graphics(on)
            self.go_view(win.inp)  # where Return brings them back
        self.dm_output = '' if on else 'Return on an empty line brings the graphics back.'

    def cmd_eef(self, cmd: Command) -> None:
        win = self.shell()
        if self.key_held:  # one end of file for each press: the next
            return  # would go to whatever is there after this one
        if win.session is None or isinstance(win, MailWindow):
            # Nothing reads this any more, or it may be waiting for another node
            # and can't: the window closes either way.
            self.remove_window(win)
        else:
            win.session.eof()

    # -------------------------------------------------------------- windows and files
    def working_directory(self) -> str | None:
        """That of the shell the DM line goes by."""
        if self.source_folder:
            return names.inside(names.to_linux(self.source_folder, '/', '/'))
        session = self.nearest_shell()
        return session.cwd() if session else None

    def directory_name(self) -> str | None:
        """The same, without a look at whether its node answers."""
        session = self.nearest_shell()
        return session.cwd_name() if session else None

    def nearest_shell(self) -> ShellSession | None:
        shell = next(
            (
                w
                for w in [self.source, self.cur, self.last, *reversed(self.windows)]
                if isinstance(w, ShellWindow) and w.session
            ),
            None,
        )
        return shell.session if shell else None

    def path(self, name: str) -> str:
        """A pathname typed to the DM, relative to the shell's working directory."""
        home, self.instead = os.path.expanduser('~'), ''
        if name == '~' or name.startswith('~/'):
            home, self.instead = names.home_to_use()  # as in a shell, if its node is off
        cwd = home if name.startswith(('/', '~')) else self.working_directory() or home
        p = names.to_linux(name, cwd, home)
        if p == names.NET_ROOT:
            raise DMError('"//" is the network root, not a file')
        return names.reach(p)

    def file(self, name: str) -> str:
        """The path of a file to read.  If it isn't there, because the home it is in can't
        be reached, say that."""
        p = self.path(name)
        if self.instead and not os.path.lexists(p):
            raise DMError(f'"{name}" - {self.instead}')
        return p

    def stand_in(self, path: str) -> str:
        """A file in the home on this node, because the usual one can't be reached."""
        return f'{names.to_aegis(path)}  ({self.instead})'

    def _open(self, cmd: Command, readonly: bool) -> None:
        if self.standing_in:  # nothing is read: it goes again before anyone sees it
            self.add_window(EditWindow(Pad('edit', title=' '.join(cmd.args))), self.region_for(cmd))
            return
        address = self.address_for(cmd)
        if is_address(address):
            if not readonly:
                raise DMError(f'"{address}" - is on the web.  READ (CV) shows it')
            self.open_web(address, self.region_for(cmd), again='-HERE' not in cmd.options)
            return
        here = '-HERE' in cmd.options
        if address:  # of a file, in some text
            name = names.file_name(address)
            path = self.file(name)
        elif here:
            name, path = self.file_under_cursor()
        elif cmd.args:
            name = ' '.join(cmd.args)
            path = self.file(name) if readonly else self.path(name)
        else:
            raise DMError(f'{cmd.name} needs a pathname')
        there = os.path.exists(path) or names.web_link(path)
        if self.missing is not None and not there:  # CE would make a new one
            raise DMError(f'"{name}" - name not found')
        region = None if here else self.region_for(cmd)
        before = self.cur
        # the right button on a name opens the text of a page, but an address is for the page
        formatted = readonly and (not here or bool(address))
        said = address or name
        anchor = said.partition('#')[2] if names.file_name(said) else ''
        self.open_file(name, path, readonly, formatted, region, anchor)
        if isinstance(before, FormattedWindow):
            self.share_folder(before, path)
        if self.instead and not here and self.cur is not before:
            new = isinstance(self.cur, EditWindow) and self.cur.pad.new_file
            self.dm_output = f'{"New file: " if new else "This is "}{self.stand_in(path)}'

    def open_file(
        self,
        name: str,
        path: str,
        readonly: bool,
        formatted: bool,
        region: pygame.Rect | None = None,
        anchor: str = '',
        run: bool = False,
        form: str | None = None,
    ) -> None:
        """In a window of the kind that shows it.  ``formatted`` is for Markdown, AsciiDoc
        and HTML, and for files of a type, and ``anchor`` a place in one.  ``run`` is to run
        the programs in a page.  ``form`` is the built-in type that was set for the file, ''
        if it goes by the file itself, and None if that isn't known yet."""
        names.reach(path)
        path = _unpacked(path, readonly, formatted)
        if readonly and os.path.isdir(path):
            page = index_in(path) if formatted else ''
            if not page:
                if formatted:
                    self.show_directory(path, region)
                else:
                    self.open_directory(path, region)
                return
            run = run and format_of(page) == 'HTML'
            self.open_file(name, page, readonly, formatted, region, anchor, run)
            if isinstance(self.cur, FormattedWindow):  # or it says what is missing for that
                self.dm_output = 'The page of this directory.  OPD shows the files in it.'
            return
        if address := names.web_link(path):
            if not readonly:
                raise DMError(f'"{name}" - is a link to a web page.  READ (CV) shows it')
            self.open_web(address, region, again=formatted, run=run)
            return
        if (
            form is None
            and formatted
            and readonly
            and os.path.isfile(path)
            and self.show_typed_file(name, path, region, anchor, run)
        ):
            return
        kind = None if form else kind_of(path)
        by_name = formatted and not form and not kind
        if by_name and not format_of(path) and format_of(names.real(path)):
            path = names.real(path)  # a link named without the ending, which says how to show it
        if kind == 'svg' and not readonly:
            kind = None  # it is text: people write and change these by hand
        if kind and not readonly:
            what = 'a PDF' if kind == 'pdf' else 'a picture'
            raise DMError(f'"{name}" - is {what}.  READ (CV) shows it')
        form = FORMATS.get(form, TEXT) if form else ''
        formatted = formatted and not kind and form != TEXT and os.path.isfile(path)
        formatted = formatted and bool(form or format_of(path))
        # an SVG file can be open as a drawing and as text, and a .md file in two ways too
        shape = PictureWindow if kind else FormattedWindow if formatted else None
        if win := self._window_on(path, shape):
            self._open_again(win, path, readonly, anchor if formatted else '', run, form)
            return
        if kind:
            self.open_picture(path, kind, name, region)
            return
        if readonly and (nowhere := names.leads_nowhere(path)):
            raise DMError(f'"{name}" - {nowhere}')
        problem = self.open_formatted(path, region, anchor, run, form) if formatted else ''
        if formatted and not problem:
            self.dm_output = ''
            return
        try:
            pad = Pad.open(path, readonly)
        except PadError as exc:
            raise DMError(f'"{name}" - {exc}') from None
        note = 'New file.' if pad.new_file else problem
        if not readonly and not pad.new_file and (why := _cannot_write(path)):
            pad.readonly = True
            note = why
        self.add_window(EditWindow(pad), region)
        self.dm_output = note

    def _window_on(self, path: str, shape: type | None) -> EditWindow | None:
        """The one that shows this file in that way; None is for its text."""
        place = names.real(path)
        for w in self.windows:
            if (
                isinstance(w, EditWindow)
                and not isinstance(w, TypeWindow)
                and w.pad.path
                and (isinstance(w, shape) if shape else not isinstance(w, SHOWN))
                and names.real(w.pad.path) == place
            ):
                return w
        return None

    def _open_again(
        self, w: EditWindow, path: str, readonly: bool, anchor: str, run: bool, form: str
    ) -> None:
        self.open_window(w)
        if not readonly and w.pad.readonly and not archives.holds(path):
            w.pad.readonly = False
        again = isinstance(w, SHOWN) and w.read_again()
        if isinstance(w, FormattedWindow) and (w.run, w.form) != (run, form):
            w.show_run(run, form)
            again = True
        if anchor and not again:
            w.go_anchor(anchor)
        self.dm_output = '' if again else 'This file was already open.'

    def open_directory(self, path: str, region: pygame.Rect | None) -> None:
        """A shell there, with the directory on top.  It is told so by commands, for the
        transcript to have all it takes to do the same again."""
        self.start_shell(region)
        win = self.cur
        win.in_pad.lines[:] = [f'wd {spell(names.to_aegis(path), SHELL)}', 'opd', '']
        win.inp.go(2, 0)
        win.heads_for = names.real(path)
        self.dm_output = ''

    def cmd_ce(self, cmd: Command) -> None:
        self._open(cmd, readonly=False)

    def cmd_cv(self, cmd: Command) -> None:
        self._open(cmd, readonly=True)

    def file_under_cursor(self) -> tuple[str, str]:
        """The name there, and its path.  A name in a listing may have any character
        in it, and be from another directory than the shell's, so it is looked for
        among the files that there are."""
        win = self.formatted_window
        if win and (path := win.file_of(win.link())):
            return os.path.basename(path), path
        v = self.v
        line, col = v.pad.line(v.line), v.col
        for look in (self.listed_directory, self.working_directory):
            try:
                directory = look()
                found = ''
                if directory:
                    found = name_in_line(line, col, os.listdir(names.reach(directory)))
            except OSError:
                continue  # gone, or its node is off
            if found:
                return found, os.path.join(directory, found)
        name = self.name_under_cursor()
        path = self.path(name)
        plain = name.rstrip('.,')  # the end of a sentence
        if plain and plain != name and not os.path.lexists(path):
            name, path = plain, self.path(plain)
        return name, path

    def listed_directory(self) -> str | None:
        """The directory whose listing by LD the cursor is in."""
        v = self.v
        if v.pad.kind != 'transcript':
            return None
        for n in range(v.line, max(-1, v.line - LONGEST_LISTING), -1):
            line = v.pad.line(n)
            if m := _LISTED.fullmatch(line):
                try:
                    return names.inside(self.path(m[1]))
                except (DMError, OSError):
                    return None
            if n < v.line and (
                line.startswith((PROMPTS[0], OPD_PROMPTS[0])) or _LISTED_END.fullmatch(line)
            ):
                return None  # it belongs to another command, or to a listing before this
        return None

    def name_under_cursor(self) -> str:
        v = self.v
        s = v.pad.line(v.line)
        a = b = min(v.col, len(s))
        while b < len(s) and _NAME_CHARS.match(s[b]):
            b += 1
        while a > 0 and _NAME_CHARS.match(s[a - 1]):
            a -= 1
        name = s[a:b]
        if not name:
            raise DMError('There is no name under the cursor.')
        return name

    def cmd_cc(self, cmd: Command) -> None:
        if not isinstance(self.cur, EditWindow):
            raise DMError('CC copies a window on a file')
        old = self.cur.active
        new = EditWindow(old.pad)
        self.add_window(new, self.region_for(cmd))
        new.active.line, new.active.col, new.active.top = old.line, old.col, old.top

    def cmd_cp(self, cmd: Command) -> None:
        """[region] CP [-WD directory] [program] [-N name] [arguments]: a program in a
        window of its own.  With no program, or /COM/SH, that is the Aegis shell."""
        folder, name, words = split_cp(cmd.words)
        shell = not words
        cwd, wd = self.start_directory(folder, shell) if folder else (None, None)
        if shell and not name and self.first_shell:
            self.take_first_shell(self.region_for(cmd))
            return
        if self.standing_in:
            command = words or None  # only for the window
        elif shell or words[0].lower() in SHELLS:
            command = [*AEGIS, *words[1:]] if words else None
        elif [w.lower() for w in words] == ['mail', '-menu']:
            old = next((w for w in self.windows if isinstance(w, MailWindow) and w.session), None)
            if old is not None:  # one mailbox, one window
                self.open_window(old)
                self.go_view(old.inp)
                return
            command = MENU
        elif words[0].upper() in IN_A_WINDOW:
            # a window on another node, or one with a picture in it
            command = [*AEGIS, '-c', ' '.join(words)]
        else:
            path = self.file(words[0]) if re.search(r'[/\\~]', words[0]) else shutil.which(words[0])
            if not path or not os.path.exists(path):
                raise DMError(f'"{words[0]}" - name not found')
            if os.path.isdir(path) or not os.access(path, os.X_OK):
                raise DMError(f'"{words[0]}" - is not a program')
            command = [path, *words[1:]]
        self.start_shell(self.region_for(cmd), name, command, cwd=cwd, wd=wd)
        self.cur.program = words

    def start_directory(self, name: str, shell: bool) -> tuple[str | None, str | None]:
        """Where CP -WD is to start its program, and where a shell is to go by itself.
        That is the same, except at log-in, which must not wait for another node."""
        if self.standing_in:
            return None, None
        if shell and self.missing is not None and names.node_of(name):
            return None, name  # the shell says so if the node is off
        try:
            path = names.inside(self.path(name))
            if os.path.isdir(path):
                return path, path if shell else None
            problem = f'"{name}" - directory not found'
        except OSError as exc:
            problem = str(exc)
        if self.missing is None:
            raise DMError(problem)
        self.missing.append(problem)  # at log-in, a shell in the home is better than none
        return None, None

    def cmd_pw(self, cmd: Command) -> None:
        if self.cur is None or not isinstance(self.cur, EditWindow):
            return
        self.cur.pad.saved_by = self.group
        self.save(self.cur.pad)

    def save(self, pad: Pad) -> None:
        if self.standing_in:
            return
        if not pad.modified and not (pad.new_file and not pad.readonly):
            return
        names.writable(names.reach(pad.path))

        def write() -> None:
            names.reach(pad.path)
            note = pad.save()
            self.keep_version(pad)
            self.saved(pad.path)
            if pad.mail:
                self.dm_output = 'Draft kept.  MAIL -DRAFT opens it.'
                return
            n = pad.count
            self.dm_output = (
                f'{n} line{"s" if n != 1 else ""} written to {os.path.basename(pad.path)}.  {note}'
            ).rstrip()

        if pad.changed_on_disk():
            what = 'File changed since you opened it.' if pad.stamp else 'That name exists already.'
            if not pad.stamp or os.path.exists(pad.path):
                raise confirmed(f'{what}  Write over it? (y/n) ', write, 'Not written.')
        write()

    def cmd_pn(self, cmd: Command) -> None:
        if self.standing_in:
            return
        if not cmd.args:
            raise DMError('PN needs a pathname')
        path = names.writable(self.path(' '.join(cmd.args)))
        if os.path.isdir(path):
            raise DMError(f'"{cmd.args[0]}" - is a directory')
        win, where = self.cur, self.stand_in(path) if self.instead else ''
        if isinstance(win, ShellWindow):

            def write() -> None:
                names.reach(path)
                editpad.write_text(path, ''.join(s + '\n' for s in win.transcript.lines))
                win.out_pad.path = path
                self.dm_output = f'Transcript kept in {where or names.to_aegis(path) + "."}'

            if os.path.exists(path) and path != win.out_pad.path:
                raise confirmed(
                    'That name exists already.  Write over it? (y/n) ', write, 'Not written.'
                )
            write()
        elif isinstance(win, EditWindow):
            pad = win.pad
            pad.path, pad.stamp, pad.new_file, pad.backed_up, pad.title = (
                path,
                None,
                True,
                False,
                '',
            )
            pad.readonly = pad.mail = False
            pad.saved_version = -1  # it needs writing under its new name
            self.dm_output = f'SAVE writes it to {where}' if where else 'Renamed.  SAVE writes it.'

    def cmd_wc(self, cmd: Command) -> None:
        win = self.named(cmd)
        if '-A' in cmd.options or '-S' in cmd.options:
            if not isinstance(win, ShellWindow):
                raise DMError('WC -A and WC -S are for shell windows')
            win.autoclose = '-A' in cmd.options
            self.dm_output = (
                'This window closes when its shell ends.'
                if win.autoclose
                else 'This window stays when its shell ends.'
            )
            return
        force = '-F' in cmd.options
        if isinstance(win, ShellWindow):
            if isinstance(win, MailWindow) and win.session and not force:
                win.enter('quit')
                return
            if win.session and not force:
                raise DMError('The shell is still running.  Ctrl+Z ends it, or use WC -F.')
        elif not any(
            w is not win and isinstance(w, EditWindow) and w.pad is win.pad for w in self.windows
        ):
            if win.pad.mail and not force:
                self.leave_mail(win, '-Q' in cmd.options and win.pad.saved_by != self.group)
                return
            if '-Q' in cmd.options:
                if win.pad.modified:
                    raise confirmed(
                        'File modified.  OK to quit? (y/n) ',
                        lambda: self.remove_window(win),
                        'Still open.',
                    )
            elif win.pad.modified:
                pad = win.pad
                try:
                    self.save(pad)
                except Ask as ask:
                    then = ask.then
                    raise Ask(
                        ask.prompt, lambda a: (then(a), self.remove_window(win)), ask.label
                    ) from None
        self.remove_window(win)

    # -------------------------------------------------------------- mail
    def cmd_mail(self, cmd: Command) -> None:
        """The shell's MAIL wants a pad for a message.  What goes in it is in a
        file (-FILE name)."""
        from ..aegis.commands.help import is_handover

        if '-FILE' not in cmd.options or not cmd.args:
            raise DMError('MAIL is a shell command.  Type it at the $ prompt')
        if not is_handover(cmd.args[0]):
            raise DMError("MAIL -FILE is for the shell's MAIL command")
        if cmd.kept is None:
            with open(cmd.args[0], encoding='utf-8') as f:
                cmd.kept = json.load(f)
            os.unlink(cmd.args[0])
        what = cmd.kept
        line = col = 0
        if 'draft' in what:
            path = self.path(what['draft'])
            for w in self.windows:
                if isinstance(w, EditWindow) and w.pad.path == path:
                    self.open_window(w)
                    return
            pad = Pad.open(path, readonly=False)
        else:
            folder, n = self.path(what['folder']), 1
            taken = {w.pad.path for w in self.windows if isinstance(w, EditWindow)}
            while (
                path := os.path.join(folder, f'draft{n if n > 1 else ""}')
            ) in taken or os.path.lexists(path):
                n += 1
            quoted = what['quoted']
            text = post.draft(what['to'], what['subject'], '\n' * 2 + quoted if quoted else '')
            pad = Pad(
                'edit', text.rstrip('\n').split('\n') if quoted else text.split('\n'), path=path
            )
            line, col = (3, 0) if what['subject'] else (1, len('Subject:  '))
        pad.ready = bool(what.get('ready'))  # it can go as it is
        pad.mail = pad.backed_up = True  # a draft needs no .bak
        win = EditWindow(pad)
        self.add_window(win)
        win.active.go(line, col)
        self.dm_output = "EXIT (F11) sends it, ABORT (Shift+F11) doesn't."

    def leave_mail(self, win: EditWindow, abort: bool) -> None:
        """EXIT on a message asks if it should be sent; ABORT closes it."""
        pad = win.pad
        kept = pad.stamp is not None
        if abort:
            if pad.modified:
                raise confirmed(
                    'Not sent.  OK to quit? (y/n) ', lambda: self.remove_window(win), 'Still open.'
                )
            self.remove_window(win)
            self.dm_output = 'Not sent.  MAIL -DRAFT opens the draft.' if kept else 'Not sent.'
            return
        if not kept and not pad.modified and not pad.ready:  # nothing was written
            self.remove_window(win)
            self.dm_output = 'Nothing sent.'
            return
        self.message_in(pad)  # say what is wrong with it before asking

        def send() -> None:
            try:
                names.reach(pad.path)
                there = True
            except OSError:
                there = False  # the draft stays, on a node that is off
            try:
                item = post.put(*self.message_in(pad))
            except MailError as exc:
                raise DMError(str(exc)) from None
            try:
                if there:
                    os.unlink(pad.path)
            except OSError:
                pass  # never saved
            self.remove_window(win)
            self.dm_output = 'Sending ...'
            self.mail.deliver(item)

        self.dm_output = ''
        raise confirmed('Send this? (y/n) ', send, 'Not sent.  The message is still open.')

    @staticmethod
    def message_in(pad: Pad) -> tuple[str, str, str]:
        try:
            return post.read_draft('\n'.join(pad.lines))
        except MailError as exc:
            raise DMError(str(exc)) from None

    # -------------------------------------------------------------- keys and scripts
    def cmd_kd(self, cmd: Command) -> None:
        from .keys import canonical

        name = canonical(cmd.args[0])
        if len(cmd.args) == 1:
            body = self.keys.get(name)
            self.dm_output = f'{name}: {body}' if body else f'{name} has no definition.'
        else:
            self.keys.define(name, cmd.args[1], keep=self.script_depth == 0)

    def cmd_cmdf(self, cmd: Command) -> None:
        if not cmd.args:
            raise DMError('CMDF needs a pathname')
        self.run_script(self.file(' '.join(cmd.args)))

    def run_script(self, path: str) -> None:
        if self.script_depth >= 10:
            raise DMError('command files are nested too deep')
        from .savewin import for_this_screen

        text = script.strip_comments(editpad.read_text(path))
        text = for_this_screen(text, self.win)
        self.script_depth += 1
        try:
            self.execute(text, prompts=True)
        finally:
            self.script_depth -= 1

    def cmd_env(self, cmd: Command) -> None:
        """ENV variable [value]: set it for the shells to come, or show what
        the shell in this window was started with."""
        if len(cmd.words) not in (1, 2):
            raise DMError("say ENV name, or ENV name 'value'")
        name, *value = cmd.words
        if value:
            self.set_env(name, value[0])
            self.dm_output = f'New shells get {name}={value[0]}'
            return
        win = self.cur
        session = win.session if isinstance(win, ShellWindow) else None
        have = session.env if session else {**os.environ, **self.env}
        self.dm_output = f'{name}={have[name]}' if name in have else f'{name} is not set.'

    def set_env(self, name: str, value: str) -> None:
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
            raise DMError(f'"{name}" - not a name for a variable')
        if name in OWN_ENV:
            raise DMError(f'{name} is for IdaiOS itself')
        self.env[name] = value

    def preset_env(self, path: str) -> None:
        """Do the ENV commands in startup_dm ahead of the rest of it: the first
        shell is there before the file is run, and is to have them too."""
        try:
            text = script.strip_comments(editpad.read_text(path))
            i = 0
            while True:
                cmd, i = script.next_command(text, i, prompts=True)
                if cmd is None:
                    return
                if cmd.name == 'ENV' and len(cmd.words) == 2 and not cmd.asks:
                    self.set_env(*cmd.words)
        except (DMError, ScriptError, PadError, OSError):
            pass  # said when the file is run

    def cmd_msg(self, cmd: Command) -> None:
        self.dm_output = ' '.join(cmd.args)

    def cmd_rs(self, cmd: Command) -> None:
        self.dirty = True

    def cmd_recall(self, cmd: Command) -> None:
        """IdaiOS's own: step through the lines entered here before (-B: later
        ones), each with its output in the transcript; -O: the last command's
        output, to edit into commands."""
        win = self.cur if self.focus == 'pad' and isinstance(self.cur, ShellWindow) else None
        if win:
            self.go_view(win.inp)
        v = self.v
        if v.pad.kind != 'input':
            raise DMError('RECALL works on an input line')
        if '-O' in cmd.options:
            self.recall_output(win)
            return
        n = len(v.history)
        pos = v.hist_pos + (1 if '-B' in cmd.options else -1)
        if not 0 <= pos <= n:
            self.dm_output = 'That is the first line typed here.' if n and pos < 0 else ''
            return
        last = v.pad.count - 1
        if v.hist_pos >= n and not (win.hiding() if win else self.mask_dm):
            v.half_typed = v.pad.line(last)
        v.hist_pos = pos
        text = v.history[pos] if pos < n else v.half_typed
        v.go(*self.change(last, 0, last, len(v.pad.line(last)), text))
        self.dm_output = ''
        if win and pos == n:
            win.out.follow = True
        elif win and not win.show_line(pos):
            self.dm_output = 'Its output is gone from the transcript.'

    def recall_output(self, win: ShellWindow | None) -> None:
        """The last command's output into the input pad, on hold.  It goes above
        a line that is only half typed, which stays unfinished."""
        if win is None or isinstance(win, MailWindow) or win.session is None:
            raise DMError('there is no shell here')
        if win.hiding():
            raise DMError('a password is being asked for')
        lines = win.last_output()
        if lines is None:
            raise DMError('No command has run here yet.')
        if not lines:
            raise DMError('The last command wrote nothing.')
        if not win.hold:
            win.set_hold(True)
        last = win.in_pad.count - 1
        self.change(last, 0, last, 0, '\n'.join(lines) + '\n')
        win.inp.go(last, 0)
        win.out.follow = True
        self.dm_output = 'On hold.  HOLD runs the lines.'

    # -------------------------------------------------------------- the session
    def _may_leave(self, name: str, cmd: Command, what: str) -> None:
        if '-F' in cmd.options:
            return
        if any(isinstance(w, ShellWindow) and w.session and w.session.busy() for w in self.windows):
            raise DMError(f'a program is still running in a shell.  {name} -F {what} anyway')
        names_ = self.unsaved()
        if names_:
            more = f' and {len(names_) - 1} more' if len(names_) > 1 else ''
            raise DMError(
                f'{os.path.basename(names_[0].path or "")}{more} not saved.  {name} -F loses the changes'
            )

    def cmd_lo(self, cmd: Command) -> None:
        self._may_leave('LO', cmd, 'logs off')
        self.end_session()
        self.dm_output = 'Logged off.'
        self.begin_login()

    cmd_logout = cmd_lo

    def cmd_ex(self, cmd: Command) -> None:
        """Out of the DM.  Aegis's went to the Boot Shell, ours to the Linux prompt."""
        self._may_leave('EX', cmd, 'leaves')
        self.exit_action = 'exit'

    def cmd_shut(self, cmd: Command) -> None:
        """The system down.  Aegis's left the node at a prompt of its boot PROM.  Below
        Linux there is none, so the node goes off, which is why we ask."""
        self._may_leave('SHUT', cmd, 'shuts down')
        raise confirmed(
            'Shut down Linux? Windows stays on. (y/n) '
            if wsl.here()
            else 'Turn this node off? (y/n) ',
            lambda: setattr(self, 'exit_action', 'poweroff'),
            'Still on.  EX leaves for Linux.',
            'poweroff',
        )

    def cmd_aside(self, cmd: Command) -> None:
        """IdaiOS's own: close IdaiOS and bring up the machine's Linux desktop.
        On a Windows PC, put it aside; it goes on running."""
        if wsl.here():
            self.going_aside = True  # as soon as the key is up: see step_aside
            self.step_aside()
            return
        if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
            raise DMError('IdaiOS is already in a window on the desktop')
        if not os.access(DESKTOP_SWITCH, os.X_OK):
            raise DMError("switching to a desktop isn't set up here.  See HELP ASIDE")
        self._may_leave('ASIDE', cmd, 'leaves')
        self.exit_action = 'desktop'

    def cmd_borrow(self, cmd: Command) -> None:
        """Lend the display to the program that is waiting for it (the shell's
        BORROW sends this; there is nothing to lend it to otherwise)."""
        problem = ''
        if self.reopen is None:
            problem = 'IdaiOS is in a window here'
        elif not borrow.installed():
            problem = "the borrowed screen isn't set up.  See HELP BORROW"
        elif not borrow.request().exists():
            problem = "type BORROW and a program's name in a shell"
        if problem:
            borrow.refusal().write_text(
                problem[0].upper() + problem[1:] + ('' if problem.endswith('.') else '.')
            )
            raise DMError(problem)
        self.lending = True

    def cmd_clock(self, cmd: Command) -> None:
        """[region] CLOCK [-S]: a clock in a small window; -S with a hand for the seconds."""
        import pygame

        from .pictures import ClockWindow

        if cmd.args or any(o != '-S' for o in cmd.options):
            raise DMError('CLOCK takes only -S, for a hand that shows the seconds')
        here = self.cur
        region = self.region_for(cmd)
        win = next((w for w in self.windows if isinstance(w, ClockWindow)), None)
        if win is None:
            win = ClockWindow('-S' in cmd.options)
            if region is None:  # to the right, a little below the middle
                w, a = max(80, self.win.w * 13 // 100), self.win
                down = 76 if a.h * 24 // 100 >= w else 54  # below the windows, if it fits there
                region = pygame.Rect(a.right - w - self.margin, a.y + a.h * down // 100, w, w)
            self.add_window(win, region)
        else:
            win.seconds = '-S' in cmd.options
            self.open_window(win)
            if region is not None:
                self.set_rect(win, region)
        if here in self.windows and here is not win:
            self.show(here)  # go on typing where you were
        self.dm_output = 'WC CLOCK takes the clock away.'

    def cmd_status(self, cmd: Command) -> None:
        """STATUS [-ON|-OFF] [-12|-24]: the indicators at the lower right.
        Alone it gives their numbers."""
        # -12 looks like a number, not an option
        opts = {a.upper() for a in cmd.args} | set(cmd.options)
        if (
            opts - {'-ON', '-OFF', '-12', '-24'}
            or {'-ON', '-OFF'} <= opts
            or {'-12', '-24'} <= opts
        ):
            raise DMError('say STATUS, or STATUS with -ON or -OFF, -12 or -24')
        if not opts:
            self.dm_output = (
                self.status.text() if self.status.on else 'STATUS -ON shows the indicators.'
            )
            return
        if opts & {'-ON', '-OFF'}:
            self.status.on = '-ON' in opts
            settings.save(status='on' if self.status.on else 'off')
        if opts & {'-12', '-24'}:
            self.status.hours = 24 if '-24' in opts else 12
            settings.save(hours=str(self.status.hours))
        self.dm_output = ''

    def cmd_saver(self, cmd: Command) -> None:
        """SAVER [n | OFF | -LOCK | -NOLOCK | -S]: the moving line, now; or when it
        starts, and whether it takes the password to get the screen back."""
        words = [w.upper() for w in cmd.args + cmd.options]
        val = words[0] if words else ''
        if len(words) > 1 or not (
            val in ('', 'OFF', '-OFF', '-LOCK', '-NOLOCK', '-S')
            or (val.isdecimal() and 0 < int(val) < 100000)
        ):
            raise DMError('say SAVER, SAVER n (minutes), SAVER OFF, -LOCK, -NOLOCK or -S')
        self.dm_output = ''
        if not val:
            self.timeout.start_saver()
            return
        if val in ('-LOCK', '-NOLOCK'):
            settings.save(lock='on' if val == '-LOCK' else 'off')
        elif val != '-S':
            settings.save(saver=str(int(val)) if val.isdecimal() else 'none')
        n = settings.saver()
        when = (
            f'Screen saver after {n} minute{"s" * (n != 1)}.' if n else 'The screen saver is off.'
        )
        if not settings.lock():
            asks = 'No password.'
        elif self.proved:
            asks = 'Your password brings the screen back.'
        else:
            asks = 'No password: there was no log-in.'
        self.dm_output = f'{when}  {asks}'

    def cmd_keycard(self, cmd: Command) -> None:
        """KEYCARD [-HOLD keys] [-ON|-OFF] [-WAIT n] [-PAD [K0]|-NPAD] [-S]: how the
        key card behaves.  Alone it shows the card to stay, or sends it away."""
        self.dm_output = ''
        if not cmd.words:
            self.card.toggle()
            return
        kept = _card_settings(cmd.words)
        if kept:
            settings.save(**kept)
            self.card.holds, self.card.wait, self.card.pad = settings.key_card()
            self.card.put_away()
        self.dm_output = _card_says(self.card)

    def cmd_mono(self, cmd: Command) -> None:
        """MONO [-ON|-OFF]: the whole screen in black and white, until you log off."""
        self.mono = _on_or_off(cmd, self.mono)
        self.take_colors()
        self.dm_output = ''

    def cmd_inv(self, cmd: Command) -> None:
        """INV [-ON|-OFF]: windows black on white, or white on black."""
        self.needs_mono('INV')
        self.inv = _on_or_off(cmd, self.inv)
        self.take_colors()
        self.dm_output = ''

    def cmd_bgc(self, cmd: Command) -> None:
        """BGC [-ON|-OFF]: a grey desktop, or a black one."""
        self.needs_mono('BGC')
        self.bgc = _on_or_off(cmd, self.bgc)
        self.take_colors()
        self.dm_output = ''

    def cmd_paper(self, cmd: Command) -> None:
        """PAPER [-ON|-OFF]: documents on white paper, or on the color of their pad."""
        self.white_paper = _on_or_off(cmd, self.white_paper)
        settings.save(paper='white' if self.white_paper else 'pad')
        now = 'white paper' if self.white_paper else "the pad's color"
        self.dm_output = f'Documents are on {now}' + ('' if not self.mono else ' after MONO -OFF')

    def needs_mono(self, name: str) -> None:
        if not self.mono:
            raise DMError(f'{name} is for a black and white screen.  MONO -ON makes it one')

    def take_colors(self) -> None:
        from .look import COLOR, black_and_white

        self.pal = black_and_white(self.inv, self.bgc) if self.mono else COLOR

    def cmd_cpscr(self, cmd: Command) -> None:
        """CPSCR [name] [-INV] [-R]: the screen in a file, as a PNG picture, and for other
        programs to paste.  It is the screen as it is now, even if the file has to wait
        for a node."""
        from . import cpscr
        from .cpo import not_here

        if self.source is None:  # the shell's command sends it
            raise DMError(not_here('CPSCR'))
        if len(cmd.args) > 1 or set(cmd.options) - {'-INV', '-R'}:
            raise DMError('say CPSCR and a name, with -INV or -R if you like')
        inverse = '-INV' in cmd.options
        if inverse and not self.mono:
            raise DMError('CPSCR -INV is for a black and white screen.  MONO -ON makes it one')
        first = cmd.kept is None
        if first:
            cmd.kept = cpscr.as_png(cpscr.picture(self, inverse)), screens.own_name()
        png, own = cmd.kept
        try:
            if cmd.args:
                path = screens.with_type(self.path(cmd.args[0]))
            else:
                path = self.path(f'~/{screens.FOLDER}/{own}')
        except mount.NotYet as wait:
            wait.rescue = functools.partial(cpscr.save_here, png, own)
            if first:
                self.offer_picture(png)
            raise
        if not cmd.args:
            os.makedirs(screens.folder()[0], exist_ok=True)
        name = self.stand_in(path) if self.instead else screens.short(path)
        if os.path.exists(path) and '-R' not in cmd.options:
            raise DMError(f'{name} already exists.  CPSCR -R replaces it')
        if first:
            self.offer_picture(png)
        cpscr.save(png, path)
        self.dm_output = f'Screen copied to {name}'

    def cmd_xi(self, cmd: Command) -> None:
        """XI [-F name]: a marked part of a window, or all of it, as a picture for other
        programs to paste, or in a file."""
        from . import copyimage, cpscr

        named = cmd.options == ['-F'] and len(cmd.args) == 1
        if cmd.words and not named:
            raise DMError('say XI, or XI -F and a pathname')
        if cmd.kept is None:
            pic, what = copyimage.copy(self, cmd)
            cmd.kept = cpscr.as_png(pic), what, screens.own_name()
            if what != copyimage.WINDOW:
                self.used_mark()
                self.desk = None
                if self.focus == 'desk':
                    self.focus = 'pad' if self.cur else 'dm'
        png, what, own = cmd.kept
        if not named:
            self.offer_picture(png)
            self.dm_output = f'{what} copied to the paste buffer'
            return
        try:
            path = screens.with_type(self.path(cmd.args[0]))
        except mount.NotYet as wait:
            wait.rescue = functools.partial(cpscr.save_here, png, own)
            raise
        cpscr.save(png, path)
        name = self.stand_in(path) if self.instead else screens.short(path)
        self.dm_output = f'{what} copied to {name}'

    def cmd_scale(self, cmd: Command) -> None:
        """SCALE [1|2|3|4|+|-|AUTO]: change the text size now and remember it
        for next time.  It always says where the size stands and how to change
        it, so that a SCALE that changes nothing doesn't look broken."""
        # Messages are short: a small screen at its largest size has room for 29 characters.
        val = (cmd.args + cmd.options + [''])[0].lower()
        most, before = self.max_scale(), self.scale
        if val in ('+', '-'):
            want = before + (1 if val == '+' else -1)
        elif val in ('1', '2', '3', '4'):
            want = int(val)
        elif val in ('', 'auto'):
            want = before
        else:
            raise DMError('say SCALE 1 to 4, +, - or AUTO')
        if val:
            self.set_scale('auto' if val == 'auto' else want)
            settings.save(self.screen_name, scale='auto' if val == 'auto' else str(self.scale))
        if most == 1:
            self.dm_output = 'Only size 1 fits this screen.'
        elif want > most:
            self.dm_output = f'Size {most} is the largest here.'
        elif want < 1:
            self.dm_output = 'Size 1 is the smallest.'
        elif self.scale != before:
            self.dm_output = f'Text size {self.scale} of {most} now.'
        else:
            how = (
                '- is smaller'
                if before == most
                else '+ is bigger'
                if before == 1
                else '+ bigger, - smaller'
            )
            self.dm_output = f'Size {before} of {most} (SCALE {how}).'

    def cmd_fl(self, cmd: Command) -> None:
        """FL [7x13|6x10|AUTO]: change the font now and remember it."""
        val = cmd.args[0].lower() if cmd.args else ''
        if val:
            if val not in ('7x13', '6x10', 'auto'):
                raise DMError('say FL 7x13, 6x10 or AUTO')
            self.set_scale(self.scale, font_name=val)
            settings.save(self.screen_name, font=val)
        self.dm_output = f'Font {self.font_name}, {self.cols} columns x {self.rows} lines{" (kept)" if val else ""}.'


def _unpacked(path: str, readonly: bool, formatted: bool) -> str:
    """For a zip or tar file that is to be read, the directory in it.  Of a file in one,
    have the contents there, and for a page those of its pictures and style sheets."""
    if readonly:
        path = names.inside(path)
    if archives.holds(path) and os.path.isfile(path):
        page = formatted and format_of(path)
        names.unpack([archives.around(path) if page else path], deep=True)
    return path


def _cannot_write(path: str) -> str:
    if archives.is_version(path):
        return 'An older version can only be read.  CPF copies it.'
    if archives.holds(path):
        return 'In an archive files can only be read.  CPF copies one out of it.'
    if not os.access(path, os.W_OK):
        return "You can't write to this file, so it is open read-only."
    return ''


__all__ = ['Ask', 'Commands', 'DMError']
