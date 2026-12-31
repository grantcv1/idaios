"""Windows on the screen: where they go, what covers what, and moving them.

:class:`WindowManager` is mixed into the DisplayManager beside
:class:`~idaios.dm.commands.Commands`.  Windows are kept twice: ``windows`` in
the order they were made, which is the order TN goes round, and ``stack`` from
bottom to top, which is the order they are drawn.

GROW and MOVE show an outline (the manual's rubber band, :class:`Band`).
While there is one, the cursor commands steer it instead of the cursor, so the
arrow keys, the mouse and any key you define all work on it alike.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

import pygame

from .calcwin import CalcWindow
from .commands import DMError
from .editpad import Mark, Pad
from .formatted import FormattedWindow
from .mailwin import MailWindow
from .pictures import ClockWindow
from .picturewin import PictureWindow
from .script import Command
from .window import EditWindow, ShellWindow, View, Window

STOCK = 5  # default window positions, as WDF numbers them


@dataclass
class Band:
    """The outline of a window being grown or moved."""

    kind: str  # 'grow' or 'move'
    win: Window
    rect: pygame.Rect
    h: int = 1  # the side that moves: -1 left, 1 right, 0 neither
    v: int = 1  # -1 top, 1 bottom, 0 neither
    origin: pygame.Rect | None = None  # where it was when the mouse took hold,
    press: tuple[float, float] | None = None  # and the pointer then
    button: bool = False  # held by the left button: letting go finishes


class WindowManager:
    # Provided by DisplayManager: windows, stack, cur, last, win (the area
    # windows live in), font, marks, focus, desk ...

    # -------------------------------------------------------------- geometry
    def parts(self, win: Window) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """The legend, the text and the input line of a window.  In a window
        on a file the text goes down to the bottom and there is no input line."""
        inner = win.rect.inflate(-4, -4)
        legend = pygame.Rect(inner.x, inner.y, inner.w, self.legend_h)
        inp = pygame.Rect(inner.x, inner.bottom - self.input_h, inner.w, self.input_h)
        bottom = inp.y - 1 if isinstance(win, ShellWindow) else inner.bottom
        return legend, pygame.Rect(inner.x, legend.bottom, inner.w, bottom - legend.bottom), inp

    def size_in_text(self, win: Window, rect: pygame.Rect | None = None) -> tuple[int, int]:
        """Columns and lines that a window has, or would have at ``rect``."""
        r = rect or win.rect
        h = r.h - 4 - self.legend_h - 8 - (self.input_h + 1 if isinstance(win, ShellWindow) else 0)
        return max(1, (r.w - 4 - 2 * self.pad_x) // self.font.w), max(1, h // self.font.h)

    def smallest(self, win: Window) -> tuple[int, int]:
        if isinstance(win, ClockWindow):
            return 40, 40
        if isinstance(win, CalcWindow):
            return 5 * (4 * self.font.w + 6) + 7, self.legend_h + 9 * (self.font.h + 5) + 24
        if isinstance(win, MailWindow):
            return 44 * self.font.w, 14 * self.font.h + 4 + self.legend_h + self.input_h
        h = 4 + self.legend_h + 8 + 3 * self.font.h
        return 24 * self.font.w + 4 + 2 * self.pad_x, h + (
            self.input_h + 1 if isinstance(win, ShellWindow) else 0
        )

    def fit(self, win: Window) -> None:
        """Lay out a window's panes for its size, and tell its program."""
        cols, rows = self.size_in_text(win)
        if isinstance(win, (MailWindow, PictureWindow, FormattedWindow)):
            win.measure(self)
        win.layout(cols, rows)
        if isinstance(win, ShellWindow) and win.session and win.text_size != (cols, rows):
            win.session.resize(cols, rows)
        win.text_size = (cols, rows)

    def clamp(self, win: Window, rect: pygame.Rect) -> pygame.Rect:
        """The nearest rectangle that is big enough and on the screen."""
        w, h = self.smallest(win)
        rect = pygame.Rect(rect)
        rect.w, rect.h = min(max(rect.w, w), self.win.w), min(max(rect.h, h), self.win.h)
        return rect.clamp(self.win)

    def set_rect(self, win: Window, rect: pygame.Rect) -> None:
        win.rect = self.clamp(win, rect)
        self.fit(win)
        self.dirty = True

    # -------------------------------------------------------------- where new windows go
    def stock_rects(self) -> list[pygame.Rect]:
        """IdaiOS's own five positions.  A screen with room for two 80-column
        windows side by side gets them, and the first, the shell you log in
        to, below them at the lower left, where a 425t running SR10.4 had it:
        (0,500) to (800,955) of 1280x1024.  A smaller screen gets one at the
        lower left with others stepping down over it, every legend in view."""
        a, cw = self.win, self.font.w
        gap = self.margin
        room = a.w - self.icon_w - gap  # icons go down the right side
        half = (room - gap) // 2
        if half >= 80 * cw + 4 + 2 * self.pad_x:
            right = a.x + half + gap
            below = a.h * 39 // 994  # bare desktop between it and the DM's windows
            # 24 lines of the larger font at least
            tall = min(a.h - below, max(a.h * 455 // 994, 364))
            first = pygame.Rect(a.x, a.bottom - below - tall, min(800, room), tall)
            top = a.h * 3 // 5
            above = max(first.y - gap - a.y, a.h // 3)
            return [
                first,
                pygame.Rect(a.x, a.y, half, above),
                pygame.Rect(right, a.y, half, above),
                pygame.Rect(right, a.y + a.h * 2 // 5, half, a.h - a.h * 2 // 5),
                pygame.Rect(a.x + half // 2, a.y + a.h // 5, half, top),
            ]
        step = self.legend_h + 4
        w = min(room, 84 * cw + 4 + 2 * self.pad_x)
        side = min(12, max(0, (room - w) // (STOCK - 1)))
        # the first one, the shell you log in to, has bare desktop beside and above it
        first = pygame.Rect(a.x, a.y + a.h - a.h * 7 // 8, w, a.h * 7 // 8)
        return [first] + [
            pygame.Rect(a.x + side * n, first.y + step * n, w, first.h - step * n)
            for n in range(1, STOCK)
        ]

    def slot_rect(self, n: int) -> pygame.Rect:
        """Position ``n``: 1 to 5, or beyond them the same ones a little lower."""
        i, again = (n - 1) % STOCK, (n - 1) // STOCK
        rect = self.own_slots.get(i + 1) or self.stock_rects()[i]
        step = self.legend_h + 4
        return rect.move(step * again // 2, step * again)

    def in_slot(self, win: Window) -> bool:
        return bool(win.slot) and win.rect == self.clamp(win, self.slot_rect(win.slot))

    def place(self, win: Window, region: pygame.Rect | None) -> None:
        """Give a new window its rectangle: the region asked for, or the first
        default position that no open window still sits in."""
        if region is not None:
            win.slot, win.rect = 0, self.clamp(win, region)
            return
        taken = {w.slot for w in self.windows if w is not win and w.on_screen and self.in_slot(w)}
        win.slot = next(n for n in range(1, len(self.windows) + STOCK + 2) if n not in taken)
        win.rect = self.clamp(win, self.slot_rect(win.slot))

    def region_rect(self, p1: tuple[int, int], p2: tuple[int, int]) -> pygame.Rect:
        """The window that two points on the screen ask for (User's Guide, table 4-5)."""
        a = self.win
        (x1, x2), (y1, y2) = sorted((p1[0], p2[0])), sorted((p1[1], p2[1]))
        if p1 == p2:
            size = min(512, a.w, a.h)
            return pygame.Rect(x1 - size // 2, y1 - size // 2, size, size)
        if y1 == y2:  # full height
            return pygame.Rect(x1, a.y, x2 - x1, a.h)
        if x1 == x2:  # full width
            return pygame.Rect(a.x, y1, a.w, y2 - y1)
        return pygame.Rect(x1, y1, x2 - x1, y2 - y1)

    def points(self, cmd: Command) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
        """The marked place and the present one, as places on the screen."""
        first = self.marks[-1].xy if self.marks else None
        return first, cmd.xy or self.cursor_xy()

    def region_for(self, cmd: Command) -> pygame.Rect | None:
        """The region a window-making command was given, using up its mark."""
        first, second = self.points(cmd)
        if first is None or second is None:
            return self.region_rect(cmd.xy, cmd.xy) if cmd.xy else None
        self.used_mark()
        self.desk = None
        return self.region_rect(first, second)

    def rescale(self, old: pygame.Rect) -> None:
        """The screen or the text size has changed: keep every window's share of it."""
        a = self.win
        fx, fy = a.w / max(1, old.w), a.h / max(1, old.h)
        self.own_slots = {
            n: pygame.Rect(a.x + (r.x - old.x) * fx, a.y + (r.y - old.y) * fy, r.w * fx, r.h * fy)
            for n, r in self.own_slots.items()
        }
        for w in self.windows:
            if w.slot and w.was_in_slot:
                w.rect = self.clamp(w, self.slot_rect(w.slot))
            else:
                r = w.rect
                w.rect = self.clamp(
                    w,
                    pygame.Rect(
                        a.x + (r.x - old.x) * fx, a.y + (r.y - old.y) * fy, r.w * fx, r.h * fy
                    ),
                )
            w.icon_xy = None
            self.fit(w)
        for w in self.windows:
            if w.icon:
                self.place_icon(w)

    # -------------------------------------------------------------- what covers what
    def box(self, win: Window) -> pygame.Rect:
        """What a window takes up on the screen, as a window or as an icon."""
        return pygame.Rect(*win.icon_xy, self.icon_w, self.icon_h) if win.icon else win.rect

    def covered(self, win: Window, part: pygame.Rect | None = None) -> bool:
        """Is any of this window (or of this part of it) behind another?"""
        part = part or self.box(win)
        return any(
            not w.hidden and self.box(w).colliderect(part)
            for w in self.stack[self.stack.index(win) + 1 :]
        )

    def window_at(self, x: float, y: float) -> Window | None:
        return next(
            (w for w in reversed(self.stack) if not w.hidden and self.box(w).collidepoint(x, y)),
            None,
        )

    def pop(self, win: Window) -> None:
        self.stack.remove(win)
        self.stack.append(win)
        self.dirty = True

    def show_covered_cursor(self) -> None:
        """You can type in a window that is partly covered, but never blind:
        when the cursor itself would be out of sight, its window comes up."""
        if self.focus != 'pad' or self.cur is None or self.band:
            return
        if self.cur.icon:
            hidden = self.covered(self.cur)
        else:
            x, y = self.cursor_pixel(self.cur.active)
            hidden = self.covered(self.cur, pygame.Rect(x, y, self.font.w, self.font.h))
        if hidden:
            self.pop(self.cur)
            if not self.through_pile:
                self.raised = self.cur

    def cursor_xy(self) -> tuple[int, int] | None:
        """Where the cursor is on the screen, if it is in a window or on the desktop."""
        if self.desk:
            return self.desk
        if self.cur is None:
            return None
        return self.box(self.cur).topleft if self.cur.icon else self.cursor_pixel(self.cur.active)

    # -------------------------------------------------------------- choosing a window
    def named(self, cmd: Command) -> Window:
        """The window a command names (its process, its file or just the file's
        last part), or the one the cursor is in."""
        if not cmd.args:
            if self.cur is None:
                raise DMError('There is no window.')
            return self.cur
        name = ' '.join(cmd.args)
        hits = [w for w in self.windows if w.answers_to(name)]
        if not hits:
            raise DMError(f'no window is called "{name}"')
        return hits[-1]

    def next_best(self, gone: Window) -> Window | None:
        """Where the cursor goes when it can't stay in ``gone``."""
        open_ = [w for w in self.stack if w is not gone and w.on_screen]
        if self.last in open_:
            return self.last
        if open_:
            return open_[-1]
        return next(
            (w for w in reversed(self.stack) if w is not gone and w.icon and not w.hidden), None
        )

    def open_window(self, win: Window) -> None:
        """Bring a window back from being an icon or invisible, on top."""
        win.icon = win.hidden = False
        self.pop(win)
        self.show(win)

    # -------------------------------------------------------------- icons
    def place_icon(self, win: Window) -> None:
        """Icons stand down the right side of the screen, next column to the left."""
        gap = self.margin
        others = [self.box(w) for w in self.windows if w is not win and w.icon and w.icon_xy]
        x = self.win.right - self.icon_w
        while x > self.win.x:
            # below the legend, so that a full-screen window's legend stays readable
            y = self.win.y + self.legend_h + 4
            while y + self.icon_h <= self.win.bottom:
                if pygame.Rect(x, y, self.icon_w, self.icon_h).collidelist(others) < 0:
                    win.icon_xy = (x, y)
                    return
                y += self.icon_h + gap
            x -= self.icon_w + gap
        win.icon_xy = (self.win.right - self.icon_w, self.win.y + self.legend_h + 4)

    def make_icon(self, win: Window) -> None:
        if win.icon and not win.hidden:
            return
        win.icon, win.hidden = True, False
        if win.icon_xy is None:
            self.place_icon(win)
        self.pop(win)
        if win is self.cur:
            self.cursor_leaves(win)
        self.dm_output = f'{win.name()} is an icon.  Shift+Ctrl+Tab goes to it.'

    def cursor_leaves(self, win: Window) -> None:
        other = self.next_best(win)
        if other is not None:
            self.show(other)
            self.last = win
        elif win.hidden:
            self.cur, self.last, self.focus = None, win, 'dm'
        # else the only thing on the screen is this icon, and the cursor is on it

    def cmd_icon(self, cmd: Command) -> None:
        """ICON [name] [-I|-W] [-C char]: a window into an icon, or an icon into a window.
        ICON -R only reads the icons' font again.  With -C an icon stays one, and only
        its picture changes."""
        problem = self.read_icons()  # its owner may have just drawn a new one
        if '-R' in cmd.options:  # that was all; EDFONT says this when it has saved them
            self.dm_output = problem or self.dm_output
            return
        cmd, ch = self.icon_chosen(cmd)
        win = self.named(cmd)
        win.icon_char = ch or win.icon_char
        if '-W' in cmd.options or (win.icon and not ch and '-I' not in cmd.options):
            self.open_window(win)
        else:
            self.make_icon(win)
        if problem:
            self.dm_output = problem

    def icon_chosen(self, cmd: Command) -> tuple[Command, str]:
        """The character after -C, and the command without it."""
        if '-C' not in cmd.options:
            return cmd, ''
        at = [w.upper() for w in cmd.words].index('-C')
        ch = cmd.words[at + 1] if at + 1 < len(cmd.words) else ''
        if len(ch) != 1:
            raise DMError("-C needs one character, such as ICON -C '!'")
        if ch not in self.icons.glyphs:
            there = ' '.join(sorted(self.icons.glyphs)) or 'none'
            raise DMError(f'there is no icon "{ch}".  There are: {there}')
        before = sum(w.upper() not in cmd.options for w in cmd.words[:at])
        return replace(cmd, args=cmd.args[:before] + cmd.args[before + 1 :]), ch

    def cmd_wi(self, cmd: Command) -> None:
        """WI [name] [-I|-W]: out of sight altogether, and back."""
        win = self.named(cmd)
        if '-W' in cmd.options or (win.hidden and '-I' not in cmd.options):
            win.hidden = False
            self.pop(win)
            self.show(win)
        elif not win.hidden:
            win.hidden = True
            if win is self.cur:
                self.cursor_leaves(win)
            self.dm_output = f'{win.name()} is invisible.  WI {win.name()} brings it back.'

    # -------------------------------------------------------------- going round and popping
    def _round(self, wanted) -> None:
        n = len(self.windows)
        i = self.windows.index(self.cur) if self.cur in self.windows else -1
        for k in range(1, n + 1):
            win = self.windows[(i + k) % n]
            if wanted(win):
                if win is not self.cur or self.focus != 'pad':
                    self.show(win)
                return

    def cmd_tn(self, cmd: Command) -> None:
        if len([w for w in self.windows if w.on_screen]) == 1 and self.cur and self.cur.on_screen:
            if isinstance(self.cur, MailWindow):  # with one window, go round its panes
                self.go_view(self.cur.next_pane())
            elif isinstance(self.cur, ShellWindow):
                self.go_view(self.cur.out if self.cur.active is self.cur.inp else self.cur.inp)
            return
        self._round(lambda w: w.on_screen)

    def cmd_tni(self, cmd: Command) -> None:
        if not any(w.icon and not w.hidden for w in self.windows):
            raise DMError('There are no icons.  ICON (Ctrl+I) makes one.')
        self._round(lambda w: w.icon and not w.hidden)
        self.dm_output = f'{self.cur.title()}   Return opens it.'

    def cmd_tlw(self, cmd: Command) -> None:
        if self.last in self.windows and not self.last.hidden:
            self.show(self.last)

    def cmd_wp(self, cmd: Command) -> None:
        """WP [name] [-T|-B]: to the top of the pile; from the top, to the bottom."""
        if self.key_held:  # once for each press, or it would go up and down
            return
        win = self.named(cmd)
        if win.hidden:
            raise DMError(f'{win.name()} is invisible.  WI {win.name()} brings it back.')
        if '-T' in cmd.options or ('-B' not in cmd.options and self.covered(win)):
            self.pop(win)
            if cmd.args:
                self.show(win)
            return
        if win is self.just_raised and not cmd.options:
            return  # Ctrl+Tab had to bring it up already: that is what was wanted
        self.through_pile = True  # the next POP is for the next window, raised or not
        at = self.cursor_xy()
        self.stack.remove(win)
        self.stack.insert(0, win)
        self.dirty = True
        if win is self.cur and not self.desk:  # the cursor stays put, so it is in what was behind
            under = self.window_at(*at)
            if under is None or under is win:  # nothing there: what now covers the rest of it
                over = [
                    w
                    for w in self.stack[1:]
                    if not w.hidden and self.box(w).colliderect(self.box(win))
                ]
                under = over[-1] if over else None
            if under is not None:
                self.show(under)

    # -------------------------------------------------------------- the bells
    def _answer_alarm(self) -> ShellWindow:
        """The window that rang first, its alarm turned off."""
        rang = [w for w in self.windows if isinstance(w, ShellWindow) and w.alarm]
        if not rang:
            raise DMError('There is no alarm.')
        win = min(rang, key=lambda w: w.alarm)
        win.alarm = 0
        self.dirty = True
        left = len(rang) - 1
        more = (
            f'  {left} more window{"s have" if left > 1 else " has"} something new.' if left else ''
        )
        self.dm_output = f'The alarm was for {win.name()}.{more}'
        return win

    def cmd_aa(self, cmd: Command) -> None:
        """AA: turn the alarm off and leave the windows as they are."""
        self._answer_alarm()

    def cmd_ap(self, cmd: Command) -> None:
        """AP: turn the alarm off and go to the window it was for."""
        win = self._answer_alarm()
        if win.on_screen:
            self.pop(win)
            self.show(win)
        else:
            self.open_window(win)

    # -------------------------------------------------------------- growing and moving
    def nearest_corner(self, rect: pygame.Rect, p: tuple[float, float]) -> tuple[int, int]:
        return (
            -1 if p[0] - rect.x < rect.right - p[0] else 1,
            -1 if p[1] - rect.y < rect.bottom - p[1] else 1,
        )

    def stretched(
        self, win: Window, rect: pygame.Rect, h: int, v: int, dx: float, dy: float
    ) -> pygame.Rect:
        """``rect`` with one side or corner moved, no smaller than a window can
        be and no further than the edge of the screen."""
        a = self.win
        mw, mh = self.smallest(win)
        left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
        if h < 0:
            left = max(a.left, min(left + dx, right - mw))
        elif h > 0:
            right = min(a.right, max(right + dx, left + mw))
        if v < 0:
            top = max(a.top, min(top + dy, bottom - mh))
        elif v > 0:
            bottom = min(a.bottom, max(bottom + dy, top + mh))
        return pygame.Rect(round(left), round(top), round(right - left), round(bottom - top))

    def _moved(self, rect: pygame.Rect, dx: float, dy: float) -> pygame.Rect:
        return rect.move(round(dx), round(dy)).clamp(self.win)

    def cmd_wg(self, cmd: Command) -> None:
        """[region] WG: the side or corner nearest the mark goes to the cursor."""
        p1, p2 = self.points(cmd)
        if p1 is None or p2 is None:
            raise DMError('WG needs a mark on the edge to move.  GROW (F4) does it with an outline')
        win = self.window_at(*p1) or self.cur
        if win is None or win.icon:
            raise DMError('There is no window there.')
        self.used_mark()
        h, v = self.nearest_corner(win.rect, p1)
        if p1[1] == p2[1]:
            v = 0
        if p1[0] == p2[0]:
            h = 0
        side = (
            win.rect.left if h < 0 else win.rect.right,
            win.rect.top if v < 0 else win.rect.bottom,
        )
        self.set_rect(win, self.stretched(win, win.rect, h, v, p2[0] - side[0], p2[1] - side[1]))
        self.desk = None

    def cmd_wm(self, cmd: Command) -> None:
        """[region] WM: the corner nearest the mark goes to the cursor."""
        p1, p2 = self.points(cmd)
        win = (self.window_at(*p1) if p1 else None) or self.cur
        if win is None or p2 is None:
            raise DMError('There is no window to move.')
        if p1 is not None:
            self.used_mark()
        box = self.box(win)
        h, v = self.nearest_corner(box, p1 or p2)
        dx = 0 if p1 and p1[0] == p2[0] else p2[0] - (box.left if h < 0 else box.right)
        dy = 0 if p1 and p1[1] == p2[1] else p2[1] - (box.top if v < 0 else box.bottom)
        self.put(win, self._moved(box, dx, dy))
        self.desk = None

    def put(self, win: Window, box: pygame.Rect) -> None:
        if win.icon:
            win.icon_xy = box.topleft
        else:
            self.set_rect(win, box)
        self.dirty = True

    def start_band(
        self, kind: str, win: Window, h: int = 1, v: int = 1, button: bool = False
    ) -> None:
        self.band = Band(kind, win, self.box(win).copy(), h, v, button=button)
        self.say_band()

    def cmd_wge(self, cmd: Command) -> None:
        if self.cur is None:
            raise DMError('There is no window to grow.')
        if self.cur.icon:
            raise DMError('An icon has only one size.  Return opens it.')
        self.start_band('grow', self.cur)

    def cmd_wme(self, cmd: Command) -> None:
        if self.cur is None:
            raise DMError('There is no window to move.')
        self.start_band('move', self.cur)

    def say_band(self) -> None:
        b = self.band
        if b.kind == 'move':
            self.dm_output = 'Move: arrows, Return to finish, Esc to cancel'
        else:
            cols, rows = self.size_in_text(b.win, b.rect)
            self.dm_output = f'Grow: {cols}x{rows}   arrows, Tab: other corner, Return, Esc'

    def band_by(self, dx: float, dy: float) -> None:
        b = self.band
        b.rect = (
            self._moved(b.rect, dx, dy)
            if b.kind == 'move'
            else self.stretched(b.win, b.rect, b.h, b.v, dx, dy)
        )
        b.press = None  # the mouse takes hold afresh
        self.say_band()

    def band_to_pointer(self) -> None:
        """The mouse has moved."""
        b, (x, y) = self.band, self.pointer
        if b.press is None:
            b.press, b.origin = (x, y), b.rect.copy()
            return
        dx, dy = x - b.press[0], y - b.press[1]
        b.rect = (
            self._moved(b.origin, dx, dy)
            if b.kind == 'move'
            else self.stretched(b.win, b.origin, b.h, b.v, dx, dy)
        )
        self.say_band()

    def finish_band(self) -> None:
        b, self.band = self.band, None
        self.put(b.win, b.rect)
        self.dm_output = ''

    def cancel_band(self) -> None:
        self.band = None
        self.dm_output = 'Nothing done.'
        self.dirty = True

    def band_command(self, cmd: Command) -> bool:
        """A command while the outline is up.  True if the outline took it;
        any other command drops the outline and then runs as usual."""
        cw, ch = self.font.w, self.font.h
        b, name = self.band, cmd.name
        far = 2 * max(self.win.size)
        steps = {
            'AL': (-cw, 0),
            'AR': (cw, 0),
            'AU': (0, -ch),
            'AD': (0, ch),
            'TL': (-far, 0),
            'TR': (far, 0),
            'TT': (0, -far),
            'TB': (0, far),
            'PT': (0, -far),
            'PB': (0, far),
        }
        if name in steps:
            self.band_by(*steps[name])
        elif name == 'PV':  # Shift+arrows: bigger steps
            self.band_by(0, 5 * ch * (1 if self._number(cmd, 1) > 0 else -1))
        elif name == 'PH':
            self.band_by(10 * cw * (1 if self._number(cmd, 1) > 0 else -1), 0)
        elif name == 'PP':  # PgUp, PgDn: to the edge of the screen
            self.band_by(0, far if self._number(cmd, 1) > 0 else -far)
        elif name in ('TH', 'THL', 'COMPLETE'):  # Tab and Shift+Tab
            if b.kind == 'grow':
                round_ = [(1, 1), (-1, 1), (-1, -1), (1, -1)]
                at = round_.index((b.h, b.v)) if (b.h, b.v) in round_ else -1
                b.h, b.v = round_[(at + (-1 if name == 'THL' else 1)) % 4]
        elif name in ('DR', 'EN') or name == {'grow': 'WGE', 'move': 'WME'}[b.kind]:
            self.finish_band()
        elif name in ('ABRT', 'SQ', 'TI'):
            self.cancel_band()
        else:
            self.cancel_band()
            self.dm_output = ''
            return False
        return True

    # -------------------------------------------------------------- default positions
    def cmd_wdf(self, cmd: Command) -> None:
        """[region] WDF n: where the n-th window goes.  WDF alone: start again
        from the first position."""
        if not cmd.args:
            for w in self.windows:
                w.slot = 0
            return
        if cmd.args[0] not in '12345' or len(cmd.args[0]) != 1:
            raise DMError('WDF takes a number from 1 to 5')
        first, second = self.points(cmd)
        if first is None or second is None:
            raise DMError('WDF needs a region: (0,0)dr;(600,400) wdf 1')
        self.used_mark()
        self.desk = None
        n = int(cmd.args[0])
        there = [w for w in self.windows if w.slot == n and self.in_slot(w)]
        self.own_slots[n] = self.region_rect(first, second)
        if self.starting:  # startup_dm places the first shell too, and at once:
            for w in there:  # the next window must find its position taken
                self.set_rect(w, self.slot_rect(n))

    # -------------------------------------------------------------- help
    def cmd_help(self, cmd: Command) -> None:
        """HELP [topic]: a page in the help window.  The shell's HELP hands
        its text over in a file (-FILE name title)."""
        from ..aegis.commands import help as pages

        if '-FILE' in cmd.options and cmd.args:
            path, title = cmd.args[0], ' '.join(cmd.args[1:])
            if not pages.is_handover(path):
                raise DMError("HELP -FILE is for the shell's HELP command")
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
            os.unlink(path)
        elif '-SEARCH' in cmd.options or '-S' in cmd.options:
            if not cmd.args:
                raise DMError('say what to look for: HELP -SEARCH rename files')
            title, text = 'SEARCH', pages.search_text(' '.join(cmd.args))
        else:
            topics = cmd.args or ['HELP']
            title = ' '.join(topics).upper()
            text, missing = pages.help_text(topics)
            if missing:
                raise DMError(f'no help for "{missing[0]}"')
        pad = Pad(
            'edit',
            text.rstrip('\n').split('\n'),
            readonly=True,
            title=pages.legend(title),
        )
        pad.help = True
        old = next(
            (
                w
                for w in self.windows
                if isinstance(w, EditWindow) and getattr(w.pad, 'help', False)
            ),
            None,
        )
        if old is None:
            self.add_window(EditWindow(pad))
        else:  # one help window, turned to the new page
            self.drop_marks(old)
            old.active.close()
            old.active = View(pad, old)
            old.panes = [old.active]
            self.fit(old)
            self.open_window(old)
        self.dm_output = 'EXIT (F11) closes help.'

    def drop_marks(self, win: Window) -> None:
        for m in [m for m in self.marks if any(m.pad is v.pad for v in win.panes)]:
            self.marks.remove(m)
        self.echo = None

    # -------------------------------------------------------------- places on the bare desktop
    def screen_mark(self, xy: tuple[int, int]) -> Mark:
        m = Mark(self.desk_pad, 0, 0, xy)
        self.desk_pad.followers.append(m)
        self.marks.append(m)
        return m

    def leave_desk(self) -> None:
        """The cursor is in a window again; marks made out on the desktop go."""
        self.desk = None
        for m in [m for m in self.marks if m.pad is self.desk_pad]:
            self.marks.remove(m)
        self.desk_pad.followers.clear()

    # -------------------------------------------------------------- the mouse on windows
    def grab(self, win: Window, x: float, y: float) -> tuple[str, int, int] | None:
        """What the left button takes hold of at the edge of a window: a side
        or corner to grow it by, or the legend to move it by."""
        r, near = win.rect, 5
        corner = 2 * self.font.h
        h = -1 if x < r.left + near else 1 if x >= r.right - near else 0
        v = -1 if y < r.top + near else 1 if y >= r.bottom - near else 0
        if h and not v:
            v = -1 if y < r.top + corner else 1 if y >= r.bottom - corner else 0
        elif v and not h:
            h = -1 if x < r.left + corner else 1 if x >= r.right - corner else 0
        if h or v:
            return 'grow', h, v
        if isinstance(win, ClockWindow):  # it has no legend: hold it anywhere
            return 'move', 0, 0
        if y < r.top + 2 + self.legend_h:
            return 'move', 0, 0
        return None
