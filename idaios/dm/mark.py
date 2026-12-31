"""The IdaiOS symbol, the button to the left of the DM's prompt: this is not Aegis.

A picture of this screen shouldn't pass for one of an Apollo, least of all where a
window or a menu is a guess or an addition of ours.  So the symbol is always there, and
CPSCR writes the name on the same line.  What the button brings is in ``linkmenu.py``.
"""

from __future__ import annotations

import functools

import pygame

from .look import Palette

NAME = 'IdaiOS'


def height(strip: int) -> int:
    return strip - 7


def width(strip: int) -> int:
    return 2 * height(strip) - 1


@functools.lru_cache(8)
def _drawn(h: int, peaks: tuple) -> pygame.Surface:
    """docs/logo/symbol.svg, but with slopes of 45 degrees: at any other the few dots
    there are make a ragged edge."""
    s = pygame.Surface((2 * h - 1, h), pygame.SRCALPHA)
    middle = h - 1
    places = ((0, 0), (-round(h * 0.15), round(h * 0.42)), (round(h * 0.34), round(h * 0.62)))
    for (ink, paper), (aside, top) in zip(peaks, places):
        for y in range(top, h):
            reach = y - top
            for x in range(-reach, reach + 1):
                edge = reach - abs(x) < 2 or y == h - 1
                s.set_at((middle + aside + x, y), ink if edge else paper)
    return s


def draw(s: pygame.Surface, at: tuple[int, int], strip: int, pal: Palette) -> None:
    peaks = pal.windows[:3]
    if len(peaks) < 3:  # black and white
        peaks = ((pal.text, pal.pad),) * 3
    s.blit(_drawn(height(strip), peaks), at)
