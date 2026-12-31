"""Bitmap fonts in BDF, the text format of X11: reading, changing and writing them.

What isn't understood here (properties, names, spacing) is kept as it was, so a font
from somewhere else survives a visit to EDFONT, and a diff shows only what was drawn.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: The biggest cell that a font may ask for.  A mistyped size mustn't fill the memory.
MOST = 256


class FontError(Exception):
    pass


@dataclass
class Font:
    w: int  # the cell that every character has room in: FONTBOUNDINGBOX
    h: int
    x: int = 0  # from the origin to the cell's left edge,
    y: int = 0  # and up to its lower one; below the baseline is negative
    glyphs: dict[str, list[int]] = field(default_factory=dict)
    # rows from the top of the cell; the left dot is the high bit
    head: list[str] = field(default_factory=list)  # the file down to CHARS
    was: dict[str, tuple[list[int], list[str]]] = field(default_factory=dict)
    # the rows a character came with, and its lines
    nameless: list[str] = field(default_factory=list)  # characters without a place, at -1

    def dot(self, ch: str, x: int, y: int) -> int:
        return self.glyphs[ch][y] >> (self.w - 1 - x) & 1

    def text(self) -> str:
        """The font as a BDF file."""
        head = self.head or [
            'STARTFONT 2.1',
            f'FONT -idaios-new-medium-r-normal--{self.h}-{self.h * 10}-72-72-c-{self.w * 10}'
            '-iso10646-1',
            f'SIZE {self.h} 72 72',
            f'FONTBOUNDINGBOX {self.w} {self.h} {self.x} {self.y}',
            'STARTPROPERTIES 2',
            f'FONT_ASCENT {max(0, self.h + self.y)}',
            f'FONT_DESCENT {max(0, -self.y)}',
            'ENDPROPERTIES',
        ]
        count = len(self.glyphs) + sum(s.startswith('STARTCHAR') for s in self.nameless)
        out = [*head, f'CHARS {count}', *self.nameless]
        for ch in sorted(self.glyphs):
            rows, lines = self.was.get(ch, (None, None))
            out += lines if rows == self.glyphs[ch] else self._block(ch, lines)
        return '\n'.join([*out, 'ENDFONT']) + '\n'

    def _block(self, ch: str, lines: list[str] | None) -> list[str]:
        """A character that was drawn here, with what else its lines said."""
        head = [
            f'STARTCHAR U+{ord(ch):04X}',
            f'ENCODING {ord(ch)}',
            f'SWIDTH {self.w * 1000 // self.h} 0',
            f'DWIDTH {self.w} 0',
        ]
        if lines:
            at = next(i for i, s in enumerate(lines) if s.split()[:1] == ['BITMAP'])
            head = [s for s in lines[:at] if s.split()[:1] != ['BBX']]
        wide = -(-self.w // 8) * 8
        return [
            *head,
            f'BBX {self.w} {self.h} {self.x} {self.y}',
            'BITMAP',
            *(f'{bits << (wide - self.w):0{wide // 4}X}' for bits in self.glyphs[ch]),
            'ENDCHAR',
        ]


def new(w: int, h: int) -> Font:
    if not (1 <= w <= MOST and 1 <= h <= MOST):
        raise FontError(f'a character is 1 to {MOST} dots wide and high')
    return Font(w, h)


def _box(words: list[str]) -> tuple[int, int, int, int]:
    w, h, x, y = (int(v) for v in words)
    if not (0 <= w <= MOST and 0 <= h <= MOST and abs(x) <= MOST and abs(y) <= MOST):
        raise ValueError('a size is out of range')
    return w, h, x, y


def parse(text: str) -> Font:
    """A font from the text of a BDF file."""
    font = None
    head: list[str] = []
    n = 0
    try:
        lines = iter(enumerate(text.splitlines(), 1))
        for n, line in lines:
            word, *rest = line.split() or ['']
            if word == 'FONTBOUNDINGBOX':
                font = Font(*_box(rest))
                if not font.w or not font.h:
                    raise ValueError('a size is out of range')
            if word == 'STARTCHAR':
                if font is None:
                    raise ValueError('FONTBOUNDINGBOX has to come first')
                n = _character(font, [line], lines, n)
            elif word == 'ENDFONT':
                break
            elif word != 'CHARS' and not (font and (font.glyphs or font.nameless)):
                head.append(line)
    except StopIteration:
        raise FontError('it ends in the middle of a character') from None
    except _At as exc:
        raise FontError(f'line {exc.n}: {exc}') from None
    except (ValueError, IndexError, OverflowError) as exc:
        raise FontError(f'line {n}: {exc}') from None
    if font is None or not font.glyphs:
        raise FontError('not a BDF font')
    font.head = head
    return font


class _At(ValueError):
    def __init__(self, n: int, why: Exception) -> None:
        super().__init__(str(why))
        self.n = n


def _character(font: Font, block: list[str], lines, n: int) -> int:
    """Read on to ENDCHAR.  Returns the number of the last line."""
    box, code, rows = (0, 0, 0, 0), -1, None
    while True:
        n, line = next(lines)
        block.append(line)
        word, *rest = line.split() or ['']
        try:
            if word == 'ENCODING':
                code = int(rest[0])
                chr(max(code, 0))
            elif word == 'BBX':
                box = _box(rest)
            elif word == 'BITMAP':
                rows = []
                for _ in range(box[1]):
                    n, line = next(lines)
                    block.append(line)
                    rows.append(_dots(line.strip(), box[0]))
                rows = _in_cell(font, rows, box)
            elif word == 'ENDCHAR':
                break
        except (ValueError, IndexError, OverflowError) as exc:
            raise _At(n, exc) from None
    if rows is None:
        raise _At(n, ValueError('a character without BITMAP'))
    if code >= 0:
        font.glyphs[chr(code)] = rows
        font.was[chr(code)] = (list(rows), block)
    else:
        font.nameless += block
    return n


def _dots(digits: str, w: int) -> int:
    room = len(digits) * 4
    if room < w:
        raise ValueError('a row is too short')
    return int(digits, 16) >> (room - w) if w else 0


def _in_cell(font: Font, rows: list[int], box: tuple) -> list[int]:
    """The rows of a character, which may be cut close, in the font's whole cell."""
    w, h, x, y = box
    left, top = x - font.x, font.h + font.y - h - y
    if not w or not h:  # a space may have no dots at all
        return [0] * font.h
    if left < 0 or top < 0 or left + w > font.w or top + h > font.h:
        raise ValueError('a character is bigger than FONTBOUNDINGBOX')
    out = [0] * font.h
    out[top : top + h] = [bits << (font.w - left - w) for bits in rows]
    return out
