"""The values in style sheets: lengths, colors, and what @media asks.

A pad has one font, so CSS's dots are turned into its rows and columns: a letter of the
usual size of 16 dots is about 8 wide, and that is a column.
"""

from __future__ import annotations

import colorsys
import math
import re
from dataclasses import dataclass
from functools import lru_cache

from pygame.color import THECOLORS

EM = 16.0  # dots, until a page says otherwise
COLUMN = 8  # dots of CSS in a column, whatever the font on the screen is

Color = tuple[int, int, int]
Alpha = tuple[int, int, int, float]

#: Where CSS and X11 have different colors by the same name.
_NAMED = {
    'gray': (128, 128, 128),
    'grey': (128, 128, 128),
    'green': (0, 128, 0),
    'maroon': (128, 0, 0),
    'purple': (128, 0, 128),
    'rebeccapurple': (102, 51, 153),
    'canvas': (255, 255, 255),
    'canvastext': (0, 0, 0),
}
_UNITS = {
    '': 1.0,
    'px': 1.0,
    'pt': 4 / 3,
    'pc': 16.0,
    'in': 96.0,
    'cm': 96 / 2.54,
    'mm': 9.6 / 2.54,
    'rem': EM,
}
#: vh, svh, dvw and so on.  How high a window is changes too often to ask for.
_OF_SCREEN = [
    size + of for size in ('', 's', 'l', 'd') for of in ('vw', 'vh', 'vi', 'vb', 'vmin', 'vmax')
]
_TOKEN = re.compile(
    r'\s*(?:([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)([a-z]+|%|)|([a-z-]*\()|(.))', re.I
)
_FUNCTIONS = {'min(': min, 'max(': max}


@dataclass(frozen=True)
class Screen:
    """What a page is shown on, as far as a style sheet can ask."""

    columns: int = 80
    mono: bool = False
    scripts: bool = False  # have the page's programs run

    @property
    def width(self) -> int:
        return self.columns * COLUMN


# ------------------------------------------------------------------ lengths
class _Sum:
    """A length, with calc() and its like."""

    def __init__(self, text: str, em: float, whole: float | None, screen: int) -> None:
        self.tokens = _TOKEN.findall(text)
        self.at = 0
        self.units = {
            **_UNITS,
            'em': em,
            'ex': em / 2,
            'ch': em / 2,
            'lh': 1.2 * em,
            'rlh': 1.2 * EM,
            **dict.fromkeys(_OF_SCREEN, screen / 100),
        }
        if whole is not None:
            self.units['%'] = whole / 100

    def peek(self) -> str:
        return self.tokens[self.at][3] if self.at < len(self.tokens) else ''

    def next(self) -> tuple[str, str, str, str]:
        self.at += 1
        return self.tokens[self.at - 1]

    def sum(self) -> float:
        out = self.product()
        while self.at < len(self.tokens):
            number, _, _, sign = self.tokens[self.at]
            if sign in ('+', '-'):
                self.at += 1
                out += self.product() * (1 if sign == '+' else -1)
            elif number[:1] in ('+', '-'):  # "1em -2px"
                out += self.product()
            else:
                break
        return out

    def product(self) -> float:
        out = self.one()
        while self.peek() in ('*', '/'):
            if self.next()[3] == '*':
                out *= self.one()
            else:
                out /= self.one()
        return out

    def one(self) -> float:
        number, unit, function, sign = self.next()
        if number:
            return float(number) * self.units[unit.lower()]
        if not function and sign != '(':
            raise ValueError(sign)
        parts = [self.sum()]
        while self.peek() == ',':
            self.next()
            parts.append(self.sum())
        if self.next()[3] != ')':
            raise ValueError(function)
        name = function.lower()
        if name == 'clamp(' and len(parts) == 3:
            return max(parts[0], min(parts[1], parts[2]))
        if name in _FUNCTIONS:
            return _FUNCTIONS[name](parts)
        if name in ('calc(', '(', '') and len(parts) == 1:
            return parts[0]
        raise ValueError(name)


