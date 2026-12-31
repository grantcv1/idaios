"""The layout of a web page that has style sheets: boxes, columns and colors on the grid of
a pad's characters.

It goes by the ``css`` that ``styling.py`` has given each node.  Blank space is at most
one line, and a few columns; a box whose contents would become too narrow beside others
goes below them, as on a phone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .cssvalue import COLUMN, EM, Color, color, length
from .markup import (
    BLOCKS,
    BOLD,
    CODE,
    HEAD,
    HEADINGS,
    ITALIC,
    NARROWEST,
    STRIKE,
    UNDERLINE,
    Node,
    Row,
    beside,
    roman,
    styled,
    with_ink,
    with_paper,
)
from .styling import is_block, words
from .webpage import WebLayout

HALF_LINE = 8  # dots: from here on, space above or below is an empty line
COLUMN_LEAST = 18  # columns, or things go below each other
COLUMNS_DEEPEST = 3  # columns in columns
BESIDE_LEAST = 34  # and of the text beside something that floats
INDENT_MOST = 8
MARK_MOST = 24  # dots: a font from this size on is a heading's

_MARKS = {'disc': '•', 'circle': '◦', 'square': '▪', 'none': ''}
_ENDS = {'right': 'right', 'end': 'right', 'center': 'center', '-webkit-center': 'center'}


@dataclass
class Flow:
    """Rows, with the space that they want to the rows above and below them, in dots."""

    rows: list[Row] = field(default_factory=list)
    above: float = 0.0
    below: float = 0.0


class StyledLayout(WebLayout):
    def __init__(self, size_of, cell: tuple[int, int], paper: Color) -> None:
        super().__init__(size_of, cell)
        self.page_ink: Color | None = None
        self.page_paper = paper
        self.wide: dict[int, tuple[int, int]] = {}  # how wide a node would be, and must be
        self.blocky: dict[int, bool] = {}
        self.in_columns = 0
        self.alone: set[int] = set()  # by id: a column that has come to stand by itself
        # By the node's id; the nodes are kept, or a new one could get the id of an old one.
        self.known_parts: dict[int, tuple[Node, list]] = {}
        self.known_children: dict[int, tuple[Node, list]] = {}

    def rows(self, tree: Node, width: int) -> list[Row]:
        body = next((n for n in [*tree.walk()] if n.tag == 'body' and n.css), tree)
        self.page_ink = self._color(body, 'color')
        return super().rows(tree, width)

    # -------------------------------------------------------------- values
    def _color(self, node: Node, name: str) -> Color | None:
        said = color(node.css.get(name, '')) if node.css else None
        return said[:3] if said and said[3] > 0.3 else None

    def dots(self, node: Node, name: str, width: int = 0) -> float | None:
        """None is auto, or nothing said.  ``width`` is what a percentage is of."""
        said = (node.css or {}).get(name)
        if said is None:
            return None
        em = float((node.css or {}).get('font-size', EM))
        return length(said, em, float(width * COLUMN))

    def columns_of(self, node: Node, name: str, width: int) -> int:
        dots = self.dots(node, name, width) or 0.0
        return min(INDENT_MOST, max(0, int(dots / COLUMN + 0.5)))

    def look(self, node: Node, style: int) -> int:
        if node.css is None:
            return super().look(node, style)
        css, was = node.css, style
        style = super().look(node, style) & ~(BOLD | ITALIC)
        weight = css.get('font-weight', 'normal')
        if weight in ('bold', 'bolder') or (weight.isdecimal() and int(weight) >= 600):
            style |= BOLD
        if css.get('font-style', 'normal').startswith(('italic', 'oblique')):
            style |= ITALIC
        if float(css.get('font-size', EM)) >= MARK_MOST and not self.block_in(node):
            style |= BOLD
        if line := css.get('text-decoration-line'):
            if 'none' in line:
                style &= ~(UNDERLINE | STRIKE) | was & (UNDERLINE | STRIKE)
            style |= UNDERLINE * ('underline' in line) | STRIKE * ('line-through' in line)
        ink = self._color(node, 'color')
        style = with_ink(style, None if ink == self.page_ink else ink)
        paint = css.get('paint')
        if paint and not self.is_block(node):
            if paint == 'soft':
                style |= CODE
            elif said := color(paint):
                style = with_paper(style & ~CODE, said[:3])
        return style

    def is_block(self, node: Node) -> bool:
        return is_block(node) or self.block_in(node)

    def block_in(self, node: Node) -> bool:
        known = self.blocky.get(id(node))
        if known is None:
            known = any(self.is_block(n) for n in node.nodes())
            self.blocky[id(node)] = known
        return known

    def centered(self, node: Node) -> bool:
        said = (node.css or {}).get('text-align')
        return said in ('center', '-webkit-center') if said else super().centered(node)

    # -------------------------------------------------------------- one below the other
    def blocks(self, node: Node, width: int, style: int = 0, gap: int = 1) -> list[Row]:
        if gap and node.css is not None:
            return self.flow(node, width, style).rows
        if node.css is None and any(n.css is not None for n in node.nodes()):
            return self.flow(node, width, style).rows
        return super().blocks(node, width, style, gap)

    def flow(self, node: Node, width: int, style: int) -> Flow:
        out = Flow()
        before: float | None = None  # the space that the last thing wants below it
        how = (node.css or {}).get('display', '')
        apart = (
            (self.dots(node, 'row-gap', width) or 0.0) if 'flex' in how or 'grid' in how else 0.0
        )
        side: _Side | None = None
        for part in self.parts(node):
            if isinstance(part, list):
                room = side.room if side else width
                rows = self.paragraph(part, room, style, False)
                done = Flow(self.lined_up(node, rows, room)) if rows else Flow()
            elif self.floats(part) and 'stacked' not in (node.css or {}):
                if side:
                    out.rows += side.rest()
                side = self.beside(part, width, style)
                if side:
                    if before is not None and max(before, side.above) >= HALF_LINE and out.rows:
                        out.rows.append(Row())
                    before = None
                    continue
                done = self.box(part, width, style)
            else:
                if side and (part.css or {}).get('clear', 'none') != 'none':
                    out.rows += side.rest()
                    side = None
                done = self.box(part, side.room if side else width, style)
            if not isinstance(part, list) and part.attrs.get('id') and not done.rows:
                done.rows = [Row()]
            if not done.rows:
                before = None if before is None else max(before, done.above, done.below)
                continue
            if not isinstance(part, list) and part.attrs.get('id'):
                done.rows[0].ids.append(part.attrs['id'])
            if before is None:
                out.above = max(out.above, done.above) if not out.rows else out.above
            elif max(before, done.above, apart) >= HALF_LINE:
                done.rows.insert(0, Row())
            before = done.below
            if side:
                done.rows = side.take(done.rows)
                side = side if side.rows else None
            out.rows += done.rows
        if side:
            out.rows += side.rest()
        out.below = before or 0.0
        return out

    def parts(self, node: Node) -> list[Node | list[Node | str]]:
        """The blocks in it, and the runs of text between them.  Several things that float
        are columns, and what floats in a paragraph comes before it."""
        if id(node) not in self.known_parts:
            self.known_parts[id(node)] = node, self._parts(node)
        return self.known_parts[id(node)][1]

    def _parts(self, node: Node) -> list[Node | list[Node | str]]:
        found: list[Node | list[Node | str]] = []
        for c in node.children:
            if isinstance(c, Node) and c.css and c.tag == 'p' and not self.block_in(c):
                floating = [n for n in c.nodes() if self.floats(n)]
                if floating:
                    found += floating
                    c.children = [n for n in c.children if n not in floating]
            if isinstance(c, Node) and (self.is_block(c) or self.floats(c)):
                found.append(c)
            elif found and isinstance(found[-1], list):
                found[-1].append(c)
            elif isinstance(c, Node) or c.strip():
                found.append([c])
        if 'stacked' in (node.css or {}):  # they had no room beside each other
            return found
        out: list[Node | list[Node | str]] = []
        row: list[Node] = []
        for part in [*found, None]:
            if part is not None and not isinstance(part, list) and self.floats(part):
                row.append(part)
                continue
            if len(row) > 1:
                given = {'display': 'flex', 'flex-wrap': 'wrap', 'floating': 'yes'}
                out.append(Node('div', {}, list(row), given))
            else:
                out += row
            row = []
            if part is not None:
                out.append(part)
        return out

    @staticmethod
    def floats(node: Node) -> bool:
        return (node.css or {}).get('float', 'none') in (
            'left',
            'right',
            'inline-start',
            'inline-end',
        )

    def lined_up(self, node: Node, rows: list[Row], width: int) -> list[Row]:
        how = _ENDS.get((node.css or {}).get('text-align', ''))
        if how is None:
            how = (
                'center' if super().centered(node) and 'text-align' not in (node.css or {}) else ''
            )
        return self.moved(rows, width, how)

    def moved(self, rows: list[Row], width: int, how: str) -> list[Row]:
        """As CSS has it, a line that is too long for it stays at the left."""
        if self.measuring or not how:
            return rows
        if how == 'center':
            return self.center(rows, width)
        wide = max((self.row_width(r) for r in rows if r.pictures), default=0)
        return beside_each(rows, [width - (self.row_width(r) if r.text else wide) for r in rows])

    def row_width(self, row: Row) -> int:
        return max([len(row.text), *(p.col + self.columns(p.size[0]) for p in row.pictures)])

    # -------------------------------------------------------------- beside the text
    def beside(self, node: Node, width: int, style: int) -> _Side | None:
        """Something that floats, or None if the text beside it would be too narrow."""
        if self.measuring:
            return None
        said = self.dots(node, 'width', width)
        wide = int(said / COLUMN + 0.5) if said else self.natural(node, style)[0]
        wide = max(min(wide, width * 2 // 5), min(self.natural(node, style)[1], width // 2))
        if width - wide - 2 < BESIDE_LEAST or wide < 1:
            return None
        self.in_columns += 1
        if node.tag == 'img':
            rows, above = self.paragraph([node], wide, style, False), 0.0
        else:
            done = self.box(node, wide, style)
            rows, above = done.rows, done.above
        self.in_columns -= 1
        if not rows or max(map(self.row_width, rows)) > wide:
            return None
        right = node.css is not None and node.css['float'] in ('right', 'inline-end')
        return _Side(rows, wide, width, right, above)

    # -------------------------------------------------------------- a box
    def block(self, node: Node, width: int, style: int) -> list[Row]:
        return self.box(node, width, style).rows

    def box(self, node: Node, width: int, style: int) -> Flow:
        """An element with what is around it: margin, border, padding and paper."""
        if node.css is None:
            rows = super().block(node, width, style)
            space = 16.0 if node.tag in BLOCKS and node.tag not in ('div', 'li') else 0.0
            return Flow(rows, space, space)
        if self.measuring:
            wish, least = self.natural(node, style)
            return Flow([Row('x' * least + ' ' * (wish - least))] if wish else [])
        style = style & ~CODE if node.css.get('paint') else style
        edges = _Edges(self, node, width)
        inner = self.inner_width(node, width, edges)
        room = max(NARROWEST, inner - edges.left - edges.right)
        done = self.inside(node, room, style)
        if not done.rows:
            space = [self.dots(node, f'margin-{s}', width) or 0.0 for s in ('top', 'bottom')]
            return Flow([], max(space), 0.0)
        out = edges.around(done, room)
        free = width - inner
        by = self.columns_of(node, 'margin-left', width)
        if node.css.get('margin-left') == 'auto':  # in the middle, or at the right
            by = free // 2 if node.css.get('margin-right') == 'auto' else free
        if by := min(by, max(0, width - inner)):
            out.rows = beside(Row(), Row(), out.rows, by)
        return out

    def inner_width(self, node: Node, width: int, edges: _Edges) -> int:
        """That of the box, without its margins."""
        css = node.css or {}
        room = width
        for s in ('left', 'right'):
            if css.get(f'margin-{s}') != 'auto':
                room -= self.columns_of(node, f'margin-{s}', width)
        room = max(room, min(width, COLUMN_LEAST))
        for name in ('width', 'max-width'):
            dots = self.dots(node, name, width)
            if id(node) in self.alone and name == 'width':
                continue
            if dots and node.tag not in ('table', 'td', 'th', 'pre', 'body', 'html'):
                least = min(room, max(COLUMN_LEAST, self.natural(node, 0)[1]))
                room = min(room, max(least, int(dots / COLUMN + 0.5)))
        return room

    def inside(self, node: Node, width: int, style: int) -> Flow:
        """The contents, by the kind of element."""
        css = node.css or {}
        how = css.get('display', '')
        style = self.look(node, style)
        if node.tag in HEADINGS and not self.block_in(node):
            return Flow(self.titled(node, width, style | BOLD | HEAD))
        if 'flex' in how and css.get('flex-direction', 'row').startswith('row'):
            return Flow(self.in_line(node, width, style))
        if 'grid' in how:
            return Flow(self.in_grid(node, width, style))
        if node.tag == 'table':
            return Flow(self.table(node, width, style))
        if node.tag in ('ul', 'ol') and how not in ('flex', 'grid'):
            items = list(node.nodes())
            if items and all(i.tag == 'li' and self.is_item(i) for i in items):
                return Flow(self.items(node, width, style))
        elif node.tag in ('pre', 'hr', 'dl', 'blockquote'):
            return Flow(super().block(node, width, style))
        cells = [n for n in node.nodes() if (n.css or {}).get('display') == 'table-cell']
        if len(cells) > 1 and node.tag != 'tr':
            return Flow(self.in_line(node, width, style))
        return self.flow(node, width, style)

    def is_item(self, node: Node) -> bool:
        return not self.floats(node) and (node.css or {}).get('display', 'list-item') in (
            'list-item',
            'block',
        )

    def titled(self, node: Node, width: int, style: int) -> list[Row]:
        rows = self.lined_up(node, self.paragraph(node.children, width, style, False), width)
        line = {'h1': '═', 'h2': '─'}.get(node.tag)
        painted = (node.css or {}).get('paint', 'none') != 'none'
        if line and rows and not (self.measuring or self.in_columns or painted):
            rows.append(styled(line * width, HEAD))
        return rows

    def listing(self, node: Node, width: int) -> list[Row]:
        rows = super().listing(node, width)
        if self.in_columns:  # a line that goes on would run into the next column
            rows = [new for r in rows for new in cut(r, width)]
        paint = color((node.css or {}).get('paint', ''))
        if paint:
            for r in rows:
                r.shades = [(a, b, paint[:3]) for a, b, *_ in r.shades]
        return rows

    # -------------------------------------------------------------- lists
    def items(self, node: Node, width: int, style: int, depth: int = 0) -> list[Row]:
        kinds = {(i.css or {}).get('list-style-type', '') for i in node.nodes()}
        if kinds != {'none'}:
            return super().items(node, width, style, depth)
        return self.flow(node, width, style).rows

    def bullet(self, node: Node, depth: int) -> str:
        first = next(node.nodes(), None)
        said = ((first.css if first else None) or {}).get('list-style-type', '')
        if said[:1] in ('"', "'"):
            return said.strip('"\'').strip()[:1]
        return _MARKS.get(said) or super().bullet(node, depth)

    def numbers(self, node: Node, count: int) -> list[str]:
        first = next(node.nodes(), None)
        said = ((first.css if first else None) or {}).get('list-style-type', '')
        kind = {'lower': str.lower, 'upper': str.upper}.get(said.partition('-')[0])
        if kind and said.endswith(('alpha', 'latin', 'roman')):
            start = node.attrs.get('start', '1')
            at = int(start) if start.isdecimal() else 1
            if said.endswith('roman'):
                return [kind(roman(n)) + '.' for n in range(at, at + count)]
            if at + count <= 27:
                return [kind(chr(96 + n)) + '.' for n in range(at, at + count)]
        return super().numbers(node, count)

    # -------------------------------------------------------------- tables
    def aligned(self, cell: Node, rows: list[Row], width: int) -> list[Row]:
        if 'text-align' in (cell.css or {}):
            return rows  # each paragraph in it is where it belongs
        return super().aligned(cell, rows, width)

    def table_row(self, row: list, widths: list[int], style: int) -> list[Row]:
        rows = super().table_row(row, widths, style)
        for at, span, cell in row:
            paint = (cell.css or {}).get('paint', 'none')
            if paint != 'none':
                a = sum(widths[:at]) + 3 * at + 1
                b = a + sum(widths[at : at + span]) + 3 * (span - 1) + 2
                for r in rows:
                    r.shades.insert(0, shade(a, b, paint))
        return rows

    # -------------------------------------------------------------- side by side
    def natural(self, node: Node, style: int) -> tuple[int, int]:
        """How wide a box would be if there were room, and its longest word."""
        known = self.wide.get(id(node))
        if known:
            return known
        was, self.measuring = self.measuring, True
        if node.tag == 'img':
            rows = self.paragraph([node], 1 << 16, style, False)
        else:
            rows = self.inside(node, 1 << 16, style).rows
        self.measuring = was
        wish = max(map(self.row_width, rows), default=0)
        # but not the lines of a table, which can be shorter
        parts = [w for r in rows for w in r.text.split() if w[0] not in '─═┌├└│']
        least = max(map(len, parts), default=0)
        if node.tag == 'table' and rows:
            least = max(least, min(wish, 6 * max(r.text.count('│') for r in rows)))
        least = max([least, *(min(12, self.row_width(r)) for r in rows if r.pictures)])
        edges = _Edges(self, node, 100)
        more = edges.left + edges.right
        for s in ('left', 'right'):
            more += self.columns_of(node, f'margin-{s}', 100)
        if (said := self.dots(node, 'width')) and '%' not in (node.css or {})['width']:
            wish = max(least, int(said / COLUMN + 0.5) - more)
        self.wide[id(node)] = known = (wish + more, least + more) if wish else (0, 0)
        return known

    def children(self, node: Node) -> list[Node]:
        """What stands side by side.  Text by itself is a box too."""
        if id(node) not in self.known_children:
            self.known_children[id(node)] = node, self._children(node)
        return self.known_children[id(node)][1]

    def _children(self, node: Node) -> list[Node]:
        out = []
        for c in node.children:
            if isinstance(c, str):
                if c.strip():
                    out.append(Node('div', {}, [c], {'made': 'yes'}))
            elif c.tag != 'br':
                if c.tag == 'img' or not (is_block(c) or self.block_in(c)):
                    inside = {k: v for k, v in (c.css or {}).items() if k in _OF_ITEMS}
                    c = Node('div', {}, [c], {**inside, 'made': 'yes'})
                out.append(c)
        out.sort(key=lambda n: _whole((n.css or {}).get('order', '0')))
        return out

    def in_line(self, node: Node, width: int, style: int) -> list[Row]:
        """display: flex, in a row."""
        css = node.css or {}
        items = [(c, *self.natural(c, style)) for c in self.children(node)]
        items = [i for i in items if i[1]]
        if not items:
            return []
        said = self.dots(node, 'column-gap', width) or 0.0
        gap = max(2, min(4, int(said / COLUMN + 0.5)))
        if css.get('flex-direction') == 'row-reverse':
            items.reverse()
        if self.measuring:
            wish = sum(w for _, w, _ in items) + gap * max(0, len(items) - 1)
            least = max((n for _, _, n in items), default=0)
            return [Row('x' * least + ' ' * (wish - least))]
        if self.too_deep(node):
            return self.stacked(node, [c for c, _, _ in items], width, style)
        sizes = [self.basis(c, wish, width, gap, len(items)) for c, wish, _ in items]
        short = all(wish <= 30 for _, wish, _ in items)
        wraps = css.get('flex-wrap', 'nowrap') != 'nowrap'
        lines: list[list[int]] = [[]]
        used = 0
        for i, size in enumerate(sizes):
            if lines[-1] and used + gap + size > width and (wraps or short):
                lines.append([])
                used = 0
            used += size + gap * bool(lines[-1])
            lines[-1].append(i)
        out: list[Row] = []
        for line in lines:
            rows = self.line(
                node, [items[i] for i in line], [sizes[i] for i in line], width, gap, style
            )
            if out and rows and (len(rows) > 1 or len(out) > 1):
                out.append(Row())
            out += rows
        return out

    def too_deep(self, node: Node) -> bool:
        """Columns that turn out to be too narrow are laid out twice, those in them four
        times, and so on."""
        return self.in_columns >= COLUMNS_DEEPEST and any(map(self.block_in, node.nodes()))

    def basis(self, node: Node, wish: int, width: int, gap: int, count: int) -> int:
        for name in ('flex-basis', 'width'):
            said = (node.css or {}).get(name, '')
            dots = self.dots(node, name, width)
            if dots is not None and (dots or name == 'width'):
                size = max(1, int(dots / COLUMN + 0.5))
                # room for the gap is taken from columns that fill the line between them
                return max(1, size - gap) if '%' in said and size < width else size
        most = self.dots(node, 'max-width', width)
        return min(wish, int(most / COLUMN + 0.5)) if most else wish

    def line(
        self, node: Node, items: list, sizes: list[int], width: int, gap: int, style: int
    ) -> list[Row]:
        css = node.css or {}
        free = width - sum(sizes) - gap * (len(items) - 1)
        if free < 0:
            sizes = narrowed(
                sizes, [least for _, _, least in items], width - gap * (len(items) - 1)
            )
            narrow = any(s < min(COLUMN_LEAST, w) or s < n for s, (_, w, n) in zip(sizes, items))
            if narrow or sum(sizes) + gap * (len(items) - 1) > width:
                return self.stacked(node, [c for c, _, _ in items], width, style)
            free = width - sum(sizes) - gap * (len(items) - 1)
        grow = [_real((c.css or {}).get('flex-grow', '0')) for c, _, _ in items]
        if free > 0 and sum(grow) > 0:
            sizes = [s + int(free * g / sum(grow)) for s, g in zip(sizes, grow)]
            free = 0
        how = css.get('justify-content', '')
        start, between = 0, 0.0
        if free > 0 and how == 'center':
            start = free // 2
        elif free > 0 and how in ('flex-end', 'end', 'right'):
            start = free
        elif free > 0 and how.startswith('space') and len(items) > 1:
            between = free / (len(items) - 1)
        elif free > 0 and css.get('floating'):
            rights = [i for i, (c, _, _) in enumerate(items) if c.css and c.css['float'] == 'right']
            if rights and rights[0] and rights == list(range(rights[0], len(items))):
                return self.placed(node, items, sizes, gap, style, rights[0], free, 0, 0)
            start = free if rights and not rights[0] else 0
        else:
            pushed = [
                i for i, (c, _, _) in enumerate(items) if (c.css or {}).get('margin-left') == 'auto'
            ]
            if free > 0 and pushed:
                return self.placed(node, items, sizes, gap, style, pushed[0], free, 0, 0)
        return self.placed(node, items, sizes, gap, style, 0, 0, start, between)

    def placed(
        self,
        node: Node,
        items: list,
        sizes: list[int],
        gap: int,
        style: int,
        jump_at: int,
        jump: int,
        start: int,
        between: float,
    ) -> list[Row]:
        at, x = [], float(start)
        for i, size in enumerate(sizes):
            x += jump if i == jump_at else 0
            at.append(int(x))
            x += size + gap + between
        middle = (node.css or {}).get('align-items') == 'center'
        width = max(a + s for a, s in zip(at, sizes))
        done = self.side_by_side([c for c, _, _ in items], at, sizes, style, middle)
        nodes = [c for c, _, _ in items]
        return self.stacked(node, nodes, width, style) if done is None else done

    def side_by_side(
        self, nodes: list[Node], at: list[int], sizes: list[int], style: int, middle: bool
    ) -> list[Row] | None:
        """None if one of them needs more room than it has."""
        self.in_columns += 1
        done = [self.box(c, w, style).rows for c, w in zip(nodes, sizes)]
        self.in_columns -= 1
        if any(self.row_width(r) > w for rows, w in zip(done, sizes) for r in rows):
            return None
        tall = max(map(len, done), default=0)
        for i, rows in enumerate(done):
            missing = tall - len(rows)
            if missing and rows and rows[0].shades and rows[-1].shades:
                last = rows[-1].text.startswith('└')  # the lines around it stay closed
                fill = [Row(shades=list(rows[-1].shades)) for _ in range(missing)]
                if last:
                    for f in fill:
                        f.beside(styled('│', HEAD), rows[0].shades[0][0])
                        f.beside(styled('│', HEAD), rows[0].shades[0][1] - 1)
                done[i] = [*rows[: len(rows) - last], *fill, *rows[len(rows) - last :]]
            elif missing and middle:
                done[i] = [*(Row() for _ in range(missing // 2)), *rows]
        out = []
        for k in range(tall):
            new = Row()
            for x, rows in zip(at, done):
                if k < len(rows):
                    new.beside(rows[k], x)
            out.append(new)
        return out

    def stacked(self, node: Node, nodes: list[Node], width: int, style: int) -> list[Row]:
        self.alone |= {id(n) for n in nodes}
        gap = {'display': 'flex', 'row-gap': (node.css or {}).get('row-gap', '0'), 'stacked': 'yes'}
        return self.flow(Node('div', {}, list(nodes), gap), width, style).rows

    def in_grid(self, node: Node, width: int, style: int) -> list[Row]:
        items = self.children(node)
        css = node.css or {}
        said = css.get('grid-template-columns', 'none')
        gap = max(2, min(4, int((self.dots(node, 'column-gap', width) or 0.0) / COLUMN + 0.5)))
        if self.measuring:
            sizes = [self.natural(c, style) for c in items]
            wish = max((w for w, _ in sizes), default=0) * max(1, len(words(said)))
            least = max((n for _, n in sizes), default=0)
            return [Row('x' * least + ' ' * (wish - least))] if wish else []
        tracks = (
            [] if css.get('grid-template-areas') else self.tracks(node, said, width, gap, items)
        )
        if len(tracks) < 2 or self.too_deep(node):
            return self.stacked(node, items, width, style)
        out: list[Row] = []
        line: list[tuple[Node, int, int]] = []  # each with its first track and how many it has
        at = 0
        for c in [*items, None]:
            first, span = _tracks_of(c, len(tracks)) if c else (0, len(tracks))
            first = max(first, at) if first is not None else at
            if c is None or first + span > len(tracks):
                if line:
                    done = self.grid_line(node, line, tracks, gap, style)
                    if out and done:
                        out.append(Row())
                    out += done
                line, first = [], 0
            if c is not None:
                line.append((c, first, span))
            at = first + span
        return out

    def grid_line(
        self, node: Node, line: list, tracks: list[int], gap: int, style: int
    ) -> list[Row]:
        at = [sum(tracks[:f]) + gap * f for _, f, _ in line]
        sizes = [sum(tracks[f : f + n]) + gap * (n - 1) for _, f, n in line]
        nodes = [c for c, _, _ in line]
        done = self.side_by_side(nodes, at, sizes, style, False)
        if done is None:
            done = self.stacked(node, nodes, sum(tracks) + gap * (len(tracks) - 1), style)
        return done

    def tracks(self, node: Node, said: str, width: int, gap: int, items: list[Node]) -> list[int]:
        """The widths of the columns, or [] if some would be too narrow."""
        em = float((node.css or {}).get('font-size', EM))
        names = [w for w in words(re.sub(r'\[[^\]]*\]', ' ', said)) if w != 'none']
        alike = 0
        out: list[str] = []
        for w in names:
            m = re.fullmatch(r'repeat\(\s*([\w-]+)\s*,\s*(.*)\)', w, re.S)
            if not m:
                out.append(w)
            elif m[1].isdecimal():
                out += words(m[2]) * min(int(m[1]), 24)
            else:  # as many as there is room for
                least = re.search(r'minmax\(\s*(.*),', m[2], re.S)
                dots = length(least[1] if least else m[2], em, float(width * COLUMN)) or 160
                alike = max(1, int((width + gap) / (max(COLUMN_LEAST, dots / COLUMN) + gap)))
                out += ['1fr'] * (min(alike, max(1, len(items))) if 'fit' in m[1] else alike)
        if len(set(out)) == 1:  # with fewer, each is wide enough
            most = (width + gap) // (COLUMN_LEAST + gap)
            out = out[: max(1, most)]
        room = width - gap * (len(out) - 1)
        fixed: list[int | None] = []
        parts: list[float] = []
        for i, w in enumerate(out):
            m = re.fullmatch(r'minmax\((.*),(.*)\)', w, re.S)
            w = (m[2] if m else w).strip()
            if w.endswith('fr'):
                parts.append(max(0.01, _real(w[:-2])))
                fixed.append(None)
                continue
            parts.append(0.0)
            dots = length(w, em, float(width * COLUMN))
            if dots is None:  # auto and its like
                dots = COLUMN * max(
                    (self.natural(c, 0)[0] for c in items[i :: len(out)]), default=1
                )
            fixed.append(max(1, int(dots / COLUMN + 0.5)))
        left = room - sum(f or 0 for f in fixed)
        whole = sum(parts) or 1.0
        sizes = [int(left * p / whole) if f is None else f for f, p in zip(fixed, parts)]
        wide = [min(COLUMN_LEAST, self.natural(c, 0)[0]) for c in items[: len(sizes)]]
        if sum(sizes) > room or any(s < w for s, w in zip(sizes, wide)):
            return []
        return sizes

    # -------------------------------------------------------------- pictures
    def picture_size(self, node: Node, width: int) -> tuple[int, int] | None:
        size = super().picture_size(node, width)
        if not size or not node.css:
            return size
        w, h = size
        room = min(width, 1 << 12) * self.cell[0]
        k = 1.0
        for name, now in (('width', w), ('height', h), ('max-width', w), ('max-height', h)):
            said = node.css.get(name, '')
            dots = length(said, float(node.css.get('font-size', EM)), float(room), room)
            if not dots or (name.endswith('height') and '%' in said):
                continue
            k = min(k, dots / now) if name.startswith('max') or name == 'height' else dots / now
        k = min(k, room / w)
        return max(1, round(w * k)), max(1, round(h * k))


#: What a picture or a link says for the box that is made around it among columns.
_OF_ITEMS = (
    'flex-grow flex-basis order width max-width margin-left margin-right float grid-column'.split()
)


@dataclass
class _Side:
    """Something at the side of the text, until there is as much text as that."""

    rows: list[Row]
    wide: int
    width: int
    right: bool
    above: float

    @property
    def room(self) -> int:
        return self.width - self.wide - 2

    def take(self, rows: list[Row]) -> list[Row]:
        out = []
        for row in rows:
            new = Row()
            if self.rows and not self.right:
                new.beside(self.rows.pop(0), 0)
                new.beside(row, self.wide + 2)
            elif self.rows:
                new.beside(row, 0)
                new.beside(self.rows.pop(0), self.room + 2)
            else:  # the rest of a paragraph that began beside it
                new.beside(row, 0)
            out.append(new)
        return out

    def rest(self) -> list[Row]:
        return self.take([Row() for _ in self.rows])


class _Edges:
    """Border, padding and paper of a box, in rows and columns."""

    def __init__(self, layout: StyledLayout, node: Node, width: int) -> None:
        css = node.css or {}
        self.layout = layout
        self.paint = css.get('paint', 'none')
        self.space = [layout.dots(node, f'margin-{s}', width) or 0.0 for s in ('top', 'bottom')]
        self.pad = [layout.dots(node, f'padding-{s}', width) or 0.0 for s in ('top', 'bottom')]
        self.lines = [self._line(layout, node, s) for s in ('top', 'right', 'bottom', 'left')]
        plain = node.tag in ('table', 'td', 'th', 'tr', 'blockquote', 'pre', 'hr', *HEADINGS)
        if plain or css.get('made'):
            self.lines = [False] * 4
        if node.tag in ('pre', 'td', 'th', 'tr'):  # they do it themselves
            self.paint = 'none'
        self.closed = all(self.lines) and width >= COLUMN_LEAST
        self.ink = self._ink(layout, node)
        listed = node.tag in ('ul', 'ol', 'dl')  # the room there is for the marks
        left, right = (
            0 if listed or plain else layout.columns_of(node, f'padding-{s}', width)
            for s in ('left', 'right')
        )
        if width < 2 * COLUMN_LEAST:
            left, right = min(left, 1), min(right, 1)
        least = int(self.paint != 'none' or self.closed)
        self.bar = self.lines[3] and not self.closed
        self.left = max(left, least) + (self.closed or 2 * self.bar - (self.bar and left > 0))
        self.right = max(right, least) + self.closed

    @staticmethod
    def _line(layout: StyledLayout, node: Node, side: str) -> bool:
        css = node.css or {}
        if css.get(f'border-{side}-style', 'none') in ('none', 'hidden'):
            return False
        wide = css.get(f'border-{side}-width', 'medium')
        c = color(css.get(f'border-{side}-color', 'currentcolor'))
        shown = c is None or c[3] > 0.05
        return shown and (wide in ('thin', 'medium', 'thick') or bool(length(wide)))

    def _ink(self, layout: StyledLayout, node: Node) -> int:
        """A color is worth showing, but most lines are some grey."""
        side = ('top', 'right', 'bottom', 'left')[self.lines.index(True)] if any(self.lines) else ''
        c = layout._color(node, f'border-{side}-color') if side else None
        return with_ink(HEAD, c) if c and max(c) - min(c) > 60 else HEAD

    def around(self, done: Flow, room: int) -> Flow:
        rows = done.rows
        if len(rows) < 2:  # lines around each line of a menu are more than what is in them
            self.closed, self.lines = False, [False, False, False, self.bar]
        boxed = self.closed or self.paint != 'none'
        above, below = self.pad[0] + done.above, self.pad[1] + done.below
        if boxed:
            rows = [*([Row()] if above >= HALF_LINE and not self.closed else []), *rows]
            rows += [Row()] if below >= HALF_LINE and not self.closed else []
        if self.left:
            first = Row()
            if self.closed or self.bar:
                first = styled('│', self.ink)
            rows = beside(first, first, rows, self.left)
        wide = self.left + room + self.right
        if self.closed:
            for r in rows:
                if self.layout.row_width(r) < wide:
                    r.beside(styled('│', self.ink), wide - 1)
            line = '─' * (wide - 2)
            rows = [styled(f'┌{line}┐', self.ink), *rows, styled(f'└{line}┘', self.ink)]
        else:
            if self.lines[0]:
                rows = [styled('─' * wide, self.ink), *rows]
            if self.lines[2]:
                rows = [*rows, styled('─' * wide, self.ink)]
        if self.paint != 'none':
            for r in rows:
                r.shades.insert(0, shade(0, wide, self.paint))
        if boxed or self.lines[0]:
            above = 0.0
        if boxed or self.lines[2]:
            below = 0.0
        return Flow(rows, max(self.space[0], above), max(self.space[1], below))


def shade(a: int, b: int, paint: str) -> tuple:
    """For a row, from one column to another."""
    if paint == 'soft':
        return a, b
    if paint == 'page':
        return a, b, None  # the pad's own paper, in a box of another color
    said = color(paint)
    return a, b, said[:3] if said else None


def beside_each(rows: list[Row], by: list[int]) -> list[Row]:
    return [beside(Row(), Row(), [r], max(0, n))[0] for r, n in zip(rows, by)]


def cut(row: Row, width: int) -> list[Row]:
    """A row as several, none wider than this."""
    out = []
    for a in range(0, max(1, len(row.text)), width):
        new = Row(row.text[a : a + width], ids=row.ids if a == 0 else [])
        for s in row.spans:
            if s.end > a and s.start < a + width:
                new.spans.append(
                    type(s)(max(0, s.start - a), min(width, s.end - a), s.style, s.link)
                )
        new.shades = [(0, width, *color) for _, _, *color in row.shades]
        out.append(new)
    return out


def narrowed(sizes: list[int], least: list[int], room: int) -> list[int]:
    """Widths that fit, the wide ones giving most, but none less than its longest word."""
    out = list(sizes)
    for _ in range(len(sizes)):
        over = sum(out) - room
        spare = [max(0, s - n) for s, n in zip(out, least)]
        if over <= 0 or not sum(spare):
            break
        out = [s - min(p, -(-over * p // sum(spare))) for s, p in zip(out, spare)]
    return out


def _tracks_of(node: Node, count: int) -> tuple[int | None, int]:
    """grid-column: the first track, if it says so, and how many."""
    said = (node.css or {}).get('grid-column', '')
    start, _, end = (s.strip() for s in said.partition('/'))
    span = re.search(r'span\s+(\d+)', said)
    if start.lstrip('-').isdecimal():
        first = int(start) - 1 if int(start) > 0 else count + 1 + int(start)
        if span:
            return first, min(int(span[1]), count)
        last = int(end) if end.lstrip('-').isdecimal() else int(start) + 1
        last = count + 1 + last if last < 0 else last - 1
        return max(0, min(first, count - 1)), max(1, min(last - first, count))
    return None, min(int(span[1]), count) if span else 1


def _whole(said: str) -> int:
    return int(said) if re.fullmatch(r'-?\d{1,9}', said) else 0


def _real(said: str) -> float:
    return float(said) if re.fullmatch(r'\d{1,6}(\.\d*)?|\.\d+', said) else 0.0
