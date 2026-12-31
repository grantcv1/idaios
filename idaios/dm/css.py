"""Style sheets: from text to rules, and which elements a rule is for.

Written by hand, since the one thing that a pad needs of CSS is small, and a sheet from
the web can be large: what a pad has no use for is dropped at once.  What isn't understood
is left out, as CSS wants it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache

from .cssvalue import _split
from .markup import Node

SIDES = ('top', 'right', 'bottom', 'left')
#: What a pad can show.
USED = (
    frozenset(
        'display visibility float clear position clip clip-path left top text-indent color '
        'background background-color font font-weight font-style font-size text-decoration '
        'text-decoration-line text-transform text-align white-space list-style list-style-type '
        'margin padding border border-color border-style border-width width max-width height '
        'max-height flex flex-direction flex-wrap flex-flow flex-grow flex-basis gap row-gap column-gap grid-gap '
        'order justify-content align-items grid-template-columns grid-template-areas grid-template '
        'grid-column content overflow'.split()
    )
    | {
        f'{a}{side}{b}'
        for side in SIDES
        for a, b in (
            ('margin-', ''),
            ('padding-', ''),
            ('border-', ''),
            ('border-', '-color'),
            ('border-', '-style'),
            ('border-', '-width'),
        )
    }
    | {'margin-inline', 'padding-inline', 'margin-block', 'padding-block'}
)

DEEPEST = 12  # blocks inside each other in a sheet
LONGEST_SELECTOR = 2000  # letters; nested blocks can make them grow without end

_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|/\*.*?(?:\*/|\Z)', re.S)
_MARK = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|url\(\s*[^"\'\s)][^)]*\)|\\.|[{};()]', re.S | re.I
)
_IMPORT = re.compile(r'@import\s+(?:url\(\s*)?["\']?([^"\')\s]+)["\']?\s*\)?\s*(.*)', re.S | re.I)


Declarations = list[tuple[str, str, bool]]  # a name, its value, and is it !important


@dataclass
class Rule:
    selectors: str
    says: Declarations
    when: tuple[str, ...]  # what @media asks for it to count
    layer: str


@dataclass
class Sheet:
    rules: list[Rule] = field(default_factory=list)
    imports: list[tuple[str, str]] = field(default_factory=list)  # an address, and when
    layers: list[str] = field(default_factory=list)  # the weakest first


# ------------------------------------------------------------------ from text to rules
@dataclass
class _Block:
    """One that is open: a rule, or something like @media around rules."""

    selectors: str = ''  # '' if it isn't a rule
    when: tuple[str, ...] = ()
    layer: str = ''
    says: Declarations = field(default_factory=list)
    skip: bool = False


def sheet_of(text: str) -> Sheet:
    out = Sheet()
    text = _COMMENT.sub(lambda m: ' ' if m[0].startswith('/*') else m[0], text)
    stack = [_Block()]
    start = depth = 0
    for m in _MARK.finditer(text):
        c = m[0]
        if c == '(':
            depth += 1
        elif c == ')':
            depth = max(0, depth - 1)
        elif c == '{':
            stack.append(_opened(out, stack[-1], text[start : m.start()].strip(), len(stack)))
            start, depth = m.end(), 0
        elif c == '}' or (c == ';' and not depth):
            _statement(out, stack[-1], text[start : m.start()].strip())
            start, depth = m.end(), 0
            if c == '}' and len(stack) > 1:
                _closed(out, stack.pop())
    if len(stack) > 1:  # the end was left out
        _statement(out, stack[-1], text[start:].strip())
    while len(stack) > 1:
        _closed(out, stack.pop())
    return out


def _closed(out: Sheet, block: _Block) -> None:
    if block.says and block.selectors and not block.skip:
        out.rules.append(Rule(block.selectors, block.says, block.when, block.layer))


def _opened(out: Sheet, outer: _Block, head: str, depth: int) -> _Block:
    new = _Block(outer.selectors, outer.when, outer.layer, skip=outer.skip or depth > DEEPEST)
    if new.skip:
        return new
    if outer.says:  # they come before what is in the block that begins here
        _closed(out, outer)
        outer.says = []
    m = re.match(r'(@[\w-]+)\s*(.*)', head, re.S)
    name, rest = (m[1], m[2]) if m else ('', head)
    name = name.lower()
    if not name:
        new.selectors = _inside(outer.selectors, head) if outer.selectors else head
        new.skip = not head or len(new.selectors) > LONGEST_SELECTOR
    elif name == '@media':
        new.when = (*outer.when, rest)
    elif name == '@supports':
        new.skip = not supported(rest)
    elif name == '@layer':
        new.layer = f'{outer.layer}.{rest.strip()}' if outer.layer else rest.strip() or ' '
        _name_layer(out, new.layer)
    else:  # fonts, films and what else a pad doesn't have
        new.skip = True
    return new


def _name_layer(out: Sheet, name: str) -> None:
    if name not in out.layers:
        out.layers.append(name)


def _inside(outer: str, head: str) -> str:
    around = f':is({outer})'
    return ', '.join(
        s.replace('&', around) if '&' in s else f'{around} {s.strip()}' for s in _split(head, ',')
    )


def _statement(out: Sheet, block: _Block, text: str) -> None:
    if not text or block.skip:
        return
    if text.startswith('@'):
        if m := _IMPORT.match(text):
            out.imports.append(
                (m[1], re.sub(r'\b(layer|supports)\b(\([^)]*\))?', '', m[2]).strip())
            )
        elif text.lower().startswith('@layer'):
            for name in text[6:].split(','):
                _name_layer(out, name.strip())
    elif block.selectors:
        block.says += declared(text)


def declared(text: str) -> Iterator[tuple[str, str, bool]]:
    """One declaration, or none if there is no use for it."""
    name, colon, value = text.partition(':')
    name = name.strip()
    custom = name.startswith('--')
    if not colon or not (custom or name.lower() in USED):
        return
    value = value.strip()
    important = value[-10:].lower() == '!important' or bool(
        re.search(r'!\s*important$', value, re.I)
    )
    if important:
        value = value[: value.rindex('!')].rstrip()
    yield name if custom else name.lower(), value, important


def in_attribute(text: str) -> Declarations:
    """What an element's own style= says."""
    if len(text) > 10000:
        return []
    out: Declarations = []
    start = depth = 0
    for m in _MARK.finditer(text + ';'):
        depth += (m[0] == '(') - (m[0] == ')')
        if m[0] == ';' and depth <= 0:
            out += declared(text[start : m.start()])
            start = m.end()
    return out


