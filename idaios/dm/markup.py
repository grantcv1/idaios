"""Markdown and AsciiDoc as they are meant to be read: laid out as rows of text for a pad.

cmark-gfm and asciidoctor turn a file into HTML (see ``formatted.py``), and that is read
here into a tree, and the tree into rows.  Everything is on the grid of the pad's
characters, lines and frames too, so that searching, marking and copying work in it as
in any other pad.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

# How a character looks.
BOLD, ITALIC, CODE, STRIKE, UNDERLINE, HEAD = (1 << n for n in range(6))
# Above these a style has room for two colors that a style sheet gives: the letters' own,
# and that of the paper behind them.
_INK, _PAPER, _COLOR = 8, 40, 0x1FFFFFF

WIDEST = 100  # columns; longer lines are hard to read
NARROWEST = 8  # columns, however deep a list is nested
DEEPEST = 60  # elements inside each other; what is deeper goes beside its parent

BLOCKS = frozenset(
    'address article aside blockquote body center dd details div dl dt fieldset figcaption figure '
    'footer h1 h2 h3 h4 h5 h6 header hr html li main nav ol p pre section summary table tbody td '
    'tfoot th thead tr ul'.split()
)
EMPTY = frozenset('area base br col colgroup embed hr img input link meta source track wbr'.split())
UNSEEN = frozenset('script style head title template'.split())
#: What a head can have in it.  Anything else ends it, as its end tag can be left out.
IN_HEAD = UNSEEN | {'base', 'link', 'meta', 'noscript', 'html'}
HEADINGS = ('h1', 'h2', 'h3', 'h4', 'h5', 'h6')

#: Where HTML lets an end tag be left out: a start tag closes an open one of these,
#: unless one of the second kind is nearer.
CLOSES = {
    'li': ({'li'}, {'ul', 'ol'}),
    'dt': ({'dt', 'dd'}, {'dl'}),
    'dd': ({'dt', 'dd'}, {'dl'}),
    'tr': ({'tr'}, {'table'}),
    'td': ({'td', 'th'}, {'tr', 'table'}),
    'th': ({'td', 'th'}, {'tr', 'table'}),
    'a': ({'a'}, {'td', 'th', 'table'}),
}

STYLES = {
    'b': BOLD,
    'strong': BOLD,
    'summary': BOLD,
    'dt': BOLD,
    'th': BOLD,
    'i': ITALIC,
    'em': ITALIC,
    'cite': ITALIC,
    'var': ITALIC,
    'code': CODE,
    'tt': CODE,
    'samp': CODE,
    'kbd': CODE | BOLD,
    'del': STRIKE,
    's': STRIKE,
    'strike': STRIKE,
    'ins': UNDERLINE,
    'u': UNDERLINE,
}

#: What the fonts have no picture of, and what takes no room.
PLAIN = str.maketrans(
    {
        '✓': 'x',
        '✔': 'x',
        '✅': 'x',
        '↩': '^',
        '\u200b': None,
        '\u200d': None,
        '\ufe0e': None,
        '\ufe0f': None,
        '\u00ad': None,
    }
)
SUPERSCRIPT = str.maketrans('123', '¹²³')
ALERT = re.compile(r'\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*(\n|$)')
BLANKS = re.compile(r'[ \t\r\n\f]+')


# ------------------------------------------------------------------ the tree
@dataclass(eq=False)
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)
    css: dict[str, str] | None = None  # what style sheets say of it (see styling.py)

    @property
    def classes(self) -> list[str]:
        return self.attrs.get('class', '').split()

    def nodes(self) -> Iterator[Node]:
        return (c for c in self.children if isinstance(c, Node))

    def walk(self) -> Iterator[Node]:
        for c in self.nodes():
            yield c
            yield from c.walk()

    def first(self, tag: str, name: str = '') -> Node | None:
        return next(
            (n for n in self.walk() if n.tag == tag and (not name or name in n.classes)), None
        )

    def text(self) -> str:
        return ''.join(c if isinstance(c, str) else c.text() for c in self.children)


def with_ink(style: int, color: tuple[int, int, int] | None) -> int:
    return _with(style, _INK, color)


def with_paper(style: int, color: tuple[int, int, int] | None) -> int:
    return _with(style, _PAPER, color)


def _with(style: int, at: int, color: tuple[int, int, int] | None) -> int:
    said = 0 if color is None else 1 << 24 | color[0] << 16 | color[1] << 8 | color[2]
    return style & ~(_COLOR << at) | said << at


def ink_of(style: int) -> tuple[int, int, int] | None:
    return _color(style >> _INK & _COLOR)


def paper_of(style: int) -> tuple[int, int, int] | None:
    return _color(style >> _PAPER & _COLOR)


def _color(said: int) -> tuple[int, int, int] | None:
    return (said >> 16 & 255, said >> 8 & 255, said & 255) if said else None


@dataclass
class Source:
    """A style sheet of a page: what is in it, or where it is."""

    text: str = ''
    media: str = ''  # what @media would say
    address: str = ''


class _Reader(HTMLParser):
    """Never complains: a README has HTML that people wrote by hand.  What the head says
    of a web page, its title and the address its links start from, goes with the root."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node('body')
        self.open = [self.root]
        self.unseen = 0
        self.in_head = self.in_title = False
        self.sheets: list[Source] = []
        self.in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.in_head and tag not in IN_HEAD:
            self.in_head, self.unseen = False, 0
        if tag in UNSEEN:
            self.unseen += 1
            self.in_head |= tag == 'head'
            self.in_title = tag == 'title' and 'title' not in self.root.attrs
        if tag == 'base':
            self.root.attrs.setdefault('base', dict(attrs).get('href') or '')
            self.root.attrs.setdefault('target', dict(attrs).get('target') or '')
        if tag in ('style', 'link') and self.open[-1].tag != 'svg':
            self._sheet(tag, {k: v or '' for k, v in attrs})
        if self.unseen:
            return
        if tag in BLOCKS and self.open[-1].tag == 'p':
            self.open.pop()
        if tag in CLOSES:
            closed, up_to = CLOSES[tag]
            for i in range(len(self.open) - 1, 0, -1):
                if self.open[i].tag in up_to:
                    break
                if self.open[i].tag in closed:
                    del self.open[i:]
                    break
        node = Node(tag, {k: v or '' for k, v in attrs})
        self.open[-1].children.append(node)
        if tag not in EMPTY and len(self.open) < DEEPEST:
            self.open.append(node)

    def _sheet(self, tag: str, attrs: dict[str, str]) -> None:
        said, media = attrs.get('rel', '').lower().split(), attrs.get('media', '')
        if 'onload' in attrs and 'style' in (attrs.get('as'), *said, media and 'style'):
            media, said = '', ['stylesheet']  # its program would switch it on
        if tag == 'style':
            self.sheets.append(Source('', media))
            self.in_style = True
        elif 'stylesheet' in said and 'alternate' not in said and 'disabled' not in attrs:
            self.sheets.append(Source(media=media, address=attrs.get('href', '')))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in EMPTY:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in UNSEEN:
            self.unseen = max(0, self.unseen - 1)
            self.in_head &= tag != 'head'
            self.in_title = self.in_style = False
            return
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i].tag == tag:
                del self.open[i:]
                return

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.root.attrs['title'] = self.root.attrs.get('title', '') + data
        if self.in_style:
            self.sheets[-1].text += data
        if not self.unseen:
            self.open[-1].children.append(data.translate(PLAIN))


