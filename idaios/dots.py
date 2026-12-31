"""The dots of lines, boxes and circles, for EDFONT and for what its window previews."""

from __future__ import annotations

import itertools
import math

Dots = dict[tuple[int, int], int]  # where, and whether the pattern has a dot there

# In the order of EDFONT's Fill menu.  Each says whether the dot at x, y is black.
FILLS = {
    'outline': None,
    '25% gray': lambda x, y: x % 2 == y % 2 == 0,
    '50% gray': lambda x, y: (x + y) % 2 == 0,
    '75% gray': lambda x, y: x % 2 == 0 or y % 2 == 0,
    'black': lambda x, y: True,
    'bricks': lambda x, y: y % 4 == 0 or (x + y // 4 % 2 * 4) % 8 == 0,
    'chex': lambda x, y: (x // 2 + y // 2) % 2 == 0,
    '/stripes': lambda x, y: (x + y) % 4 == 0,
    '\\stripes': lambda x, y: (x - y) % 4 == 0,
    '|stripes': lambda x, y: x % 3 == 0,
    '-stripes': lambda x, y: y % 3 == 0,
    'tri': lambda x, y: x % 6 <= y % 6,
    'waves': lambda x, y: (y + (0, 1, 2, 1)[x % 4]) % 4 == 0,
}
# The sixteen ways to put a dot (src) on what is there (dst).
MASKS = {
    'clear': lambda s, d: 0,
    'src & dst': lambda s, d: s & d,
    'src & ~dst': lambda s, d: s & ~d,
    'src': lambda s, d: s,
    '~src & dst': lambda s, d: ~s & d,
    'dst': lambda s, d: d,
    'src ^ dst': lambda s, d: s ^ d,
    'src | dst': lambda s, d: s | d,
    '~(src | dst)': lambda s, d: ~(s | d),
    '~(src ^ dst)': lambda s, d: ~(s ^ d),
    '~dst': lambda s, d: ~d,
    'src | ~dst': lambda s, d: s | ~d,
    '~src': lambda s, d: ~s,
    '~src | dst': lambda s, d: ~s | d,
    '~(src & dst)': lambda s, d: ~(s & d),
    'set': lambda s, d: 1,
}


def line(points: list[tuple[int, int]]) -> Dots:
    """From each point to the next.  Where the line crosses itself there is one dot."""
    out = dict.fromkeys(points[:1], 1)
    for (x, y), (x2, y2) in itertools.pairwise(points):
        n = max(abs(x2 - x), abs(y2 - y))
        for i in range(1, n + 1):  # half a dot rounds the same way in both directions
            out[x + _part(x2 - x, i, n), y + _part(y2 - y, i, n)] = 1
    return out


def _part(d: int, i: int, n: int) -> int:
    whole = (2 * abs(d) * i + n) // (2 * n)
    return whole if d >= 0 else -whole


def box(x: int, y: int, x2: int, y2: int, fill: str = 'outline') -> Dots:
    x, x2, y, y2 = min(x, x2), max(x, x2), min(y, y2), max(y, y2)
    black = FILLS[fill]
    return {
        (i, j): int(black(i, j)) if black else 1
        for j in range(y, y2 + 1)
        for i in range(x, x2 + 1)
        if black or i in (x, x2) or j in (y, y2)
    }


def circle(x: int, y: int, r: int, fill: str = 'outline') -> Dots:
    black = FILLS[fill]
    half = {j: math.isqrt(r * r + r - j * j) for j in range(-r, r + 1)}  # to r + a half
    out: Dots = {}
    for j, reach in half.items():
        for i in range(-reach, reach + 1):
            edge = not half.get(j - 1, -1) >= abs(i) <= half.get(j + 1, -1) or abs(i) == reach
            if black or edge:
                out[x + i, y + j] = int(black(x + i, y + j)) if black else 1
    return out
