"""The arithmetic of CALC, without its window: a number, what waits for the next
one, and a memory.

It works as the pocket calculators of the late 1970s did.  A function acts at once on
the number shown, and ``+ - * /`` and powers wait for their turn: 3 + 4 * 5 is 23.

Numbers are decimal, so that 1.1 - 1 is 0.1, and have many more digits than are
shown.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from decimal import Context, Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext

DIGITS = 10  # shown, and as many can be typed
LARGEST = Decimal('9.99999995E99')  # it would be shown as 1E100
UNITS = ('DEG', 'RAD', 'GRAD')
#: How tightly the keys that wait bind.
LEVEL = {'+': 1, '-': 1, '*': 2, '/': 2, '^': 3, 'root': 3}
WITH_INV = {
    'x2': 'sqrt',
    'sqrt': 'x2',
    'ln': 'exp',
    'log': 'ten',
    '^': 'root',
    'sum': 'less',
    'sin': 'asin',
    'cos': 'acos',
    'tan': 'atan',
    'drg': 'convert',
}
FUNCTIONS = frozenset(
    'recip x2 sqrt ln log exp ten fact pi sin cos tan asin acos atan percent convert'.split()
)
MEMORY = frozenset(('sto', 'rcl', 'sum', 'less', 'exc'))

_math = Context(prec=34, Emax=9999, Emin=-9999, traps=[InvalidOperation, DivisionByZero, Overflow])
PI = Decimal('3.141592653589793238462643383279502884')
ZERO = Decimal(0)


class Calculator:
    def __init__(self) -> None:
        self.memory = ZERO
        self.unit = 'DEG'
        self.clear()

    def clear(self) -> None:
        self.value = ZERO
        self.digits = ''  # the number that is being typed, without its sign
        self.minus = False
        self.power: str | None = None  # what is typed of it after EE
        self.waiting: list[tuple[Decimal, str]] = []  # an open ( is an entry too
        self.chosen = False  # the last key was one that waits: another replaces it
        self.has_number = False  # what is shown belongs to the sum, so a ( multiplies it
        self.inv = False
        self.error = False

    def copy(self) -> Calculator:
        other = copy.copy(self)
        other.waiting = list(self.waiting)
        return other

    # -------------------------------------------------------------- keys
    def press(self, key: str) -> None:
        if key == 'ac':
            self.memory = ZERO
            self.clear()
        elif key == 'clear' and self.error:
            self.clear()
        elif not self.error:
            try:
                with localcontext(_math):
                    self._press(key)
            except ArithmeticError:
                self.clear()
                self.error = True

    def _press(self, key: str) -> None:
        if key == 'inv':
            self.inv = not self.inv
            return
        if self.inv:
            key, self.inv = WITH_INV.get(key, key), False
        if key.isdigit() or key == '.':
            self._digit(key)
        elif key == 'ee':
            self._exponent()
        elif key == 'sign':
            self._sign()
        elif key == 'clear':
            self._clear_number()
        elif key == 'back':
            self._back()
        elif key in LEVEL:
            self._operator(key)
        elif key == '(':
            if self.has_number:
                self._operator('*')
            self.waiting.append((ZERO, '('))
            self._show(ZERO, has_number=False)
        elif key == ')':
            self._close()
        elif key == '=':
            self._finish(0)
            while self.waiting:
                self.waiting.pop()
                self._finish(0)
            self._show(self.value, has_number=False)
        elif key == 'drg':
            self.unit = self._next_unit()
        elif key in MEMORY:
            self._remember(key)
        elif key in FUNCTIONS:
            self._show(self._function(key, self.value))

    def number(self, value: Decimal) -> None:
        """A whole number at once, as PASTE brings it."""
        try:
            with localcontext(_math):
                self._show(value)
        except ArithmeticError:
            self.clear()
            self.error = True

    def _show(self, value: Decimal, has_number: bool = True) -> None:
        """This is the number now, and it isn't being typed."""
        if abs(value) >= LARGEST:
            raise Overflow
        self.value = value if abs(value) >= Decimal('1E-99') else ZERO
        self.digits, self.minus, self.power = '', False, None
        self.chosen, self.has_number = False, has_number

    # -------------------------------------------------------------- typing a number
    def _typed(self) -> None:
        self.value = Decimal(
            f'{"-" * self.minus}{self.digits.rstrip(".") or 0}E{self._power_digits()}'
        )
        self.chosen, self.has_number = False, True

    def _power_digits(self) -> str:
        return self.power if self.power not in (None, '', '-') else '0'

    def _digit(self, key: str) -> None:
        if self.power is not None:
            if key != '.':
                minus = '-' * self.power.startswith('-')
                self.power = minus + (self.power.lstrip('-') + key)[-2:]
        else:
            if not self.digits:
                self.minus = False
            if key == '.':
                self.digits = self.digits or '0'
                if '.' not in self.digits:
                    self.digits += '.'
            elif self.digits in ('', '0'):
                self.digits = key
            elif len(self.digits.replace('.', '')) < DIGITS:
                self.digits += key
        self._typed()

    def _exponent(self) -> None:
        if not self.digits:
            if self.value and not self.chosen:
                return  # there is a result, and no telling what it should be times ten to
            self.digits, self.minus = '1', False
        if self.power is None:
            self.power = ''
        self._typed()

    def _sign(self) -> None:
        if not self.digits:
            self._show(-self.value)
            return
        if self.power is None:
            self.minus = not self.minus
        else:
            self.power = self.power[1:] if self.power.startswith('-') else '-' + self.power
        self._typed()

    def _back(self) -> None:
        if not self.digits:
            return  # a result has no last digit that was typed
        if self.power is not None:
            self.power = self.power[:-1] if self.power else None
        else:
            self.digits = self.digits[:-1] or '0'
            self.minus = self.minus and self.digits != '0'
        self._typed()

    def _clear_number(self) -> None:
        """Once for the number, and again for all that waits.  The memory stays."""
        if not self.digits and not self.value:
            self.waiting.clear()
        self._show(ZERO, has_number=False)

    # -------------------------------------------------------------- working out
    def _operator(self, op: str) -> None:
        self._finish(LEVEL[op])
        self.waiting.append((self.value, op))
        self.chosen, self.has_number = True, False

    def _close(self) -> None:
        if any(op == '(' for _, op in self.waiting):
            self._finish(0)
            self.waiting.pop()
            self._show(self.value)

    def _finish(self, level: int) -> None:
        """Do what binds at least this tightly, back to the last (."""
        if self.chosen:
            self.value = self.waiting.pop()[0]
        value = self.value
        while self.waiting and self.waiting[-1][1] != '(' and LEVEL[self.waiting[-1][1]] >= level:
            before, op = self.waiting.pop()
            value = _apply(op, before, value)
        self._show(value)

    def _remember(self, key: str) -> None:
        memory, value = self.memory, self.value
        if key in ('rcl', 'exc'):
            self._show(memory)
        elif self.digits:
            self._show(value)  # the next digit begins another number
        if key in ('sto', 'exc'):
            self.memory = value
        elif key in ('sum', 'less'):
            total = _add(memory, value if key == 'sum' else -value)
            if abs(total) >= LARGEST:
                raise Overflow
            self.memory = total

    # -------------------------------------------------------------- functions
    def _next_unit(self) -> str:
        return UNITS[(UNITS.index(self.unit) + 1) % 3]

    def _circle(self) -> Decimal:
        return {'DEG': Decimal(360), 'RAD': 2 * PI, 'GRAD': Decimal(400)}[self.unit]

    def _function(self, key: str, x: Decimal) -> Decimal:
        if key == 'percent':
            return self._percent(x)
        if key == 'convert':
            turns = x / self._circle()
            self.unit = self._next_unit()
            return turns * self._circle()
        if key in ('asin', 'acos', 'atan'):
            angle = _asin(x / (1 + x * x).sqrt() if key == 'atan' else x)
            return (PI / 2 - angle if key == 'acos' else angle) * self._circle() / (2 * PI)
        if key in ('sin', 'cos', 'tan'):
            sine = self._sin(x)
            if key == 'sin':
                return sine
            cosine = self._sin(self._circle() / 4 - abs(x))
            return cosine if key == 'cos' else sine / cosine
        return {
            'recip': lambda: 1 / x,
            'x2': lambda: x * x,
            'sqrt': x.sqrt,
            'ln': lambda: _log(x.ln, x),
            'log': lambda: _log(x.log10, x),
            'exp': x.exp,
            'ten': lambda: 10**x,
            'fact': lambda: _factorial(x),
            'pi': lambda: PI,
        }[key]()

    def _percent(self, x: Decimal) -> Decimal:
        """After + or -, so many percent of the number before it: 80 + 5 % is 84."""
        if self.waiting and self.waiting[-1][1] in ('+', '-') and not self.chosen:
            return self.waiting[-1][0] * x / 100
        return x / 100

    def _sin(self, x: Decimal) -> Decimal:
        """Brought to the first quarter of the circle before anything is rounded, so
        that the sine of 180 degrees is 0 and the tangent of 90 an error."""
        circle = self._circle()
        x %= circle
        if abs(x) > circle / 2:
            x -= circle.copy_sign(x)
        if abs(x) > circle / 4:
            x = (circle / 2).copy_sign(x) - x
        return _sine(x * 2 * PI / circle)

    # -------------------------------------------------------------- what it shows
    def shown(self) -> tuple[str, str]:
        """The number and its power of ten, or '' where it has none."""
        if self.error:
            return 'Error', ''
        if self.digits:
            return '-' * self.minus + self.digits, self._power_shown()
        return in_digits(self.value)

    def _power_shown(self) -> str:
        if self.power is None:
            return ''
        minus = '-' * self.power.startswith('-')
        return minus + self.power.lstrip('-').rjust(2, '0')

    def text(self) -> str:
        """The number as other programs read it."""
        number, power = self.shown()
        return number.rstrip('.') + (f'E{int(power)}' if power else '')

    def signs(self) -> list[str]:
        """What stands above the number: the unit, and what is on or waiting."""
        depth = sum(op == '(' for _, op in self.waiting)
        out = [self.unit, 'INV' * self.inv, 'M' * bool(self.memory)]
        if self.waiting:
            op = self.waiting[-1][1]
            names = {'*': '×', '/': '÷', '^': 'y^x', 'root': 'x√y', '(': ''}
            out += [f'({depth}' if depth else '', names.get(op, op)]
        return [s for s in out if s]