def tree_of(html: str) -> Node:
    return page_of(html)[0]


def page_of(html: str) -> tuple[Node, list[Source]]:
    """The tree, and the style sheets that it asks for."""
    reader = _Reader()
    reader.feed(html)
    reader.close()
    _name_headings(reader.root)
    return reader.root, reader.sheets


def _name_headings(root: Node) -> None:
    """GitHub's names for headings, which links in a Markdown file go by."""
    seen: dict[str, int] = {}
    for n in root.walk():
        if n.tag in HEADINGS and 'id' not in n.attrs:
            name = re.sub(r'[^\w\- ]', '', n.text().strip().lower()).replace(' ', '-')
            count = seen.get(name, 0)
            seen[name] = count + 1
            n.attrs['id'] = f'{name}-{count}' if count else name


# ------------------------------------------------------------------ rows
class Link(str):
    """Where a link in a web page leads, and the window that the page wants it in."""

    target = ''

    @classmethod
    def to(cls, address: str, target: str) -> Link:
        link = cls(address)
        link.target = target.strip()
        return link


class Shown(str):
    """The address of a picture that isn't a link.  Return opens it, a click doesn't."""


@dataclass
class Span:
    start: int
    end: int
    style: int
    link: str = ''


@dataclass
class Picture:
    """A picture, whose first row this is."""

    col: int
    src: str
    size: tuple[int, int]  # in dots of the display