def supported(condition: str) -> bool:
    """@supports.  Whoever asks for grid gets it; what a pad has no idea of it hasn't got."""
    text = condition.strip()
    if text.lower().startswith('not'):
        return not supported(text[3:])
    asked = re.findall(r'\(\s*(--|[a-z-]+)[\w-]*\s*:', text, re.I)
    if not asked or 'selector(' in text:
        return False
    said = [name == '--' or name.lower() in USED for name in asked]
    return any(said) if re.search(r'\)\s*or\s*\(', text, re.I) else all(said)


# ------------------------------------------------------------------ elements
class Element:
    """A node, with what a selector asks about its place among the others."""

    __slots__ = ('after', 'before', 'classes', 'id', 'index', 'inside', 'node', 'of', 'tags')

    def __init__(self, node: Node, of: Element | None, index: int, before: Element | None) -> None:
        self.node = node
        self.of = of
        self.index = index
        self.before, self.after = before, None
        self.tags = (node.tag,)
        self.id = node.attrs.get('id', '')
        self.classes = frozenset(node.classes)
        self.inside: list[Element] = []
        for i, c in enumerate(node.nodes()):
            last = self.inside[-1] if self.inside else None
            new = Element(c, self, i, last)
            if last:
                last.after = new
            self.inside.append(new)

    def walk(self) -> Iterator[Element]:
        for e in self.inside:
            yield e
            yield from e.walk()


Test = Callable[[Element], bool]


@dataclass(frozen=True)
class Selector:
    """The parts between the combinators, from the last to the first, each with how the
    one before it is related."""

    parts: tuple[tuple[str, tuple[Test, ...]], ...]
    key: tuple[str, str]  # what the last part can be looked up by: '#', '.', a tag or ''
    weight: tuple[int, int, int]
    pseudo: str  # before, after or ''

    def fits(self, e: Element) -> bool:
        return self._from(0, e)

    def _from(self, i: int, e: Element) -> bool:
        how, tests = self.parts[i]
        for test in tests:
            if not test(e):
                return False
        if i + 1 == len(self.parts):
            return True
        if how in '>+':
            other = e.of if how == '>' else e.before
            return other is not None and self._from(i + 1, other)
        step = 'before' if how == '~' else 'of'
        other = getattr(e, step)
        while other is not None:
            if self._from(i + 1, other):
                return True
            other = getattr(other, step)
        return False


class _Unknown(ValueError):
    """This isn't a selector that we understand."""


