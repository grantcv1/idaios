"""Drawing the screen: windows, icons, the outline, and the DM strip at the bottom.

:class:`Drawing` is mixed into the DisplayManager.  Nothing here changes what
is on the screen, only shows it.
"""

from __future__ import annotations

import time

import pygame
import pygame.freetype

from . import editpad, iconfont, mark, status
from .calcwin import CalcWindow
from .formatted import FormattedWindow, white_paper
from .look import BELL, CURSOR_OFF, CURSOR_ON, WHITE
from .mailwin import MailWindow
from .pictures import (
    ClockWindow,
    Figures,
    NetMap,
    draw_clock,
)
from .picturewin import PictureWindow
from .typed import TypeWindow, draw_type_icon
from .window import EditWindow, ShellWindow, View, Window


def icon_of(win: Window) -> str:
    """The window's character in the icons' font, '' for one that shows what is in it."""
    figures = getattr(win, 'figures', None)
    ch = ''
    if win.icon_char:  # ICON -C
        ch = win.icon_char
    elif isinstance(win, CalcWindow):
        ch = iconfont.CALC
    elif isinstance(win, MailWindow):
        ch = iconfont.MAIL if win.new > 0 else iconfont.LETTER
    elif isinstance(figures, Figures):
        ch = iconfont.FIGURES
    elif isinstance(figures, NetMap):
        ch = iconfont.NETWORK
    elif isinstance(win, ShellWindow) and win.chatting():
        ch = iconfont.QUESTION
    elif isinstance(win, ShellWindow) and win.tree:
        ch = iconfont.TREE
    elif isinstance(win, EditWindow) and win.is_mail():
        ch = iconfont.LETTER
    return ch


