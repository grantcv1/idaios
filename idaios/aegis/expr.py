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
from typing import Callable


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
                raise ExprError('booleans can only be compared with = or <>')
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


def evaluate(text: str, lookup: Callable[[str], object]) -> object:
    """Evaluate ``text``; ``lookup(name)`` returns a variable's value."""
    toks = _tokens(text)
    pos = 0

    def peek() -> tuple[str, object] | None:
        return toks[pos] if pos < len(toks) else None

    def take_op(*ops: str) -> str | None:
        nonlocal pos
        t = peek()
        if t and t[0] == 'op' and t[1] in ops:
            pos += 1
            return t[1]  # type: ignore[return-value]
        return None

    def p_or() -> object:
        v = p_and()
        while take_op('OR'):
            r = p_and()
            v = _as_bool(v) or _as_bool(r)
        return v

    def p_and() -> object:
        v = p_not()
        while take_op('AND'):
            r = p_not()
            v = _as_bool(v) and _as_bool(r)
        return v

    def p_not() -> object:
        if take_op('NOT'):
            return not _as_bool(p_not())
        return p_cmp()

    def p_cmp() -> object:
        v = p_add()
        op = take_op('=', '<>', '<', '>', '<=', '>=')
        if op:
            v = _compare(v, p_add(), op)
        return v

    def p_add() -> object:
        v = p_mul()
        while True:
            op = take_op('+', '-')
            if not op:
                return v
            r = p_mul()
            if op == '+' and (
                isinstance(v, str)
                and not v.strip().lstrip('-').isdigit()
                or isinstance(r, str)
                and not r.strip().lstrip('-').isdigit()
            ):
                v = str(v) + str(r)
            elif op == '+':
                v = _as_int(v) + _as_int(r)
            else:
                v = _as_int(v) - _as_int(r)

    def p_mul() -> object:
        v = p_unary()
        while True:
            op = take_op('*', '/', 'MOD')
            if not op:
                return v
            r = _as_int(p_unary())
            if op != '*' and r == 0:
                raise ExprError('division by zero')
            if op == '*':
                v = _as_int(v) * r
            elif op == '/':
                q = abs(_as_int(v)) // abs(r)
                v = q if (_as_int(v) >= 0) == (r > 0) else -q
            else:
                v = _as_int(v) % r

    def p_unary() -> object:
        if take_op('-'):
            return -_as_int(p_unary())
        if take_op('+'):
            return _as_int(p_unary())
        return p_atom()

    def p_atom() -> object:
        nonlocal pos
        t = peek()
        if t is None:
            raise ExprError('expression ends too soon')
        if t == ('op', '('):
            pos += 1
            v = p_or()
            if not take_op(')'):
                raise ExprError('missing )')
            return v
        pos += 1
        if t[0] == 'val':
            return t[1]
        if t[0] == 'name':
            return lookup(t[1])  # type: ignore[arg-type]
        raise ExprError(f'unexpected {t[1]}')

    if not toks:
        raise ExprError('empty expression')
    v = p_or()
    if pos != len(toks):
        raise ExprError(f'unexpected {toks[pos][1]}')
    return v


def to_text(v: object) -> str:
    if isinstance(v, bool):
        return 'TRUE' if v else 'FALSE'
    return str(v)
