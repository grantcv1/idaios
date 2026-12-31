"""EDFONT's work: a font, the character that is being drawn, and the commands.

The commands are those of Domain/OS's edfont, from its manual page.  A click or a drag
in the window (``dm/glyphpane.py``) types one of them, so the transcript has everything
that was done, and SOURCE can do it again.  Points are counted from the upper left
corner of the cell, 0 0; the manual page doesn't say where Apollo counted from.
"""

from __future__ import annotations

import math
import os
from collections import deque
from collections.abc import Callable
from pathlib import Path

from .. import SYS_DIR, bdf, dots
from . import dirtypes

PROMPT = 'Edfont> '
UNDOES = 10  # changes to each character, as in Apollo's
DEEPEST = 5  # SOURCE files that call each other
LONGEST = 1_000_000  # characters in one

USAGE = {
    'box': 'box x1 y1 x2 y2',
    'circle': 'circle x y radius',
    'close': 'close [-save | -nosave]',
    'copy': 'copy character [fontfile]',
    'cut': 'cut x1 y1 x2 y2 [-keep]',
    'delete': 'delete',
    'grid': 'grid on | off',
    'help': 'help [command]',
    'line': 'line x1 y1 x2 y2 [x3 y3 ...]',
    'metrics': 'metrics on | off',
    'next': 'next',
    'open': 'open fontfile  or  open -new width height fontfile',
    'paste': 'paste x y',
    'pixel': 'pixel x y [x y ...]',
    'previous': 'previous',
    'quit': 'quit [-save | -nosave]',
    'rotate': 'rotate degrees',
    'save': 'save [fontfile]',
    'select': 'select character',
    'set': 'set fill=pattern  or  set mask=operation',
    'source': 'source file',
    'undo': 'undo',
    'unzoom': 'unzoom',
    'zoom': 'zoom x1 y1 x2 y2',
}


class EditError(Exception):
    pass


class Quit(Exception):
    pass


def sys_fonts() -> Path:
    return SYS_DIR / 'DM' / 'FONTS'


def own_fonts() -> Path:
    return Path(os.path.expanduser('~')) / 'user_data' / 'fonts'


def standard_for(path: Path) -> Path | None:
    """The font of IdaiOS's own that a file is, or goes over."""
    std = sys_fonts() / path.name.upper()
    return std if path.parent in (sys_fonts(), own_fonts()) and std.is_file() else None


class TypeIcon(bdf.Font):
    """The picture of a directory type (see ``dirtypes.py``), as a font of one character.
    Its file isn't BDF but has a letter for each dot."""

    CH = 'i'

    @classmethod
    def read(cls, text: str) -> TypeIcon:
        w, h = dirtypes.ICON
        rows = [
            int(''.join('01'[c == '#'] for c in line.ljust(w)), 2)
            for line in dirtypes.icon_rows(text.splitlines())
        ]
        return cls(w, h, glyphs={cls.CH: rows + [0] * (h - len(rows))})

    def text(self) -> str:
        return ''.join(
            ''.join('.#'[bits >> x & 1] for x in reversed(range(self.w))) + '\n'
            for bits in self.glyphs[self.CH]
        )


def is_type_icon(path: Path) -> bool:
    return path.name == 'icon' and (path.parent / 'type').is_file()


def character(word: str) -> str:
    """A character as edfont takes it: itself, or its number."""
    try:
        if word[:2].lower() == '0x':
            return chr(int(word[2:], 16))
        if word.isascii() and word.isdigit():
            return chr(int(word, 8 if word[0] == '0' else 10))
    except (ValueError, OverflowError):
        raise EditError(f'"{word}" is not the number of a character') from None
    if len(word) != 1:
        raise EditError(f'"{word}" is not one character.  0x41, 0101 and 65 are all A')
    return word


def spelled(ch: str) -> str:
    """What to type for a character."""
    plain = ch.isascii() and ch.isprintable() and not ch.isspace() and not ch.isdigit()
    return ch if plain else f'0x{ord(ch):x}'


def ints(words: list[str]) -> list[int]:
    try:
        return [int(w) for w in words]
    except ValueError:
        raise EditError('a whole number is needed there') from None


