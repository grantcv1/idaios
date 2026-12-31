"""CALC: a pocket calculator in a window, with keys to click or type.

After xcalc, the one of the X Window System, which in turn was after the scientific
calculators that students had around 1980.  Where the keys are, and the letters for
them, are xcalc's as far as it had them; the drawing is ours.  The arithmetic is in
``calculator.py``.

COPY, PASTE, UNDO, LINE DEL and the rest are the DM's own keys, and do here what they
do in a pad.
"""

from __future__ import annotations

import re
from decimal import Decimal

import pygame

from .calculator import DIGITS, Calculator
from .commands import DMError
from .editpad import Pad
from .script import Command
from .viewer import AS_USUAL
from .window import EditWindow

#: The keys from the top left, as (what the arithmetic calls it, what is on it).
KEYS = (
    (('recip', '1/x'), ('x2', 'x²'), ('sqrt', '√x'), ('clear', 'CE/C'), ('ac', 'AC')),
    (('inv', 'INV'), ('sin', 'sin'), ('cos', 'cos'), ('tan', 'tan'), ('drg', 'DRG')),
    (('percent', '%'), ('ee', 'EE'), ('log', 'log'), ('ln', 'ln'), ('^', 'y^x')),
    (('pi', 'π'), ('fact', 'x!'), ('(', '('), (')', ')'), ('/', '÷')),
    (('sto', 'STO'), ('7', '7'), ('8', '8'), ('9', '9'), ('*', '×')),
    (('rcl', 'RCL'), ('4', '4'), ('5', '5'), ('6', '6'), ('-', '-')),
    (('sum', 'SUM'), ('1', '1'), ('2', '2'), ('3', '3'), ('+', '+')),
    (('exc', 'EXC'), ('0', '0'), ('.', '.'), ('sign', '±'), ('=', '=')),
)
#: What to type for a key.  The memory has capitals.
LETTERS = {
    **{c: c for c in '0123456789.+-*/()=^'},
    ',': '.',  # on the keypads of half of Europe
    '%': 'percent',
    '!': 'fact',
    ' ': 'clear',
    'a': 'ac',
    'c': 'cos',
    'd': 'drg',
    'e': 'ee',
    'g': 'log',
    'i': 'inv',
    'l': 'ln',
    'n': 'sign',
    'p': 'pi',
    'q': 'x2',
    'r': 'sqrt',
    's': 'sin',
    't': 'tan',
    'v': 'recip',
    'y': '^',
    'S': 'sto',
    'R': 'rcl',
    'M': 'sum',
    'X': 'exc',
}
KEYPAD = {f'NP{c}': c for c in '0123456789.+-*/'} | {'NPE': '=', 'ESC': 'clear'}
#: These are drawn light, and the functions dark.
LIGHT = frozenset('0123456789.+-*/=') | {'sign'}

#: DM commands that are a key here, and those about a cursor in text, which do nothing.
AS_KEYS = {'EN': '=', 'EE': 'back', 'ED': 'back'}
NOTHING_TO_DO = frozenset(
    'AU AD AL AR TL TR TT TB PT PB PP PV PH TH THL COMPLETE ECHO TOW TI EI RO DR'.split()
)
MOST_UNDONE = 100
LONGEST_SUM = 1000  # characters that PASTE takes

_PASTED = re.compile(
    r'\s*(\d[\d,]*\.?\d*(?:[Ee][-+]?\d+)?|\.\d+(?:[Ee][-+]?\d+)?|\*\*|[-+*/()=^%×÷−])'
)
_SAME = {'**': '^', '×': '*', '÷': '/', '−': '-', '%': 'percent'}

#: The seven bars of a digit: across at the top, middle and bottom, and the uprights
#: at the upper left, upper right, lower left and lower right.
BARS = {
    '0': 'tb1234',
    '1': '24',
    '2': 'tmb23',
    '3': 'tmb24',
    '4': 'm124',
    '5': 'tmb14',
    '6': 'tmb134',
    '7': 't24',
    '8': 'tmb1234',
    '9': 'tmb124',
    '-': 'm',
    'E': 'tmb13',
    'r': 'm3',
    'o': 'mb34',
}
CELLS = DIGITS + 4  # a sign, the digits, and the power with its sign