@dataclass
class Row:
    text: str = ''
    spans: list[Span] = field(default_factory=list)
    #: Columns behind a listing, or with a color from a style sheet.
    shades: list[tuple] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)  # what links to here call it

    def beside(self, other: Row, col: int) -> None:
        """Put the other row on this one, from a column that is still free."""
        self.text = self.text.ljust(col) + other.text
        self.spans += [Span(s.start + col, s.end + col, s.style, s.link) for s in other.spans]
        self.shades += [(a + col, b + col, *color) for a, b, *color in other.shades]
        self.pictures += [Picture(p.col + col, p.src, p.size) for p in other.pictures]
        self.ids += other.ids

    def link_at(self, col: int) -> str:
        return next((s.link for s in self.spans if s.link and s.start <= col < s.end), '')


def styled(text: str, style: int = 0) -> Row:
    return Row(text, [Span(0, len(text), style)] if style and text else [])


def beside(first: Row, rest: Row, rows: list[Row], col: int) -> list[Row]:
    """The rows moved to the right, after ``first`` and, below that, ``rest``."""
    out = []
    for i, row in enumerate(rows or [Row()]):
        new = Row()
        new.beside(rest if i else first, 0)
        new.beside(row, col)
        out.append(new)
    return out


def checkbox(row: Row) -> Row:
    """asciidoctor's marks for what is done and what isn't, as in Markdown."""
    if row.text[:2] not in ('x ', '❏ '):
        return row
    new = Row('[x]' if row.text[0] == 'x' else '[ ]')
    spans = [Span(max(0, s.start - 2), s.end - 2, s.style, s.link) for s in row.spans if s.end > 2]
    new.beside(Row(row.text[2:], spans, ids=row.ids), 4)
    return new


def joined(parts: list[list[Row]], gap: int = 1) -> list[Row]:
    out: list[Row] = []
    for rows in parts:
        if rows and out:
            out += [Row() for _ in range(gap)]
        out += rows
    return out


# ------------------------------------------------------------------ text that runs on
@dataclass
class _Run:
    """Text with a style and a link for each character, before it is put in rows."""

    chars: list[str] = field(default_factory=list)
    looks: list[tuple[int, str]] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)

    def add(self, text: str, look: tuple[int, str]) -> None:
        text = BLANKS.sub(' ', text)
        if text[:1] == ' ' and (not self.chars or self.chars[-1] in ' \n'):
            text = text[1:]
        self.chars += text
        self.looks += [look] * len(text)

    def newline(self) -> None:
        while self.chars and self.chars[-1] == ' ':
            self.chars.pop()
            self.looks.pop()
        self.chars.append('\n')
        self.looks.append((0, ''))

    def row(self, a: int, b: int) -> Row:
        row = Row(''.join(self.chars[a:b]).replace('\xa0', ' '))
        for i in range(a, b):
            style, link = self.looks[i]
            last = row.spans[-1] if row.spans else None
            if last and last.end == i - a and (last.style, last.link) == (style, link):
                last.end += 1
            elif style or link:
                row.spans.append(Span(i - a, i - a + 1, style, link))
        return row

    def rows(self, width: int) -> list[Row]:
        s = ''.join(self.chars).rstrip(' \n')
        out, a = [], 0
        while a < len(s):
            end = s.find('\n', a, a + width + 1)
            if end < 0:
                end = len(s)
                if end - a > width:
                    end = s.rfind(' ', a, a + width + 1)
                    if end <= a:
                        end = a + width  # a word wider than the window
            out.append(self.row(a, len(s[:end].rstrip(' '))))
            a = end + (s[end : end + 1] in (' ', '\n'))
        if self.ids:
            out = out or [Row()]
            out[0].ids += self.ids
        return out


