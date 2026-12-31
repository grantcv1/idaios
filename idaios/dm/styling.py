"""What a page's style sheets make of its elements.

``dress`` gives each node of a page its ``css``: the values that hold for it, with what it
has from the elements around it.  What can be said in the tree itself is put there, such
as letters made large and text that a sheet adds.  ``boxes.py`` lays such a tree out.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache

from .css import SIDES, Declarations, Element, Selector, Sheet, in_attribute, selectors
from .cssvalue import EM, Color, Screen, color, contrast, length, lightness, matches, over
from .markup import BLOCKS, BOLD, HEADINGS, ITALIC, STYLES, Node

SLOWEST = 8.0  # seconds for all elements, or the page is shown without its style sheets
LONGEST_VALUE = 4000  # letters: a value that names others can grow without end
MENU = 3  # links, from which on something hidden is a menu that would open by a click
PALE = 40  # from the least to the most of red, green and blue: more is a color
ENOUGH = 200  # letters; with fewer left, a program was to show the rest
CLOSE = 1.35  # contrast between two papers, up to which a pad's own shade will do

INHERITED = frozenset(
    'color font-size font-style font-weight list-style-type text-align text-transform '
    'visibility white-space'.split()
)
_EVERYWHERE = ('inherit', 'initial', 'unset', 'revert', 'revert-layer')
_DISPLAYS = frozenset(
    'none block inline inline-block flex inline-flex grid inline-grid list-item contents flow-root '
    'table table-row table-cell table-caption table-row-group table-header-group inline-table '
    'table-footer-group table-column table-column-group'.split()
)
_SPACE = {'margin-top': '16px', 'margin-bottom': '16px'}
#: What browsers have of themselves, as far as it isn't in the layout for all pages.
DEFAULTS: dict[str, dict[str, str]] = {
    **dict.fromkeys(('p', 'ul', 'ol', 'dl', 'pre', 'blockquote', 'figure', *HEADINGS), _SPACE),
    **{t: {'margin-top': '8px', 'margin-bottom': '8px'} for t in ('hr', 'table', 'fieldset')},
    'h1': {**_SPACE, 'font-size': '2em'},
    'h2': {**_SPACE, 'font-size': '1.5em'},
    'small': {'font-size': '0.85em'},
    'center': {'text-align': 'center'},
}
for _tag, _style in STYLES.items():
    if _style & BOLD:
        DEFAULTS[_tag] = {**DEFAULTS.get(_tag, {}), 'font-weight': 'bold'}
    if _style & ITALIC:
        DEFAULTS[_tag] = {**DEFAULTS.get(_tag, {}), 'font-style': 'italic'}
for _tag in HEADINGS:
    DEFAULTS[_tag] = {**DEFAULTS[_tag], 'font-weight': 'bold'}


# ------------------------------------------------------------------ one value for several
def words(value: str) -> list[str]:
    """At blanks that aren't in parentheses."""
    out, depth = [''], 0
    for c in value:
        depth += (c == '(') - (c == ')')
        if c.isspace() and depth == 0:
            out.append('')
        else:
            out[-1] += c
    return [w for w in out if w]


def _four(name: str, value: str) -> list[tuple[str, str]]:
    said = words(value)
    if not 1 <= len(said) <= 4:
        return []
    top, right, bottom, left = {1: said * 4, 2: said * 2, 3: [*said, *said[1:2]], 4: said}[
        len(said)
    ]
    return [(name.replace('*', s), v) for s, v in zip(SIDES, (top, right, bottom, left))]


def _border(name: str, value: str) -> list[tuple[str, str]]:
    sides = [name[7:]] if name != 'border' else SIDES
    how, wide, ink = 'none', '', 'currentcolor'
    for w in words(value.lower()):
        if color(w) or w == 'currentcolor':
            ink = w
        elif length(w) is not None or w in ('thin', 'medium', 'thick'):
            wide = w
        else:
            how = w
    return [
        (f'border-{s}-{what}', v)
        for s in sides
        for what, v in (('style', how), ('width', wide or 'medium'), ('color', ink))
    ]


