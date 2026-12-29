"""The mail window's half in the DM (MAIL -MENU).

From the top: eight boxes, the list of mail, the message, the transcript and
the input line with the ``Mail>`` prompt.  The program behind it is
``mail/menu.py``: it does what is typed and sends the list and the message
here.  A box, a soft key or an arrow never does anything by itself.  It types
a command, which goes the way of any line in an input pad, so that the
transcript is the whole story.  It has each command in full, however little of
it was typed.

The boxes, the list and what is selected are in the colour of the window's
edge; the message, the transcript and the prompt are black, as in a shell.
The layout is after the debugger in Apollo's Domain/OS brochure of 1988.  For
mail it is IdaiOS's own.
"""

from __future__ import annotations

import itertools
import json
import os

import pygame

from ..aegis.commands.help import is_handover
from ..mail.words import COMMANDS, in_full, meant, trouble
from .editpad import Pad
from .window import ShellWindow, View

# Ctrl+F1 to Ctrl+F8
BOXES = ('next', 'reply', 'write', 'forward', 'delete', 'find', 'list', 'quit')
ABOUT = ('read', 'reply', 'forward', 'delete', 'undelete')  # these are about a message


class MailWindow(ShellWindow):
    def __init__(self, number: int, command: list[str]) -> None:
        super().__init__(number, 'MAIL', command)
        self.for_command()
        self.text_pad = Pad('message', [''], readonly=True)
        self.text = View(self.text_pad, self)
        self.panes = [self.text, self.out, self.inp]  # the first is what the scroll keys move
        self.head = ''
        self.rows: list[tuple[int, str]] = []
        self.at = 0  # which row is selected
        self.top = 0  # the first row in view
        self.lines = 1  # how many rows are
        self.new = 0
        self.what = 'all'
        self.user = ''
        self.ch, self.small = 13, False

    def title(self) -> str:
        return 'MAIL' if self.session else 'MAIL   (ended)'

    def icon_label(self) -> str:
        return 'MAIL'

    # ------------------------------------------------------------------ what the program says
    def take_note(self, kind: str, what: str) -> None:
        if kind != 'mailmenu':
            super().take_note(kind, what)
            return
        try:
            if not is_handover(what):
                return
            with open(what, encoding='utf-8') as f:
                d = json.load(f)
            os.unlink(what)
            rows = [(int(n), str(line)) for n, line in d['rows']]
            head, new, kind_, user, at, text = (
                str(d['head']),
                int(d['new']),
                str(d['what']),
                str(d['user']),
                d['at'],
                d.get('text'),
            )
        except (OSError, ValueError, KeyError, TypeError):
            return
        was = (
            self.at if at is None else next((i for i, r in enumerate(rows) if r[0] == at), self.at)
        )
        if at is None and self.selected is not None:  # the list has moved under the selection
            was = next((i for i, r in enumerate(rows) if r[0] <= self.selected), len(rows) - 1)
        self.head, self.rows, self.new, self.what, self.user = head, rows, new, kind_, user
        self.select(was)
        if self.text_size[1]:
            self.layout(*self.text_size)  # a longer list gets more room
        if text is not None:
            self.text_pad.lines[:] = str(text).rstrip('\n').split('\n')
            self.text.top = self.text.left = 0
            self.text.go(0, 0)
        if not self.arrived:
            self.autoclose = self.arrived = True

    @property
    def selected(self) -> int | None:
        """The number of the message that is selected."""
        return self.rows[self.at][0] if self.at < len(self.rows) else None

    def select(self, i: int) -> None:
        self.at = max(0, min(i, len(self.rows) - 1))
        self.top = max(min(self.top, self.at), self.at - self.lines + 1, 0)

    # ------------------------------------------------------------------ typing commands
    def enter(self, line: str) -> None:
        """Send a command, in front of anything half typed."""
        if self.session is None:
            return
        at = self.in_pad.count - 1
        self.in_pad.lines.insert(at, line)
        self.inp.go(self.inp.line + 1, self.inp.col)
        self.out.follow = True
        self.new_output = True
        self.send_waiting()

    def complete(self) -> None:
        """Return: an empty line reads the message that is selected, and a
        command about a message with no number means that one."""
        lines = self.in_pad.lines
        if len(lines) < 2 or self.hold or self.selected is None:
            return
        words = lines[-2].split()
        if not words:
            lines[-2] = f'read {self.selected}'
        elif meant(words[0], COMMANDS) in ([w] for w in ABOUT) and not (
            len(words) > 1 and words[1].isdecimal()
        ):
            lines[-2] = ' '.join([words[0], str(self.selected), *words[1:]])

    def send_waiting(self) -> bool:
        if self.waiting:
            self.in_pad.lines[0] = in_full(self.in_pad.lines[0])
        return super().send_waiting()

    def write_out(self) -> str:
        """Ctrl+Shift: put the command that is half typed in full, to see what it
        is before Return.  What is wrong with it, if that can't be done."""
        v = self.inp
        if self.active is not v:
            return ''
        line = self.in_pad.line(v.line)
        full = in_full(line)
        if full != line:
            self.in_pad.lines[v.line] = full
            v.go(v.line, max(0, v.col + len(full) - len(line)))
        return trouble(line)

    def pick(self, box: str) -> None:
        """A box, or its soft key."""
        if box == 'find':  # it needs a word: that has to be typed
            last = self.in_pad.count - 1
            self.in_pad.lines[last] = 'find '
            self.inp.go(last, 5)
            return
        n = self.selected
        if box == 'write':
            box = f'write {self.user}'
        elif box == 'list':
            box = 'list -all' if self.what != 'all' else 'list -new'
        elif box in ABOUT:
            if n is None:
                return
            box = f'forward {n} {self.user}' if box == 'forward' else f'{box} {n}'
        self.enter(box)
        if box.startswith('delete'):
            self.select(self.at + 1)  # on to the next, as the finger is on the key

    def next_pane(self) -> View:
        return (
            self.panes[(self.panes.index(self.active) + 1) % 3]
            if self.active in self.panes
            else self.inp
        )

    def key(self, name: str) -> bool:
        """The keys this window has of its own.  True if this was one."""
        if name in ('F1', 'F2', 'F3', 'F4', 'F5', 'F6', 'F7', 'F8'):
            self.pick(BOXES[int(name[1]) - 1])
        elif name in ('L8', 'LE') and self.active is self.inp and not self.waiting:
            self.select(self.at + (1 if name == 'LE' else -1))
        else:
            return False
        return True

    # ------------------------------------------------------------------ where things are
    def measure(self, dm) -> None:
        self.ch, self.small = dm.font.h, dm.win.h < 400

    @property
    def box_h(self) -> int:
        return self.ch + 9

    @property
    def list_y(self) -> int:
        """From the legend down to the first row of the list."""
        return self.box_h + 5 + self.ch + 3

    def layout(self, cols: int, rows: int) -> None:
        ch = self.ch
        # lines, without the boxes, the heading and the rules
        room = rows - -(-(self.list_y + 16) // ch)
        for v in self.panes:
            v.cols = cols
        said = 1 if self.small or room < 14 else 3
        self.inp.rows = max(1, min(self.in_pad.count, 3))
        self.lines = max(1, min(max(len(self.rows), 3), room // 3))
        self.out.rows = said
        self.text.rows = max(1, room - self.lines - said - (self.inp.rows - 1))
        self.select(self.at) if self.at >= self.top + self.lines else None

    def places(self, area: pygame.Rect, inp: pygame.Rect) -> list[tuple[View, pygame.Rect]]:
        """Each pane's rectangle.  ``area`` is what a shell's transcript has."""
        ch = self.ch
        y = area.y + self.list_y + self.lines * ch + 4
        grown = (self.inp.rows - 1) * ch
        bottom = area.bottom - grown
        top = bottom - self.out.rows * ch - 7
        return [
            (self.text, pygame.Rect(area.x, y, area.w, top - y)),
            (self.out, pygame.Rect(area.x, top, area.w, bottom - top)),
            (self.inp, pygame.Rect(inp.x, inp.y - grown, inp.w, inp.h + grown)),
        ]

    def box_rects(self, area: pygame.Rect) -> list[pygame.Rect]:
        n = len(BOXES)
        edges = [area.x + 3 + (area.w - 3) * i // n for i in range(n + 1)]
        return [
            pygame.Rect(a, area.y + 3, b - a - 3, self.box_h - 3)
            for a, b in itertools.pairwise(edges)
        ]

    def click(self, area: pygame.Rect, x: float, y: float) -> bool:
        """M1 on a box or in the list.  False if it was somewhere else."""
        for name, r in zip(BOXES, self.box_rects(area)):
            if r.collidepoint(x, y):
                self.pick(name)
                return True
        row = int((y - area.y - self.list_y) // self.ch)
        if y < area.y or row >= self.lines:
            return False
        if row >= 0 and self.top + row < len(self.rows):
            if self.top + row == self.at:
                self.enter(f'read {self.selected}')
            else:
                self.select(self.top + row)
        return True

    def wheel(self, area: pygame.Rect, y: float, n: int) -> bool:
        """Scroll the list, if the pointer is on it."""
        if not area.y <= y < area.y + self.list_y + self.lines * self.ch:
            return False
        self.top = max(0, min(self.top + n, len(self.rows) - self.lines))
        return True

    # ------------------------------------------------------------------ drawing
    def look(self) -> tuple:
        return (
            self.head,
            self.at,
            self.top,
            self.lines,
            tuple(self.rows[self.top : self.top + self.lines]),
        )

    def draw(self, dm, area: pygame.Rect, ink: tuple, paper: tuple) -> None:
        """The boxes, the list and the rules between the panes."""
        s, f, cw, ch = dm.screen, dm.font, dm.font.w, dm.font.h
        for name, r in zip(BOXES, self.box_rects(area)):
            pygame.draw.rect(s, ink, r, 1)
            word = name[: max(1, (r.w - 2) // cw)]
            dm.bold.draw(s, r.x + (r.w - len(word) * cw) // 2, r.y + (r.h - ch) // 2 + 1, word, ink)
        x, y = area.x + dm.pad_x, area.y + self.box_h + 5
        cols = max(1, (area.w - 2 * dm.pad_x) // cw)
        f.draw(s, x, y, self.head[:cols], ink)
        pygame.draw.line(s, ink, (x, y + ch + 1), (area.right - dm.pad_x - 1, y + ch + 1))
        y = area.y + self.list_y
        for i, (_, line) in enumerate(self.rows[self.top : self.top + self.lines], self.top):
            if i == self.at:
                pygame.draw.rect(s, ink, (x - 1, y, area.right - dm.pad_x - x + 1, ch))
            f.draw(s, x, y, line[:cols], paper if i == self.at else ink)
            y += ch
        if not self.rows and self.head:
            f.draw(s, x, y, '    No mail.'[:cols], ink)
        for _view, r in self.places(area, area)[:2]:
            pygame.draw.line(s, ink, (r.x, r.y - 1), (r.right - 1, r.y - 1))


def draw_mail_icon(s: pygame.Surface, area: pygame.Rect, ink: tuple, up: bool) -> None:
    """A mailbox on its post, from the side, with its flag up for mail that
    hasn't been read.  Apollo had a mail icon with a mailbox; this drawing is ours."""
    small = area.h < 32
    w, h = (28, 13) if small else (37, 21)
    post, flag = (4, 5) if small else (8, 9)
    x = area.x + (area.w - w) // 2
    y = area.y + max(0, (area.h - h - post - flag) // 2) + flag
    r = x + w - 1
    b = y + h - 1
    c = 3 if small else 6  # how far the round top comes down
    pygame.draw.lines(
        s,
        ink,
        False,
        [
            (x, b),
            (x, y + c),
            (x + c // 2, y + c // 3),
            (x + c, y),
            (r - c, y),
            (r - c // 2, y + c // 3),
            (r, y + c),
            (r, b),
        ],
        1 if small else 2,
    )
    pygame.draw.line(s, ink, (x, b), (r, b), 1 if small else 2)
    door = x + (8 if small else 12)
    pygame.draw.lines(s, ink, False, [(x + c, y), (door - 2, y + c // 3), (door, y + c), (door, b)])
    s.fill(ink, (x + 3, y + h // 2, 3, 1 if small else 2))
    s.fill(ink, (x + w // 2 - 2, b + 1, 5, post))
    at = r - (9 if small else 11)
    if up:
        s.fill(ink, (at, y - flag, 2, flag + h // 2))
        s.fill(ink, (at + 2, y - flag, 6, 4 if small else 5))
    else:
        s.fill(ink, (at - 8, y + h // 2, 10, 2))
        s.fill(ink, (at - 8, y + h // 2, 4, 4 if small else 5))
