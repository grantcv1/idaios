"""A web page made ready to be read as text: what it is about first, and no controls.

Pages are written for a browser, with menus around the text, buttons that need a program
in the page, and tables that only put things in their places.  ``tidy`` takes the tree of
``markup.py`` and leaves what makes sense in a pad.
"""

from __future__ import annotations

import re
import time

from .cssvalue import length
from .markup import BLOCKS, Layout, Link, Node, Row
from .web import is_address, joined

#: Controls.  They do nothing without the page's own programs, or aren't built yet (forms).
CONTROLS = frozenset(
    'button select datalist option textarea input label svg canvas object progress meter'.split()
)
#: What many sites, Wikipedia among them, call things that aren't for a reader who
#: prints the page or has it read aloud.
ASIDE = frozenset(
    'noprint sr-only visually-hidden screen-reader-text skip-link mw-editsection'.split()
)
SMALL = 40  # dots each way: an icon, which would only break up the text
CARD = 300  # letters at most in a box that is one link
MENU = 5  # links, from which on the head of a page is a menu
LONGEST = 10  # seconds to lay a page out, while the DM does nothing else
ENOUGH = 200  # letters in the main part, or the site has marked the wrong one
NOTHING_IN_FILE = 'This page has nothing to read without the programs in it.'
NOTHING = f'{NOTHING_IN_FILE}  BROWSE runs them.'
NOTHING_YET = (
    'This page has nothing to read, even after its programs ran.  It needs a real browser.'
)
_NOT_SHOWN = re.compile(r'(display\s*:\s*none|visibility\s*:\s*hidden)', re.I)


def tidy(tree: Node, address: str = '', ran: bool = False) -> Node:
    """The page as a new tree, with every address in it complete.  If its programs ``ran``,
    what it has for those without them is left out.  A page without an address is a file
    here, and what it leads to is named from there."""
    if ran:
        for node in [tree, *tree.walk()]:
            node.children = [c for c in node.children if isinstance(c, str) or c.tag != 'noscript']
    base = joined(address, tree.attrs.get('base', '')) or address
    for node in tree.walk():
        if node.tag == 'a':
            node.attrs.setdefault('target', tree.attrs.get('target', ''))
    _clean(tree, base, address)
    if not tree.text().strip() and not tree.first('img'):
        nothing = NOTHING_YET if ran else NOTHING if address else NOTHING_IN_FILE
        tree.children = [Node('p', {}, [nothing])]
    title = ' '.join(tree.attrs.get('title', '').split())
    main = _main_part(tree)
    if main is None:
        _menus_last(tree)
        if title and not _headed(tree):
            tree = _with_title(title, [tree])
        tree.attrs['title'] = title  # LINK names the link by it
        return tree
    menus = _take_menus(main)
    parts: list[Node | str] = [Node('div', main.attrs, main.children, main.css)]
    main.attrs, main.children, main.css = (
        {},
        menus,
        None,
    )  # the rest of the page has these in its place
    if tree.text().strip():
        parts += [Node('hr'), tree]
    if title and not _headed(parts[0]):
        parts = _with_title(title, parts).children
    return Node('body', {'title': title}, parts)


def _with_title(title: str, parts: list) -> Node:
    return Node('body', {}, [Node('h1', {}, [title]), *parts])


def _headed(node: Node) -> bool:
    return node.first('h1') is not None


# ------------------------------------------------------------------ what is left out
def _hidden(node: Node) -> bool:
    a = node.attrs
    return (
        'hidden' in a
        # a formula's picture is hidden from those who have it read aloud, but not from us
        or (a.get('aria-hidden') == 'true' and node.tag != 'img')
        or (node.tag == 'dialog' and 'open' not in a)
        or not ASIDE.isdisjoint(node.classes)
        or (node.css or {}).get('hidden') is not None
        or (node.css is None and _NOT_SHOWN.search(a.get('style', '')) is not None)
    )


def _clean(node: Node, base: str, address: str) -> None:
    children: list[Node | str] = []
    for c in node.children:
        if isinstance(c, str):
            children.append(c)
        elif c.tag == 'button' and node.tag in ('pre', 'code', 'span') and not _hidden(c):
            children.append(Node('span', {}, c.children, c.css))  # it tells of the word on it
        elif c.tag in CONTROLS or _hidden(c):
            continue
        elif new := _made_plain(c, base, address):
            children.append(new)
    node.children = children
    _find_empty_links(node)