def _background(_: str, value: str) -> list[tuple[str, str]]:
    # the first color of a gradient will do for all of it
    for w in re.findall(r'#[0-9a-f]+|(?:rgb|hsl|okl)\w*\([^)]*\)|[a-z-]+(?!\()\b', value.lower()):
        if color(w):
            return [('background-color', w)]
    return [('background-color', 'transparent')]


def _font(_: str, value: str) -> list[tuple[str, str]]:
    out = {'font-style': 'normal', 'font-weight': 'normal'}
    for w in words(value.lower()):
        w = w.partition('/')[0]
        if w in ('italic', 'oblique'):
            out['font-style'] = w
        elif w in ('bold', 'bolder', 'lighter') or re.fullmatch('[1-9]00', w):
            out['font-weight'] = w
        elif w in _SIZES or length(w, whole=1) is not None:
            out['font-size'] = w
            break
    return list(out.items())


def _flex(_: str, value: str) -> list[tuple[str, str]]:
    said = words(value.lower())
    numbers = [w for w in said if re.fullmatch(r'[\d.]+', w)]
    basis = next((w for w in said if w not in numbers), '0' if numbers else 'auto')
    grow = numbers[0] if numbers else '1' if said == ['auto'] else '0'
    return [('flex-grow', grow), ('flex-basis', 'auto' if basis == 'none' else basis)]


def _flow(_: str, value: str) -> list[tuple[str, str]]:
    return [('flex-wrap' if 'wrap' in w else 'flex-direction', w) for w in words(value.lower())]


def _list_style(_: str, value: str) -> list[tuple[str, str]]:
    said = [w for w in words(value) if w not in ('inside', 'outside') and 'url(' not in w]
    return [('list-style-type', said[0] if said else 'disc')]


def _sides(name: str, value: str) -> list[tuple[str, str]]:
    kind, _, way = name.partition('-')
    a, b = ('left', 'right') if way == 'inline' else ('top', 'bottom')
    said = words(value)
    return [(f'{kind}-{a}', said[0]), (f'{kind}-{b}', said[-1])] if said else []


_SHORT = {
    'margin': lambda n, v: _four('margin-*', v),
    'padding': lambda n, v: _four('padding-*', v),
    'border-style': lambda n, v: _four('border-*-style', v),
    'border-width': lambda n, v: _four('border-*-width', v),
    'border-color': lambda n, v: _four('border-*-color', v),
    'border': _border,
    **{f'border-{s}': _border for s in SIDES},
    **{f'{k}-{w}': _sides for k in ('margin', 'padding') for w in ('inline', 'block')},
    'background': _background,
    'font': _font,
    'flex': _flex,
    'flex-flow': _flow,
    'list-style': _list_style,
    'text-decoration': lambda n, v: [('text-decoration-line', v.lower())],
    'gap': lambda n, v: [('row-gap', words(v)[0]), ('column-gap', words(v)[-1])],
    'grid-gap': lambda n, v: [('row-gap', words(v)[0]), ('column-gap', words(v)[-1])],
    'grid-template': lambda n, v: [('grid-template-columns', v.rpartition('/')[2].strip())],
}


@lru_cache(20000)
def longhand(name: str, value: str) -> tuple[tuple[str, str], ...]:
    """A declaration as those that it stands for, without what makes no sense."""
    if not value:
        return ()
    if value.lower() in _EVERYWHERE:
        value = value.lower()
        if name in _SHORT:
            like = {'font': 'normal', 'flex': 'none'}.get(name, '0')
            return tuple((n, value) for n, _ in _SHORT[name](name, like))
        return ((name, value),)
    if name in _SHORT:
        return tuple(_SHORT[name](name, value))
    if name.endswith('color') and value.lower() != 'currentcolor' and not color(value):
        return ()  # one before it may be for those who don't know this kind of color
    if name == 'display':
        value = value.lower()
        return ((name, value),) if value in _DISPLAYS else ()
    return ((name, value),)


