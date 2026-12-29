"""The ``((expression))`` evaluator.

Values are integers, strings and booleans (TRUE / FALSE).

Operators, loosest first::

    OR
    AND
    NOT
    =  <>  <  >  <=  >=
    +  -
    *  /  MOD
    unary -  +

Names are shell variables (``^`` in front is optional), quoted text is a
string, and ``TRUE`` / ``FALSE`` are booleans.  ``+`` joins two strings.
"""

from __future__ import annotations

import re
from collections.abc import Callable


class ExprError(ValueError):
    pass


_TOKEN = re.compile(
    r"""\s*(?:
        (?P<num>\d+)
      | "(?P<dq>(?:[^"@]|@.)*)"
      | '(?P<sq>[^']*)'
      | (?P<op><=|>=|<>|[-+*/()=<>])
      | \^?(?P<name>[A-Za-z_$][A-Za-z0-9_$]*|\d+)
    )""",
    re.VERBOSE,
)


def _tokens(text: str) -> list[tuple[str, object]]:
    out: list[tuple[str, object]] = []
    pos = 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ExprError(f'cannot read expression at {text[pos:]!r}')
        pos = m.end()
        if m.group('num') is not None:
            out.append(('val', int(m.group('num'))))
        elif m.group('dq') is not None:
            out.append(('val', re.sub(r'@(.)', r'\1', m.group('dq'))))
        elif m.group('sq') is not None:
            out.append(('val', m.group('sq')))
        elif m.group('op') is not None:
            out.append(('op', m.group('op')))
        else:
            name = m.group('name')
            up = name.upper()
            if up in ('AND', 'OR', 'NOT', 'MOD'):
                out.append(('op', up))
            elif up == 'TRUE':
                out.append(('val', True))
            elif up == 'FALSE':
                out.append(('val', False))
            else:
                out.append(('name', name))
    return out


def _as_int(v: object) -> int:
    if isinstance(v, bool):
        raise ExprError('a boolean is not a number')
    if isinstance(v, int):
        return v
    try:
        return int(str(v).strip())
    except ValueError:
        raise ExprError(f'"{v}" is not a number') from None


def _as_bool(v: object) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().upper()
    if s in ('TRUE', 'T'):
        return True
    if s in ('FALSE', 'F'):
        return False
    raise ExprError(f'"{v}" is not TRUE or FALSE')


def _compare(a: object, b: object, op: str) -> bool:
    try:
        x, y = _as_int(a), _as_int(b)
    except ExprError:
        if isinstance(a, bool) or isinstance(b, bool):
            if op not in ('=', '<>'):
                raise ExprError('booleans can only be compared with = or <>') from None
            x, y = _as_bool(a), _as_bool(b)  # type: ignore[assignment]
        else:
            x, y = str(a), str(b)  # type: ignore[assignment]
    return {
        '=': x == y,
        '<>': x != y,
        '<': x < y,
        '>': x > y,
        '<=': x <= y,
        '>=': x >= y,
    }[op]


def _is_words(v: object) -> bool:
    """Is it text that isn't a number?  ``+`` joins such text."""
    return isinstance(v, str) and not v.strip().lstrip('-').isdigit()


def _divide(a: int, b: int) -> int:
    """Whole division, rounded towards zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


class _Evaluator:
    """Works an expression out while reading it: a method for each level of
    operators, loosest first."""

    def __init__(self, toks: list[tuple[str, object]], lookup: Callable[[str], object]) -> None:
        self.toks = toks
        self.lookup = lookup
        self.at = 0

    def take_op(self, *ops: str) -> str:
        """The next token if it is one of these operators, else ''."""
        if self.at < len(self.toks):
            kind, value = self.toks[self.at]
            if kind == 'op' and value in ops:
                self.at += 1
                return str(value)
        return ''

    def whole(self) -> object:
        v = self.either()
        if self.at != len(self.toks):
            raise ExprError(f'unexpected {self.toks[self.at][1]}')
        return v

    def either(self) -> object:
        v = self.both()
        while self.take_op('OR'):
            r = self.both()
            v = _as_bool(v) or _as_bool(r)
        return v

    def both(self) -> object:
        v = self.negation()
        while self.take_op('AND'):
            r = self.negation()
            v = _as_bool(v) and _as_bool(r)
        return v

    def negation(self) -> object:
        if self.take_op('NOT'):
            return not _as_bool(self.negation())
        return self.comparison()

    def comparison(self) -> object:
        v = self.sum()
        op = self.take_op('=', '<>', '<', '>', '<=', '>=')
        return _compare(v, self.sum(), op) if op else v

    def sum(self) -> object:
        v = self.product()
        while op := self.take_op('+', '-'):
            r = self.product()
            if op == '-':
                v = _as_int(v) - _as_int(r)
            elif _is_words(v) or _is_words(r):
                v = str(v) + str(r)
            else:
                v = _as_int(v) + _as_int(r)
        return v

    def product(self) -> object:
        v = self.signed()
        while op := self.take_op('*', '/', 'MOD'):
            r = _as_int(self.signed())
            if op != '*' and r == 0:
                raise ExprError('division by zero')
            n = _as_int(v)
            v = n * r if op == '*' else _divide(n, r) if op == '/' else n % r
        return v

    def signed(self) -> object:
        if self.take_op('-'):
            return -_as_int(self.signed())
        if self.take_op('+'):
            return _as_int(self.signed())
        return self.atom()

    def atom(self) -> object:
        if self.at == len(self.toks):
            raise ExprError('expression ends too soon')
        if self.take_op('('):
            v = self.either()
            if not self.take_op(')'):
                raise ExprError('missing )')
            return v
        kind, value = self.toks[self.at]
        self.at += 1
        if kind == 'val':
            return value
        if kind == 'name':
            return self.lookup(str(value))
        raise ExprError(f'unexpected {value}')


def evaluate(text: str, lookup: Callable[[str], object]) -> object:
    """Evaluate ``text``; ``lookup(name)`` returns a variable's value."""
    toks = _tokens(text)
    if not toks:
        raise ExprError('empty expression')
    return _Evaluator(toks, lookup).whole()


def to_text(v: object) -> str:
    if isinstance(v, bool):
        return 'TRUE' if v else 'FALSE'
    return str(v)