class Drawing:
    def draw(self) -> None:
        p = self.pal
        s = self.screen
        s.fill(p.desktop)
        self.cursor_was_lit = self.cursor_lit

        for i, win in enumerate(self.stack if self.state != 'locked' else ()):
            if win.hidden:
                continue
            box = self.box(win)
            if any(w.on_screen and w.rect.contains(box) for w in self.stack[i + 1 :]):
                continue  # wholly behind another window
            s.set_clip(box)
            if win.icon:
                self.draw_icon(win, box)
            elif win is self.cur:
                self.draw_window(win)
            else:  # not typed in: often just as it was
                look = self.look_of(win)
                if win.picture is None or win.picture[0] != look:
                    self.draw_window(win)
                    win.picture = (look, s.subsurface(box).copy())
                else:
                    s.blit(win.picture[1], box)
            s.set_clip(None)
        if self.state != 'locked':
            self.draw_desk()
            self.draw_band()
        self.draw_strip()
        self.draw_carried()
        if self.link_menu and self.state == 'session':
            self.link_menu.draw(self)
        self.card.draw(self)
        self.draw_pointer()
        self.dirty = False

    def look_of(self, win: Window) -> tuple:
        """Everything a window without the cursor is drawn from.  While it
        stays the same, so does the picture; a Pi has better things to do."""
        parts: list = [win.rect.size, self.font_name, win.title(), self.colors_of(win), self.flash]
        if isinstance(win, ClockWindow):
            parts.append(win.now())
        if isinstance(win, ShellWindow):
            parts += [
                id(win.figures),
                win.figures and win.figures.top,
                win.hold,
                win.autohold,
                win.hiding(),
                win.on_top() and win.on_top().look(),
                win.on_top() and win.in_pad.lines[-1],
            ]
        if isinstance(win, (MailWindow, PictureWindow, FormattedWindow, CalcWindow)):
            parts.append(win.look())
        for v in win.panes:
            top = v.first_line()
            parts += [
                top,
                v.left,
                v.rows,
                v.cols,
                v.prompt,
                v.pad.insert,
                v.pad.readonly,
                v.pad.lines[top : top + v.rows],
            ]
        return tuple(parts)

    def colors_of(self, win: Window) -> tuple[tuple, tuple]:
        """The border and legend colour of a window, and its pad's."""
        border, pad = self.pal.windows[win.color % len(self.pal.windows)]
        if isinstance(win, FormattedWindow) and not self.mono and white_paper():
            pad = WHITE
        return border, pad

    def outline(self, rect: pygame.Rect) -> None:
        """A line that shows on any background."""
        pygame.draw.rect(self.screen, (0, 0, 0), rect, 3)
        pygame.draw.rect(self.screen, (255, 255, 255), rect.inflate(-2, -2), 1)

    def draw_desk(self) -> None:
        """The cursor on the bare desktop, and the region marked out there."""
        if not self.desk:
            return
        if self.marks and self.marks[-1].pad is self.desk_pad and self.marks[-1].xy != self.desk:
            r = self.region_rect(self.marks[-1].xy, self.desk)
            pygame.draw.rect(self.screen, (255, 255, 255), r, 1)
        if self.focus == 'desk' and self.cursor_was_lit:
            pygame.draw.rect(self.screen, (255, 255, 255), (*self.desk, self.font.w, self.font.h))

    def draw_band(self) -> None:
        b = self.band
        if b is None:
            return
        self.outline(b.rect)
        if b.kind == 'grow':  # a block on the corner or side that moves
            x = {-1: b.rect.left, 0: b.rect.centerx - 5, 1: b.rect.right - 10}[b.h]
            y = {-1: b.rect.top, 0: b.rect.centery - 5, 1: b.rect.bottom - 10}[b.v]
            pygame.draw.rect(self.screen, (0, 0, 0), (x, y, 10, 10))
            pygame.draw.rect(self.screen, (255, 255, 255), (x + 1, y + 1, 8, 8))

    def draw_icon(self, win: Window, box: pygame.Rect) -> None:
        """A character of the icons' font, or the window's text with a dot to a
        character, over its label, all in the colour of the edge."""
        p, s = self.pal, self.screen
        border, pad = self.colors_of(win)
        edge = border if border not in (p.desktop, pad) else p.text
        pygame.draw.rect(s, pad, box)
        pygame.draw.rect(s, edge if pad != edge else p.legend_text, box, 1)
        label_h = self.font.h
        frame = pygame.Rect(box.x + 4, box.y + 4, box.w - 8, box.h - 6 - label_h)
        ch = icon_of(win)
        if ch in self.icons.glyphs:
            iconfont.draw(self.icons, s, frame, ch, edge)
        elif isinstance(win, ClockWindow):
            draw_clock(s, frame.inflate(2, 2), edge)
        elif isinstance(win, PictureWindow):
            self.draw_picture_icon(win, frame, edge)
        elif isinstance(win, TypeWindow) and win.kind.icon:
            draw_type_icon(s, frame, edge, win.kind.icon)
        else:
            self.draw_small_window(win, frame, edge)
        here = win is self.cur and self.focus == 'pad'
        strip = pygame.Rect(box.x + 1, box.bottom - 1 - label_h, box.w - 2, label_h)
        if here:
            pygame.draw.rect(s, p.mark, strip)
        label = win.icon_label()[: strip.w // self.font.w]
        self.font.draw(
            s,
            strip.x + (strip.w - len(label) * self.font.w) // 2,
            strip.y,
            label,
            pad if here else edge,
        )

    def draw_small_window(self, win: Window, frame: pygame.Rect, edge: tuple) -> None:
        """What most icons show: the window's text, and a shell's input line."""
        s = self.screen
        pygame.draw.rect(s, edge, frame, 1)
        shell = isinstance(win, ShellWindow)
        if shell:
            pygame.draw.line(
                s, edge, (frame.x, frame.bottom - 6), (frame.right - 1, frame.bottom - 6)
            )
            for i, ch in enumerate(
                (win.inp.prompt + ('' if win.hiding() else win.in_pad.line(0)))[: frame.w - 4]
            ):
                if ch != ' ':
                    s.fill(edge, (frame.x + 2 + i, frame.bottom - 4, 1, 2))
        page = pygame.Rect(frame.x + 2, frame.y + 2, frame.w - 4, frame.h - 4 - (5 if shell else 0))
        rows = page.h // 2
        lines = win.main.pad.lines
        first = max(0, len(lines) - rows) if shell else win.main.first_line()
        shown = lines[first : first + rows]
        for n, line in enumerate(shown):
            for i, ch in enumerate(editpad.expand(line)[: page.w]):
                if ch != ' ':
                    s.fill(edge, (page.x + i, page.y + 2 * n, 1, 1))

    def draw_window(self, win: Window) -> None:
        p, s, f = self.pal, self.screen, self.font
        cw, ch = f.w, f.h
        if isinstance(win, ClockWindow):
            hands, face = p.clock
            pygame.draw.rect(s, face, win.rect)
            if win is self.cur and self.focus == 'pad':
                pygame.draw.rect(s, hands, win.rect.inflate(-2, -2), 1)  # you are in it
            draw_clock(s, win.rect, hands, win.seconds)
            return
        border, paper = self.colors_of(win)
        legend = self.parts(win)[0]
        pygame.draw.rect(s, paper, win.rect)  # a thin line, and paper up to the legend
        pygame.draw.rect(s, border, win.rect, 1)
        # legend
        pygame.draw.rect(s, border, legend)
        ly = legend.y + (self.legend_h - ch) // 2
        # Each mode has a place of its own, counted in columns from the right.
        # A file has the number of its top line there; a transcript scrolls (S).
        if isinstance(win, ShellWindow):
            modes = (
                ('A', 14, win.autohold),
                ('I', 11, win.in_pad.insert),
                ('H', 8, win.hold),
                ('S', 5, True),
            )
        elif isinstance(win, CalcWindow):
            modes = ()
        else:
            pad = win.active.pad
            modes = (('R', 11, pad.readonly), ('I', 11, pad.insert and not pad.readonly))
            picture = isinstance(win, PictureWindow)
            line_txt = win.place() if picture else str(win.main.first_line() + 1)
            f.draw(s, legend.right - 3 - len(line_txt) * cw, ly, line_txt, p.legend_text)
        box = pygame.Rect(0, legend.y + 2, 2 * cw - 1, self.legend_h - 4)
        x = legend.right - 11 * cw
        for letter, place, on in modes:
            if on:
                box.x = legend.right - place * cw
                x = min(x, box.x)
                pygame.draw.rect(s, p.legend_text, box)
                self.bold.draw(s, box.x + (box.w - cw + 1) // 2, ly, letter, border)
        # the title gets what is left; a long path loses its front
        room = max(0, (x - cw - legend.x - 3) // cw)
        title = win.title()
        if len(title) > room:
            head = (
                title[: title.index('   ') + 3]
                if isinstance(win, ShellWindow) and '   ' in title
                else ''
            )
            keep = room - len(head) - 3
            title = head + '...' + title[len(title) - keep :] if keep > 0 else title[:room]
        f.draw(s, legend.x + 3, ly, title, p.legend_text)
        area = pygame.Rect(legend.x, legend.bottom, legend.w, win.rect.bottom - 2 - legend.bottom)
        ink = border if border != paper else p.text
        if isinstance(win, PictureWindow):
            self.draw_picture(win, ink, paper)
            return
        if isinstance(win, CalcWindow):
            win.draw(self, area, ink, paper)
            return
        if isinstance(win, ShellWindow) and win.figures:
            win.figures.draw(self, win, area)  # over the input line too, as on the Apollo
            return
        if isinstance(win, MailWindow) and not win.bare:
            win.draw(self, self.parts(win)[1], ink, paper)
        if isinstance(win, ShellWindow) and win.on_top():
            win.on_top().draw(self, win, self.parts(win)[1], ink, paper)
        for view, rect in self.pane_rects(win):
            if view.pad.kind == 'input':
                pygame.draw.line(s, border, (rect.x, rect.y - 1), (rect.right - 1, rect.y - 1))
            self.draw_view(view, rect)

    def draw_view(self, v: View, rect: pygame.Rect) -> None:
        """The lines of a pad, the marked range in reverse, and the cursor."""
        p, s, f = self.pal, self.screen, self.font
        cw, ch = f.w, f.h
        paper = self.colors_of(v.win)[1]
        x0, y = rect.x + self.pad_x, rect.y + self.pane_pad(v)
        hidden = isinstance(v.win, ShellWindow) and v is v.win.inp and v.win.hiding()
        top = v.first_line()
        here = self.focus == 'pad' and self.cur is not None and self.cur.active is v

        def reverse(text: str, a: int, b: int, color: tuple = p.mark) -> None:
            a, b = max(a, v.left), min(b, v.left + v.cols)
            if b > a:
                pygame.draw.rect(s, color, (x0 + (a - v.left) * cw, y, (b - a) * cw, ch))
                f.draw(s, x0 + (a - v.left) * cw, y, text[a:b], paper)

        formatted = v.win if isinstance(v.win, FormattedWindow) else None
        if formatted:
            shown = range(top, min(v.pad.count, top + v.rows))
            for n, i in enumerate(shown):
                formatted.draw_shades(self, i, x0, y + n * ch)
            formatted.draw_pictures(self, s)
        for i in range(top, min(v.pad.count, top + v.rows)):
            raw = v.pad.line(i)
            indent = v.indent(i)
            text = (v.prompt if indent else '') + ('' if hidden else editpad.expand(raw))
            if formatted:
                formatted.draw_row(self, i, x0, y)
            else:
                f.draw(s, x0, y, text[v.left : v.left + v.cols], p.text)
            span = self.marked(v, i) if here else None
            if span:
                a, b = span
                end = editpad.visual_col(raw, min(b, len(raw))) + (
                    b > len(raw) and not self.echo_rect
                )
                if self.echo_rect:
                    end = editpad.visual_col(raw, b)
                reverse(text, indent + editpad.visual_col(raw, a), indent + end)
            if self.flash and self.flash[:2] == (v.pad, i):
                at = indent + editpad.visual_col(raw, self.flash[2])
                reverse(text, at, at + 1)
            if here and i == v.line and self.cursor_was_lit:
                cx = indent if hidden else v.cursor_x()
                if self.echo and self.echo.pad is v.pad:
                    # hollow, because this character is not in the marked range
                    pygame.draw.rect(s, paper, (x0 + (cx - v.left) * cw, y, cw, ch))
                    f.draw(s, x0 + (cx - v.left) * cw, y, text[cx : cx + 1], p.text)
                    pygame.draw.rect(s, p.cursor, (x0 + (cx - v.left) * cw, y, cw, ch), 1)
                elif v.pad.insert or v.pad.readonly:
                    reverse(text, cx, cx + 1, p.cursor)
                else:
                    pygame.draw.rect(s, p.cursor, (x0 + (cx - v.left) * cw, y + ch - 2, cw, 2))
            y += ch

    def marked(self, v: View, i: int) -> tuple[int, int] | None:
        """The columns of line ``i`` in the marked range.  One more than the
        line has means its newline is in the range too."""
        m = self.echo
        if m is None or m.pad is not v.pad:
            return None
        (l1, c1), (l2, c2) = sorted([(m.line, m.col), (v.line, v.col)])
        if not l1 <= i <= l2:
            return None
        if self.echo_rect:
            return min(m.col, v.col), max(m.col, v.col)
        n = len(v.pad.line(i))
        a = min(c1, n) if i == l1 else 0
        b = min(c2, n) if i == l2 else n + 1
        return (a, b) if b > a else None

    def draw_strip(self) -> None:
        p, s, f = self.pal, self.screen, self.font
        cw, ch = f.w, f.h
        cmd_rect, alarm_rect, out_rect = self.strip_cells()
        for r, bg, border in (
            (cmd_rect, p.cmd_pad, p.cmd_border),
            (alarm_rect, p.pad, p.msg_border),
            (out_rect, p.pad, p.out_border),
        ):
            if r.w > 0:
                pygame.draw.rect(s, bg, r)
                pygame.draw.rect(s, border, r, 1)
        ty = self.cmd_rect.y + (self.strip_h - ch) // 2
        if any(isinstance(w, ShellWindow) and w.alarm for w in self.windows) and alarm_rect.w >= 20:
            for k in (-9, 2):  # a pair of bells
                for row, bits in enumerate(BELL):
                    for col, bit in enumerate(bits):
                        if bit == '#':
                            s.fill(
                                p.text,
                                (
                                    alarm_rect.centerx + k + col,
                                    alarm_rect.centery - len(BELL) // 2 + row,
                                    1,
                                    1,
                                ),
                            )
            # as in a picture of SR10; what they said, nobody remembers
            if alarm_rect.w >= 2 * cw + 34:
                f.draw(s, alarm_rect.centerx - 15 - cw, ty, '#', p.text)
                f.draw(s, alarm_rect.centerx + 14, ty, '#', p.text)
        # Command cell
        r = cmd_rect
        self.draw_button()
        x = self.prompt_x
        f.draw(s, x, ty, self.dm_prompt, p.text)
        x += len(self.dm_prompt) * cw
        room = self.dm_room()
        shown = '' if self.mask_dm else self.dm_input
        start = self.dm_view.left if not self.mask_dm else 0
        f.draw(s, x, ty, shown[start : start + room], p.text)
        if self.focus == 'dm' and self.cursor_was_lit:
            cx = x + ((self.dm_cursor - start) if not self.mask_dm else 0) * cw
            pygame.draw.rect(s, p.cursor, (cx, ty, cw, ch))
            under = shown[self.dm_cursor : self.dm_cursor + 1] if not self.mask_dm else ''
            if under.strip():
                f.draw(s, cx, ty, under, p.cmd_pad)
        ib = pygame.Rect(r.right - 2 - (2 * cw + 4), r.y + 2, 2 * cw + 4, self.strip_h - 4)
        pygame.draw.rect(s, p.cmd_border, ib, 2)
        f.draw(s, ib.x + (ib.w - cw + 1) // 2, ty, 'I', p.text)
        if not self.dm_output and self.status.on and self.state == 'session':
            room = out_rect.inflate(-4 * self.pad_x, 0)
            taken = (len(mark.NAME) + 1) * cw * self.signed
            room.x, room.w = room.x + taken, room.w - taken
            status.draw(s, room, f, p.text, self.status)
        text, x = self.dm_output, out_rect.x + self.pad_x
        if self.signed:
            text = f'{mark.NAME}  {text}'
        f.draw(s, x, ty, text[: max(0, (out_rect.right - self.pad_x - x) // cw)], p.text)

    def button(self) -> pygame.Rect:
        """The symbol's own part of the DM's input window, to the left of the prompt."""
        r = self.cmd_rect
        return pygame.Rect(r.x, r.y, mark.width(self.strip_h) + 2 * self.pad_x + 4, r.h)

    def draw_button(self) -> None:
        """A box like the one around the I at the other end.  It is filled while its menu
        is there."""
        p, r = self.pal, self.button()
        line = p.cmd_border if p.cmd_border != p.cmd_pad else p.text
        if self.link_menu:
            pygame.draw.rect(self.screen, line, r)
            pygame.draw.rect(self.screen, p.cmd_pad, r.inflate(-6, -6))
        else:
            pygame.draw.line(self.screen, line, (r.right - 1, r.y), (r.right - 1, r.bottom - 1))
        h = mark.height(self.strip_h)
        at = r.x + (r.w - mark.width(self.strip_h)) // 2, r.y + (r.h - h) // 2
        mark.draw(self.screen, at, self.strip_h, p)

    @property
    def prompt_x(self) -> int:
        """Where the DM's prompt begins."""
        return self.button().right + self.pad_x

    def strip_cells(self) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """The DM's input, alarm and output windows.  A long question or a
        long message borrows room from the others."""
        cw = self.font.w
        cmd, alarm, out = self.cmd_rect.copy(), self.alarm_rect.copy(), self.out_rect.copy()
        right = out.right
        if self.asking:
            cmd.w = min(
                right, max(cmd.w, (len(self.dm_prompt) + 9) * cw + self.prompt_x + self.pad_x)
            )
        else:
            need = len(self.dm_output) * cw + 2 * self.pad_x
            typed = self.button().w + (len(self.dm_prompt) + len(self.dm_input) + 6) * cw
            if need > out.w:  # but never over what is being typed
                cmd.w = min(cmd.w, max(right - need - alarm.w, typed, 20 * cw))
        alarm.x = cmd.right
        alarm.w = max(0, min(alarm.w, right - alarm.x))
        out.x = alarm.right
        out.w = max(0, right - out.x)
        return cmd, alarm, out

    def message_room(self) -> int:
        """Characters of a message that fit, with the room it may borrow."""
        cw = self.font.w
        room = self.strip_cells()[2].w
        if not self.asking:
            letters = max(len(self.dm_prompt) + len(self.dm_input) + 6, 20)
            typed = letters * cw + self.button().w
            room = max(self.out_rect.w, self.out_rect.right - self.alarm_rect.w - typed)
        return max(1, (room - 2 * self.pad_x) // cw)

    def dm_room(self) -> int:
        """Characters of the DM line that fit after its prompt."""
        room = self.strip_cells()[0].w - self.prompt_x - self.pad_x
        return max(1, room // self.font.w - 4 - len(self.dm_prompt))

    @property
    def cursor_lit(self) -> bool:
        return (time.monotonic() - self.flash_from) % (CURSOR_ON + CURSOR_OFF) < CURSOR_ON

    def until_flash(self) -> float:
        """Seconds until the cursor next comes or goes."""
        at = (time.monotonic() - self.flash_from) % (CURSOR_ON + CURSOR_OFF)
        return (CURSOR_ON if at < CURSOR_ON else CURSOR_ON + CURSOR_OFF) - at