_VAR = re.compile(r'var\(\s*(--[^\s,()]+)\s*(,)?', re.I)


def filled_in(value: str, custom: dict[str, str], depth: int = 0) -> str | None:
    """With var(--name) replaced, or None if there is no such name."""
    while m := _VAR.search(value):
        end, open_ = m.end(), 1
        while end < len(value) and open_:
            open_ += (value[end] == '(') - (value[end] == ')')
            end += 1
        instead = custom.get(m[1])
        if instead is None and m[2]:
            instead = value[m.end() : end - 1].strip()
        if instead is None or depth > 20:
            return None
        if 'var(' in instead:
            instead = filled_in(instead, custom, depth + 1)
            if instead is None:
                return None
        value = value[: m.start()] + instead + value[end:]
        if len(value) > LONGEST_VALUE:
            return None
    return value


# ------------------------------------------------------------------ which rules hold
Priority = tuple[int, tuple[int, int, int], int]


class _Rules:
    """All rules of a page, by what the last part of their selectors asks for."""

    def __init__(self, sheets: list[Sheet], screen: Screen) -> None:
        self.by: dict[tuple[str, str], list[tuple[Selector, Priority, Declarations]]]
        self.by = defaultdict(list)
        order = 0
        layers = {n: i for i, n in enumerate(dict.fromkeys(n for s in sheets for n in s.layers))}
        for sheet in sheets:
            for rule in sheet.rules:
                order += 1
                if not all(matches(q, screen) for q in rule.when):
                    continue
                layer = layers.get(rule.layer, 0) if rule.layer else len(layers)
                for s in selectors(rule.selectors):
                    self.by[s.key].append((s, (layer, s.weight, order), rule.says))

    def for_(self, e: Element) -> dict[str, list[tuple[Priority, Declarations]]]:
        """For the element itself, under '', and for what comes before and after it."""
        out: dict[str, list[tuple[Priority, Declarations]]] = {}
        keys = [('', ''), *(('tag', t) for t in e.tags), *(('.', c) for c in e.classes)]
        if e.id:
            keys.append(('#', e.id))
        for key in keys:
            for selector, priority, says in self.by.get(key, ()):
                if selector.fits(e):
                    out.setdefault(selector.pseudo, []).append((priority, says))
        return out


def _in_order(found: list[tuple[Priority, Declarations]], own: str) -> Iterator[tuple[str, str]]:
    """The declarations, the strongest last."""
    found.sort(key=lambda f: f[0])
    inline = in_attribute(own) if own else []
    for wanted in (False, True):
        for _, says in found:
            yield from ((n, v) for n, v, important in says if important == wanted)
        yield from ((n, v) for n, v, important in inline if important == wanted)


_SIZES = {
    'xx-small': 9, 'x-small': 10, 'small': 13, 'medium': 16, 'large': 18, 'x-large': 24,
    'xx-large': 32, 'xxx-large': 48, 'smaller': 0, 'larger': 0,
}  # fmt: skip


def _font_size(said: str, around: float, screen: Screen) -> float:
    said = said.lower()
    if said in ('smaller', 'larger'):
        return around * (1.2 if said == 'larger' else 1 / 1.2)
    if said in _SIZES:
        return _SIZES[said]
    size = length(said, around, around, screen.width)
    return around if size is None else min(max(size, 0.0), 1000.0)


