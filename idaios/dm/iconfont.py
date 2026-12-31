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

from .. import SYS_DIR, bdf

# The characters that Apollo's own icon font had for the same things.
MAIL, CALC, FIGURES, NETWORK, QUESTION = '!', '$', '&', '+', '?'
# Apollo's list has nothing at these two.
LETTER, TREE = 'm', 't'


def draw(font: bdf.Font, surf: pygame.Surface, area: pygame.Rect, ch: str, ink: tuple) -> None:
    """The character in the middle of the area."""
    x = area.x + (area.w - font.w) // 2
    y = area.y + (area.h - font.h) // 2
    for row in range(font.h):
        for col in range(font.w):
            if font.dot(ch, col, row):
                surf.fill(ink, (x + col, y + row, 1, 1))


def std_path(small: bool) -> Path:
    return SYS_DIR / 'DM' / 'FONTS' / ('ICONS.SMALL' if small else 'ICONS')


def user_path(small: bool) -> Path:
    name = 'icons.small' if small else 'icons'
    return Path(os.path.expanduser('~')) / 'user_data' / 'fonts' / name


def load(small: bool) -> tuple[bdf.Font, str]:
    """The standard icons with the user's own over them, and a complaint or ''.

    A user's file needs only the characters that differ, so that icons which an
    update brings are there too."""
    font, problem = _read(std_path(small))
    if font is None:
        return bdf.new(1, 1), problem  # every icon is then a small picture of its window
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


def _read(path: Path, missing_is_fine: bool = False) -> tuple[bdf.Font | None, str]:
    try:
        return bdf.parse(path.read_text(encoding='utf-8')), ''
    except FileNotFoundError:
        return None, '' if missing_is_fine else f'?(dm) {path} is missing; icons are plain'
    except (OSError, UnicodeDecodeError, bdf.FontError) as exc:
        return None, f'?(dm) cannot read {path}: {exc}'