def in_digits(value: Decimal) -> tuple[str, str]:
    """At most DIGITS digits, with a power of ten where they aren't enough."""
    if not value:
        return '0', ''
    if abs(value) < Decimal(10**DIGITS) - Decimal('0.5'):
        whole = len(str(int(abs(value))))
        fixed = f'{value:.{DIGITS - whole}f}'
        if '.' in fixed:
            fixed = fixed.rstrip('0').rstrip('.')
        if abs(value) >= Decimal('0.001') or Decimal(fixed) == value:
            return fixed, ''
    number, _, power = f'{value:.{DIGITS - 3}E}'.partition('E')
    minus = '-' * power.startswith('-')
    return number.rstrip('0').rstrip('.'), minus + power.strip('+-').rjust(2, '0')


# ------------------------------------------------------------------ arithmetic
def _add(a: Decimal, b: Decimal) -> Decimal:
    """Where all but the last digits cancel, what is left is only rounding:
    1 / 3 * 3 - 1 is nothing."""
    total = a + b
    return total if abs(total) > abs(a) * Decimal('1E-30') else ZERO


def _apply(op: str, a: Decimal, b: Decimal) -> Decimal:
    if op in '+-':
        return _add(a, b if op == '+' else -b)
    if op == '*':
        return a * b
    if op == '/':
        return a / b
    return a ** (b if op == '^' else 1 / b)


def _log(log: Callable[[], Decimal], x: Decimal) -> Decimal:
    if x <= 0:  # of 0 it would be infinite, which can't be shown
        raise InvalidOperation
    return log()


def _factorial(x: Decimal) -> Decimal:
    n = int(x.to_integral_value()) if abs(x) < 70 else -1  # 70! has more than 99 zeros
    if n < 0 or abs(x - n) > Decimal('1E-20'):
        raise InvalidOperation
    return Decimal(math.factorial(n))


def _sine(x: Decimal) -> Decimal:
    """Of at most a quarter turn, in radians."""
    term = total = x
    n = 1
    while abs(term) > abs(total) * Decimal('1E-36'):
        term *= -x * x / ((n + 1) * (n + 2))
        total += term
        n += 2
    return total


def _asin(x: Decimal) -> Decimal:
    if abs(x) > 1:
        raise InvalidOperation
    if abs(x) == 1:
        return (PI / 2).copy_sign(x)
    angle = Decimal(math.asin(float(x)))
    for _ in range(2):  # the float is good to 16 digits, and each step doubles them
        cosine = _sine(PI / 2 - abs(angle))
        if not cosine:
            break
        angle += (x - _sine(angle)) / cosine
    return angle