class Dresser:
    def __init__(self, tree: Node, sheets: list[Sheet], screen: Screen) -> None:
        self.screen = screen
        self.rules = _Rules(sheets, screen)
        self.until = time.monotonic() + SLOWEST
        self.top = Element(tree, None, 0, None)
        kinds = {n.tag for n in self.top.node.nodes()}
        # a page can do without <html> and <body>, and the root stands for both then
        self.top.tags = ('html', 'body') if 'html' not in kinds else ()
        for e in self.top.inside:
            if e.node.tag == 'html' and not any(i.node.tag == 'body' for i in e.inside):
                e.tags = ('html', 'body')

    def dress(self) -> None:
        self._go(self.top, {}, {})

    def _go(self, e: Element, around: dict[str, str], custom: dict[str, str]) -> None:
        if time.monotonic() > self.until:
            raise TimeoutError
        found = self.rules.for_(e)
        css, custom = self.values(e.node, found.get('', []), around, custom)
        node = e.node
        node.css = css
        if not _hidden(css):
            given = {k: css[k] for k in INHERITED if k in css}
            for inside in e.inside:
                self._go(inside, given, custom)
            _write_text(node, css)
            for pseudo in ('before', 'after'):
                if pseudo in found:
                    self._add(node, pseudo, found[pseudo], given, custom)
            _keep_apart(node, css, self.screen)

    def values(
        self,
        node: Node,
        found: list[tuple[Priority, Declarations]],
        around: dict[str, str],
        custom: dict[str, str],
    ) -> tuple[dict[str, str], dict[str, str]]:
        said = list(_in_order(found, node.attrs.get('style', '')))
        if any(n.startswith('--') for n, _ in said):
            custom = {**custom, **{n: v for n, v in said if n.startswith('--')}}
        own = dict(DEFAULTS.get(node.tag, {}))
        first = dict(own)
        for name, value in said:
            if name.startswith('--'):
                continue
            if 'var(' in value:
                filled = filled_in(value, custom)
                value = 'unset' if filled is None else filled
            for n, v in longhand(name, value):
                self._set(own, n, v, around, first)
        size = float(around.get('font-size', EM))
        if 'font-size' in own:
            own['font-size'] = str(_font_size(own['font-size'], size, self.screen))
        ink = own.get('color', '')
        if ink.lower() == 'currentcolor':
            del own['color']
        return {**around, **own}, custom

    @staticmethod
    def _set(own: dict, name: str, value: str, around: dict, first: dict) -> None:
        if value not in _EVERYWHERE:
            own[name] = value
        elif value == 'inherit' or (value == 'unset' and name in INHERITED):
            if name == 'font-size':
                own.pop(name, None)
            elif name in around:
                own[name] = around[name]
            else:
                own.pop(name, None)
        elif value.startswith('revert') and name in first:
            own[name] = first[name]
        elif name in INHERITED:
            own[name] = {'font-size': 'medium', 'color': 'canvastext'}.get(name, 'normal')
        else:
            own.pop(name, None)

    def _add(self, node: Node, pseudo: str, found: list, around: dict, custom: dict) -> None:
        """What ::before or ::after puts there, if it is text."""
        css, custom = self.values(Node('span'), found, around, custom)
        text = _content(css.get('content', 'none'), node)
        if not text or _hidden(css):
            return
        new = Node('span', {}, [text], css)
        _write_text(new, css)
        if css.get('display') == 'block':
            new.tag = 'div'
        node.children.insert(0 if pseudo == 'before' else len(node.children), new)


_STRING = re.compile(
    r'"((?:\\.|[^"\\])*)"|\'((?:\\.|[^\'\\])*)\'|attr\(\s*([\w-]+)[^)]*\)|([^\s"\']+)'
)


def _content(said: str, node: Node) -> str:
    out = ''
    for m in _STRING.finditer(said.partition(' / ')[0]):
        if m[4]:
            out += {'open-quote': '“', 'close-quote': '”'}.get(m[4].lower(), '')
        elif m[3]:
            out += node.attrs.get(m[3].lower(), '')
        else:
            text = m[1] if m[1] is not None else m[2] or ''
            out += re.sub(
                r'\\(?:([0-9a-fA-F]{1,6})\s?|(.))',
                lambda c: chr(min(int(c[1], 16), 0x10FFFF)) if c[1] else c[2],
                text,
            )
    # the letters for private use are the pictures of an icon font
    out = re.sub('[\ue000-\uf8ff\U000f0000-\U0010ffff\ud800-\udfff]', '', out)
    return out if out.isprintable() or '\n' in out else ''


