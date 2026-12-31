"""The character that EDFONT is drawing, on top of a shell's window.

The program is ``aegis/commands/edfont.py``.  As with the directory of OPD and the mail
window, nothing here changes anything by itself: a click or a drag types a command at the
``Edfont>`` prompt, so the transcript tells the whole story and can be run again.  Only
which tool the mouse has is kept here, for that is about the hand and not the font.

The menus are those of Domain/OS's edfont.  Where they stand is IdaiOS's own.
"""

from __future__ import annotations

import json

import pygame

from .. import dots
from ..aegis.fontedit import spelled
from .window import ShellWindow

TOOLS = ('Pixel', 'Freehand', 'Line', 'Box', 'Circle', 'Cut', 'Copy', 'Paste', 'Zoom')
MENUS = {
    'Font': ('Open...', 'Save', 'Select...', 'Close', 'Quit'),
    'Tools': ('Grid', 'Metrics'),
    'Commands': ('Undo', 'Source...', 'Copy glyph...', 'Delete glyph', 'Rotate glyph'),
    'Draw': (*TOOLS, 'Unzoom'),
    'Fill': tuple(dots.FILLS),
    'Mask': tuple(dots.MASKS),
}
#: What the menus type.  Dots at the end: the rest of it has to be typed.
TYPES = {
    'Open...': 'open ',
    'Save': 'save',
    'Select...': 'select ',
    'Close': 'close',
    'Quit': 'quit',
    'Undo': 'undo',
    'Source...': 'source ',
    'Copy glyph...': 'copy ',
    'Delete glyph': 'delete',
    'Rotate glyph': 'rotate 90',
    'Unzoom': 'unzoom',
}
LONGEST = 3000  # characters in a line: a terminal takes 4095, and no more