def _find_empty_links(box: Node) -> None:
    """A link without text is an icon, or lies unseen over the box that it is in.  Then
    what is in the box becomes the link; otherwise it gets the text for those who have the
    page read aloud."""
    empty = [c for c in box.nodes() if c.tag == 'a' and 'label' in c.attrs]
    if not empty:
        return
    rest = Node(box.tag, {}, [c for c in box.children if c not in empty], box.css)
    if (
        len(empty) == 1
        and box.tag in BLOCKS
        and not any('href' in n.attrs for n in rest.walk())
        and 0 < len(rest.text().strip()) <= CARD
    ):
        box.children = _each_linked(rest, empty[0].attrs['href'])
        return
    for link in empty:
        link.children = [link.attrs.pop('label')]


def _made_plain(node: Node, base: str, address: str) -> Node | None:
    """One element, or what stands for it, or None."""
    a = node.attrs
    if node.tag in ('iframe', 'video', 'audio'):
        return _elsewhere(node, base)
    if node.tag == 'img':
        return _picture(node, base, address)
    label = ''
    if node.tag == 'a' and 'href' in a:
        a['href'] = Link.to(_link(a['href'], base, address), a.get('target', ''))
        label = ' '.join((a.get('aria-label') or node.text() or a.get('title', '')).split())
        for n in node.walk():
            if n.tag == 'button':  # the link is what works
                n.tag = 'span'
    if node.tag == 'table' and not _is_data(node):
        node = _as_rows(node)
    is_menu = _is_menu(node)  # by a control, which goes now
    _clean(node, base, address)
    if is_menu:
        node.attrs['role'] = 'navigation'
    if (
        label
        and (is_address(a['href']) or not address)
        and not node.text().strip()
        and not node.first('img')
    ):
        a['label'] = label
        node.children = []
    if node.tag == 'a' and Layout.has_block(node):
        return Node('div', {'id': a.get('id', '')}, _each_linked(node, a.get('href', '')), node.css)
    return node


def _each_linked(node: Node, href: str) -> list[Node | str]:
    """What is in a link around a heading or a whole box, with a link around each text:
    in a pad a link is some letters."""
    out: list[Node | str] = []
    for c in node.children:
        if isinstance(c, Node) and (c.tag in BLOCKS or Layout.has_block(c)):
            c.children = _each_linked(c, href)
            out.append(c)
        elif isinstance(c, Node) or c.strip():
            out.append(Node('a', {'href': href}, [c]))
        else:
            out.append(c)
    return out


def _link(href: str, base: str, address: str) -> str:
    full = joined(base, href)
    if href.strip() == '#':  # for a program in the page
        return ''
    if full.lower().startswith(('javascript:', 'data:', 'blob:')):
        return ''
    page, _, place = full.partition('#')
    if page == address.partition('#')[0] and '#' in full:
        return f'#{place}' if place else ''
    return full


def _picture(node: Node, base: str, address: str) -> Node | None:
    a = node.attrs
    src = a.get('src', '')
    if not src or src.startswith('data:'):  # its program would put the picture in later
        src = a.get('data-src', '')
    full = joined(base, src) if src else ''
    sizes = [int(a[k]) for k in ('width', 'height') if a.get(k, '').isdecimal()]
    if (
        node.css
        and (said := [length(node.css.get(k, '')) for k in ('width', 'height')]) != [None] * 2
    ):
        sizes = [int(n) for n in said if n]
    shown = is_address(full) or (full and not address)
    if not shown or (sizes and max(sizes) < SMALL):
        alt = a.get('alt', '').strip()
        return Node('span', {}, [f'[{alt}]']) if alt else None
    a['src'] = full
    return node


def _elsewhere(node: Node, base: str) -> Node | None:
    """A film, a sound or a page in a frame: a link to it, if one can be made."""
    inside = node.first('source')
    src = node.attrs.get('src') or (inside.attrs.get('src', '') if inside else '')
    full = joined(base, src) if src else ''
    title = node.attrs.get('title', '').strip()
    if not is_address(full) or (node.tag == 'iframe' and not title):  # mostly advertisements
        return None
    return Node('a', {'href': full}, [f'[{title or node.tag}]'])


# ------------------------------------------------------------------ tables
def _is_data(table: Node) -> bool:
    """Or is it only there to put things in their places, as before there was CSS?"""
    a = table.attrs
    if a.get('role') in ('presentation', 'none'):
        return False
    if any(n.tag in ('th', 'thead', 'caption') for n in table.walk()):
        return table.first('table') is None
    if a.get('border', '1').strip() == '0' or table.first('table'):
        return False
    rows = [n for n in table.walk() if n.tag == 'tr']
    return len(rows) > 1 and any(sum(c.tag == 'td' for c in r.nodes()) > 1 for r in rows)