# ------------------------------------------------------------------ what the tree can say
def _write_text(node: Node, css: dict[str, str]) -> None:
    """Large and small letters, and blanks and lines that are to stay."""
    how, space = css.get('text-transform', 'none'), css.get('white-space', 'normal')
    if node.tag == 'pre':
        space = 'normal'  # that has a layout of its own
        for n in node.walk():
            if n.css:
                n.css.pop('white-space', None)
    lines = space in ('pre', 'pre-wrap', 'pre-line', 'break-spaces')
    if not lines and space != 'nowrap' and how not in ('uppercase', 'lowercase', 'capitalize'):
        return
    out: list[Node | str] = []
    for c in node.children:
        if not isinstance(c, str):
            out.append(c)
            continue
        if how == 'uppercase':
            c = c.upper()
        elif how == 'lowercase':
            c = c.lower()
        elif how == 'capitalize':
            c = re.sub(r"(?<![\w'’])[^\W\d_]", lambda m: m[0].upper(), c)
        if space == 'nowrap' and len(c.strip()) <= 30:
            c = re.sub(r'(?<=\S)\s+(?=\S)', '\xa0', c)
        if not lines or '\n' not in c.strip(' '):
            out.append(c if not lines or space == 'pre-line' else c.replace('  ', '\xa0 '))
            continue
        for i, line in enumerate(c.split('\n')):
            if i:
                out.append(Node('br'))
            out.append(line if space == 'pre-line' else line.expandtabs(8).replace(' ', '\xa0'))
    node.children = out


def _dots(css: dict[str, str], name: str, screen: Screen) -> float:
    if name not in css:
        return 0.0
    return length(css[name], float(css.get('font-size', EM)), 0.0, screen.width) or 0.0


def _keep_apart(node: Node, css: dict[str, str], screen: Screen) -> None:
    """The room beside words in a line, as in a menu, is a blank here."""
    if is_block(node):
        return
    if painted := css.get('background-color'):
        c = color(painted)
        if c and c[3] > 0.2 and _dots(css, 'padding-left', screen) >= 4 and node.text().strip():
            node.children = ['\xa0', *node.children, '\xa0']
    for at, side in ((0, 'left'), (len(node.children), 'right')):
        room = _dots(css, f'margin-{side}', screen) + _dots(css, f'padding-{side}', screen)
        if room >= 4 and node.tag not in ('img', 'br', 'code', 'kbd'):
            node.children.insert(at if side == 'left' else len(node.children), ' ')


def is_block(node: Node) -> bool:
    """By itself, whatever is in it."""
    how = node.css.get('display', '') if node.css else ''
    if how in ('', 'contents') or node.tag in ('td', 'th', 'tr', 'img', 'br'):
        return node.tag in BLOCKS
    return not how.startswith('inline')


# ------------------------------------------------------------------ what isn't shown
def _hidden(css: dict[str, str]) -> bool:
    if css.get('display') == 'none' or css.get('visibility') in ('hidden', 'collapse'):
        return True
    if (length(css.get('text-indent', '0')) or 0) < -500:
        return True  # a picture is shown instead
    if css.get('position') not in ('absolute', 'fixed'):
        return False
    # for those only who have the page read aloud
    small = [length(css.get(k, 'auto')) for k in ('width', 'height')]
    away = [length(css.get(k, 'auto')) or 0 for k in ('left', 'top')]
    return (
        all(s is not None and s <= 1 for s in small)
        or min(away) < -500
        or re.sub(r'[\s,]|px', '', css.get('clip', '')) in ('rect(0000)', 'rect(1111)')
        or css.get('clip-path', '').replace(' ', '') in ('inset(50%)', 'inset(100%)')
    )