_NAME = r'(?:\\.|[\w\u0080-\uffff-])+'
_PART = re.compile(
    rf'(?P<tag>\*|{_NAME})|#(?P<id>{_NAME})|\.(?P<cls>{_NAME})|\[(?P<attr>(?:"[^"]*"|\'[^\']*\'|[^\]])*)\]'
    rf'|(?P<pseudo>::?{_NAME})(?P<open>\()?'
)
_JOIN = re.compile(r'\s*([>+~])\s*|\s+')
_ATTR = re.compile(
    rf'\s*({_NAME})\s*(?:([~|^$*]?)=\s*("[^"]*"|\'[^\']*\'|[^\s"\']+)\s*([is])?)?\s*', re.I
)
#: What only happens in a browser that someone clicks in.
_NEVER = frozenset(
    'hover focus active visited target focus-within focus-visible focus-visible disabled invalid '
    'valid autofill -webkit-autofill user-invalid popover-open fullscreen modal open playing '
    'placeholder-shown indeterminate required optional read-only read-write default'.split()
)
_LISTS = ('is', 'where', 'not', 'matches', '-webkit-any', '-moz-any')


@lru_cache(20000)
def selectors(text: str) -> tuple[Selector, ...]:
    """All of a list.  One that isn't understood makes all of them void, as in CSS."""
    out = []
    try:
        for part in _split(text, ','):
            made = _selector(part.strip())
            if made:
                out.append(made)
    except (_Unknown, RecursionError):
        return ()
    return tuple(out)


def _plain(name: str) -> str:
    def letter(m: re.Match) -> str:
        return chr(min(int(m[1], 16), 0x10FFFF)) if m[1] else m[2]

    return re.sub(r'\\(?:([0-9a-fA-F]{1,6})\s?|(.))', letter, name) if '\\' in name else name


def _selector(text: str) -> Selector | None:
    """None for a pseudo-element that a pad doesn't show."""
    if not text:
        raise _Unknown(text)
    parts: list[tuple[str, tuple[Test, ...]]] = []
    tests: list[Test] = []
    key = ('', '')
    weight = [0, 0, 0]
    pseudo = ''
    i, how = 0, ''
    while i < len(text):
        m = _PART.match(text, i)
        if not m:
            j = _JOIN.match(text, i)
            if not j or not tests:
                raise _Unknown(text)
            parts.append((how, tuple(tests)))
            how, tests, key, i = j[1] or ' ', [], ('', ''), j.end()
            continue
        i = m.end()
        if m['tag']:
            if m['tag'] != '*':
                tag = _plain(m['tag']).lower()
                tests.append(lambda e, tag=tag: tag in e.tags)
                key = key if key[0] else ('tag', tag)
                weight[2] += 1
            elif not tests:
                tests.append(lambda e: True)
        elif m['id']:
            name = _plain(m['id'])
            tests.append(lambda e, name=name: e.id == name)
            key = ('#', name)
            weight[0] += 1
        elif m['cls']:
            name = _plain(m['cls'])
            tests.append(lambda e, name=name: name in e.classes)
            key = key if key[0] == '#' else ('.', name)
            weight[1] += 1
        elif m['attr'] is not None:
            tests.append(_attribute(m['attr']))
            weight[1] += 1
        else:
            name, inside = m['pseudo'].lower(), ''
            if m['open']:
                inside, i = _until_closed(text, i)
            if name.startswith('::') or name in (
                ':before',
                ':after',
                ':first-line',
                ':first-letter',
            ):
                pseudo = name.strip(':')
                tests = tests or [lambda e: True]
                continue
            test, more = _pseudo(name[1:], inside.strip())
            tests.append(test)
            weight = [a + b for a, b in zip(weight, more)]
    if not tests or (pseudo and pseudo not in ('before', 'after')):
        return None
    parts.append((how, tuple(tests)))
    # each part goes with how it is joined to the one before it
    joined = [(h, t) for h, t in reversed(parts)]
    return Selector(tuple(joined), key, (weight[0], weight[1], weight[2]), pseudo)


def _until_closed(text: str, i: int) -> tuple[str, int]:
    depth = 1
    for j in range(i, len(text)):
        depth += (text[j] == '(') - (text[j] == ')')
        if depth == 0:
            return text[i:j], j + 1
    raise _Unknown(text)