class CalcWindow(EditWindow):
    """To everything that isn't in this file, a read-only pad with nothing in it."""

    def __init__(self) -> None:
        super().__init__(Pad('edit', [''], readonly=True, title='Calculator'))
        self.calc = Calculator()
        self.before: list[Calculator] = []  # for UNDO
        self.undone: list[Calculator] = []  # and REDO
        self.held = ''  # the key that is down

    def answers_to(self, name: str) -> bool:
        return name.lower() == 'calc' or super().answers_to(name)

    def icon_label(self) -> str:
        return 'CALC'

    # -------------------------------------------------------------- keys
    def keep(self) -> None:
        self.before.append(self.calc.copy())
        del self.before[:-MOST_UNDONE]
        self.undone.clear()

    def press(self, key: str) -> None:
        self.keep()
        self.calc.press(key)
        self.held = key

    def undo(self) -> None:
        if not self.before:
            raise DMError('There is nothing to undo.')
        self.undone.append(self.calc)
        self.calc = self.before.pop()

    def redo(self) -> None:
        if not self.undone:
            raise DMError('There is nothing to redo.')
        self.before.append(self.calc)
        self.calc = self.undone.pop()

    def paste(self, text: str) -> None:
        """A number, or a sum such as 12 * (3 + 4.5)."""
        keys = pasted(text)
        self.keep()
        for key in keys:
            if isinstance(key, Decimal):
                self.calc.number(key)
            else:
                self.calc.press(key)

    # -------------------------------------------------------------- where things are
    @staticmethod
    def places(
        area: pygame.Rect, ch: int
    ) -> tuple[pygame.Rect, list[tuple[str, str, pygame.Rect]]]:
        """The display, and each key with what is on it.  ``area`` is all below the
        legend, and ``ch`` the height of a character."""
        gap = 3
        area = area.inflate(-2 * gap, -2 * gap)
        display = pygame.Rect(area.x, area.y, area.w, ch + max(ch + 8, area.h // 9) + 6)
        top = display.bottom + gap
        across = [area.x + (area.w + gap) * i // 5 for i in range(6)]
        down = [top + (area.bottom + gap - top) * i // len(KEYS) for i in range(len(KEYS) + 1)]
        return display, [
            (
                key,
                label,
                pygame.Rect(
                    across[i], down[n], across[i + 1] - across[i] - gap, down[n + 1] - down[n] - gap
                ),
            )
            for n, row in enumerate(KEYS)
            for i, (key, label) in enumerate(row)
        ]

    # -------------------------------------------------------------- drawing
    def look(self) -> tuple:
        return (*self.calc.shown(), *self.calc.signs(), self.held)

    def draw(self, dm, area: pygame.Rect, ink: tuple, paper: tuple) -> None:
        s, f = dm.screen, dm.font
        display, keys = self.places(area, f.h)
        glass, lit = dm.pal.led
        pygame.draw.rect(s, glass, display)
        pygame.draw.rect(s, ink, display, 1)
        x = display.x + 4 + 2 * f.w  # after the cursor
        f.draw(s, x, display.y + 3, '  '.join(self.calc.signs()), lit)
        if self is dm.cur and dm.focus == 'pad' and dm.cursor_was_lit:
            pygame.draw.rect(s, lit, (display.x + 4, display.y + 3, f.w, f.h))
        digits = pygame.Rect(display.x + 4, display.y + f.h + 6, display.w - 8, 0)
        digits.h = display.bottom - 5 - digits.y
        draw_digits(s, digits, *self.calc.shown(), lit)
        for key, label, r in keys:
            if (key == self.held) == (key in LIGHT):
                pygame.draw.rect(s, ink, r)
                color = paper
            else:
                pygame.draw.rect(s, ink, r, 1)
                color = ink
            draw_label(dm, r, label, color)


def pasted(text: str) -> list[str | Decimal]:
    """The keys that a pasted text stands for."""
    wrong = DMError("that isn't a number or a sum")
    keys: list[str | Decimal] = []
    at, text, minus = 0, text.strip(), False
    if len(text) > LONGEST_SUM:
        raise wrong

    def ended() -> bool:
        """Is there a number, or something in ( ), just before this?"""
        return bool(keys) and (
            isinstance(keys[-1], Decimal) or keys[-1] in (')', 'percent', 'sign')
        )

    while at < len(text):
        m = _PASTED.match(text, at)
        if not m:
            raise wrong
        word, at = m[1], m.end()
        if word[0].isdigit() or word[0] == '.':
            if ',' in word and not re.fullmatch(r'\d{1,3}(,\d{3})+(\.\d*)?', word):
                raise wrong
            if ended():
                raise wrong  # two numbers with nothing between them
            keys.append(Decimal(word.replace(',', '')))
            if minus:
                keys.append('sign')
            minus = False
            continue
        if minus:
            raise wrong
        word = _SAME.get(word, word)
        if word in '+-' and (not keys or keys[-1] in ('(', '+', '-', '*', '/', '^')):
            minus = word == '-'
        elif keys and word != '(' and not ended():
            raise wrong
        else:
            keys.append(word)
    if minus or not keys:
        raise wrong
    return keys


def draw_label(dm, r: pygame.Rect, label: str, color: tuple) -> None:
    """What is on a key.  The x of y^x stands a little higher."""
    f = dm.font
    text = label.replace('^', '')
    x, y = r.x + (r.w - len(text) * f.w + 1) // 2, r.y + (r.h - f.h + 1) // 2
    if '^' in label:
        base, power = label.split('^')
        f.draw(dm.screen, x, y + 1, base, color)
        f.draw(dm.screen, x + len(base) * f.w, y - 3, power, color)
    else:
        f.draw(dm.screen, x, y, text, color)


def draw_digits(s: pygame.Surface, area: pygame.Rect, number: str, power: str, lit: tuple) -> None:
    """The number at the right of its ten places, and the power of ten beside it."""
    cell = area.w // CELLS
    end = area.right - 3 * cell
    count = len(number.replace('.', ''))
    x = area.x if number == 'Error' else end - count * cell
    if number != 'Error' and '.' not in number:
        number += '.'  # the lamp for the point was always on in one of the places
    for c in number:
        if c == '.':
            draw_point(s, x - cell, area, cell, lit)
            continue
        draw_digit(s, pygame.Rect(x, area.y, cell, area.h), c, lit)
        x += cell
    x = area.right - len(power) * cell
    for c in power:
        draw_digit(s, pygame.Rect(x, area.y, cell, area.h), c, lit)
        x += cell


def draw_point(s: pygame.Surface, x: int, area: pygame.Rect, cell: int, lit: tuple) -> None:
    wide = max(2, cell // 8)
    s.fill(lit, (x + cell - wide, area.bottom - wide, wide, wide))


def draw_digit(s: pygame.Surface, r: pygame.Rect, c: str, lit: tuple) -> None:
    thick = max(1, r.w // 7)
    space = max(3, thick + 2)  # to the next one, with the point in it
    w = max(3, min(r.w - space, r.h * 2 // 3))
    left, right = r.right - space - w, r.right - space
    upper, middle, lower = r.y, r.y + (r.h - thick) // 2, r.bottom - thick
    bars = {
        't': (left + 1, upper, w - 2, thick),
        'm': (left + 1, middle, w - 2, thick),
        'b': (left + 1, lower, w - 2, thick),
        '1': (left, upper + 1, thick, middle - upper - 1),
        '2': (right - thick, upper + 1, thick, middle - upper - 1),
        '3': (left, middle + 1, thick, lower - middle - 1 + thick // 2),
        '4': (right - thick, middle + 1, thick, lower - middle - 1 + thick // 2),
    }
    for bar in BARS.get(c, ''):
        s.fill(lit, bars[bar])


def draw_calc_icon(s: pygame.Surface, area: pygame.Rect, ink: tuple) -> None:
    """The calculator, small: its display and four rows of keys."""
    h = area.h
    w = min(area.w, h * 3 // 4)
    r = pygame.Rect(area.x + (area.w - w) // 2, area.y, w, h)
    pygame.draw.rect(s, ink, r, 1)
    s.fill(ink, (r.x + 3, r.y + 3, w - 6, max(3, h // 5)))
    top = r.y + 3 + max(3, h // 5) + 2
    rows, step = 4, (w - 6 + 2) // 4
    for n in range(rows):
        y = top + (r.bottom - 1 - top) * n // rows
        for i in range(4):
            s.fill(ink, (r.x + 3 + i * step, y, max(1, step - 2), 2))


class Calculating:
    # Mixed into the DisplayManager, like Commands.

    @property
    def calc_window(self) -> CalcWindow | None:
        """The calculator, if the cursor is in it."""
        win = self.cur
        here = isinstance(win, CalcWindow) and self.focus == 'pad' and win.on_screen
        return win if here else None

    def cmd_calc(self, cmd: Command) -> None:
        """[region] CALC: the calculator, or back to it where it is."""
        if cmd.words:
            raise DMError('CALC takes nothing after it.  DCALC works out what you type')
        region = self.region_for(cmd)
        win = next((w for w in self.windows if isinstance(w, CalcWindow)), None)
        if win is None:
            self.add_window(CalcWindow(), region or self.calc_place())
        else:
            self.open_window(win)
            if region is not None:
                self.set_rect(win, region)
        self.dm_output = 'Type, or click the keys.  EXIT (F11) closes it.'

    def calc_place(self) -> pygame.Rect:
        """At the lower right, left of where the clock and the icons go."""
        a, f = self.win, self.font
        w, h = 5 * (5 * f.w + 13) + 7, self.legend_h + 9 * (f.h + 11) + f.h + 14
        beside = max(self.icon_w, a.w * 13 // 100) + 2 * self.margin
        return pygame.Rect(a.right - beside - w, a.bottom - h - a.h // 25, w, h)

    def calc_letter(self, ch: str) -> bool:
        """What is typed.  True if the cursor is in the calculator."""
        win = self.calc_window
        if win is None:
            return False
        key = LETTERS.get(ch) or LETTERS.get(ch.lower())
        if key:
            win.press(key)
            self.dm_output = ''
        else:
            self.dm_output = f'No key for {ch}.  HELP CALC has the letters.'
        return True

    def calc_pad(self, name: str) -> bool:
        """The numeric keypad types numbers here, and isn't DM keys.  Esc is CE/C."""
        win = self.calc_window
        if win is None or self.band or name not in KEYPAD:
            return False
        win.press(KEYPAD[name])
        self.dm_output = ''
        return True

    def calc_click(self, win: CalcWindow) -> None:
        self.show(win)
        self.drag = None
        for key, _, r in win.places(self.calc_area(win), self.font.h)[1]:
            if r.collidepoint(self.pointer):
                win.press(key)
                self.dm_output = ''

    def calc_area(self, win: CalcWindow) -> pygame.Rect:
        """The window below its legend."""
        legend = self.parts(win)[0]
        return pygame.Rect(legend.x, legend.bottom, legend.w, win.rect.bottom - 2 - legend.bottom)

    def calc_up(self) -> None:
        """The key or the button is up again."""
        for win in self.windows:
            if isinstance(win, CalcWindow):
                win.held = ''

    def calc_command(self, cmd: Command) -> bool:
        """A command while the cursor is in the calculator.  True if it was for that."""
        win, name = self.calc_window, cmd.name
        if win is None or name in AS_USUAL:
            return False
        if name in AS_KEYS:
            win.press(AS_KEYS[name])
            self.dm_output = ''
        elif name in ('XC', 'XD'):
            if '-HERE' not in cmd.options:  # LINE DEL only clears, like CE/C
                self._store(cmd, win.calc.text())
                self.dm_output = f'Copied {win.calc.text()}.'
            if name == 'XD':
                win.press('clear')
        elif name == 'XP':
            win.paste(self._to_paste(cmd))
            self.dm_output = ''
        elif name == 'UNDO':
            win.undo()
        elif name == 'REDO':
            win.redo()
        elif name == '=':
            self.dm_output = win.calc.text()
        elif name not in NOTHING_TO_DO:
            if name and not hasattr(self, 'cmd_' + name.lower()):
                return False  # to be told that there is no such command
            raise DMError(f'{name or "a place"} is for text, and this is the calculator')
        self.dirty = True
        return True
