"""DCALC: the desk calculator.

Numbers are floating point; shifts and the logical operators work on 32-bit
whole numbers.  The order of the operators is the 1987 manual's, which isn't
everybody's: ``|``, ``&`` and ``^`` go from left to right, and a sign binds
tighter than ``**``.
"""

from __future__ import annotations

import math
import re

from ..opts import parse
from ..shell import ERROR, OK, Ctx, command
from .pattern import _inputs
from .text import lines_of

#: Loosest first.
LEVELS = [
    ['|', '&', '^'],
    ['!'],
    ['==', '!=', '>=', '<=', '>', '<'],
    ['+', '-'],
    ['*', '/', '%'],
    ['**'],
    ['<<', '>>'],
]
_TOKEN = re.compile(
    r'\s*(\d+#[0-9A-Za-z.]+|\d[0-9A-Za-z]*(?:\.[0-9A-Za-z]*)?|\.\d+|[A-Za-z][A-Za-z0-9]*'
    r'|\*\*|<<|>>|==|!=|>=|<=|[-+*/%<>!|&^()=])'
)
_DIGITS = '0123456789abcdefghijklmnopqrstuvwxyz'


class CalcError(Exception):
    pass


def number(text: str, base: int) -> float:
    whole, _, part = text.lower().partition('.')
    value = 0.0
    for c in whole:
        value = value * base + _digit(c, base, text)
    for i, c in enumerate(part, 1):
        value += _digit(c, base, text) * float(base) ** -i
    return value


def _digit(c: str, base: int, text: str) -> int:
    d = _DIGITS.find(c)
    if not 0 <= d < base:
        raise CalcError(f'"{text}" is not a number in base {base}')
    return d


def show(value: float, base: int) -> str:
    if math.isinf(value) or math.isnan(value):
        raise CalcError('the result is too big')
    if base == 10:
        return str(int(value)) if value == int(value) and abs(value) < 1e15 else f'{value:.12g}'
    sign, value = ('-' if value < 0 else ''), abs(value)
    n, part = int(value), value - int(value)
    out = ''
    while n:
        n, d = divmod(n, base)
        out = _DIGITS[d] + out
    out = out or '0'
    if part:
        out += '.'
        for _ in range(12):
            part *= base
            out += _DIGITS[int(part)]
            part -= int(part)
            if not part:
                break
    return sign + out


class Calculator:
    def __init__(self, base: int = 10) -> None:
        self.ibase = self.obase = base
        self.vars: dict[str, float] = {}
        self.toks: list[str] = []
        self.depth = 0

    def line(self, text: str) -> str | None:
        """What one line comes to, or None if there is nothing to show."""
        self.toks, i, text = [], 0, text.rstrip()
        self.depth = 0
        while i < len(text):
            m = _TOKEN.match(text, i)
            if not m:
                raise CalcError(f'"{text[i:].strip()[:1]}" - not something DCALC knows')
            self.toks.append(m[1])
            i = m.end()
        if not self.toks:
            return None
        if len(self.toks) > 1 and self.toks[1] == '=' and self.toks[0][0].isalpha():
            name = self.toks[0]
            del self.toks[:2]
            value = self.whole()
            if name.lower() in ('ibase', 'obase'):
                if value != int(value) or not 2 <= value <= 36:
                    raise CalcError('a base is a whole number from 2 to 36')
                setattr(self, name.lower(), int(value))
            else:
                self.vars[name] = value
            return None
        return show(self.whole(), self.obase)

    def whole(self) -> float:
        value = self.level(0)
        if self.toks:
            raise CalcError(f'"{self.toks[0]}" - not expected there')
        return value

    def level(self, n: int) -> float:
        if n == len(LEVELS):
            return self.atom()
        ops = LEVELS[n]
        if ops == ['!']:
            if self.toks[:1] == ['!']:
                self.toks.pop(0)
                self._deeper()
                value = self.level(n)
                self.depth -= 1
                return float(not value)
            return self.level(n + 1)
        value = self.level(n + 1)
        while self.toks and self.toks[0] in ops:
            op = self.toks.pop(0)
            value = self.apply(op, value, self.level(n + 1))
        return value

    def _deeper(self) -> None:
        self.depth += 1
        if self.depth > 50:
            raise CalcError('that is nested too deeply')

    def atom(self) -> float:
        if not self.toks:
            raise CalcError('the expression stops short')
        t = self.toks.pop(0)
        if t in '+-':
            self._deeper()
            value = self.atom()
            self.depth -= 1
            return -value if t == '-' else value
        if t == '(':
            self._deeper()
            value = self.level(0)
            self.depth -= 1
            if not self.toks or self.toks.pop(0) != ')':
                raise CalcError('a ")" is missing')
            return value
        if '#' in t:
            base, _, digits = t.partition('#')
            if not 2 <= int(base) <= 36:
                raise CalcError('a base is a whole number from 2 to 36')
            return number(digits, int(base))
        if t[0].isdigit() or t[0] == '.':
            return number(t, self.ibase)
        if t.lower() in ('ibase', 'obase'):
            return float(getattr(self, t.lower()))
        if t[0].isalpha():
            if t not in self.vars:
                raise CalcError(
                    f'"{t}" has no value'
                    + (
                        f'.  A number that starts with a letter needs a 0 in front: 0{t}'
                        if self.ibase > 10
                        else ''
                    )
                )
            return self.vars[t]
        raise CalcError(f'"{t}" - not expected there')

    def apply(self, op: str, a: float, b: float) -> float:
        if op in ('/', '%') and not b:
            raise CalcError('dividing by zero')
        if op in ('<<', '>>', '&', '|', '^'):
            x, y = int(a) & 0xFFFFFFFF, int(b) & 0xFFFFFFFF
            if op in ('<<', '>>'):
                n = x << min(y, 32) if op == '<<' else x >> min(y, 32)
            else:
                n = x & y if op == '&' else x | y if op == '|' else x ^ y
            n &= 0xFFFFFFFF
            return float(n - (1 << 32) if n >> 31 else n)
        try:
            value = {
                '**': lambda: a**b,
                '*': lambda: a * b,
                '/': lambda: a / b,
                '%': lambda: math.fmod(a, b),
                '+': lambda: a + b,
                '-': lambda: a - b,
                '==': lambda: a == b,
                '!=': lambda: a != b,
                '>': lambda: a > b,
                '>=': lambda: a >= b,
                '<': lambda: a < b,
                '<=': lambda: a <= b,
            }[op]()
        except ZeroDivisionError:
            raise CalcError('dividing by zero') from None
        except OverflowError:
            raise CalcError('the result is too big') from None
        if isinstance(value, complex):
            raise CalcError('that root is not a real number')
        return float(value)


@command('DCALC', 'DESK_CALCULATOR', 'work out arithmetic, in any number base')
def cmd_dcalc(ctx: Ctx) -> int:
    p = parse(ctx, {'-H': 'flag'}, 'DCALC [-H] [pathname ...]')
    calc = Calculator(16 if p.has('H') else 10)
    st = OK
    for _, f in _inputs(ctx, p.rest):
        for line in lines_of(f):
            try:
                said = calc.line(line)
            except (CalcError, OverflowError, ValueError) as exc:
                ctx.err(f'{exc}')
                st = ERROR
                continue
            if said is not None:
                ctx.stdout.write(said + '\n')
                ctx.stdout.flush()
    return st