def _unplaced(node: Node) -> dict[str, str] | None:
    """What style sheets say of it, but for its place in a table."""
    if node.css is None:
        return None
    return {k: v for k, v in node.css.items() if k not in ('display', 'width', 'height')}


def _as_rows(table: Node) -> Node:
    rows: list[Node | str] = []
    for part in [table, *(n for n in table.nodes() if n.tag in ('tbody', 'thead', 'tfoot'))]:
        for tr in part.nodes():
            if tr.tag == 'caption':
                rows.append(Node('div', tr.attrs, tr.children, tr.css))
            if tr.tag != 'tr':
                continue
            row = Node('div', tr.attrs, css=_unplaced(tr))
            for cell in tr.nodes():
                if Layout.has_block(cell):
                    row.children.append(Node('div', cell.attrs, cell.children, _unplaced(cell)))
                else:
                    row.children += [Node('span', cell.attrs, cell.children, _unplaced(cell)), ' ']
            rows.append(row)
    return Node('div', {**table.attrs, 'class': 'close'}, rows, _unplaced(table))


# ------------------------------------------------------------------ the main part
def _is_menu(node: Node) -> bool:
    return (
        node.tag == 'nav'
        or node.attrs.get('role') in ('navigation', 'menu', 'search')
        or any('aria-haspopup' in n.attrs for n in node.nodes())  # opens beside its button
    )


def _main_part(tree: Node) -> Node | None:
    """What the page itself says is the main thing in it."""
    nodes = list(tree.walk())
    found = [n for n in nodes if n.tag == 'main' or n.attrs.get('role') == 'main'][:1]
    if not found:
        found = [n for n in nodes if n.tag == 'article']
    return found[0] if len(found) == 1 and len(found[0].text()) >= ENOUGH else None


def _menus_last(tree: Node) -> None:
    """In a page that doesn't say what the main thing in it is.  Else all pages of a site
    would look the same at the top."""
    menus = _take_menus(tree, heads=True)
    if len(tree.text()) >= ENOUGH:
        tree.children += [Node('hr'), *menus] if menus else []
    else:
        tree.children = [*menus, *tree.children]


def _is_site_head(node: Node) -> bool:
    """What stands at the top of all pages of a site, and not the head of an article."""
    links = sum('href' in n.attrs for n in node.walk())
    return node.tag == 'header' and links >= MENU and not _headed(node)


def _take_menus(node: Node, heads: bool = False) -> list[Node | str]:
    """``heads`` is to take the heads of a site too."""
    out: list[Node | str] = []
    children = []
    for c in node.children:
        if isinstance(c, Node) and (_is_menu(c) or (heads and _is_site_head(c))):
            out.append(c)
            continue
        if isinstance(c, Node):
            out += _take_menus(c, heads)
        children.append(c)
    node.children = children
    return out


# ------------------------------------------------------------------ the layout
class _TooLong(Exception):
    pass


class WebLayout(Layout):
    until = 0.0

    def rows(self, tree: Node, width: int) -> list[Row]:
        """Without the empty lines that empty elements leave: one at a time is enough."""
        self.until = time.monotonic() + LONGEST
        try:
            rows = super().rows(tree, width)
        except _TooLong:
            return [Row('This page is too complicated to show.')]
        out: list[Row] = []
        ids: list[str] = []
        for row in rows:
            if row.text.strip() or row.spans or row.shades or row.pictures:
                row.ids += ids
                ids = []
            elif not out or not (out[-1].text.strip() or out[-1].spans or out[-1].shades):
                ids += row.ids
                continue
            out.append(row)
        return out or [Row()]

    def block(self, node: Node, width: int, style: int) -> list[Row]:
        if 'close' in node.classes and node.tag == 'div':
            rows = self.blocks(node, width, style, gap=0)
        else:
            rows = super().block(node, width, style)
        if time.monotonic() > self.until:
            raise _TooLong
        return rows

    def described(self, node: Node) -> str:
        """By HTML's rules, a picture without a description doesn't matter."""
        alt = ' '.join(node.attrs.get('alt', '').split())
        return f'[{alt}]' if alt else ''


def listing(text: str) -> Node:
    """Plain text, as it is."""
    return Node('body', {}, [Node('pre', {}, [text.replace('\r\n', '\n')])])