@lru_cache(4096)
def length(
    text: str, em: float = EM, whole: float | None = None, screen: int = 640
) -> float | None:
    """In dots, or None for auto and what else isn't a length.  ``whole`` is what a
    percentage is of."""
    try:
        s = _Sum(text, em, whole, screen)
        out = s.sum()
    except (ValueError, KeyError, IndexError, ZeroDivisionError, RecursionError):
        return None
    return out if s.at == len(s.tokens) and math.isfinite(out) else None


# ------------------------------------------------------------------ colors
@lru_cache(4096)
def color(text: str) -> Alpha | None:
    """Red, green and blue, and how much it covers, from 0 to 1."""
    text = text.strip().lower()
    if text == 'transparent':
        return 0, 0, 0, 0.0
    if text in _NAMED:
        return *_NAMED[text], 1.0
    if text.startswith('#'):
        return _hex(text[1:])
    name, paren, rest = text.partition('(')
    if not paren:
        return (*THECOLORS[text][:3], 1.0) if text in THECOLORS else None
    if name == 'light-dark':
        return color(rest.partition(',')[0])
    try:
        return _function(name, [w for w in re.split(r'[\s,/]+', rest.strip(' )')) if w])
    except (ValueError, IndexError):
        return None


def _hex(digits: str) -> Alpha | None:
    if not re.fullmatch(r'[0-9a-f]+', digits) or len(digits) not in (3, 4, 6, 8):
        return None
    if len(digits) < 5:
        digits = ''.join(d * 2 for d in digits)
    r, g, b, a = (int(digits[i : i + 2] or 'ff', 16) for i in (0, 2, 4, 6))
    return r, g, b, a / 255


def _function(name: str, words: list[str]) -> Alpha | None:
    def number(word: str, whole: float = 1.0) -> float:
        if word == 'none':
            return 0.0
        if word.endswith('%'):
            return float(word[:-1]) / 100 * whole
        return float(re.sub(r'(deg|turn)$', '', word)) * (360 if word.endswith('turn') else 1)

    a = min(1.0, max(0.0, number(words[3]))) if len(words) > 3 else 1.0
    if name in ('rgb', 'rgba'):
        rgb = [number(w, 255) / 255 for w in words[:3]]
    elif name in ('hsl', 'hsla'):
        hue, s, light = number(words[0]), number(words[1]), number(words[2])
        # percentages, whose sign may be left out nowadays
        s, light = (v / 100 if v > 1 else v for v in (s, light))
        rgb = list(colorsys.hls_to_rgb(hue / 360 % 1, light, s))
    elif name in ('oklch', 'oklab'):
        x, y = number(words[1], 0.4), number(words[2], 0.4)
        if name == 'oklch':
            turn = math.radians(number(words[2]))
            x, y = x * math.cos(turn), x * math.sin(turn)
        rgb = _oklab(number(words[0]), x, y)
    else:
        return None
    r, g, b = (round(255 * min(1.0, max(0.0, v))) for v in rgb)
    return r, g, b, a


def _oklab(light: float, a: float, b: float) -> list[float]:
    """Björn Ottosson's color space, which newer style sheets are written in."""
    x = (light + 0.3963377774 * a + 0.2158037573 * b) ** 3
    y = (light - 0.1055613458 * a - 0.0638541728 * b) ** 3
    z = (light - 0.0894841775 * a - 1.2914855480 * b) ** 3
    linear = (
        4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
        -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
        -0.0041960863 * x - 0.7034186147 * y + 1.7076147010 * z,
    )
    return [12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in linear]


def over(top: Alpha, below: Color) -> Color:
    """What is seen when something half transparent lies on a color."""
    r, g, b = (round(t * top[3] + u * (1 - top[3])) for t, u in zip(top, below))
    return r, g, b


@lru_cache(1024)
def lightness(c: Color) -> float:
    """From 0 to 1, as WCAG has it."""
    r, g, b = (v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Color, b: Color) -> float:
    """From 1, the same, to 21, black on white."""
    dark, light = sorted((lightness(a), lightness(b)))
    return (light + 0.05) / (dark + 0.05)


