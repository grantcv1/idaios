"""LINKS -MENU: the links in ~/user_data/links as a menu that rises from the button on the DM line.

An extension.  The IdaiOS symbol to the left of ``Command:`` is the button.  The menu is
laid out like the first Start menu, that of Windows 95, and drawn like the DM's windows.
A directory among them opens a further menu beside its name.  Under a line come IdaiOS's
own links, those in /SYS/LINKS, which lead to its documentation.  There are no commands of its
own here: what is picked becomes a CV, as it would be typed, and goes with the lines that
were typed on the DM line.  An action link runs what it leads to (see ``linkrun.py``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import pygame

from .. import SYS_DIR, __version__
from ..aegis import names
from ..aegis.complete import DM_LINE, spell
from ..aegis.dirtypes import Registry
from .linkplace import FOLDER
from .linkrun import verb_for
from .mark import NAME

MOST = 1000  # names to read, in all directories together
DEEPEST = 6
#: What to read before anything else.
FIRST = [str(SYS_DIR / 'LINKS' / 'Documentation' / n) for n in ('Tutorial', 'Getting Started')]
LONGEST = 40  # letters of a name

PAGE = (
    '....#####....',
    '..##.#.#.##..',
    '.#..#..#..#..',
    '.#..#...#..#.',
    '#############',
    '#...#...#...#',
    '#...#...#...#',
    '#...#...#...#',
    '#############',
    '.#..#...#..#.',
    '.#..#...#..#.',
    '..##.#.#.##..',
    '....#####....',
)
FILE = (
    '.########....',
    '.#......##...',
    '.#......#.#..',
    '.#......####.',
    '.#.........#.',
    '.#.######..#.',
    '.#.........#.',
    '.#.######..#.',
    '.#.........#.',
    '.#.######..#.',
    '.#.........#.',
    '.#.........#.',
    '.###########.',
)
DIRECTORY = (
    '.............',
    '.#####.......',
    '#.....#......',
    '#......#####.',
    '#...........#',
    '#############',
    '#...........#',
    '#...........#',
    '#...........#',
    '#...........#',
    '#...........#',
    '#############',
    '.............',
)
WINDOW = (
    '#############',
    '#############',
    '#############',
    '#...........#',
    '#.#.#####...#',
    '#...........#',
    '#.#.#######.#',
    '#...........#',
    '#.#.####....#',
    '#...........#',
    '#...........#',
    '#...........#',
    '#############',
)
#: For a link that does something.
ACTION = (
    '.............',
    '..##.........',
    '..####.......',
    '..######.....',
    '..########...',
    '..##########.',
    '..###########',
    '..##########.',
    '..########...',
    '..######.....',
    '..####.......',
    '..##.........',
    '.............',
)
ICON = len(PAGE)
ARROW = 4  # dots from the back of the arrow to its tip


@dataclass
class Item:
    name: str
    icon: tuple[str, ...]
    command: str = ''  # none for a directory, and for a line that only says something
    inside: list[Item] | None = None
    key: str = ''  # that does the same


@dataclass
class Panel:
    """A menu: the first one, or that of a directory."""

    items: list[Item]
    rect: pygame.Rect = field(default_factory=lambda: pygame.Rect(0, 0, 0, 0))
    here: int | None = None  # the row that stands out
    top: int = 0
    rows: int = 0  # that fit

    def go(self, row: int) -> None:
        self.here = max(0, min(row, len(self.items) - 1))
        self.top = max(min(self.top, self.here), self.here - self.rows + 1)

    def scroll(self, n: int) -> None:
        self.top = max(0, min(self.top + n, len(self.items) - self.rows))

    @property
    def item(self) -> Item | None:
        return None if self.here is None else self.items[self.here]


def icon_for(path: str, types: Registry) -> tuple[str, ...]:
    """What a link leads to, as far as this node can tell without asking another.  A
    directory of some type has the type's own picture."""
    if names.web_link(path):
        return PAGE
    if names.leads_away(path) or not os.path.isdir(path):
        return FILE
    return types.small_for(path) or DIRECTORY


def _place(e: os.DirEntry) -> tuple[int, str]:
    return FIRST.index(e.path) if e.path in FIRST else len(FIRST), e.name.lower()