def _mark_hidden(tree: Node) -> None:
    """What isn't shown gets ``hidden``.  Menus that would open under the pointer, or by a
    program, stay if they lead to where nothing else on the page does."""
    seen: set[str] = set()
    menus: list[tuple[Node, set[str]]] = []

    def go(node: Node) -> int:
        """How many letters are to be seen."""
        size = sum(len(c.strip()) for c in node.children if isinstance(c, str))
        if node.attrs.get('href'):
            seen.add(node.attrs['href'])
        for c in node.nodes():
            if not (c.css and _hidden(c.css)):
                size += go(c)
                continue
            c.css['hidden'] = 'yes'
            links = [n for n in [c, *c.walk()] if n.attrs.get('href')]
            text = len(''.join(c.text().split()))
            if len(links) >= MENU and sum(len(''.join(n.text().split())) for n in links) > text / 2:
                menus.append((c, {n.attrs['href'] for n in links}))
        return size

    shown = go(tree)
    if shown < ENOUGH <= len(tree.text().strip()):
        for n in tree.walk():
            if n.css:
                n.css.pop('hidden', None)
        return
    for node, links in menus:
        if not links <= seen:
            seen |= links
            del node.css['hidden']
            node.attrs['role'] = 'navigation'
            for n in [node, *node.walk()]:  # what keeps them apart hasn't been looked up
                for i in range(len(n.children) - 1, 0, -1):
                    c = n.children[i]
                    if isinstance(c, Node) and c.tag == 'a':
                        n.children.insert(i, ' ')


# ------------------------------------------------------------------ papers
def _written(c: Color) -> str:
    return '#{:02x}{:02x}{:02x}'.format(*c)


def _paper_of(node: Node, below: Color) -> Color:
    said = node.css.get('background-color') if node.css else None
    c = color(said) if said else None
    return over(c, below) if c and c[3] > 0.05 else below


def _find_papers(tree: Node) -> None:
    """``paint`` is the color to put behind an element, if it is another than what is
    around it, or 'soft' if it is nearly the same.  The page's own paper is the pad's."""
    sizes: dict[int, int] = {}

    def measure(node: Node) -> int:
        n = sum(len(c) if isinstance(c, str) else measure(c) for c in node.children)
        sizes[id(node)] = n
        return n

    everything = measure(tree)
    page, node = (255, 255, 255), tree
    while True:  # what most of the text stands on
        page = _paper_of(node, page)
        inner = [c for c in node.nodes() if sizes[id(c)] * 5 > everything * 3]
        if not inner:
            break
        node = inner[0]
    tree.attrs['paper'] = _written(page)

    def go(node: Node, below: Color) -> None:
        paper = _paper_of(node, below)
        if node.css and paper != below:
            if contrast(paper, page) < 1.02:
                node.css['paint'] = 'none' if contrast(below, page) < CLOSE else 'page'
            elif (
                contrast(paper, page) < CLOSE
                and lightness(page) > 0.1
                and max(paper) - min(paper) <= PALE
            ):
                node.css['paint'] = 'soft'
            else:
                node.css['paint'] = _written(paper)
        for c in node.nodes():
            go(c, paper)

    go(tree, page)
    for n in [tree, *tree.walk()]:  # around the text there is nothing to see of it
        if n.css and sizes.get(id(n), 0) * 5 > everything * 3:
            n.css.pop('paint', None)


def dress(tree: Node, sheets: list[Sheet], screen: Screen) -> bool:
    """False if it would take too long, and then the tree is of no use any more."""
    try:
        Dresser(tree, sheets, screen).dress()
    except (TimeoutError, RecursionError):
        return False
    _mark_hidden(tree)
    _find_papers(tree)
    return True


def queries(sheets: list[Sheet]) -> list[str]:
    return list(dict.fromkeys(q for s in sheets for r in s.rules for q in r.when))
