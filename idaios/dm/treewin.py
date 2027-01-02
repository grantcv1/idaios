"""The directory on top of a shell's window: a tree of names to click, drag and steer.

The shell keeps it (``aegis/tree.py``) and sends the rows; this draws them.  As in Mentor
Graphics' tools, whatever the mouse does becomes a command that is typed for you, so that
the transcript tells the whole story and can be run again.  Looking around (SEL, OPD,
XDMC CV) runs at once.  A command that changes files waits at the prompt for Return.

The boxes are NETMAP's: a plain one can be opened, a filled one is open.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import NamedTuple

import pygame

from ..aegis import names, wild
from ..aegis.archives import leads_in
from ..aegis.complete import DM_LINE, SHELL, spell
from ..aegis.dmnames import for_xdmc
from ..aegis.marks import LONGEST
from ..aegis.node import local_node
from ..aegis.regex import AegisRegexError
from ..aegis.tree import as_typed
from .linkrun import verb_for
from .window import DMError, ShellWindow

STEP = 3  # columns to the right for each level
TO_NAME = 18  # dots from the left of a directory's box to its name
WORD = LONGEST + 2  # columns
STARTS_DRAG = 4  # dots that a hand moves without meaning to
#: Commands that take the selected names when they are given none, and run at once.
ABOUT_NAMES = {'SEL', 'OPD', 'CATF'}
#: These change files.  Return first writes the names out; the next one does it.
DELETES = {'DLF', 'DLT', 'DLL'}
ABOUT = 16  # letters for the type and the length of a file

#: What clicks type.  They may come faster than the shell gets through them.
LOOKING = {'wd', 'sel', 'opd', 'xdmc cv', 'xdmc ce', 'xdmc cpo', 'xdmc cmdf'}
MOVES = {'MVF', 'CPF', 'CPT', 'CHN', 'CPL'}


class Row(NamedTuple):
    depth: int
    kind: str  # dir, open or file; a link is what it leads to
    name: str
    full: str
    type: str
    length: str
    when: str
    node: str  # the other node it is on
    selected: bool
    to: str = ''  # for a link, the type of the directory that it leads to
    mark: str = ''  # a word from the type of a directory above it

    @property
    def archive(self) -> bool:
        """A zip or tar file: it opens like a directory, but is copied as the file it is."""
        return self.kind != 'file' and bool(self.length)


@dataclass
class Press:
    """The left button is down in a tree."""

    win: ShellWindow
    name: str  # in full: the list may change while the button is down
    xy: tuple[float, float]
    on_name: bool
    add: bool  # with Shift
    moved: bool = False


class TreePane:
    def __init__(self, win: ShellWindow | None = None) -> None:
        self.win = win
        self.rows: list[Row] = []
        self.here = 0  # the row with the frame, where the arrows are
        self.top = 0
        self.lines = 1
        self.at = self.wd = self.nd = ''
        self.case = self.more = True
        self.small: dict[str, list[str]] = {}  # the pictures of types of directories
        self.sweep: tuple[int, int] | None = None  # rows being dragged over
        self.target: int | None = None  # the row that something is held over
        self.clicked = ''  # its SEL is on the way

    def take(self, what: str) -> None:
        """What the shell says is there now.  Raises ValueError and the like for nonsense."""
        d = json.loads(what)
        rows = [
            Row(int(r[0]), *(str(c) for c in r[1:8]), bool(r[8]), *r[9:11])  # type: ignore[arg-type]
            for r in d['rows']
        ]
        if not rows:
            raise ValueError('no rows')
        rows = [r._replace(type='action') if self.verb(r) != 'cv' else r for r in rows]
        framed = self.rows[self.here].full if self.rows else ''
        at = str(d['at'])
        if at != self.at or any(r.selected for r in rows) != any(r.selected for r in self.rows):
            framed = at
        self.clicked = ''
        self.rows, self.at, self.wd, self.nd = rows, at, str(d['wd']), str(d['nd'])
        self.case, self.more = bool(d['case']), bool(d['more'])
        # a shell on another node may be of a version that says nothing of these
        small = d.get('small', {})
        self.small = {str(t): [str(line) for line in dots] for t, dots in small.items()}
        place = self.find(framed)
        self.go(self.here if place is None else place)

    def go(self, row: int) -> None:
        self.here = max(0, min(row, len(self.rows) - 1))
        self.top = max(min(self.top, self.here), self.here - self.lines + 1, 0)

    def find(self, full: str) -> int | None:
        return next((i for i, r in enumerate(self.rows) if r.full == full), None)

    def scroll(self, n: int) -> None:
        self.top = max(0, min(self.top + n, len(self.rows) - self.lines))

    @property
    def selected(self) -> list[Row]:
        return [r for r in self.rows if r.selected]

    @property
    def marked(self) -> bool:
        """Is there a column for words?  Only while there are some."""
        return any(r.mark for r in self.rows)

    def look(self) -> tuple:
        return self.rows, self.here, self.top, self.lines, self.sweep, self.target, self.more

    # -------------------------------------------------------------- where things are
    def share(self, rows: int) -> int:
        """How many of a window's lines are left for the transcript."""
        said = max(1, rows // 6)
        self.lines = max(1, rows - said - 3)  # the heading, and the rules
        self.go(self.here)
        return said

    def head(self, ch: int) -> int:
        return ch + 8

    def row_at(self, area: pygame.Rect, y: float, ch: int) -> int | None:
        n = int((y - area.y - self.head(ch)) // ch)
        return self.top + n if 0 <= n < self.lines and self.top + n < len(self.rows) else None

    def name_x(self, row: Row, area: pygame.Rect, cw: int) -> int:
        return area.x + 5 + row.depth * STEP * cw + TO_NAME

    # -------------------------------------------------------------- commands
    def where(self) -> tuple[str, str]:
        """The working and naming directories, for short names.  Not while a WD is on its
        way: then names are typed in full, and mean the same before and after it."""
        moving = self.win and any(
            re.search(r'\b(wd|cd|nd|working_dir|naming_dir)', line, re.I)
            for line in before(self.win)
        )
        return ('//', '') if moving else (self.wd, self.nd)

    def word(self, row: Row) -> str:
        """The name as it is typed in this shell."""
        if not row.full.isprintable():  # a newline in it would run what follows
            raise DMError('This name has a control character in it.  Use a wildcard for it.')
        return spell(as_typed(row.full, *self.where()), SHELL)

    def directory_of(self, i: int) -> int:
        """The row itself if it is a directory, or the one that it is in."""
        while self.rows[i].kind == 'file' and i > 0:
            depth = self.rows[i].depth
            i = next(k for k in range(i - 1, -1, -1) if self.rows[k].depth < depth)
        return i

    def open_or_read(self, i: int) -> str:
        """What Return and a second click do."""
        row = self.rows[i]
        if row.kind == 'file' or row.to:  # a link to a page, which a type's directory has
            return self.show(self.verb(row), [row])
        if row.kind == 'open' and row.full == self.wd:
            return f'opd {self.word(row)} -off'
        return f'wd {self.word(row)}'

    def verb(self, row: Row) -> str:
        """What a file is opened with.  An action link runs what it leads to."""
        if row.type not in ('link', 'action') or row.node or names.node_of(row.full):
            return 'cv'
        try:
            return verb_for(names.to_linux(row.full, '/', names.account_place()))
        except OSError:
            return 'cv'  # which says what is wrong

    def show(self, verb: str, rows: list[Row]) -> str:
        """CV, CE or such of these names.  They are the DM's commands, for one name each."""
        lines = []
        wd, nd = self.where()
        home = names.to_aegis(os.path.expanduser('~'))  # the DM's ~, whatever ND says
        for row in rows:
            self.word(row)  # refuses a name with a control character in it
            name = as_typed(row.full, wd, nd if nd == home else '')
            # CPO takes several words for a program and its arguments, not for one name
            word = spell(spell(name, DM_LINE), SHELL) if verb == 'cpo' else for_xdmc(name)
            lines.append(f'xdmc {verb} {word}')
        return '; '.join(lines)

    def filled_in(self, line: str) -> tuple[str, bool]:
        """A line with the names that it leaves out, and whether to wait for another Return.
        Those are the selected ones, or the framed one without any."""
        words = line.split()
        if not words:
            return self.open_or_read(self.here), False
        verb, names = words[0].upper(), [w for w in words[1:] if not w.startswith('-')]
        rows = self.selected or [self.rows[self.here]]
        if verb == 'XDMC' and len(names) == 1 and names[0].upper() in ('CV', 'CE'):
            return self.show(names[0], rows), False
        some = [self.word(r) for r in rows]
        if verb in ABOUT_NAMES | DELETES and not names and '-off' not in line.lower():
            return ' '.join([words[0], *some, *words[1:]]), verb in DELETES
        plain = not re.search(r"[;|<>&'\"()]", line)
        if verb in MOVES and len(names) == 1 and plain and (len(some) == 1 or verb != 'CHN'):
            return ' '.join([words[0], together(some), *words[1:]]), True
        return line, False

    def carry(self, rows: list[Row], target: str, node: str) -> str:
        """The command for names dragged to a directory: to move them, or if that is on
        another node, or they are in an archive, to copy them."""
        to = spell(as_typed(target, *self.where()).rstrip('/'), SHELL) + '/='
        near = [r for r in rows if r.node == node and not leads_in(r.full)]
        far = [r for r in rows if r not in near]  # or in an archive, where it stays
        files = [self.word(r) for r in far if r.kind == 'file' or r.archive]
        trees = [self.word(r) for r in far if r.kind != 'file' and not r.archive]
        parts = [
            f'{verb} {together(words)} {to}'
            for verb, words in (
                ('mvf', [self.word(r) for r in near]),
                ('cpf', files),
                ('cpt', trees),
            )
            if words
        ]
        return '; '.join(parts)

    def delete(self) -> str:
        """The commands that delete the selected names, or the framed one without any:
        Aegis has one for files, one for directories and one for links."""
        rows = self.selected or [self.rows[self.here]]
        whole = [r.full + '/' for r in rows if _deletes_with(r) == 'dlt']
        rows = [r for r in rows if not any(r.full.startswith(d) for d in whole)]
        if any(r.depth == 0 or re.fullmatch('//[^/]*', r.full) for r in rows):
            raise DMError('Delete is for the names in the tree, not for the directory it shows.')
        parts = []
        for verb in ('dlf', 'dll', 'dlt'):
            words = [self.word(r) for r in rows if _deletes_with(r) == verb]
            if words:
                parts.append(' '.join([verb, *words]))
        return '; '.join(parts)

    def matching(self, line: str) -> set[int]:
        """The rows that the last wildcard in a half-typed line stands for."""
        word = line.split(' ')[-1] or (line.split() or [''])[-1]
        if not wild.has_wildcards(word) or not line.strip().partition(' ')[2]:
            return set()
        word = word.lstrip('(').rstrip(')')
        if word.startswith('~/'):
            word = self.nd.rstrip('/') + word[1:]
        elif not word.startswith('/'):
            word = self.wd.rstrip('/') + '/' + word.removeprefix('./')
        try:
            pattern = _path_regex(word)
            found = re.compile(pattern, 0 if self.case else re.I)
        except (AegisRegexError, re.error):
            return set()  # half a pattern
        return {i for i, r in enumerate(self.rows) if found.fullmatch(r.full)}

    # -------------------------------------------------------------- drawing
    def draw(self, dm, win: ShellWindow, area: pygame.Rect, ink: tuple, paper: tuple) -> None:
        s, f, cw, ch = dm.screen, dm.font, dm.font.w, dm.font.h
        x0, right = area.x + dm.pad_x, area.right - dm.pad_x
        columns = (right - x0) // cw >= 64 + (WORD if self.marked else 0)
        out = win.top_places(area, ch)[0]
        head = 'Type      Length  Modified        ' if columns else 'Length'
        if self.marked:
            head = f'{"Mark":<{WORD}}{head}'
        f.draw(s, x0 + 2 * cw, area.y + 3, 'Name', ink)
        f.draw(s, right - len(head) * cw, area.y + 3, head, ink)
        pygame.draw.line(s, ink, (x0, area.y + ch + 4), (right - 1, area.y + ch + 4))
        half_typed = win.in_pad.line(win.in_pad.count - 1)
        lit = self.matching(half_typed) if wild.has_wildcards(half_typed) else None
        y = area.y + self.head(ch)
        shown = range(self.top, min(len(self.rows), self.top + self.lines))
        self.draw_lines(s, ink, x0, y, cw, ch)
        for i in shown:
            row = self.rows[i]
            chosen = i in lit if lit is not None else row.selected
            if self.sweep and min(self.sweep) <= i <= max(self.sweep):
                chosen = True
            self.draw_row(dm, row, chosen, pygame.Rect(x0, y, right - x0, ch), columns, ink, paper)
            name_x = self.name_x(row, area, cw)
            if i == self.target or (i == self.here and win is dm.cur and dm.focus == 'pad'):
                wide = min(len(row.name) * cw + 7, right - name_x + 3)
                color = paper if chosen else ink
                frame = pygame.Rect(name_x - 3, y, wide, ch)
                pygame.draw.rect(s, color, frame, 1)
                if i == self.target:
                    pygame.draw.rect(s, color, frame.inflate(-2, -2), 1)
            y += ch
        if self.more:
            f.draw(s, x0, out.y - ch, 'There is more than fits in a list.', ink)
        pygame.draw.line(s, ink, (out.x, out.y - 1), (out.right - 1, out.y - 1))

    def draw_lines(self, s: pygame.Surface, ink: tuple, x0: int, y0: int, cw: int, ch: int) -> None:
        """From each directory to what is in it, also where one end is out of sight."""
        parents: dict[int, int] = {}
        last = min(len(self.rows), self.top + self.lines)
        top = y0 - 2
        for i in range(last):
            depth = self.rows[i].depth
            parents[depth] = i
            if not depth:
                continue
            x = x0 + 4 + (depth - 1) * STEP * cw + 4
            y = y0 + (i - self.top) * ch + ch // 2
            start = y0 + (parents[depth - 1] - self.top) * ch + ch // 2 + 5
            if y > top:
                pygame.draw.line(s, ink, (x, max(top, start)), (x, y))
            if i >= self.top:
                end = x + STEP * cw - 4 + (4 if self.rows[i].kind == 'file' else 0)
                pygame.draw.line(s, ink, (x, y), (end, y))
        for i in range(last, len(self.rows)):  # and on, below the window
            depth = self.rows[i].depth
            for deeper in [d for d in parents if d >= depth]:
                del parents[deeper]
            if not parents:
                break
            if depth and depth - 1 in parents:
                x = x0 + 4 + (depth - 1) * STEP * cw + 4
                start = y0 + (parents[depth - 1] - self.top) * ch + ch // 2 + 5
                pygame.draw.line(s, ink, (x, max(top, start)), (x, y0 + self.lines * ch))

    def draw_row(
        self,
        dm,
        row: Row,
        chosen: bool,
        at: pygame.Rect,
        columns: bool,
        ink: tuple,
        paper: tuple,
    ) -> None:
        s, f, cw = dm.screen, dm.font, dm.font.w
        x = at.x + 4 + row.depth * STEP * cw
        small = self.small.get(row.to or row.type, []) if row.kind != 'file' else []
        if small and len(small) <= at.h:
            draw_small(s, ink, paper, x + 4, at.y + at.h // 2, small)
        else:
            draw_mark(s, ink, paper, x, at.y + at.h // 2, row)
        name_x = x + TO_NAME
        color = ink
        if chosen:
            pygame.draw.rect(s, ink, (name_x - 3, at.y, at.right - name_x + 3, at.h))
            color = paper
        when = row.when
        # see dirtypes.py
        typed = row.kind != 'file' and row.type not in ('dir', 'link') and not row.archive
        word = row.type[: ABOUT if typed else ABOUT - 1 - len(row.length)]
        said = word if typed else f'{word}{row.length:>{ABOUT - len(word)}}'
        side = f'{said:<{ABOUT}}  {when:<16}' if columns else said if typed else row.length
        if self.marked:
            side = f'{row.mark[:LONGEST]:<{WORD}}{side:>{0 if columns else len("Length")}}'
        room = (at.right - name_x) // cw - len(side) - 1
        name = ''.join(c if c.isprintable() else '?' for c in row.name)
        name = name if len(name) <= room else name[: max(1, room - 3)] + '...'
        f.draw(s, name_x, at.y, name, color)
        if row.full == self.wd:  # you are here: struck twice, as a printer makes bold
            f.draw(s, name_x + 1, at.y, name, color)
        f.draw(s, at.right - len(side) * cw, at.y, side, color)


def draw_small(
    s: pygame.Surface, ink: tuple, paper: tuple, x: int, y: int, small: list[str]
) -> None:
    """The small picture of a type of directory, in the place of its box."""
    wide = max(map(len, small))
    area = pygame.Rect(x - wide // 2, y - len(small) // 2, wide, len(small))
    pygame.draw.rect(s, paper, area)  # over the line to its name
    for dy, line in enumerate(small):
        for dx, dot in enumerate(line):
            if dot == '#':
                s.fill(ink, (area.x + dx, area.y + dy, 1, 1))


def draw_mark(s: pygame.Surface, ink: tuple, paper: tuple, x: int, y: int, row: Row) -> None:
    box = pygame.Rect(x, y - 4, 9, 9)
    if row.kind == 'open':
        pygame.draw.rect(s, ink, box)
    elif row.type == 'action':
        for d in range(9):
            pygame.draw.line(s, ink, (x + d, y - 4 + d // 2), (x + d, y + 4 - d // 2))
    elif row.type == 'link':
        pygame.draw.line(s, ink, (x, y), (x + 8, y))
        for d in (1, 2, 3):
            pygame.draw.line(s, ink, (x + 8 - d, y - d), (x + 8 - d, y + d))
    elif row.kind == 'dir':
        pygame.draw.rect(s, paper, box)
        pygame.draw.rect(s, ink, box, 1)


def _deletes_with(row: Row) -> str:
    if row.type in ('link', 'action'):
        return 'dll'
    return 'dlf' if row.kind == 'file' or row.archive else 'dlt'


def _verb(line: str) -> str:
    """The command in a line, with the DM's that follows XDMC."""
    words = line.lower().split()
    return ' '.join(words[: 2 if words[:1] == ['xdmc'] else 1])


def before(win: ShellWindow) -> list[str]:
    """The commands that the shell is still at, or has yet to do."""
    return win.in_pad.lines[:-1] + ([] if win.at_prompt else win.inp.history[-1:])


def together(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f'({" ".join(words)})'


def _path_regex(word: str) -> str:
    """A whole pathname with wildcards, as a regular expression."""
    out = []
    for part in word.split('/'):
        if part == '...':
            out.append('(?:[^/]+/)*')
        else:
            piece = wild._component_regex(part)
            hidden = '' if wild.unescape(part).startswith('.') or not part else r'(?!\.)'
            out.append(hidden + piece + '/')
    return ''.join(out).removesuffix('/')


def everywhere(win: ShellWindow, full: str) -> str:
    """A name in a tree that means the same in a shell on another node."""
    if win.node or full.startswith('//'):
        return full
    return local_node().path + ('' if full == '/' else full)


class TreeMouse:
    """Mixed into the DisplayManager: the keys and the mouse in a tree."""

    def tree_under(self, x: float, y: float) -> tuple[ShellWindow, int | None] | None:
        """The window whose tree is at a point, and the row there."""
        win = self.window_at(x, y)
        if (
            not isinstance(win, ShellWindow)
            or win.on_top() is not win.tree
            or not win.tree
            or win.icon
            or win.figures
        ):
            return None
        area = self.parts(win)[1]
        if not area.y <= y < win.top_places(area, self.font.h)[0].y:
            return None
        return win, win.tree.row_at(area, y, self.font.h)

    def tree_click(self, button: int, x: float, y: float) -> bool:
        """A button went down.  True if that was in a tree."""
        hit = self.tree_under(x, y)
        if hit is None or button not in (1, 3):
            return False
        win, i = hit
        tree, line = win.tree, win.in_pad.line(win.in_pad.count - 1)
        self.drag = None
        self.go_view(win.inp)
        if i is None:
            if button == 1 and tree.selected and not line:
                self.tree_enter(win, 'sel -off')
            return True
        row = tree.rows[i]
        if button == 3:
            self.tree_enter(win, tree.show('cv', [row]))
            return True
        area = self.parts(win)[1]
        left = tree.name_x(row, area, self.font.w)
        shift = bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
        if left - TO_NAME - 2 <= x < left - 5 and row.kind != 'file':
            if row.kind == 'open':
                self.tree_enter(win, f'opd {tree.word(row)} -off')
            else:
                self.tree_enter(win, f'{"opd" if shift else "wd"} {tree.word(row)}')
            return True
        on_name = left - 3 <= x < left + len(row.name) * self.font.w + 3
        self.tree_press = Press(win, row.full, (x, y), on_name, shift)
        return True

    def tree_enter(self, win: ShellWindow, line: str) -> None:
        """Type a command for a click, unless a program would get it instead of the shell."""
        if any(_verb(b) not in LOOKING for b in before(win)):
            self.dm_output = 'A command is still running in this window.'
            return
        self.dm_output = ''
        if win.in_pad.lines[-1] == win.dragged and _verb(line) == 'wd':
            win.in_pad.lines[-1] = win.dragged = ''  # that was for the directory you leave
            win.inp.go(win.in_pad.count - 1, 0)
        win.enter(line)

    def tree_motion(self) -> None:
        press, (x, y) = self.tree_press, self.pointer
        if press.win not in self.windows or press.win.tree is None:
            self.tree_let_go()
            return
        if not press.moved and max(abs(x - press.xy[0]), abs(y - press.xy[1])) <= STARTS_DRAG:
            return
        press.moved = True
        for win in self.windows:
            if isinstance(win, ShellWindow) and win.tree:
                win.tree.target = None
        hit = self.tree_under(x, y)
        if press.on_name:
            if hit and hit[1] is not None:
                hit[0].tree.target = hit[0].tree.directory_of(hit[1])
        elif hit and hit[0] is press.win and hit[1] is not None:
            start = press.win.tree.find(press.name)
            press.win.tree.sweep = None if start is None else (start, hit[1])

    def tree_let_go(self) -> None:
        self.tree_press = None
        for win in self.windows:
            if isinstance(win, ShellWindow) and win.tree:
                win.tree.target = win.tree.sweep = None

    def tree_release(self) -> None:
        press, win = self.tree_press, self.tree_press.win
        hit = self.tree_under(*self.pointer) if press.moved else None
        sweep = win.tree.sweep if win.tree else None
        self.tree_let_go()
        i = win.tree.find(press.name) if win in self.windows and win.tree else None
        if i is None:
            return
        tree, add = win.tree, ' -add' if press.add else ''
        row = tree.rows[i]
        if not press.moved:
            self.tree_clicked(win, i, press.add)
        elif sweep:
            rows = tree.rows[min(sweep) : max(sweep) + 1]
            self.tree_enter(win, f'sel {" ".join(tree.word(r) for r in rows)}{add}')
        elif press.on_name and hit and hit[1] is not None:
            rows = tree.selected if row.selected else [row]
            self.tree_dropped(win, rows, *hit)

    def tree_clicked(self, win: ShellWindow, i: int, add: bool) -> None:
        tree, row = win.tree, win.tree.rows[i]
        last = win.in_pad.count - 1
        line = win.in_pad.line(last)
        if line.strip() and line != win.dragged:  # the name goes into what you are typing
            self.go_view(win.inp)
            v = win.inp
            before = v.pad.line(v.line)[: v.col]
            gap = '' if not before or before.endswith((' ', '(')) else ' '
            self.insert_text(gap + tree.word(row))
        elif add:
            self.tree_enter(win, f'sel {tree.word(row)} {"-off" if row.selected else "-add"}')
        elif tree.clicked == row.full or (row.selected and len(tree.selected) == 1):
            self.tree_enter(win, tree.open_or_read(i))
        else:
            tree.clicked = row.full
            self.tree_enter(win, f'sel {tree.word(row)}')

    def tree_dropped(self, win: ShellWindow, rows: list[Row], other: ShellWindow, i: int) -> None:
        to = other.tree.rows[other.tree.directory_of(i)]
        full = to.full
        if other is not win and win.node != other.node:
            full = everywhere(other, full)
        if full == '//':
            self.dm_output = 'Nothing can be put in //.  Let go on a node or a directory.'
            return
        if other is win and any(
            r.full.rpartition('/')[0] == full.rstrip('/') or full == r.full for r in rows
        ):
            return  # it is there already
        if any((full + '/').startswith(r.full.rstrip('/') + '/') for r in rows if r.kind != 'file'):
            self.dm_output = "A directory can't be put in itself."
            return
        last = win.in_pad.count - 1
        line = win.in_pad.line(last)
        if line.strip() and line != win.dragged:
            self.dm_output = 'There is a command at the prompt already.  LINE DEL clears it.'
            return
        self.go_view(win.inp)
        self.tree_suggest(win, win.tree.carry(rows, full, to.node))

    def tree_suggest(self, win: ShellWindow, line: str) -> None:
        """Put a command that changes files at the prompt, to be seen before Return."""
        last = win.in_pad.count - 1
        win.dragged = win.in_pad.lines[last] = line
        win.inp.go(last, len(line))
        win.inp.show_cursor()
        self.dm_output = 'Return does it.  LINE DEL (F6) forgets it.'

    def names_filled_in(self, win: ShellWindow) -> bool:
        """Return in a window with a directory on top: write out the names that the command
        leaves out.  True if it is to be seen first, and not to run yet."""
        if (
            not win.tree
            or win.on_top() is not win.tree
            or win.in_pad.count > 1
            or not win.at_prompt
            or win.hold
        ):
            return False
        line, wait = win.tree.filled_in(win.in_pad.line(0))
        if line == win.in_pad.line(0):
            return False
        win.in_pad.lines[0] = line
        win.inp.go(0, len(line))
        win.inp.show_cursor()
        if wait:
            self.dm_output = 'Return does it.  LINE DEL (F6) forgets it.'
        return wait

    def tree_key(self, name: str) -> bool:
        """The arrows and Delete on an empty input line.  True if it was one of them."""
        win = self.cur
        if (
            not isinstance(win, ShellWindow)
            or not win.tree
            or win.on_top() is not win.tree
            or self.focus != 'pad'
            or not win.on_screen
            or self.band
            or win.active is not win.inp
            or win.in_pad.lines != ['']
        ):
            return False
        tree = win.tree
        if not win.at_prompt:
            return False  # a program may want the arrows
        row = tree.rows[tree.here]
        steps = {'L8': -1, 'LE': 1, 'LD': 1 - tree.lines, 'LF': tree.lines - 1}
        if name in steps:
            tree.go(tree.here + steps[name])
        elif name == 'LC' and row.kind != 'file':
            self.tree_enter(win, f'wd {tree.word(row)}')
        elif name == 'LA' and row.kind == 'open':
            self.tree_enter(win, f'opd {tree.word(row)} -off')
        elif name == 'LA' and row.depth:
            depth = row.depth
            tree.go(next(k for k in range(tree.here, -1, -1) if tree.rows[k].depth < depth))
        elif name == 'DEL' and self.keys.get(name) == self.keys.standard.get(name):
            try:
                self.tree_suggest(win, tree.delete())
            except DMError as exc:
                self.complain(exc)
            return True
        elif name not in ('LC', 'LA'):
            return False
        self.dm_output = ''
        return True

    def tree_file_key(self, defn: str) -> bool:
        """READ and EDIT, which ask for a name: they take the selected ones."""
        verb, win = re.match(r'(cv|ce)\b.*&|', defn.strip(), re.I)[1], self.cur
        if not verb or not isinstance(win, ShellWindow) or not win.tree or win.bare:
            return False
        rows = [r for r in win.tree.selected if r.kind == 'file' or verb.lower() == 'cv']
        if not rows or self.focus != 'pad' or win.in_pad.lines != [''] or not win.at_prompt:
            return False
        self.tree_enter(win, win.tree.show(verb.lower(), rows))
        return True

    def tree_names(self) -> str:
        """What COPY takes from a tree: the selected names, one to a line."""
        win = self.cur
        if self.focus != 'pad' or not isinstance(win, ShellWindow) or not win.tree or win.bare:
            return ''
        if win.active is not win.inp or self.marks:
            return ''
        return '\n'.join(r.full for r in win.tree.selected)

    def draw_carried(self) -> None:
        """The names that the pointer has with it."""
        press = self.tree_press
        if not press or not press.moved or not press.on_name or press.win.tree is None:
            return
        i = press.win.tree.find(press.name)
        if i is None:
            return
        row, chosen = press.win.tree.rows[i], press.win.tree.selected
        text = f'{len(chosen)} names' if row.selected and len(chosen) > 1 else row.name
        cw, ch = self.font.w, self.font.h
        box = pygame.Rect(self.pointer[0] + 14, self.pointer[1] + 6, len(text) * cw + 8, ch + 5)
        box.clamp_ip(self.screen.get_rect())
        pygame.draw.rect(self.screen, (255, 255, 255), box)
        self.font.draw(self.screen, box.x + 4, box.y + 3, text, (0, 0, 0))
        self.outline(box)