def _attribute(text: str) -> Test:
    m = _ATTR.fullmatch(text)
    if not m:
        raise _Unknown(text)
    name, how, value, flag = _plain(m[1]).lower(), m[2], m[3], m[4]
    if value is None:
        return lambda e: name in e.node.attrs
    value = value[1:-1] if value[0] in '"\'' else value
    if not value and how in ('~', '^', '$', '*') and how:
        return lambda e: False
    tests: dict[str, Callable[[str, str], bool]] = {
        '': lambda has, want: has == want,
        '~': lambda has, want: want in has.split(),
        '|': lambda has, want: has == want or has.startswith(want + '-'),
        '^': str.startswith,
        '$': str.endswith,
        '*': lambda has, want: want in has,
    }
    test = tests[how]
    if (flag or '').lower() == 'i':
        value = value.lower()
        return lambda e: name in e.node.attrs and test(e.node.attrs[name].lower(), value)
    return lambda e: name in e.node.attrs and test(e.node.attrs[name], value)


def _pseudo(name: str, inside: str) -> tuple[Test, tuple[int, int, int]]:
    one = (0, 1, 0)
    if name in _LISTS:
        return _list(name, inside)
    if name == 'has':
        found = [_relative(s.strip()) for s in _split(inside, ',')]
        return lambda e: any(f(e) for f in found), one
    if name.startswith('nth-') and inside:
        return _nth(name, inside), one
    if name in _NEVER:
        return lambda e: False, one
    simple = _SIMPLE.get(name)
    if simple is None:
        raise _Unknown(name)
    return simple, one


def _list(name: str, inside: str) -> tuple[Test, tuple[int, int, int]]:
    if name == 'not':
        made = selectors(inside)
        if not made:
            raise _Unknown(inside)
    else:  # here one that isn't understood doesn't spoil the others
        made = tuple(s for part in _split(inside, ',') for s in selectors(part.strip()))
    weight = max((s.weight for s in made), default=(0, 0, 0))
    if name == 'not':
        return lambda e: not any(s.fits(e) for s in made), weight
    return lambda e: any(s.fits(e) for s in made), (0, 0, 0) if name == 'where' else weight


def _relative(text: str) -> Test:
    how = text[0] if text[:1] in '>+~' else ' '
    made = selectors(text.lstrip('>+~ '))
    if not made:
        raise _Unknown(text)

    def near(e: Element) -> Iterator[Element]:
        if how == '>':
            yield from e.inside
        elif how == ' ':
            yield from e.walk()
        while how in '+~' and e.after:
            e = e.after
            yield e
            if how == '+':
                return

    return lambda e: any(s.fits(n) for n in near(e) for s in made)


def _place(e: Element, last: bool, same: bool) -> int:
    """Which child it is, from 1, counted from one end or the other."""
    row = e.of.inside if e.of else [e]
    if not same:
        return len(row) - e.index if last else e.index + 1
    alike = row[e.index :] if last else row[: e.index + 1]
    return sum(o.node.tag == e.node.tag for o in alike)


def _nth(name: str, inside: str) -> Test:
    said = inside.lower().replace(' ', '')
    said = {'odd': '2n+1', 'even': '2n'}.get(said, said)
    m = re.fullmatch(r'(?:([+-]?\d*)n)?([+-]?\d+)?', said)
    kinds = ('nth-child', 'nth-last-child', 'nth-of-type', 'nth-last-of-type')
    if not m or not said or name not in kinds:
        raise _Unknown(inside)
    step = 0 if m[1] is None else int(m[1] + '1' if m[1] in ('', '+', '-') else m[1])
    first = int(m[2] or 0)
    last, same = 'last' in name, 'type' in name

    def test(e: Element) -> bool:
        by = _place(e, last, same) - first
        return by == 0 if step == 0 else by % step == 0 and by // step >= 0

    return test


_SIMPLE: dict[str, Test] = {
    'root': lambda e: 'html' in e.tags,
    'first-child': lambda e: e.index == 0,
    'last-child': lambda e: _place(e, True, False) == 1,
    'only-child': lambda e: e.of is None or len(e.of.inside) == 1,
    'first-of-type': lambda e: _place(e, False, True) == 1,
    'last-of-type': lambda e: _place(e, True, True) == 1,
    'only-of-type': lambda e: _place(e, False, True) == 1 == _place(e, True, True),
    'empty': lambda e: not e.node.children,
    'link': lambda e: 'href' in e.node.attrs,
    'any-link': lambda e: 'href' in e.node.attrs,
    'checked': lambda e: 'checked' in e.node.attrs,
    'enabled': lambda e: 'disabled' not in e.node.attrs,
    'defined': lambda e: True,
    'scope': lambda e: 'html' in e.tags,
}
