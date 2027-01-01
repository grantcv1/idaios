"""The mouse: what a button does where, dragging, and the pointer.

:class:`Mouse` is mixed into the DisplayManager.
"""

from __future__ import annotations

import pygame
import pygame.freetype

from .calcwin import CalcWindow
from .document import PDF
from .look import ARROW
from .mailwin import MailWindow
from .picturewin import PictureWindow
from .window import ShellWindow, View, Window


class Mouse:
    def on_motion(self, ev: pygame.event.Event) -> None:
        self.move_pointer(ev)
        if self.band:
            self.band_to_pointer()
        elif self.tree_press:
            if ev.buttons[0]:
                self.tree_motion()
            else:
                self.tree_let_go()  # let go of where we could not see it
        elif self.glyph_press:
            if ev.buttons[0]:
                self.glyph_motion()
            else:
                self.glyph_let_go()
        elif self.icon_press and self.cur is not None:
            (x, y), (px, py) = self.pointer, self.icon_press
            if abs(x - px) + abs(y - py) > 4:  # dragged, not clicked: move it
                self.start_band('move', self.cur, button=True)
                self.band.press, self.band.origin = self.icon_press, self.band.rect.copy()
                self.icon_press = None
                self.band_to_pointer()
        elif self.panning:
            if ev.buttons[0]:
                self.pan()
            else:
                self.panning = None  # let go of where we could not see it
        elif self.marking:
            if ev.buttons[0]:
                self.mark_page()
            else:
                self.marking = None
        elif self.focus == 'desk' and ev.buttons[0] and self.pointer[1] < self.cmd_rect.y:
            self.desk = (int(self.pointer[0]), int(self.pointer[1]))
        elif self.drag and not ev.buttons[0]:
            self.drag = None  # let go of where we could not see it
        elif self.drag:
            self.drag_to()
        else:
            self.glyph_hover()
            self.expect_marking()

    def on_release(self) -> None:
        """The left button came up."""
        if self.tree_press:
            self.tree_release()
            return
        if self.glyph_press:
            self.glyph_release()
            return
        pressed = self.drag
        self.drag = self.panning = self.marking = None
        self.calc_up()
        if pressed and not self.echo:
            self.click_link(pressed[0])
        if self.band and self.band.button:
            b = self.band
            before = self.box(b.win).copy()
            self.finish_band()
            if b.kind == 'move' and not b.win.icon and b.rect == before:
                self.pop(b.win)  # clicked on the legend, not dragged
                self.raised = b.win
        if self.icon_press:
            self.icon_press = None
            if self.cur is not None and self.cur.icon:
                self.open_window(self.cur)

    def expect_marking(self) -> None:
        """Read the words of a PDF once the pointer is on it, so that they are there
        when the button goes down.  With a long file that takes a moment."""
        win = self.window_at(*self.pointer) if self.pointer else None
        if isinstance(win, PictureWindow) and isinstance(win.doc, PDF) and win.doc.pages:
            win.doc.read_text()

    def move_pointer(self, ev: pygame.event.Event) -> None:
        W, H = self.screen.get_size()
        if not self.own_pointer:
            self.pointer = [ev.pos[0] / self.scale, ev.pos[1] / self.scale]
            return
        if self.pointer is None:
            self.pointer = [W / 2, H / 2]
        # The mouse's own movement, not SDL's position: that is in the
        # display's coordinates, which are sideways on the uConsole panel.
        dx, dy = ev.rel
        self.pointer[0] = min(max(0.0, self.pointer[0] + dx / self.scale), W - 1)
        self.pointer[1] = min(max(0.0, self.pointer[1] + dy / self.scale), H - 1)
        self.pointer_shown = True

    def wheel(self, n: int) -> None:
        """Scroll the window under the pointer, wherever the cursor is."""
        win = self.window_at(*self.pointer) if self.pointer else None
        win = win or self.cur
        if win is not None and win.on_screen:
            if (
                isinstance(win, MailWindow)
                and self.pointer
                and win.wheel(self.parts(win)[1], self.pointer[1], n)
            ):
                return
            if isinstance(win, PictureWindow):
                win.scroll(0, n * self.font.h * self.scale)
                if self.marking:
                    self.mark_page()
                return
            if self.pointer and self.tree_under(*self.pointer):
                win.tree.scroll(n)
                return
            self._scroll(n, win.main)

    def click(self, ev: pygame.event.Event) -> None:
        """M1 puts the cursor there, follows a link, and marks text when dragged;
        on the edge of a window it grows it, on the legend it moves it, on an icon it
        opens it.  M2 and M3 put the cursor there and run their key definitions."""
        if self.own_pointer:
            if self.pointer is None:
                return
        else:
            self.pointer = [ev.pos[0] / self.scale, ev.pos[1] / self.scale]
        x, y = self.pointer
        if self.state != 'session':
            return
        self.flash = None
        if self.band:
            if ev.button == 1:
                self.finish_band()
            else:
                self.cancel_band()
            return
        if y >= self.cmd_rect.y:
            self.click_strip(ev.button, x, y)
            return
        win = self.window_at(x, y)
        if win is None:  # the bare desktop: M1 can mark out a new window
            if ev.button == 1:
                self.focus, self.desk = 'desk', (int(x), int(y))
                self.drag = None
                self.cmd_cms(None)
                self.screen_mark(self.desk)
            return
        if win.icon:
            self.show(win)
            if ev.button == 1:
                self.icon_press = (x, y)
            else:
                self.run_button(ev.button)
            return
        if ev.button == 1:
            self.forget_drag()
        hold = self.grab(win, x, y) if ev.button == 1 else None
        if hold:
            self.show(win)
            self.start_band(hold[0], win, *hold[1:], button=True)
            self.dm_output = ''
            self.band_to_pointer()
            return
        if isinstance(win, MailWindow) and ev.button == 1 and win.click(self.parts(win)[1], x, y):
            self.drag = None
            self.go_view(win.inp)
            return
        if self.tree_click(ev.button, x, y) or self.glyph_click(ev.button, x, y):
            return
        if isinstance(win, CalcWindow) and ev.button == 1:
            self.calc_click(win)
            return
        if isinstance(win, PictureWindow) and ev.button == 1:
            self.show(win)
            self.drag = None
            self.hold_page(win)
            return
        view, line, col = self.view_at(x, y)
        before = win.active
        self.go_view(view)
        view.go(line, min(col, len(view.pad.line(line))) if view.pad.kind == 'input' else col)
        if ev.button == 1:
            self.drag, self.drag_from = (view, view.line, view.col), (x, y)
            return
        self.run_button(ev.button)
        if (
            view is not before
            and view.pad.kind in ('transcript', 'message')
            and win in self.windows
        ):
            win.active = before  # come back to the input line, not the listing

    def click_strip(self, button: int, x: float, y: float) -> None:
        if self.button().collidepoint(x, y) and not self.asking:
            self.execute('links -menu')
            if self.link_menu:
                self.link_menu.pressed = button == 1  # it may be let go on a name
            return
        self.focus = 'dm'
        view, line, col = self.view_at(x, y)
        view.go(line, min(col, len(self.dm_input)))

    def run_button(self, button: int) -> None:
        defn = self.keys.get(f'M{button}')
        if defn:
            self.execute(defn, prompts=True)

    def drag_to(self) -> None:
        view, line, col = self.drag
        if view.win is not self.cur or self.focus != 'pad' or self.cur.active is not view:
            self.drag = None
            return
        hit = self.view_at(*self.pointer)
        if hit is None or hit[0] is not view:
            return
        to_line, to_col = hit[1:]
        if view.pad.kind == 'input':  # as for a click: nothing past the end of the line
            to_col = min(to_col, len(view.pad.line(to_line)))
        if (to_line, to_col) == (view.line, view.col):
            return
        marked = self.drag_mark is not None and self.echo is self.drag_mark
        if (
            not marked
            and max(abs(a - b) for a, b in zip(self.pointer, self.drag_from)) < self.font.w
        ):
            return  # a hand is never quite still in a click
        if not (
            self.echo
            and self.echo.pad is view.pad
            and (self.echo.line, self.echo.col) == (line, col)
        ):
            self.cmd_cms(None)
            view.go(line, col)
            self.echo = self.drag_mark = self.push_mark(view)
            self.echo_rect = False
        view.go(to_line, to_col)

    def forget_drag(self) -> None:
        """Drop what was marked by dragging.  A mark made with MARK stays."""
        m, self.drag_mark = self.drag_mark, None
        if m is not None and m in self.marks:
            self.marks.remove(m)
            m.pad.followers.remove(m)
            if self.echo is m:
                self.echo = None

    def view_at(self, x: float, y: float) -> tuple[View, int, int] | None:
        """The pad, line and column under a point on the screen."""
        cw, ch = self.font.w, self.font.h
        if y >= self.cmd_rect.y:
            v = self.dm_view
            return (
                v,
                0,
                max(0, int((x - self.prompt_x) // cw) - len(self.dm_prompt) + v.left),
            )
        win = self.window_at(x, y)
        if win is None or win.icon:
            return None
        for v, r in self.pane_rects(win):
            if y < r.bottom or v is win.panes[-1]:
                row = int((y - r.y - self.pane_pad(v)) // ch)
                return v, *v.at(min(max(0, row), v.rows - 1), int((x - r.x - self.pad_x) // cw))
        return None

    def cursor_pixel(self, v: View) -> tuple[int, int]:
        if v is self.dm_view or self.cur is None:
            x = self.prompt_x + (len(self.dm_prompt) + v.col - v.left) * self.font.w
            return x, self.cmd_rect.y + (self.strip_h - self.font.h) // 2
        r = next(r for p, r in self.pane_rects(v.win) if p is v)
        return (
            r.x + self.pad_x + (v.cursor_x() - v.left) * self.font.w,
            r.y + self.pane_pad(v) + (v.line - v.first_line()) * self.font.h,
        )

    def pane_rects(self, win: Window) -> list[tuple[View, pygame.Rect]]:
        """Where each pane's text goes, top to bottom."""
        _, tr, ir = self.parts(win)
        if not isinstance(win, ShellWindow):
            return [(win.active, tr)]
        if isinstance(win, MailWindow):
            return win.places(tr, ir)
        grown = (win.inp.rows - 1) * self.font.h
        if win.on_top():
            tr = win.top_places(tr, self.font.h)[0]
            tr.h += grown
        return [
            (win.out, pygame.Rect(tr.x, tr.y, tr.w, tr.h - grown)),
            (win.inp, pygame.Rect(ir.x, ir.y - grown, ir.w, ir.h + grown)),
        ]

    def pane_pad(self, v: View) -> int:
        """Space above the first line of a pane."""
        return (self.input_h - self.font.h) // 2 if v.pad.kind == 'input' else 4

    def draws_pointer(self) -> bool:
        """Whether IdaiOS draws the pointer.  In a window the system's own shows,
        and so it does over the whole screen in Windows, which never hides it."""
        if self.rotation:
            return True
        return self.fullscreen_hint or not self.screen_name.startswith('window')

    def shape_pointer(self) -> None:
        """Give the pointer that Windows shows the shape of ours."""
        if self.own_pointer or not self.screen_name.startswith('windows '):
            return
        arrow = pygame.Surface((len(ARROW[0]), len(ARROW)), pygame.SRCALPHA)
        for y, row in enumerate(ARROW):
            for x, dot in enumerate(row):
                if dot != '.':
                    arrow.set_at((x, y), (0, 0, 0, 255) if dot == '#' else (255, 255, 255, 255))
        w, h = arrow.get_size()
        arrow = pygame.transform.scale(arrow, (w * self.scale, h * self.scale))
        try:
            pygame.mouse.set_cursor(pygame.cursors.Cursor((w * self.scale - 1, 0), arrow))
        except pygame.error:
            pass  # then it is the Windows arrow

    def draw_pointer(self) -> None:
        # On the desktop it is the only cursor there is, so a key doesn't hide it
        shown = self.pointer_shown or self.focus == 'desk'
        if not (self.own_pointer and shown and self.pointer):
            return
        x, y = int(self.pointer[0]), int(self.pointer[1])
        x -= len(ARROW[0]) - 1  # it leans to the right: the tip is its top right dot
        for dy, row in enumerate(ARROW):
            for dx, dot in enumerate(row):
                if dot != '.':
                    self.screen.set_at(
                        (x + dx, y + dy), (0, 0, 0) if dot == '#' else (255, 255, 255)
                    )