@lru_cache(1024)
def readable(ink: Color, paper: Color, least: float = 4.0) -> Color:
    """The ink, darker or lighter if need be, so that it can be read on this paper."""
    if contrast(ink, paper) >= least:
        return ink
    end = (
        (0, 0, 0) if contrast((0, 0, 0), paper) >= contrast((255, 255, 255), paper) else (255,) * 3
    )
    for n in range(1, 10):
        new = over((*end, n / 10), ink)
        if contrast(new, paper) >= least:
            return new
    return end


# ------------------------------------------------------------------ what @media asks
_FEATURES = {
    # A letter has its place in a grid here, as on a terminal, and this is what says so.
    'grid': '1',
    'hover': 'none',  # nothing shows up under the pointer
    'any-hover': 'none',
    'pointer': 'fine',
    'any-pointer': 'fine',
    'prefers-reduced-motion': 'reduce',
    'prefers-color-scheme': 'light',
    'orientation': 'landscape',
    'update': 'slow',
}


@lru_cache(2048)
def matches(query: str, screen: Screen) -> bool:
    """Is this for our screen?  What isn't known doesn't match."""
    return any(_one_query(q.strip().lower(), screen) for q in _split(query, ','))


def _split(text: str, at: str) -> list[str]:
    """At commas that aren't in parentheses."""
    out, depth = [''], 0
    for c in text:
        depth += (c == '(') - (c == ')')
        if c == at and depth == 0:
            out.append('')
        else:
            out[-1] += c
    return out


def _one_query(query: str, screen: Screen) -> bool:
    m = re.match(r'(not\s+|only\s+)?([a-z]+)\b(?!\s*\()\s*(and\s+)?', query)
    if not m or m[2] in ('not', 'and', 'or'):
        return _condition(query, screen) if query else True
    right = m[2] in ('all', 'screen') and (not m[3] or _condition(query[m.end() :], screen))
    return right != bool(m[1] and m[1].startswith('not'))


def _condition(text: str, screen: Screen) -> bool:
    text = text.strip()
    if text.startswith('not'):
        return not _condition(text[3:], screen)
    parts, words, depth, start = [], [], 0, 0
    for i, c in enumerate(text):
        if c == '(':
            if depth == 0:
                words.append(text[start:i].strip())
                start = i + 1
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                parts.append(text[start:i].strip())
                start = i + 1
    if not parts or depth or text[start:].strip():
        return False
    said = [
        _condition(p, screen) if p[:1] == '(' or p[:4] == 'not ' else _feature(p, screen)
        for p in parts
    ]
    if words[0]:
        return False
    for i, w in enumerate(words[1:], 1):
        if w == 'and not':
            said[i] = not said[i]
    return any(said) if 'or' in words else all(said)


_COMPARE = {
    '<': lambda a, b: a < b,
    '<=': lambda a, b: a <= b,
    '>': lambda a, b: a > b,
    '>=': lambda a, b: a >= b,
    '=': lambda a, b: a == b,
}


def _feature(text: str, screen: Screen) -> bool:
    sizes = {'width': screen.width, 'device-width': screen.width, 'height': screen.width * 3 // 4}
    if m := re.fullmatch(r'(min-|max-)?([a-z-]*width|height)\s*:\s*(.+)', text):
        want = length(m[3])
        if want is None or m[2] not in sizes:
            return False
        have = sizes[m[2]]
        return have >= want if m[1] == 'min-' else have <= want if m[1] else have == want
    if re.search('[<>=]', text):
        words = [w.strip() for w in re.split(r'([<>]=?|=)', text)]
        values = [sizes.get(w, length(w)) for w in words[::2]]
        return None not in values and all(
            _COMPARE[how](a, b) for a, how, b in zip(values, words[1::2], values[1:])
        )
    name, _, want = (s.strip() for s in text.partition(':'))
    if name in ('color', 'min-color', 'monochrome'):
        return screen.mono == (name == 'monochrome') and want != '0'
    if name == 'scripting':
        return want == ('enabled' if screen.scripts else 'none')
    have = _FEATURES.get(name)
    return have is not None and (have == want if want else have != 'none')
