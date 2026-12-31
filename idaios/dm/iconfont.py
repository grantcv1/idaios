"""The icons' font: each picture is a character of it, as on an Apollo.

There, ``/sys/dm/fonts/icons`` was a font like any other, and the font editor drew
the icons too.  Ours are BDF files, a text format from X11: a changed dot shows in a
diff, and other font editors read them.  Small pictures don't shrink well, so there
is a font for each of the two sizes of icon.
"""

from __future__ import annotations

import os
from pathlib import Path

import pygame

from .. import SYS_DIR

# The characters that Apollo's own icon font had for the same things.
MAIL, CALC, FIGURES, NETWORK, QUESTION = '!', '$', '&', '+', '?'
# Apollo's list has nothing at these two.
LETTER, TREE = 'm', 't'

#: The biggest cell that a font may ask for.  A mistyped size mustn't fill the memory.
MOST = 256


class IconFontError(Exception):
    pass


class IconFont:
    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.glyphs: dict[str, list[int]] = {}  # rows from the top; the left dot is the high bit

    def __contains__(self, ch: str) -> bool:
        return ch in self.glyphs

    def draw(self, surf: pygame.Surface, area: pygame.Rect, ch: str, ink: tuple) -> None:
        """The character in the middle of the area."""
        x = area.x + (area.w - self.w) // 2
        y = area.y + (area.h - self.h) // 2
        for n, bits in enumerate(self.glyphs[ch]):
            for col in range(self.w):
                if bits >> (self.w - 1 - col) & 1:
                    surf.fill(ink, (x + col, y + n, 1, 1))


def _box(words: list[str]) -> tuple[int, int, int, int]:
    w, h, x, y = (int(v) for v in words)
    if not (0 <= w <= MOST and 0 <= h <= MOST and abs(x) <= MOST and abs(y) <= MOST):
        raise ValueError('a size is out of range')
    return w, h, x, y


def parse(text: str) -> IconFont:
    """A font from the text of a BDF file."""
    font = None
    cell = box = (0, 0, 0, 0)
    code = -1
    lines = iter(enumerate(text.splitlines(), 1))
    n = 0
    try:
        for n, line in lines:
            word, *rest = line.split() or ['']
            if word == 'FONTBOUNDINGBOX':
                cell = _box(rest)
                font = IconFont(cell[0], cell[1])
            elif word == 'ENCODING':
                code = int(rest[0])
            elif word == 'BBX':
                box = _box(rest)
            elif word == 'BITMAP':
                if font is None:
                    raise ValueError('FONTBOUNDINGBOX has to come first')
                rows = []
                for _ in range(box[1]):
                    n, line = next(lines)
                    rows.append(int(line, 16) >> (len(line.strip()) * 4 - box[0]))
                if code >= 0:  # -1 is a character without a place in the font
                    font.glyphs[chr(code)] = _in_cell(rows, box, cell)
    except StopIteration:
        raise IconFontError('it ends in the middle of a character') from None
    except (ValueError, IndexError, OverflowError) as exc:
        raise IconFontError(f'line {n}: {exc}') from None
    if font is None or not font.glyphs:
        raise IconFontError('not a BDF font')
    return font


def _in_cell(rows: list[int], box: tuple, cell: tuple) -> list[int]:
    """The rows of a character, which may be cut close, in the font's whole cell."""
    w, h, x, y = box
    left, top = x - cell[2], cell[1] + cell[3] - h - y
    if left < 0 or top < 0 or left + w > cell[0] or top + h > cell[1]:
        raise ValueError('a character is bigger than FONTBOUNDINGBOX')
    out = [0] * cell[1]
    out[top : top + h] = [bits << (cell[0] - left - w) for bits in rows]
    return out


def std_path(small: bool) -> Path:
    return SYS_DIR / 'DM' / 'FONTS' / ('ICONS.SMALL' if small else 'ICONS')


def user_path(small: bool) -> Path:
    name = 'icons.small' if small else 'icons'
    return Path(os.path.expanduser('~')) / 'user_data' / 'fonts' / name


def load(small: bool) -> tuple[IconFont, str]:
    """The standard icons with the user's own over them, and a complaint or ''.

    A user's file needs only the characters that differ, so that icons which an
    update brings are there too."""
    font, problem = _read(std_path(small))
    if font is None:
        return IconFont(1, 1), problem  # every icon is then a small picture of its window
    own, problem = _read(user_path(small), missing_is_fine=True)
    if own is not None:
        if (own.w, own.h) == (font.w, font.h):
            font.glyphs.update(own.glyphs)
        else:
            problem = (
                f'?(dm) {user_path(small)}: the icons are {own.w} by {own.h} dots, '
                f'not {font.w} by {font.h}'
            )
    return font, problem


def _read(path: Path, missing_is_fine: bool = False) -> tuple[IconFont | None, str]:
    try:
        return parse(path.read_text(encoding='utf-8')), ''
    except FileNotFoundError:
        return None, '' if missing_is_fine else f'?(dm) {path} is missing; icons are plain'
    except (OSError, UnicodeDecodeError, IconFontError) as exc:
        return None, f'?(dm) cannot read {path}: {exc}'