class Editor:
    """Everything but the window and the prompt."""

    def __init__(self, place: Callable[[str], str], say: Callable[[str], None]) -> None:
        self.place, self.say = place, say  # a pathname as Linux has it; and a line to show
        self.font: bdf.Font | None = None
        self.path = Path()
        self.standard: bdf.Font | None = None  # when this is the user's own over ours
        self.ch = ' '
        self.saved: dict[str, list[int]] = {}
        self.before: dict[str, deque] = {}
        self.fill, self.mask = 'outline', 'src ^ dst'
        self.grid = self.metrics = True
        self.zooms: list[tuple[int, int, int, int]] = []
        self.clip: list[list[int]] = []  # rows of dots that CUT took
        self.deep = 0

    # ------------------------------------------------------------------ the font
    @property
    def changed(self) -> bool:
        return self.font is not None and self.font.glyphs != self.saved

    def having(self) -> bdf.Font:
        if self.font is None:
            raise EditError('no font is open')
        return self.font

    def rows(self) -> list[int]:
        """The character as it is: a copy, blank if the font hasn't got it."""
        font = self.having()
        return list(font.glyphs.get(self.ch, [0] * font.h))

    def find(self, name: str) -> Path:
        """A bare name is looked for here, and then among the DM's fonts."""
        path = Path(self.place(name))
        if '/' not in name and not path.exists():
            for folder, there in ((sys_fonts(), name.upper()), (own_fonts(), name)):
                if (folder / there).exists():
                    return folder / there
        return path

    @staticmethod
    def read(path: Path) -> bdf.Font:
        try:
            if is_type_icon(path):  # a type may have none yet
                return TypeIcon.read(path.read_text(encoding='utf-8') if path.exists() else '')
            return bdf.parse(path.read_text(encoding='utf-8'))
        except UnicodeDecodeError:
            raise EditError(f'"{path.name}" is not a font in BDF') from None
        except bdf.FontError as exc:
            raise EditError(f'"{path.name}": {exc}') from None

    def open_font(self, name: str) -> None:
        path = self.find(name)
        std = standard_for(path)
        standard = None
        if std:
            standard, font = self.read(std), self.read(std)
            path = own_fonts() / std.name.lower()
            if path.exists():
                own = self.read(path)
                if (own.w, own.h) != (font.w, font.h):
                    raise EditError(
                        f'your own {path.name} is {own.w} by {own.h} dots, not {font.w} by {font.h}'
                    )
                font.glyphs.update(own.glyphs)
        else:
            font = self.read(path)
        self.take(font, path, standard)

    def take(self, font: bdf.Font, path: Path, standard: bdf.Font | None = None) -> None:
        self.font, self.path, self.standard = font, path, standard
        self.saved = {ch: list(rows) for ch, rows in font.glyphs.items()}
        self.before, self.zooms = {}, []
        self.ch = min(font.glyphs, default='A')

    def write(self, path: Path) -> None:
        """The whole font; or, over a standard one, only what differs from it."""
        font = self.having()
        out = font
        if self.standard and path == self.path:
            theirs = self.standard.glyphs
            out = bdf.new(font.w, font.h)
            out.x, out.y = font.x, font.y
            out.glyphs = {c: r for c, r in font.glyphs.items() if r != theirs.get(c)}
            if not out.glyphs:  # all as it came: nothing of one's own is left
                path.unlink(missing_ok=True)
                self.saved = {c: list(r) for c, r in font.glyphs.items()}
                return
        if path.parent == own_fonts():
            path.parent.mkdir(parents=True, exist_ok=True)
        real = Path(os.path.realpath(path))  # a link stays one
        part = real.with_name(real.name + '.new')
        try:
            part.write_text(out.text(), encoding='utf-8')
            if real.exists():
                part.chmod(real.stat().st_mode & 0o777)
            os.replace(part, real)
        finally:
            part.unlink(missing_ok=True)
        if path == self.path:
            self.saved = {c: list(r) for c, r in font.glyphs.items()}

    def leave(self, words: list[str], verb: str) -> None:
        """What CLOSE and QUIT have in common."""
        option = words[0].lower() if words else ''
        if len(words) > 1 or option not in ('', '-save', '-nosave'):
            raise EditError(f'say {USAGE[verb]}')
        if self.changed:
            if not option:
                raise EditError(f'the font has changed: {verb} -save, or {verb} -nosave')
            if option == '-save':
                self.do_save([])

    # ------------------------------------------------------------------ changing a character
    def change(self, rows: list[int] | None) -> None:
        """Every change goes through here, so that UNDO can take it back."""
        font = self.having()
        was = font.glyphs.get(self.ch)
        if rows == was:
            return
        self.before.setdefault(self.ch, deque(maxlen=UNDOES)).append(was)
        if rows is None:
            del font.glyphs[self.ch]
        else:
            font.glyphs[self.ch] = rows

    def draw(self, shape: dots.Dots) -> None:
        font, rows, mask = self.having(), self.rows(), dots.MASKS[self.mask]
        for (x, y), src in shape.items():
            if 0 <= x < font.w and 0 <= y < font.h:
                at = font.w - 1 - x
                dst = rows[y] >> at & 1
                rows[y] = rows[y] & ~(1 << at) | (mask(src, dst) & 1) << at
        if any(rows) or self.ch in font.glyphs:
            self.change(rows)

    def points(self, words: list[str], verb: str, most: int | None = None) -> list[tuple[int, int]]:
        v = ints(words)
        if len(v) % 2 or not v or (most and len(v) != most):
            raise EditError(f'say {USAGE[verb]}')
        self.near(v)
        return list(zip(v[::2], v[1::2]))

    def near(self, values: list[int]) -> None:
        """Dots may fall outside the cell, but not so far that drawing takes for ever."""
        self.having()
        if any(abs(v) > 2 * bdf.MOST for v in values):
            raise EditError('that is too far outside the character')

    def region(self, words: list[str], verb: str) -> tuple[int, int, int, int]:
        """The corners of a rectangle, sorted, and inside the cell."""
        (a, b), (c, d) = self.points(words, verb, 4)
        font = self.having()
        x, x2 = max(0, min(a, c)), min(font.w - 1, max(a, c))
        y, y2 = max(0, min(b, d)), min(font.h - 1, max(b, d))
        if x > x2 or y > y2:
            raise EditError('that is outside the character')
        return x, y, x2, y2

    def do_pixel(self, words: list[str]) -> None:
        self.draw(dict.fromkeys(self.points(words, 'pixel'), 1))

    def do_line(self, words: list[str]) -> None:
        points = self.points(words, 'line')
        if len(points) < 2:
            raise EditError(f'say {USAGE["line"]}')
        self.draw(dots.line(points))

    def do_box(self, words: list[str]) -> None:
        a, b = self.points(words, 'box', 4)
        self.draw(dots.box(*a, *b, self.fill))

    def do_circle(self, words: list[str]) -> None:
        v = ints(words)
        if len(v) != 3 or v[2] < 0:
            raise EditError(f'say {USAGE["circle"]}')
        self.near(v)
        self.draw(dots.circle(*v, self.fill))

    def do_cut(self, words: list[str]) -> None:
        keep = [w.lower() for w in words[-1:]] == ['-keep']
        x, y, x2, y2 = self.region(words[:-1] if keep else words, 'cut')
        rows, right = self.rows(), self.having().w - 1
        self.clip = [
            [rows[j] >> (right - i) & 1 for i in range(x, x2 + 1)] for j in range(y, y2 + 1)
        ]
        if not keep and self.ch in self.having().glyphs:
            gone = sum(1 << (right - i) for i in range(x, x2 + 1))
            self.change([r & ~gone if y <= j <= y2 else r for j, r in enumerate(rows)])

    def do_paste(self, words: list[str]) -> None:
        ((x, y),) = self.points(words, 'paste', 2)
        if not self.clip:
            raise EditError('nothing has been cut yet')
        self.draw(
            {(x + i, y + j): src for j, row in enumerate(self.clip) for i, src in enumerate(row)}
        )

    def do_copy(self, words: list[str]) -> None:
        if not words:
            raise EditError(f'say {USAGE["copy"]}')
        font, ch = self.having(), character(words[0])
        other = self.read(self.find(' '.join(words[1:]))) if len(words) > 1 else font
        if ch not in other.glyphs:
            raise EditError(f'there is no {spelled(ch)} in that font')
        rows = other.glyphs[ch]
        if (other.w, other.h) != (font.w, font.h):
            # from the left and up from the baseline, as text would have it
            down = (font.h + font.y) - (other.h + other.y)
            moved = [0] * font.h
            for j, bits in enumerate(rows):
                if bits and 0 <= j + down < font.h:
                    by = font.w - other.w + font.x - other.x
                    moved[j + down] = (bits << by if by >= 0 else bits >> -by) & (1 << font.w) - 1
            lost = sum(b.bit_count() for b in rows) - sum(b.bit_count() for b in moved)
            rows = moved
            if lost:
                self.say(f'{lost} dots had no room here.  UNDO puts back what there was.')
        self.change(list(rows))

    def do_delete(self, words: list[str]) -> None:
        font = self.having()
        if self.ch not in font.glyphs:
            raise EditError(f'there is no {spelled(self.ch)} in this font')
        std = self.standard.glyphs.get(self.ch) if self.standard else None
        if std is not None:
            if std == font.glyphs[self.ch]:
                raise EditError(f'{spelled(self.ch)} is one of the standard ones, and stays')
            self.say(f'{spelled(self.ch)} is the standard one again.')
        self.change(None if std is None else list(std))

    def do_rotate(self, words: list[str]) -> None:
        if len(words) != 1:
            raise EditError(f'say {USAGE["rotate"]}')
        (degrees,) = ints(words)
        font, rows = self.having(), self.rows()
        black = {
            (x, y) for y in range(font.h) for x in range(font.w) if rows[y] >> font.w - 1 - x & 1
        }
        turned = turn(black, degrees % 360)
        out = [0] * font.h
        for x, y in turned:
            if 0 <= x < font.w and 0 <= y < font.h:
                out[y] |= 1 << font.w - 1 - x
        lost = len(turned) - sum(bits.bit_count() for bits in out)
        if black:
            self.change(out)
        if lost:
            self.say(f'{lost} dots had no room here.  UNDO puts back what there was.')

    def do_undo(self, words: list[str]) -> None:
        font, stack = self.having(), self.before.get(self.ch)
        if not stack:
            raise EditError('there is nothing to undo in this character')
        was = stack.pop()
        if was is None:
            font.glyphs.pop(self.ch, None)
        else:
            font.glyphs[self.ch] = was

    # ------------------------------------------------------------------ files and characters
    def do_open(self, words: list[str]) -> None:
        if not words:
            raise EditError(f'say {USAGE["open"]}')
        if self.changed:
            raise EditError('the font has changed: close -save, or close -nosave, comes first')
        if words[0].lower() != '-new':
            self.open_font(' '.join(words))
            return
        if len(words) < 4:
            raise EditError(f'say {USAGE["open"]}')
        w, h = ints(words[1:3])
        path = Path(self.place(' '.join(words[3:])))
        if path.exists() or standard_for(path):
            raise EditError(f'"{path.name}" is there already')
        if is_type_icon(path):
            raise EditError('that is the icon of a directory type: OPEN it without -NEW')
        self.take(bdf.new(w, h), path)

    def do_save(self, words: list[str]) -> None:
        self.having()
        path = Path(self.place(' '.join(words))) if words else self.path
        if words and path != self.path:
            if standard_for(path):
                raise EditError('that is the name of a standard font.  Copy characters into it')
            if path.exists():
                raise EditError(f'"{path.name}" is there already')
        if not self.font.glyphs:
            raise EditError('there is nothing in this font yet')
        if (SYS_DIR / 'TYPES') in path.parents:
            raise EditError(
                f'type {path.parent.name} comes with IdaiOS, and stays.  Copy it into '
                '~/user_data/types with CPT, and draw in the copy'
            )
        self.write(path)
        self.say(f'Saved in {self.show(path)}.')

    show: Callable[[Path], str] = staticmethod(str)  # a pathname as Aegis has it

    def do_close(self, words: list[str]) -> None:
        self.having()
        self.leave(words, 'close')
        self.font, self.standard, self.zooms = None, None, []

    def do_quit(self, words: list[str]) -> None:
        self.leave(words, 'quit')
        raise Quit

    def do_select(self, words: list[str]) -> None:
        self.having()
        if len(words) != 1:
            raise EditError(f'say {USAGE["select"]}')
        ch = character(words[0])
        if isinstance(self.font, TypeIcon) and ch != self.ch:
            raise EditError('the icon of a directory type is one picture')
        self.ch = ch
        if self.ch not in self.font.glyphs:
            self.say(f'{spelled(self.ch)} is not in this font yet.  Draw it, and it is.')

    def step(self, by: int) -> None:
        there = sorted({*self.having().glyphs, self.ch})
        self.ch = there[(there.index(self.ch) + by) % len(there)]

    def do_next(self, words: list[str]) -> None:
        self.step(1)

    def do_previous(self, words: list[str]) -> None:
        self.step(-1)

    # ------------------------------------------------------------------ how it is shown
    def do_set(self, words: list[str]) -> None:
        name, eq, value = ' '.join(words).partition('=')
        name, value = name.strip().lower(), ' '.join(value.split())
        table = {'fill': dots.FILLS, 'mask': dots.MASKS}.get(name)
        if not words:
            self.say(f'fill={self.fill}\nmask={self.mask}')
        elif table is None or not eq:
            raise EditError(f'say {USAGE["set"]}')
        elif value not in table:
            raise EditError(f'{name} is one of: {", ".join(table)}')
        else:
            setattr(self, name, value)

    def switch(self, words: list[str], verb: str) -> None:
        if [w.lower() for w in words] not in (['on'], ['off']):
            raise EditError(f'say {USAGE[verb]}')
        setattr(self, verb, words[0].lower() == 'on')

    def do_grid(self, words: list[str]) -> None:
        self.switch(words, 'grid')

    def do_metrics(self, words: list[str]) -> None:
        self.switch(words, 'metrics')

    def do_zoom(self, words: list[str]) -> None:
        self.zooms.append(self.region(words, 'zoom'))

    def do_unzoom(self, words: list[str]) -> None:
        if not self.zooms:
            raise EditError('the whole character is in view')
        self.zooms.pop()

    # ------------------------------------------------------------------ lines
    def do_source(self, words: list[str]) -> None:
        if not words:
            raise EditError(f'say {USAGE["source"]}')
        with open(self.place(' '.join(words)), encoding='utf-8', errors='replace') as f:
            lines = f.read(LONGEST).split('\n')
        # in a piece cut out of a transcript, what has no prompt was said, not typed
        if any(line.startswith(PROMPT) for line in lines):
            lines = [line[len(PROMPT) :] for line in lines if line.startswith(PROMPT)]
        if self.deep >= DEEPEST:
            raise EditError('the SOURCE files call each other')
        self.deep += 1
        try:
            for line in lines:
                if line.strip() and not line.lstrip().startswith('#'):
                    self.say(PROMPT + line.strip())
                    if not self.command(line):
                        raise EditError(f'{" ".join(words)} stopped there')
        finally:
            self.deep -= 1

    def do_help(self, words: list[str]) -> None:
        if words and words[0].lower() in USAGE:
            self.say(USAGE[words[0].lower()])
        else:
            self.say('\n'.join(USAGE.values()))

    def command(self, line: str) -> bool:
        """Do one line.  False if it didn't work."""
        name, *words = line.split() or ['']
        if not name:
            return True
        try:
            if name.lower() not in USAGE:
                raise EditError(f'"{name}" - not an edfont command.  HELP lists them')
            getattr(self, f'do_{name.lower()}')(words)
            return True
        except (EditError, bdf.FontError) as exc:
            self.say(f'?(edfont) {exc}')
        except OSError as exc:
            what = f': "{self.show(Path(exc.filename))}"' if exc.filename else ''
            self.say(f'?(edfont) {exc.strerror or exc}{what}')
        return False

    def state(self) -> dict:
        """What the window shows."""
        out: dict = {
            'file': self.path.name if self.font else '',
            'fill': self.fill,
            'mask': self.mask,
            'grid': self.grid,
            'metrics': self.metrics,
            'clip': [len(self.clip[0]), len(self.clip)] if self.clip else None,
            'changed': self.changed,
        }
        if self.font:
            f = self.font
            out |= {
                'w': f.w,
                'h': f.h,
                'left': -f.x,  # the origin, from the upper left corner
                'base': f.h + f.y,
                'ch': ord(self.ch),
                'there': self.ch in f.glyphs,
                'rows': [f'{bits:x}' for bits in self.rows()],
                'zoom': list(self.zooms[-1]) if self.zooms else None,
            }
        return out


def turn(black: set[tuple[int, int]], degrees: int) -> set[tuple[int, int]]:
    """Dots turned clockwise about the middle of what they take up."""
    if not black or not degrees:
        return black
    xs, ys = [x for x, _ in black], [y for _, y in black]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    if degrees % 90 == 0:  # exact: each dot has one place to go to
        cos, sin = {90: (0, 1), 180: (-1, 0), 270: (0, -1)}[degrees]
        return {
            (
                math.floor(cx + (x - cx) * cos - (y - cy) * sin),
                math.floor(cy + (x - cx) * sin + (y - cy) * cos),
            )
            for x, y in black
        }
    a = math.radians(degrees)
    cos, sin = math.cos(a), math.sin(a)
    r = math.ceil(math.hypot(max(xs) - cx, max(ys) - cy)) + 1
    # from where each dot would have come, so that no holes are left
    return {
        (x, y)
        for x in range(math.floor(cx) - r, math.ceil(cx) + r + 1)
        for y in range(math.floor(cy) - r, math.ceil(cy) + r + 1)
        if (
            round(cx + (x - cx) * cos + (y - cy) * sin),
            round(cy - (x - cx) * sin + (y - cy) * cos),
        )
        in black
    }