# ------------------------------------------------------------------ the layout
class Layout:
    """Lays a tree out for a width.

    ``size_of`` says how large a picture is, in dots of the display, or None for one
    that can't be shown, or can't yet.  ``cell`` is the size of a character in the same
    dots.
    """

    def __init__(
        self,
        size_of: Callable[[str], tuple[int, int] | None],
        cell: tuple[int, int],
    ) -> None:
        self.size_of = size_of
        self.cell = cell
        self.measuring = False  # how wide would it be, if there were room

    def rows(self, tree: Node, width: int) -> list[Row]:
        return self.blocks(tree, max(NARROWEST, min(width, WIDEST))) or [Row()]

    # -------------------------------------------------------------- blocks
    def blocks(self, node: Node, width: int, style: int = 0, gap: int = 1) -> list[Row]:
        """What is in an element, one thing below the other."""
        parts: list[list[Row]] = []
        inline: list[Node | str] = []
        centered = self.centered(node)

        def flush() -> None:
            if inline:
                parts.append(self.paragraph(inline, width, style, centered))
                inline.clear()

        for c in node.children:
            if isinstance(c, Node) and (c.tag in BLOCKS or self.has_block(c)):
                flush()
                rows = self.block(c, width, style)
                if centered and c.tag not in ('table', 'ul', 'ol', 'pre'):
                    rows = self.center(rows, width) if not self.centered(c) else rows
                if c.attrs.get('id'):
                    rows = rows or [Row()]
                    rows[0].ids.append(c.attrs['id'])
                parts.append(rows)
            else:
                inline.append(c)
        flush()
        return joined(parts, gap)

    def look(self, node: Node, style: int) -> int:
        """The style of what is in an element, which stands where this one holds."""
        return style | STYLES.get(node.tag, 0)

    @staticmethod
    def has_block(node: Node) -> bool:
        return any(n.tag in BLOCKS for n in node.walk())

    @staticmethod
    def centered(node: Node) -> bool:
        return (
            node.tag == 'center'
            or node.attrs.get('align', '').lower() == 'center'
            or 'text-center' in node.classes
        )

    def center(self, rows: list[Row], width: int) -> list[Row]:
        if self.measuring:
            return rows
        out = []
        by = 0
        for row in rows:
            if row.pictures or row.text:  # the empty rows of a picture go with it
                wide = [p.col + self.columns(p.size[0]) for p in row.pictures]
                by = max(0, (width - max([len(row.text), *wide])) // 2)
            new = Row()
            new.beside(row, by if row.text or row.spans else 0)
            out.append(new)
        return out

    def block(self, node: Node, width: int, style: int) -> list[Row]:
        tag, classes = node.tag, node.classes
        style = self.look(node, style)
        if tag in HEADINGS:
            return self.heading(node, width, BOLD | HEAD)
        if tag == 'pre':
            return self.listing(node, width)
        if tag == 'hr':
            return [styled('─' * (3 if self.measuring else width), HEAD)]
        if tag in ('ul', 'ol'):
            return self.items(node, width, style)
        if tag == 'dl':
            return self.definitions(node, width, style)
        if tag == 'table':
            return self.table(node, width, style)
        if tag == 'blockquote':
            return self.quotation(node, width, style)
        if 'admonitionblock' in classes:
            label, body = node.first('td', 'icon'), node.first('td', 'content')
            if label and body:
                return self.beside_bar(label.text().strip(), body, width, style)
        if 'sidebarblock' in classes or 'exampleblock' in classes:
            return self.beside_bar('', node, width, style)
        if 'title' in classes or node.attrs.get('id') == 'toctitle' or tag == 'figcaption':
            style |= BOLD
        # the title of a listing, or a picture, stays with it
        tight = any('title' in n.classes for n in node.nodes())
        return self.blocks(node, width, style, gap=0 if tight else 1)

    def heading(self, node: Node, width: int, style: int) -> list[Row]:
        rows = self.paragraph(node.children, width, style, self.centered(node))
        line = {'h1': '═', 'h2': '─'}.get(node.tag)
        if line and rows and not self.measuring:
            rows.append(styled(line * width, HEAD))
        return rows

    def listing(self, node: Node, width: int) -> list[Row]:
        """As it is, on a shade.  A line that is too long goes on past the window's edge."""
        rows = [Row()]
        pieces = list(self.pieces(node, 0, ''))
        for i, (text, look, link) in enumerate(pieces):
            if i == len(pieces) - 1:
                text = text.rstrip('\n')
            for k, part in enumerate(text.split('\n')):
                if k:
                    rows.append(Row())
                row = rows[-1]
                part = (row.text + part).expandtabs(8)[len(row.text) :]
                if part and (look & ~CODE or link):
                    row.spans.append(
                        Span(len(row.text), len(row.text) + len(part), look & ~CODE, link)
                    )
                row.text += part
        out = beside(Row(), Row(), rows, 2)
        if not self.measuring:
            wide = max(width, max(len(r.text) for r in out) + 1)
            for r in out:
                r.shades = [(0, wide)]
        return out

    def pieces(self, node: Node, style: int, link: str) -> Iterator[tuple[str, int, str]]:
        for c in node.children:
            if isinstance(c, str):
                yield c, style, link
            elif c.tag == 'br':
                yield '\n', style, link
            else:
                yield from self.pieces(c, self.look(c, style), c.attrs.get('href', '') or link)

    def beside_bar(self, label: str, body: Node, width: int, style: int) -> list[Row]:
        rows = self.blocks(body, max(NARROWEST, width - 2), style)
        if label:
            rows = [styled(label.upper(), BOLD | HEAD), *rows]
        bar = styled('│', HEAD)
        return beside(bar, bar, rows, 2)

    def quotation(self, node: Node, width: int, style: int) -> list[Row]:
        """GitHub has notes and warnings as a quotation that begins with [!NOTE]."""
        first = next(node.nodes(), None)
        if first is not None and first.children and isinstance(first.children[0], str):
            m = ALERT.match(first.children[0])
            if m:
                rest = Node(first.tag, first.attrs, [first.children[0][m.end() :]])
                rest.children += first.children[1:]
                at = node.children.index(first)
                empty = not rest.text().strip() and len(rest.children) == 1
                body = [*([] if empty else [rest]), *node.children[at + 1 :]]
                return self.beside_bar(m[1], Node('div', {}, body), width, style)
        return self.beside_bar('', node, width, style)

    # -------------------------------------------------------------- lists
    def items(self, node: Node, width: int, style: int, depth: int = 0) -> list[Row]:
        items = [c for c in node.nodes() if c.tag == 'li']
        marks = self.numbers(node, len(items)) if node.tag == 'ol' else None
        wide = max(map(len, marks), default=0) + 1 if marks else 2
        parts = []
        for i, item in enumerate(items):
            inner = max(NARROWEST, width - wide)
            rows: list[Row] = []
            own: list[Node | str] = []  # all but the lists in it
            several = 0
            for c in [*item.children, None]:
                nested = isinstance(c, Node) and self.only_list(c)
                if c is not None and not nested:
                    own.append(c)
                    several += isinstance(c, Node) and c.tag in BLOCKS
                    continue
                if own:
                    rows += self.blocks(
                        Node('li', {}, own, item.css), inner, self.look(item, style)
                    )
                    own = []
                if nested:
                    rows += self.items(nested, inner, style, depth + 1)
            mark = marks[i].rjust(wide - 1) if marks else self.bullet(node, depth)
            if rows and 'checklist' in node.classes:
                rows[0] = checkbox(rows[0])
            if rows and not marks and rows[0].text.startswith(('[x] ', '[ ] ')):
                mark = ''
            rows = beside(styled(mark, HEAD), Row(), rows, wide)
            if item.attrs.get('id'):
                rows[0].ids.append(item.attrs['id'])
            parts.append((rows, several > 1))
        out: list[Row] = []
        for i, (rows, long) in enumerate(parts):
            if i and (long or parts[i - 1][1]):
                out.append(Row())
            out += rows
        return out

    def bullet(self, node: Node, depth: int) -> str:
        return '•◦▪'[min(depth, 2)]

    def only_list(self, node: Node) -> Node | None:
        """The list that this is, or that is all there is in it: asciidoctor puts
        each in a div."""
        if node.tag in ('ul', 'ol'):
            return node
        inside = [c for c in node.children if isinstance(c, Node) or c.strip()]
        if node.tag == 'div' and len(inside) == 1 and isinstance(inside[0], Node):
            return self.only_list(inside[0])
        return None

    @staticmethod
    def numbers(node: Node, count: int) -> list[str]:
        try:
            start = int(node.attrs.get('start', '1'))
        except ValueError:
            start = 1
        kind = node.attrs.get('type', '1')
        out = []
        for n in range(start, start + count):
            if kind in ('a', 'A') and 1 <= n <= 26:
                out.append(chr(ord(kind) + n - 1) + '.')
            elif kind in ('i', 'I') and 1 <= n < 4000:
                out.append((roman(n) if kind == 'I' else roman(n).lower()) + '.')
            else:
                out.append(f'{n}.')
        return out

    def definitions(self, node: Node, width: int, style: int) -> list[Row]:
        out: list[Row] = []
        for c in node.nodes():
            if c.tag == 'dt':
                out += self.blocks(c, width, self.look(c, style))
            elif c.tag == 'dd':
                out += beside(
                    Row(), Row(), self.blocks(c, max(NARROWEST, width - 4), self.look(c, style)), 4
                )
            else:  # HTML lets a div be around each pair
                out += self.block(c, width, style)
            if c.attrs.get('id') and out:
                out[-1].ids.append(c.attrs['id'])
        return out

    # -------------------------------------------------------------- tables
    def table(self, node: Node, width: int, style: int) -> list[Row]:
        cells, heads = self.cells_of(node)
        out = []
        for c in node.nodes():
            if c.tag == 'caption':
                out += self.blocks(c, width, style | BOLD)
        if not cells:
            return out
        columns = max(at + span for row in cells for at, span, _ in row)
        widths = self.widths(cells, columns, width - 3 * columns - 1, style)

        def line(left: str, middle: str, right: str) -> Row:
            return styled(left + middle.join('─' * (w + 2) for w in widths) + right, HEAD)

        out.append(line('┌', '┬', '┐'))
        before = 1
        for i, row in enumerate(cells):
            done = self.table_row(row, widths, style)
            if i and ((heads[i - 1] and not heads[i]) or len(done) > 1 or before > 1):
                out.append(line('├', '┼', '┤'))
            out += done
            before = len(done)
        out.append(line('└', '┴', '┘'))
        return out

    @staticmethod
    def cells_of(node: Node) -> tuple[list[list[tuple[int, int, Node]]], list[bool]]:
        """For each row its cells, each with its first column and how many it has, and
        whether the row is a heading."""
        rows, heads = [], []
        found = [(c, False) for c in node.nodes() if c.tag == 'tr']
        for part in node.nodes():
            if part.tag in ('thead', 'tbody', 'tfoot'):
                found += [(c, part.tag == 'thead') for c in part.nodes() if c.tag == 'tr']
        taken: dict[int, int] = {}  # by a cell of a row above: how many rows more
        for tr, head in found:
            row, at = [], 0
            blocked = {k for k, n in taken.items() if n > 0}
            taken = {k: n - 1 for k, n in taken.items() if n > 1}
            for cell in tr.nodes():
                if cell.tag not in ('td', 'th'):
                    continue
                while at in blocked:
                    at += 1
                span, down = (_number(cell.attrs.get(k)) for k in ('colspan', 'rowspan'))
                row.append((at, span, cell))
                if down > 1:
                    taken.update(dict.fromkeys(range(at, at + span), down - 1))
                at += span
            if row:
                rows.append(row)
                heads.append(head or all(c.tag == 'th' for _, _, c in row))
        return rows, heads

    def widths(self, cells: list, columns: int, room: int, style: int) -> list[int]:
        """Each column as wide as what is in it if there is room, and otherwise at
        least its longest word."""
        wish, least = [1] * columns, [1] * columns
        was, self.measuring = self.measuring, True
        for row in cells:
            for at, span, cell in row:
                if span > 1:
                    continue
                rows = self.blocks(cell, 1 << 20, style)
                for r in rows:
                    wide = [self.columns(p.size[0]) for p in r.pictures]
                    wish[at] = max([wish[at], len(r.text), *wide])
                    least[at] = max([least[at], *map(len, r.text.split())])
        self.measuring = was
        if sum(wish) <= room or self.measuring:
            return wish
        if sum(least) > room:
            # words will be cut; those of narrow columns last
            share = max(3, room // columns)
            for _ in range(3):
                small = [w for w in least if w <= share]
                if len(small) < columns:
                    share = max(3, (room - sum(small)) // (columns - len(small)))
            return [min(w, share) for w in least]
        spare, more = room - sum(least), sum(wish) - sum(least)
        return [a + (b - a) * spare // more for a, b in zip(least, wish)]

    def table_row(self, row: list, widths: list[int], style: int) -> list[Row]:
        done = []
        for at, span, cell in row:
            wide = sum(widths[at : at + span]) + 3 * (span - 1)
            left = sum(widths[:at]) + 3 * at
            rows = self.blocks(cell, wide, self.look(cell, style))
            done.append((left, wide, self.aligned(cell, rows, wide)))
        out = []
        starts = {left for left, _, _ in done}
        inside = [(left, left + wide) for left, wide, _ in done]
        edges = {0}
        for w in widths:
            edges.add(max(edges) + w + 3)
        for i in range(max(len(rows) for _, _, rows in done)):
            new = Row()
            for x in sorted(edges):
                # no line through a cell that has several columns
                if x in starts or not any(a < x < b for a, b in inside):
                    new.beside(styled('│', HEAD), x)
                for left, _, rows in done:
                    if left == x and i < len(rows):
                        new.beside(rows[i], x + 2)
            out.append(new)
        return out

    def aligned(self, cell: Node, rows: list[Row], width: int) -> list[Row]:
        how = cell.attrs.get('align', '').lower()
        for c in cell.classes:
            if c.startswith('halign-'):
                how = c[7:]
        if how == 'center':
            return self.center(rows, width)
        if how == 'right' and not self.measuring:
            return [beside(Row(), Row(), [r], max(0, width - len(r.text)))[0] for r in rows]
        return rows

    # -------------------------------------------------------------- text
    def paragraph(
        self, children: list[Node | str], width: int, style: int, centered: bool
    ) -> list[Row]:
        """Text, wrapped.  A picture in it gets rows of its own."""
        out: list[Row] = []
        run = _Run()

        def flush() -> None:
            nonlocal run
            out.extend(run.rows(width))
            run = _Run()

        def add(items: list[Node | str], style: int, link: str) -> None:
            for c in items:
                if isinstance(c, str):
                    run.add(c, (style, link))
                    continue
                if name := c.attrs.get('id') or c.attrs.get('name'):
                    run.ids.append(name)
                if c.tag == 'img':
                    src = c.attrs.get('src', '')
                    size = self.picture_size(c, width)
                    if size:
                        flush()
                        out.extend(self.picture(src, size, link))
                    else:
                        run.add(self.described(c), (style, link or Shown(src)))
                elif c.tag == 'br':
                    run.newline()
                elif c.tag == 'input':
                    if c.attrs.get('type') == 'checkbox':
                        run.add('[x] ' if 'checked' in c.attrs else '[ ] ', (style, link))
                elif c.tag == 'sup':
                    raised(c, style, link)
                elif c.tag == 'q':
                    add(['"', *c.children, '"'], style, link)
                else:
                    add(c.children, self.look(c, style), c.attrs.get('href', '') or link)

        def raised(node: Node, style: int, link: str) -> None:
            text = node.text().strip()
            if 'footnote-ref' in node.classes:
                add(['[', *node.children, ']'], style, link)
            elif node.first('a') or not text:
                add(node.children, style, link)
            elif set(text) <= set('123'):
                run.add(text.translate(SUPERSCRIPT), (style, link))
            else:
                run.add('^' + (text if text.isalnum() else f'({text})'), (style, link))

        add(children, style, '')
        flush()
        return self.center(out, width) if centered else out

    # -------------------------------------------------------------- pictures
    def columns(self, dots: int) -> int:
        return -(-dots // self.cell[0])

    def picture_size(self, node: Node, width: int) -> tuple[int, int] | None:
        """As large as the file says, or the picture is, but not wider than the text."""
        size = self.size_of(node.attrs.get('src', ''))
        if not size:
            return None
        w, h = size
        room = min(width, WIDEST) * self.cell[0]
        said = [
            re.match(r'(\d+(?:\.\d+)?)(%|px)?\s*$', node.attrs.get(k, ''))
            for k in ('width', 'height')
        ]
        if said[0]:
            k = float(said[0][1]) * (room / 100 if said[0][2] == '%' else 1) / w
        elif said[1] and said[1][2] != '%':
            k = float(said[1][1]) / h
        else:
            k = 1
        k = min(k, room / w)
        return max(1, round(w * k)), max(1, round(h * k))

    def described(self, node: Node) -> str:
        """What stands in the text for a picture that isn't shown."""
        name = node.attrs.get('src', '').rsplit('/', 1)[-1]
        return f'[{node.attrs.get("alt", "").strip() or name or "picture"}]'

    def picture(self, src: str, size: tuple[int, int], link: str) -> list[Row]:
        rows = [Row() for _ in range(-(-size[1] // self.cell[1]))]
        rows[0].pictures.append(Picture(0, src, size))
        for r in rows:
            r.spans.append(Span(0, self.columns(size[0]), 0, link or Shown(src)))
        return rows


def _number(said: str | None) -> int:
    return min(int(said), 100) if said and said.isdecimal() and int(said) else 1


def roman(n: int) -> str:
    out = ''
    steps = 'M 1000 CM 900 D 500 CD 400 C 100 XC 90 L 50 XL 40 X 10 IX 9 V 5 IV 4 I 1'.split()
    for letters, value in zip(steps[::2], map(int, steps[1::2])):
        out += letters * (n // value)
        n %= value
    return out


# ------------------------------------------------------------------ places
class Places:
    """Which row is the same place after the rows have been laid out for another width:
    the one with as many letters before it."""

    def __init__(self, rows: list[Row]) -> None:
        self.before = [0]
        for r in rows:
            letters = sum(1 for ch in r.text if unicodedata.category(ch)[0] in 'LN')
            self.before.append(self.before[-1] + letters + len(r.pictures))

    def of(self, line: int) -> tuple[int, int]:
        """The letters before a row, and how many rows since that number was reached."""
        n = self.before[min(line, len(self.before) - 1)]
        first = line
        while first and self.before[first - 1] == n:
            first -= 1
        return n, line - first

    def row(self, place: tuple[int, int]) -> int:
        n, further = place
        last = len(self.before) - 2
        at = min(last, bisect_right(self.before, n) - 1)
        while at and self.before[at - 1] == n:
            at -= 1
        while further and at < last and self.before[at + 1] == n:
            at += 1
            further -= 1
        return at