class GlyphPane:
    def __init__(self) -> None:
        self.d: dict = {}
        self.rows: list[int] = []
        self.w = self.h = 0
        self.tool = 'Freehand'
        self.menu = ''  # the one that is open
        self.lines = 1  # of the window, that this has
        self.path: list[tuple[int, int]] = []  # where the drag has been, in dots of the font
        self.over: tuple[int, int] | None = None  # the pointer, for PASTE

    def take(self, what: str) -> None:
        """What the program says there is now.  Raises ValueError and the like for nonsense."""
        d = json.loads(what)
        rows, w, h = [], 0, 0
        if d['file']:
            w, h = int(d['w']), int(d['h'])
            rows = [int(r, 16) for r in d['rows']]
            chr(d['ch'])
            if len(rows) != h or not 0 < w <= 256 or not 0 < h <= 256:
                raise ValueError('not a character')
            x, y, x2, y2 = d['zoom'] or (0, 0, w - 1, h - 1)
            if not (0 <= x <= x2 < w and 0 <= y <= y2 < h):
                raise ValueError('nothing in view')
        if d['fill'] not in dots.FILLS or d['mask'] not in dots.MASKS:
            raise ValueError('not known here')
        if (d.get('ch'), d['file']) != (self.d.get('ch'), self.d.get('file')):
            self.path = []
        self.d, self.rows, self.w, self.h = d, rows, w, h

    def look(self) -> tuple:
        return id(self.d), self.tool, self.menu, self.lines, tuple(self.path), self.over

    def head(self, ch: int) -> int:
        return ch + 9

    def share(self, rows: int) -> int:
        """How many of a window's lines are left for the transcript."""
        said = max(1, min(rows // 5, 8))
        self.lines = max(1, rows - said - 2)
        return said

    # ------------------------------------------------------------------ where things are
    def view(self) -> tuple[int, int, int, int]:
        """The corner of what is shown, and how much of it there is."""
        x, y, x2, y2 = self.d['zoom'] or (0, 0, self.w - 1, self.h - 1)
        return x, y, x2 - x + 1, y2 - y + 1

    def places(self, area: pygame.Rect, out: pygame.Rect, dm) -> dict[str, pygame.Rect]:
        """The canvas, the panel at its right, and the two buttons there."""
        cw, ch = dm.font.w, dm.font.h
        top = area.y + self.head(ch)
        room = pygame.Rect(area.x + 4, top, area.w - 8, out.y - 4 - top)
        side = min(max(17 * cw, self.w + 8), room.w // 2)
        panel = pygame.Rect(room.right - side, room.y, side, room.h)
        canvas = pygame.Rect(room.x, room.y, 0, 0)
        if self.w:
            _, _, w, h = self.view()
            size = max(1, min((room.w - side - 8) // w, (room.h - 2) // h))
            canvas.size = (size * w + 1, size * h + 1)
            canvas.x += max(0, (room.w - side - 8 - canvas.w) // 2)
        half = (side - 4) // 2
        back = pygame.Rect(panel.x, panel.y, half, ch + 7)
        return {'canvas': canvas, 'panel': panel, '<<<': back, '>>>': back.move(half + 4, 0)}

    def menu_rects(self, area: pygame.Rect, dm) -> list[tuple[str, pygame.Rect]]:
        cw, ch = dm.font.w, dm.font.h
        gap = max(4, min(2 * cw, (area.w - 6 - 28 * cw) // len(MENUS)))
        out, x = [], area.x + 3
        for name in MENUS:
            r = pygame.Rect(x, area.y + 3, len(name) * cw + gap, ch + 3)
            out.append((name, r))
            x = r.right
        return out

    def item_rects(self, area: pygame.Rect, out: pygame.Rect, dm) -> list[tuple[str, pygame.Rect]]:
        """The items of the menu that is open, in as many columns as they need."""
        if not self.menu:
            return []
        cw, ch = dm.font.w, dm.font.h
        items = MENUS[self.menu]
        bar = dict(self.menu_rects(area, dm))[self.menu]
        rows = max(1, min(len(items), (out.y - 4 - bar.bottom) // (ch + 2)))
        wide = (max(map(len, items)) + 2) * cw
        x = min(bar.x, area.right - 3 - wide * -(-len(items) // rows))
        return [
            (
                item,
                pygame.Rect(
                    x + i // rows * wide, bar.bottom + 1 + i % rows * (ch + 2), wide, ch + 2
                ),
            )
            for i, item in enumerate(items)
        ]

    def dot_at(self, canvas: pygame.Rect, x: float, y: float, stay: bool) -> tuple | None:
        """The dot under a point.  With ``stay`` one outside is taken to the edge."""
        if not self.w or not (stay or canvas.collidepoint(x, y)):
            return None
        left, top, w, h = self.view()
        size = (canvas.w - 1) // w
        i, j = int((x - canvas.x) // size), int((y - canvas.y) // size)
        return left + max(0, min(i, w - 1)), top + max(0, min(j, h - 1))

    # ------------------------------------------------------------------ the mouse
    def lit(self, item: str) -> bool:
        """Is this item of the open menu the one in use?"""
        return {
            'Tools': bool(self.d.get(item.lower())),
            'Draw': item == self.tool,
            'Fill': item == self.d.get('fill'),
            'Mask': item == self.d.get('mask'),
        }.get(self.menu, False)

    def picked(self, item: str) -> str:
        """The command for an item of the open menu; '' for a tool, which needs none."""
        if item in TOOLS:
            self.tool = item
            return ''
        if self.menu == 'Tools':
            return f'{item.lower()} {"off" if self.lit(item) else "on"}'
        if self.menu in ('Fill', 'Mask'):
            return f'set {self.menu.lower()}={item}'
        return TYPES[item]

    def move(self, at: tuple[int, int]) -> None:
        if self.path and at != self.path[-1]:
            self.path = [*self.path, at] if self.tool == 'Freehand' else [self.path[0], at]

    def drawn(self) -> list[str]:
        """The commands for the drag that has ended."""
        path, tool = self.path, self.tool
        self.path = []
        (x, y), (x2, y2) = path[0], path[-1]
        if tool == 'Paste':
            return [f'paste {x2} {y2}']
        if tool == 'Pixel' or (tool in ('Freehand', 'Line') and len(path) == 1):
            return [f'pixel {x2} {y2}']
        if tool == 'Freehand':
            return strokes(path)
        if tool == 'Circle':
            return [f'circle {x} {y} {radius(path)}']
        corners = f'{x} {y} {x2} {y2}'
        if tool in ('Cut', 'Copy'):
            self.tool = 'Paste'
            return [f'cut {corners}{" -keep" if tool == "Copy" else ""}']
        return [f'{tool.lower()} {corners}']

    def preview(self) -> dots.Dots:
        """What the drag would draw if it ended here."""
        if self.tool == 'Paste':
            at = self.path[-1] if self.path else self.over
            if not at or not self.d['clip']:
                return {}
            w, h = self.d['clip']
            return dots.box(*at, at[0] + w - 1, at[1] + h - 1)
        if not self.path:
            return {}
        a, b = self.path[0], self.path[-1]
        if self.tool == 'Pixel':
            return {b: 1}
        if self.tool == 'Circle':
            shape = dots.circle(*a, radius(self.path), self.d['fill'])
        elif self.tool == 'Box':
            shape = dots.box(*a, *b, self.d['fill'])
        elif self.tool in ('Cut', 'Copy', 'Zoom'):
            shape = dots.box(*a, *b)
        else:
            shape = dots.line(self.path)
        return {at: 1 for at, src in shape.items() if src}

    # ------------------------------------------------------------------ drawing
    def draw(self, dm, win: ShellWindow, area: pygame.Rect, ink: tuple, paper: tuple) -> None:
        s, f, cw, ch = dm.screen, dm.font, dm.font.w, dm.font.h
        out = win.top_places(area, ch)[0]
        for name, r in self.menu_rects(area, dm):
            if name == self.menu:
                pygame.draw.rect(s, ink, r)
            f.draw(
                s,
                r.x + (r.w - len(name) * cw) // 2,
                r.y + 2,
                name,
                paper if name == self.menu else ink,
            )
        y = area.y + self.head(ch) - 2
        pygame.draw.line(s, ink, (area.x + 3, y - 1), (area.right - 4, y - 1))
        pygame.draw.line(s, ink, (out.x, out.y - 1), (out.right - 1, out.y - 1))
        at = self.places(area, out, dm)
        old = s.get_clip()
        s.set_clip(pygame.Rect(area.x, area.y, area.w, out.y - 1 - area.y).clip(old))
        if self.w:
            self.draw_canvas(s, at['canvas'], ink, paper)
            self.draw_panel(dm, at, ink, paper)
        else:
            f.draw(s, area.x + 5, area.y + self.head(ch) + 4, 'No font is open.', ink)
        items = self.item_rects(area, out, dm)
        if items:
            around = items[0][1].unionall([r for _, r in items]).inflate(2, 2)
            pygame.draw.rect(s, paper, around)
            pygame.draw.rect(s, ink, around, 1)
        for item, r in items:
            chosen = self.lit(item)
            pygame.draw.rect(s, ink if chosen else paper, r)
            f.draw(s, r.x + cw, r.y + 1, item, paper if chosen else ink)
        s.set_clip(old)

    def draw_canvas(self, s: pygame.Surface, box: pygame.Rect, ink: tuple, paper: tuple) -> None:
        left, top, w, h = self.view()
        size = (box.w - 1) // w
        pale = tuple((a + 4 * b) // 5 for a, b in zip(ink, paper))
        ghost = self.preview()
        if self.d['grid'] and size >= 4:
            for i in range(w + 1):
                pygame.draw.line(
                    s, pale, (box.x + i * size, box.y), (box.x + i * size, box.bottom - 1)
                )
            for j in range(h + 1):
                pygame.draw.line(
                    s, pale, (box.x, box.y + j * size), (box.right - 1, box.y + j * size)
                )
        gap = 1 if self.d['grid'] and size >= 4 else 0
        inner = max(1, (size + 1) // 2)
        for j in range(h):
            for i in range(w):
                x, y = box.x + i * size, box.y + j * size
                black = self.rows[top + j] >> (self.w - 1 - left - i) & 1
                if black:
                    s.fill(ink, (x + gap, y + gap, size - gap, size - gap))
                if (left + i, top + j) in ghost:
                    d = (size - inner + gap) // 2
                    s.fill(paper if black and size > 2 else ink, (x + d, y + d, inner, inner))
        pygame.draw.rect(s, ink, box, 1)
        if self.d['metrics']:
            self.draw_metrics(s, box, size, ink)

    def draw_metrics(self, s: pygame.Surface, box: pygame.Rect, size: int, ink: tuple) -> None:
        """The origin and the baseline in fine dots, and a box around the character."""
        left, top, _, _ = self.view()
        x = box.x + (self.d['left'] - left) * size
        y = box.y + (self.d['base'] - top) * size
        if box.y <= y < box.bottom:
            for i in range(box.x, box.right, 3):
                s.fill(ink, (i, y, 1, 1))
        if box.x <= x < box.right:
            for j in range(box.y, box.bottom, 3):
                s.fill(ink, (x, j, 1, 1))
        used = [j for j, bits in enumerate(self.rows) if bits]
        if not used:
            return
        every = 0
        for bits in self.rows:
            every |= bits
        x1, x2 = self.w - every.bit_length(), self.w - (every & -every).bit_length()
        around = pygame.Rect(
            box.x + (x1 - left) * size,
            box.y + (used[0] - top) * size,
            (x2 - x1 + 1) * size + 1,
            (used[-1] - used[0] + 1) * size + 1,
        )
        old = s.get_clip()
        s.set_clip(box.clip(old))
        for i in range(around.x, around.right, 8):
            for j in (around.y, around.bottom - 1):
                s.fill(ink, (i, j, min(5, around.right - i), 1))
        for j in range(around.y, around.bottom, 8):
            for i in (around.x, around.right - 1):
                s.fill(ink, (i, j, 1, min(5, around.bottom - j)))
        s.set_clip(old)

    def draw_panel(self, dm, at: dict[str, pygame.Rect], ink: tuple, paper: tuple) -> None:
        s, f, cw, ch = dm.screen, dm.font, dm.font.w, dm.font.h
        for name in ('<<<', '>>>'):
            r = at[name]
            pygame.draw.rect(s, ink, r, 1)
            dm.bold.draw(s, r.x + (r.w - 3 * cw) // 2, r.y + 4, name, ink)
        panel = at['panel']
        x, y = panel.x, at['<<<'].bottom + 5
        code = self.d['ch']
        word = spelled(chr(code))
        lines = [
            self.d['file'] + ('  *' if self.d['changed'] else ''),
            f'{word}  ({code})' if self.d['there'] else f'{word}  (new)',
            self.tool,
            self.d['fill'],
            self.d['mask'],
        ]
        for line in lines:
            f.draw(s, x, y, line[: max(1, panel.w // cw)], ink)
            y += ch
        y += 5
        if y + self.h <= panel.bottom:  # as big as it really is
            for j, bits in enumerate(self.rows):
                for i in range(self.w):
                    if bits >> (self.w - 1 - i) & 1:
                        s.fill(ink, (x + i, y + j, 1, 1))


def radius(path: list[tuple[int, int]]) -> int:
    (x, y), (x2, y2) = path[0], path[-1]
    return round(((x2 - x) ** 2 + (y2 - y) ** 2) ** 0.5)


def strokes(path: list[tuple[int, int]]) -> list[str]:
    """LINE for a stroke of the hand, without the points that lie between two others."""
    kept = path[:1]
    for before, at, after in zip(path, path[1:], path[2:]):
        a = (at[0] - before[0], at[1] - before[1])
        b = (after[0] - at[0], after[1] - at[1])
        if a != b or max(map(abs, a)) > 1:
            kept.append(at)
    kept.append(path[-1])
    out, line = [], 'line'
    for n, (x, y) in enumerate(kept):
        line += f' {x} {y}'
        if len(line) > LONGEST and n < len(kept) - 2:  # the next one goes on beside it
            out.append(line)
            line = 'line'
    return [*out, line]


class GlyphMouse:
    """Mixed into the DisplayManager: the mouse in EDFONT's window."""

    def glyph_under(self, x: float, y: float) -> ShellWindow | None:
        win = self.window_at(x, y)
        if not isinstance(win, ShellWindow) or win.icon or win.figures or win.glyph is None:
            return None
        if win.on_top() is not win.glyph:
            return None
        area = self.parts(win)[1]
        return win if area.y <= y < win.top_places(area, self.font.h)[0].y else None

    def glyph_enter(self, win: ShellWindow, line: str) -> None:
        if win.programs:
            self.dm_output = 'A command is still running in this window.'
            return
        self.dm_output = ''
        win.enter(line)

    def glyph_click(self, button: int, x: float, y: float) -> bool:
        """A button went down.  True if that was on the character or beside it."""
        win = self.glyph_under(x, y)
        if win is None or button not in (1, 3):
            return False
        pane, area = win.glyph, self.parts(win)[1]
        out = win.top_places(area, self.font.h)[0]
        self.drag = None
        self.go_view(win.inp)
        if button == 3:
            return True
        was = pane.menu
        for item, r in pane.item_rects(area, out, self):
            if r.collidepoint(x, y):
                line = pane.picked(item)
                pane.menu = ''
                self.glyph_type(win, line)
                return True
        pane.menu = ''
        for name, r in pane.menu_rects(area, self):
            if r.collidepoint(x, y):
                pane.menu = '' if name == was else name
                return True
        if was:
            return True  # a click beside a menu only closes it
        at = pane.places(area, out, self)
        for name, verb in (('<<<', 'previous'), ('>>>', 'next')):
            if pane.w and at[name].collidepoint(x, y):
                self.glyph_enter(win, verb)
                return True
        dot = pane.dot_at(at['canvas'], x, y, stay=False)
        if dot:
            pane.path = [dot]
            self.glyph_press = win
        return True

    def glyph_type(self, win: ShellWindow, line: str) -> None:
        if not line.endswith(' '):
            if line:
                self.glyph_enter(win, line)
            return
        last = win.in_pad.count - 1
        if win.in_pad.line(last).strip():
            self.dm_output = 'There is a command at the prompt already.  LINE DEL clears it.'
            return
        win.in_pad.lines[last] = line
        win.inp.go(last, len(line))
        win.inp.show_cursor()

    def glyph_motion(self) -> None:
        win = self.glyph_press
        if win not in self.windows or win.glyph is None or win.on_top() is not win.glyph:
            self.glyph_let_go()
            return
        win.glyph.move(self.glyph_dot(win, stay=True))

    def glyph_dot(self, win: ShellWindow, stay: bool) -> tuple[int, int] | None:
        area = self.parts(win)[1]
        out = win.top_places(area, self.font.h)[0]
        return win.glyph.dot_at(win.glyph.places(area, out, self)['canvas'], *self.pointer, stay)

    def glyph_hover(self) -> None:
        """What PASTE has goes with the pointer."""
        here = self.glyph_under(*self.pointer) if self.pointer else None
        for win in self.windows:
            if isinstance(win, ShellWindow) and win.glyph:
                win.glyph.over = self.glyph_dot(win, stay=False) if win is here else None

    def glyph_let_go(self) -> None:
        win, self.glyph_press = self.glyph_press, None
        if win is not None and win.glyph:
            win.glyph.path = []

    def glyph_release(self) -> None:
        win, self.glyph_press = self.glyph_press, None
        if win not in self.windows or win.glyph is None or not win.glyph.path:
            return
        for line in win.glyph.drawn():
            self.glyph_enter(win, line)