def read(path: str, name: str, left: list[int], types: Registry, depth: int = 1) -> list[Item]:
    """A directory of links: the directories in it, and then the rest."""
    folders, others = [], []
    with os.scandir(path) as entries:
        shown = [e for e in entries if e.name[0] != '.']
    found = sorted(shown, key=_place)
    for e in found:
        if not left[0] or not e.name.isprintable():
            continue
        left[0] -= 1
        full = f'{name}/{e.name}'
        if e.is_dir(follow_symlinks=False) and depth < DEEPEST:
            try:
                inside = read(e.path, full, left, types, depth + 1)
            except OSError:
                inside = []  # not ours to read
            folders.append(Item(e.name, DIRECTORY, inside=inside or [Item('(empty)', ())]))
        else:
            verb = verb_for(e.path)
            icon = icon_for(e.path, types) if verb == 'cv' else ACTION
            others.append(Item(e.name, icon, f'{verb} {spell(full, DM_LINE)}'))
    return folders + others


class LinkMenu:
    def __init__(self, items: list[Item], ours: list[Item]) -> None:
        last = Item('Open links', WINDOW, 'links', key='Ctrl+D')
        items = items or [Item('No links yet. LINK makes one.', ())]
        self.panels = [Panel([*items, *ours, last])]
        self.links = len(items)  # the rows above the line
        self.pressed = False  # the button is down since the menu came, or on a name

    # -------------------------------------------------------------- where things are
    def lay_out(self, dm) -> None:
        """The first menu stands on the DM line at the left; the others go beside it."""
        cw, area = dm.font.w, dm.win
        self.row_h = max(dm.font.h, ICON) + (8 if area.h >= 600 else 4)
        bottom = dm.cmd_rect.y
        self.gap = 5  # for the line
        for n, p in enumerate(self.panels):
            p.rows = min(len(p.items), max(1, (bottom - 9) // self.row_h))
            longest = max(len(i.name) + (len(i.key) + 3 if i.key else 0) for i in p.items)
            w = ICON + 16 + max(14, min(longest, LONGEST)) * cw + 3 * ARROW
            h = p.rows * self.row_h + 4
            if n == 0:
                w += self.banner(dm)
                # with few links there is some room under them, or the name wouldn't fit
                self.gap = max(5, min(bottom, 2 * len(NAME) * dm.bold.w + 12) - h)
                h += self.gap
                p.rect = pygame.Rect(0, bottom - h, min(w, area.w), h)
            else:
                before = self.panels[n - 1]
                w = min(w, area.w)
                x = before.rect.right - 3
                if x + w > area.w:  # to the left then, or over the one before
                    x = max(0, before.rect.x - w + 3 if before.rect.x >= w else area.w - w)
                y = self.row_rect(n - 1, before.here).y - 2
                p.rect = pygame.Rect(x, max(0, min(y, bottom - h)), w, h)
            p.scroll(0)

    def banner(self, dm) -> int:
        return 2 * dm.font.h - 2

    def row_rect(self, n: int, row: int) -> pygame.Rect:
        p = self.panels[n]
        y = p.rect.y + 2 + (row - p.top) * self.row_h
        if n == 0 and row >= self.links:
            y += self.gap
        left = self.edge if n == 0 else 0
        return pygame.Rect(p.rect.x + left + 2, y, p.rect.w - left - 4, self.row_h)

    def at(self, x: float, y: float) -> tuple[int, int | None] | None:
        """The menu at a point, and the row there."""
        for n in reversed(range(len(self.panels))):
            p = self.panels[n]
            if p.rect.collidepoint(x, y):
                shown = range(p.top, min(len(p.items), p.top + p.rows))
                rows = (i for i in shown if self.row_rect(n, i).collidepoint(x, y))
                return n, next(rows, None)
        return None

    # -------------------------------------------------------------- moving in it
    def choose(self, dm, n: int, row: int) -> None:
        """Make a row stand out, and open the menu of a directory."""
        p = self.panels[n]
        if p.here == row and len(self.panels) > n + 1:
            self.panels[n + 1].here = None
            del self.panels[n + 2 :]
            return
        del self.panels[n + 1 :]
        p.go(row)
        if p.item.inside is not None:
            self.panels.append(Panel(p.item.inside))
        self.place(dm)

    def place(self, dm) -> None:
        self.edge = self.banner(dm)
        self.lay_out(dm)

    @property
    def deepest(self) -> int:
        """The menu that the arrows move in: the last with a row that stands out."""
        return max((n for n, p in enumerate(self.panels) if p.here is not None), default=0)

    def step(self, dm, to: int) -> None:
        n = self.deepest
        p = self.panels[n]
        self.choose(dm, n, to % len(p.items))

    def letter(self, dm, ch: str) -> None:
        """To the next name that begins with this."""
        n = self.deepest
        items, here = self.panels[n].items, self.panels[n].here
        start = 0 if here is None else here + 1
        for i in [*range(start, len(items)), *range(start)]:
            if items[i].name.lower().startswith(ch.lower()):
                self.choose(dm, n, i)
                return

    # -------------------------------------------------------------- drawing
    def draw(self, dm) -> None:
        ink, paper = dm.pal.cmd_border, dm.pal.cmd_pad
        ink = ink if ink != paper else dm.pal.text
        for n, p in enumerate(self.panels):
            pygame.draw.rect(dm.screen, dm.pal.desktop, p.rect.inflate(2, 2))
            pygame.draw.rect(dm.screen, paper, p.rect)
            pygame.draw.rect(dm.screen, ink, p.rect, 1)
            if n == 0:
                self.draw_banner(dm, p.rect, ink)
            for i in range(p.top, min(len(p.items), p.top + p.rows)):
                self.draw_row(dm, p, i, self.row_rect(n, i), ink, paper)
            if n == 0 and p.top + p.rows > self.links:
                below = self.row_rect(0, self.links)
                y = below.y - 3
                pygame.draw.line(dm.screen, ink, (below.x + 2, y), (below.right - 3, y))

    def draw_banner(self, dm, rect: pygame.Rect, ink: tuple) -> None:
        """The name up the left side, in letters of twice the size if there is room."""
        side = pygame.Rect(rect.x, rect.y, self.edge, rect.h)
        pygame.draw.rect(dm.screen, ink, side)
        name = pygame.Surface((len(NAME) * dm.bold.w, dm.bold.h), pygame.SRCALPHA)
        dm.bold.draw(name, 0, 0, NAME, dm.pal.legend_text)
        if 2 * name.get_width() + 8 <= rect.h:
            name = pygame.transform.scale_by(name, 2)
        name = pygame.transform.rotate(name, 90)
        x = side.x + (side.w - name.get_width()) // 2 + 1
        dm.screen.blit(name, (x, side.bottom - 5 - name.get_height()), None)

    def draw_row(self, dm, p: Panel, i: int, at: pygame.Rect, ink: tuple, paper: tuple) -> None:
        s, f, item = dm.screen, dm.font, p.items[i]
        color = dm.pal.text
        if i == p.here:
            pygame.draw.rect(s, ink, at)
            ink = color = paper
        if item.icon:
            left = at.x + 5 + (ICON - max(map(len, item.icon))) // 2
            top = at.y + (at.h - len(item.icon)) // 2
        for dy, row in enumerate(item.icon):
            for dx, dot in enumerate(row):
                if dot == '#':
                    s.fill(ink, (left + dx, top + dy, 1, 1))
        x, y = at.x + (ICON + 12 if item.icon else 5), at.y + (at.h - f.h) // 2
        end = at.right - 3 * ARROW
        room = (end - x) // f.w
        name = item.name if len(item.name) <= room else item.name[: max(1, room - 3)] + '...'
        f.draw(s, x, y, name, color)
        if item.key:
            f.draw(s, at.right - 5 - len(item.key) * f.w, y, item.key, color)
        if item.inside is not None:
            for d in range(ARROW + 1):
                x, half = at.right - 5 - d, d
                pygame.draw.line(s, ink, (x, at.centery - half), (x, at.centery + half))
        # there is more above or below
        first, last = i == p.top and p.top > 0, i == p.top + p.rows - 1 < len(p.items) - 1
        if first or last:
            for d in range(ARROW):
                y = at.y + 1 + d if first else at.bottom - 2 - d
                pygame.draw.line(s, ink, (at.right - 18 - d, y), (at.right - 18 + d, y))


class LinkMenus:
    # Mixed into the DisplayManager, like Commands.

    def show_link_menu(self) -> None:
        """LINKS -MENU: show it, or put it away."""
        if self.link_menu:
            self.link_menu = None
            return
        types = Registry()
        types.refresh()
        try:
            items = read(self.links_folder(), FOLDER, [MOST], types)
        except FileNotFoundError:
            items = []
        mine = {i.name for i in items}
        try:
            ours = read(str(SYS_DIR / 'LINKS'), '/SYS/LINKS', [MOST], types)
        except OSError:
            ours = []
        self.link_menu = LinkMenu(items, [i for i in ours if i.name not in mine])
        self.link_menu.place(self)
        self.dm_output = self.links_moved or f'IdaiOS {__version__}   {self.node.path}'

    def pick_link(self, item: Item | None) -> None:
        if item is None or not item.command:
            return
        self.link_menu = None
        self.remember_line(item.command)
        self.execute(item.command)

    def link_menu_key(self, name: str) -> bool:
        """The keys that the menu has while it is there.  Any other puts it away, and
        does what it always does."""
        menu = self.link_menu
        if menu is None:
            return False
        n = menu.deepest
        p = menu.panels[n]
        here = -1 if p.here is None else p.here
        page = max(1, p.rows - 1)
        steps = {'L8': len(p.items) - 1 if here < 0 else here - 1, 'LE': here + 1}
        jumps = {'LD': max(0, here - page), 'LF': min(len(p.items) - 1, here + page)}
        jumps |= {'L4': 0, 'L6': len(p.items) - 1}
        name = MEANS.get(name, name)
        if name in steps:
            menu.step(self, steps[name])
        elif name in jumps:
            menu.step(self, jumps[name])
        elif self.key_held:
            pass  # still the key that brought it
        elif name in ('CR', 'LC') and p.item and p.item.inside is not None:
            menu.choose(self, n, here)
            menu.choose(self, n + 1, 0)
        elif name == 'CR':
            self.pick_link(p.item)
        elif name == 'LA' and n:
            p.here = None
            del menu.panels[n + 1 :]
        elif name == 'ESC':
            self.link_menu = None
        elif name not in ('LA', 'LC'):
            self.link_menu = None
            # a key of the user's for the menu would bring it back at once
            return ' '.join((self.keys.get(name) or '').lower().split()) == 'links -menu'
        return True

    def link_menu_mouse(self, ev: pygame.event.Event) -> bool:
        """The mouse while the menu is there.  True if that was for the menu.  The button may
        be clicked twice, on the symbol and on a name, or held down from the one to the other."""
        menu = self.link_menu
        if menu is None or self.pointer is None:
            return False
        hit = menu.at(*self.pointer)
        if ev.type == pygame.MOUSEMOTION:
            self.move_pointer(ev)
            hit = menu.at(*self.pointer)
            if hit and hit[1] is not None:
                menu.choose(self, *hit)
            return True
        if ev.type == pygame.MOUSEWHEEL:
            if hit:
                del menu.panels[hit[0] + 1 :]
                menu.panels[hit[0]].here = None
                menu.panels[hit[0]].scroll(-ev.y)
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            if menu.pressed and hit and hit[1] is not None:
                self.pick_link(menu.panels[hit[0]].items[hit[1]])
            menu.pressed = False
            return True
        if ev.type != pygame.MOUSEBUTTONDOWN:
            return False
        if hit:
            menu.pressed = ev.button == 1
            if hit[1] is not None:
                menu.choose(self, *hit)
            return True
        if not self.button().collidepoint(self.pointer):  # there, the click puts it away
            self.link_menu = None
        return False


#: The keypad, HOME and END, as the keys that they stand for here.
MEANS = {
    'NP8': 'L8',
    'NP2': 'LE',
    'NP4': 'LA',
    'NP6': 'LC',
    'NP9': 'LD',
    'NP3': 'LF',
    'HOME': 'L4',
    'END': 'L6',
    'NPE': 'CR',
}
