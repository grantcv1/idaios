"""The Display Manager's screen: drawing, the keyboard and the mouse.

Windows (shell pads, and pads on files) and icons lie over the black desktop,
with the DM strip along the bottom: the ``Command:`` input, the DM output area
and the message area.  Every key runs the DM commands it is defined as (see
``keys.py`` and ``/SYS/DM/STD_KEYS``); the commands themselves are in
``commands.py`` and, for windows, in ``wm.py``.
"""

from __future__ import annotations

import os
import queue
import select
import subprocess
import sys
import termios
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

import pygame
import pygame.freetype

from .. import DN_HOME, __version__, borrow
from ..aegis.node import local_node
from ..mail.watch import Watch
from . import dark, editpad, keys, login, settings, status, tryout
from .commands import AEGIS, DESKTOP_SWITCH, IN_A_WINDOW, MENU, Ask, Commands, DMError
from .editpad import Mark, Pad, PadError
from .keycard import CTRL, SHIFT, KeyCard
from .mailwin import MailWindow, draw_mail_icon
from .pictures import (
    ClockWindow,
    Figures,
    NetMap,
    draw_ask_icon,
    draw_clock,
    draw_figures_icon,
    draw_map_icon,
)
from .session import ShellSession
from .window import EditWindow, ShellWindow, View, Window
from .wm import Band, WindowManager

FONT_DIR = DN_HOME / 'fonts'

_WAKE = pygame.USEREVENT + 1
MODIFIERS = (*CTRL, *SHIFT, pygame.K_LALT, pygame.K_RALT)

SAID_FOR = 10.0  # seconds a message stays before the indicators come back
READ_FOR = 4.0  # and before news of mail may take its place

#: The DM's alarm: a program wrote to a window that is partly out of sight.
BELL = (
    '...#...',
    '..###..',
    '.#####.',
    '.#####.',
    '.#####.',
    '.#####.',
    '#######',
    '.......',
    '...#...',
)


@dataclass
class Palette:
    desktop: tuple
    windows: tuple  # (border and legend, pad) for each new window in turn
    pad: tuple
    text: tuple
    legend_text: tuple
    cmd_pad: tuple
    cmd_border: tuple
    out_border: tuple
    msg_border: tuple
    cursor: tuple
    mark: tuple  # marked text, and the label of the icon the cursor is on


COLOR = Palette(
    desktop=(0, 0, 0),
    windows=(
        ((0x2A, 0x7A, 0x7A), (0xDB, 0xE8, 0xC9)),
        ((0x9A, 0x54, 0x12), (0xF2, 0xEA, 0xD0)),
        ((0x5F, 0x45, 0x96), (0xE6, 0xE1, 0xEE)),
        ((0x2D, 0x5D, 0x9A), (0xFB, 0xFB, 0xE6)),
        ((0x3D, 0x7A, 0x3D), (0xE9, 0xF6, 0xC8)),
        ((0x9A, 0x2D, 0x2D), (0xF4, 0xE2, 0xD6)),
    ),
    pad=(0xDB, 0xE8, 0xC9),
    text=(0x1B, 0x1B, 0x1B),
    legend_text=(255, 255, 255),
    cmd_pad=(0xF2, 0xEA, 0xD0),
    cmd_border=(0x9A, 0x54, 0x12),
    out_border=(0x2A, 0x7A, 0x7A),
    msg_border=(0x5F, 0x45, 0x96),
    cursor=(0x22, 0x2A, 0xB0),
    mark=(0x1B, 0x1B, 0x1B),
)
MONO = Palette(
    desktop=(0, 0, 0),
    windows=(((0, 0, 0), (255, 255, 255)),),
    pad=(255, 255, 255),
    text=(0, 0, 0),
    legend_text=(255, 255, 255),
    cmd_pad=(255, 255, 255),
    cmd_border=(255, 255, 255),
    out_border=(255, 255, 255),
    msg_border=(255, 255, 255),
    cursor=(0, 0, 0),
    mark=(0, 0, 0),
)

# The cursor's flash, in seconds, as measured on a film of an HP Apollo 425t
# running SR10.4: shown for one second, gone for half of one.
CURSOR_ON, CURSOR_OFF = 1.0, 0.5


#: The window around the DM has another size.  Which of these comes depends on pygame.
RESIZED = (
    pygame.VIDEORESIZE,
    getattr(pygame, 'WINDOWRESIZED', -1),
    getattr(pygame, 'WINDOWSIZECHANGED', -1),
)


class BitmapFont:
    """An X11 bitmap font (PCF) drawn pixel for pixel through FreeType."""

    def __init__(self, path: str) -> None:
        self.ft = pygame.freetype.Font(path, 0)
        sizes = self.ft.get_sizes()
        if sizes:
            _, height, width, _, _ = sizes[0]
            self.ft.size = (sizes[0][3], sizes[0][4]) if sizes[0][3] else height
            self.w, self.h = width, height
        else:  # pragma: no cover - scalable fallback
            self.ft.size = 13
            self.w, self.h = 7, 13
        self.ft.antialiased = False
        self.ft.pad = True
        self.ft.origin = False

    def draw(
        self,
        surf: pygame.Surface,
        x: int,
        y: int,
        text: str,
        color,
        bold: BitmapFont | None = None,
    ) -> None:
        if text:
            (bold or self).ft.render_to(surf, (x, y), text, color)


#: The mouse pointer, dot by dot.  A polygon this small comes out bent and
#: pinched, which shows as soon as SCALE makes the dots bigger.
ARROW = (
    '..........#',
    '.........##',
    '........#o#',
    '.......#oo#',
    '......#ooo#',
    '.....#oooo#',
    '....#ooooo#',
    '...#oooooo#',
    '..#ooooooo#',
    '.#oooooooo#',
    '#####ooooo#',
    '....#oo#oo#',
    '...#oo#.#o#',
    '...#oo#..##',
    '..#oo#....#',
    '..#oo#.....',
    '...##......',
)


class DisplayManager(WindowManager, Commands):
    def __init__(
        self,
        screen: pygame.Surface,
        font_name: str = 'auto',
        mono: bool = False,
        require_login: bool = True,
        startup: list[str] | None = None,
        rotation: int = 0,
        scale: int | str = 1,
        fullscreen: bool = False,
        screen_name: str = 'window',
        dense: bool = False,
    ) -> None:
        # rotation: degrees clockwise to turn the picture on the way to the
        # display, for panels that are portrait underneath (the uConsole's
        # 720x1280 panel).  scale: draw at 1/scale size and blow the picture
        # up by whole pixels, so the bitmap font stays crisp but readable on
        # a small dense screen.  With either, IdaiOS draws on a surface of its
        # own and present() puts it on the real one.
        self.rotation = rotation % 360
        self.pal = MONO if mono else COLOR
        self.font_setting = font_name
        self.fullscreen_hint = fullscreen  # a small full screen is a dense panel
        self.dense = dense  # so is a monitor with very small pixels
        self.screen_name = screen_name  # remembered settings are kept per screen
        # On the console IdaiOS draws its own pointer, in its own (turned,
        # scaled) picture, so it moves the way you see it on any screen.
        # It appears when the mouse moves and hides again when you type.
        self.own_pointer = self.draws_pointer()
        self.pointer: list[float] | None = None
        self.pointer_shown = False
        self.scale = 1
        self._fonts: dict[str, BitmapFont] = {}
        self.out_size = screen.get_size()
        self.set_scale(scale, layout=False)
        self.node = local_node()
        self.events: queue.Queue[tuple[ShellWindow, str | int]] = queue.Queue()
        self.wake_posted = False

        self.windows: list[Window] = []  # in the order they were made
        self.stack: list[Window] = []  # from the bottom of the pile to the top
        self.band: Band | None = None  # the outline, while growing or moving
        self.icon_press: tuple[float, float] | None = None  # the left button went down on an icon
        self.own_slots: dict[int, pygame.Rect] = {}  # default positions set with WDF
        self.starting = False  # while startup_dm runs
        self.colors = 0  # windows given a colour so far
        self.cur: Window | None = None  # the window (or icon) the cursor is in
        self.last: Window | None = None  # the one before it (TLW)
        self.source: Window | None = None  # the shell an XDMC command came from
        # the key that is down, and since when
        self.key_down: tuple[int | None, float] = (None, 0.0)
        self.card = KeyCard()  # what F1 to F12 do, while Ctrl or Shift is held
        # came up by itself, to show the cursor, at the last key or click
        self.raised: Window | None = None
        self.just_raised: Window | None = None  # the same, while the next one is dealt with
        self.through_pile = False  # a POP has just sent a window to the bottom
        self.going_aside = False  # ASIDE was given, on a Windows PC
        self.key_held = False  # this key press is the keyboard repeating it
        self.shells = 0
        self.keys = keys.KeyTable()
        self.swallow_text = False  # the last key was a DM key: one on the keypad, or with Ctrl

        self.focus = 'pad'  # 'pad' (the window), 'dm' (the DM line) or 'desk'
        self.desk: tuple[int, int] | None = None  # the cursor's place on the bare desktop
        self.desk_pad = Pad('input')  # what marks out there belong to
        self.dm_view = View(Pad('input'))
        self.dm_prompt = 'Command: '
        self.status = status.Status()  # the indicators at the lower right
        self.mail = Watch()  # mail as it arrives
        self.dm_output = f'IdaiOS {__version__}   {self.node.path}'
        self.asking: tuple[Ask, Callable[[], object]] | None = None
        self.waiting_commands: list[tuple[Window, str]] = []
        self.mask_dm = False

        self.marks: list[Mark] = []
        self.old_mark: Mark | None = None  # for RM
        self.echo: Mark | None = None  # highlight from here to the cursor
        self.echo_rect = False
        self.flash: tuple[Pad, int, int] | None = None  # a character to point out (BL)
        self.drag: tuple[View, int, int] | None = None
        self.drag_from = (0.0, 0.0)  # where the button went down
        self.drag_mark: Mark | None = None  # made by dragging: typing or a click drops it
        self.buffers: dict[str, str] = {}
        self.group = 0  # one number for each step UNDO takes back
        self.last_search: str | None = None
        self.last_sub: tuple[str, str] | None = None
        self.search_case = False
        self.tabs = [0]
        self.tab_repeat = 5
        self.script_depth = 0

        self.state = 'login' if require_login else 'session'
        self.login_user = ''
        self.shown = None  # main.Shown: the display and how we use it
        self.reopen: Callable[[], object] | None = None  # takes the display again; None in a window
        self.fits: Callable[[], bool] = lambda: True  # is there memory to take it again?
        self.lending = False  # a program has asked for the display
        self.away = False  # it has it: there is nothing to draw on
        self.timeout = dark.ScreenTimeout(self)
        self.exit_action: str | None = None  # None, 'shut', 'desktop' or 'poweroff'
        self.quit_asked = False
        self.startup = list(startup or [])
        # the cursor's flash starts here, with the cursor showing
        self.flash_from = time.monotonic()
        self.cursor_was_lit = True  # when last drawn
        self.dirty = True
        self.layout()
        if self.state == 'login':
            self.begin_login()
        else:
            self.begin_session()

    # ------------------------------------------------------------------ messages
    @property
    def dm_output(self) -> str:
        """What the DM's output window says."""
        return self._dm_output

    @dm_output.setter
    def dm_output(self, text: str) -> None:
        self._dm_output = text
        self.said_at = time.monotonic()

    def let_messages_go(self) -> None:
        """A message gives way to the indicators after a while, unless it says
        what to do in the middle of something."""
        if self.away or self.band or self.asking or self.state != 'session':
            self.said_at = time.monotonic()
        elif self.status.on and self.dm_output and time.monotonic() - self.said_at > SAID_FOR:
            self.dm_output = ''
            self.dirty = True

    def tell_news(self) -> None:
        """Say what the mail has to say, but not in the middle of something, and
        not before the last message could be read."""
        if (
            self.mail.news.empty()
            or self.away
            or self.band
            or self.asking
            or self.state != 'session'
            or (
                self.dm_output not in ('', 'Sending ...')
                and time.monotonic() - self.said_at < READ_FOR
            )
        ):
            return
        self.dm_output = self.mail.news.get_nowait()
        self.dirty = True

    # ------------------------------------------------------------------ size
    def landscape_size(self) -> tuple[int, int]:
        w, h = self.out_size
        return (h, w) if self.rotation in (90, 270) else (w, h)

    def max_scale(self) -> int:
        """The largest scale that still leaves a usable screen."""
        W, H = self.landscape_size()
        return max((n for n in (2, 3, 4) if W // n >= 320 and H // n >= 200), default=1)

    def set_scale(
        self, scale: int | str, font_name: str | None = None, layout: bool = True
    ) -> None:
        """Choose the drawing scale (1, 2, 3 or 'auto') and font, and lay out again."""
        if font_name is not None:
            self.font_setting = font_name
        W, H = self.landscape_size()
        if scale == 'auto':
            # A small high-density panel (the uConsole's 5" 1280x720) gets
            # doubled pixels; ordinary monitors are drawn 1:1.
            scale = 2 if self.dense or (H <= 800 and self.fullscreen_hint) else 1
        self.scale = max(1, min(self.max_scale(), int(scale)))
        lw, lh = W // self.scale, H // self.scale
        if self.rotation or self.scale > 1:
            self.screen = pygame.Surface((lw, lh))
        else:
            self.screen = pygame.display.get_surface() or pygame.Surface((lw, lh))
        name = self.font_setting
        if name == 'auto':
            name = '6x10' if lh <= (500 if self.dense else 768) else '7x13'
        bold = {'7x13': '7x13B', '6x10': '6x10'}[name]
        self.font_name = name
        self.font = BitmapFont(str(FONT_DIR / f'{name}.pcf.gz'))
        self.bold = BitmapFont(str(FONT_DIR / f'{bold}.pcf.gz'))
        self.shape_pointer()
        if layout:
            self.layout()
            self.dirty = True

    def fonts(self, name: str) -> BitmapFont:
        """A font by its name, for pictures that need another than the pads'."""
        if name == self.font_name:
            return self.font
        if name not in self._fonts:
            self._fonts[name] = BitmapFont(str(FONT_DIR / f'{name}.pcf.gz'))
        return self._fonts[name]

    def take_display(self, shown) -> None:
        """Back on a display after lending it; it may be another one."""
        same = shown.name == self.screen_name
        self.shown = shown
        self.out_size = shown.surface.get_size()
        self.rotation, self.screen_name = shown.rotation, shown.name
        self.fullscreen_hint, self.dense = shown.panel, shown.dense
        scale: int | str = self.scale
        if not same:
            saved = settings.load(shown.name)
            scale = saved.get('scale', 'auto')
            self.font_setting = saved.get('font', 'auto')
            scale = int(scale) if scale in ('1', '2', '3', '4') else 'auto'
            if self.font_setting not in ('7x13', '6x10'):
                self.font_setting = 'auto'
        self.own_pointer = self.draws_pointer()
        self.pointer_shown = False
        self.set_scale(scale)

    # ------------------------------------------------------------------ layout
    def layout(self) -> None:
        """Measure the screen: the area for windows, and the strip below it."""
        old = getattr(self, 'win', None)
        for w in self.windows:
            w.was_in_slot = self.in_slot(w)
        W, H = self.screen.get_size()
        cw, ch = self.font.w, self.font.h
        # The proportions of Domain/OS SR10.4: 18, 22 and 23 dots for a font 14 high.
        self.strip_h = ch + 9
        self.margin = 8 if W >= 1000 else 4  # between windows; they go up to the edges
        self.win = pygame.Rect(0, 0, W, H - self.strip_h - self.margin)
        self.legend_h = ch + 5
        self.input_h = ch + 8
        self.pad_x = 3
        self.icon_w, self.icon_h = (60, 60) if H >= 600 else (52, 40)
        # What a window that fills the screen holds: a transcript over one input line, or a file.
        self.cols = max(20, (self.win.w - 4 - 2 * self.pad_x) // cw)
        body = self.win.h - 4 - self.legend_h - 8
        self.rows = max(3, (body - self.input_h - 1) // ch)
        self.edit_rows = max(3, body // ch)
        sy = H - self.strip_h
        # the DM's input window, the small one for alarms, and its output window
        # The same size on a wide screen as on a 1024-dot one, as on a 425t: the
        # output window gets the rest.
        c1, c2 = min(561, W * 54 // 100), min(612, W * 59 // 100)
        self.cmd_rect = pygame.Rect(0, sy, c1, self.strip_h)
        self.alarm_rect = pygame.Rect(c1, sy, c2 - c1, self.strip_h)
        self.out_rect = pygame.Rect(c2, sy, W - c2, self.strip_h)
        self.band = None
        if old is not None and self.windows:
            self.rescale(old)

    # ------------------------------------------------------------------ session
    @property
    def shell_window(self) -> ShellWindow | None:
        """The shell in front, or the last one opened."""
        if isinstance(self.cur, ShellWindow):
            return self.cur
        return next((w for w in reversed(self.windows) if isinstance(w, ShellWindow)), None)

    @property
    def session(self) -> ShellSession | None:
        win = self.shell_window
        return win.session if win else None

    @property
    def transcript(self):
        win = self.shell_window
        return win.transcript if win else None

    @property
    def confirm(self) -> str | None:
        """What the DM line is asking about, if it is asking."""
        return self.asking[0].label if self.asking else None

    @property
    def dm_input(self) -> str:
        return self.dm_view.pad.line(0)

    @property
    def dm_cursor(self) -> int:
        return self.dm_view.col

    def clear_dm_line(self) -> None:
        pad = self.dm_view.pad
        pad.lines[:] = ['']
        pad.changes.clear()
        self.dm_view.go(0, 0)
        self.dm_view.left = 0
        self.dm_view.hist_pos = len(self.dm_view.history)

    def begin_login(self) -> None:
        self.state = 'login'
        self.focus = 'dm'
        self.asking = None
        self.dm_prompt = 'Please log in: '
        self.clear_dm_line()
        self.mask_dm = False
        self.login_user = ''
        self.dirty = True

    def greet(self) -> None:
        """The first window opens with who made this, and then the node's disk
        (in 1K blocks), its ID and its entry directory, as on a 425t."""
        win = next((w for w in self.windows if isinstance(w, ShellWindow)), None)
        if win is not None:
            win.feed(
                f'\nIdaiOS  Version {__version__}\n\nCopyright (c)  Grant Vergottini, 2026\n\n'
                'HELP shows how to get help; HELP DM_KEYS, what the keys do.\n'
                + '-' * 66
                + '\n\n'
                + self.disk_line()
            )

    def disk_line(self) -> str:
        try:
            v = os.statvfs('/')
        except OSError:
            return ''
        free, total = (n * v.f_frsize // 1024 for n in (v.f_bavail, v.f_blocks))
        node = self.node.path.rsplit('_', 1)[-1]
        return (
            f'{"# free":>11}{"# total":>12}{"% free":>9}{"node id":>12}  entry directory\n'
            f'{free:>11}{total:>12}{100 * free // max(total, 1):>9}{node:>12}  /\n\n'
        )

    def begin_session(self) -> None:
        self.state = 'session'
        self.dm_prompt = 'Command: '
        self.mask_dm = False
        self.clear_dm_line()
        problem = self.keys.load()
        kept = settings.load()
        self.status.on = kept.get('status') != 'off'
        self.status.hours = 24 if kept.get('hours') == '24' else 12
        self.start_shell(login=True)
        own = os.path.expanduser('~/user_data/startup_dm')
        if os.path.isfile(own):
            self.starting = True  # WDF in there places the first shell too
            try:
                self.run_script(own)
            except (DMError, PadError, OSError) as exc:
                self.complain(exc)
            finally:
                self.starting = False
        if problem:
            self.dm_output = problem

    def start_shell(
        self,
        region: pygame.Rect | None = None,
        name: str = '',
        command: list[str] | None = None,
        login: bool = False,
    ) -> None:
        """A program in a new window (the Aegis shell unless ``command`` says
        otherwise); or, if the shell in this window has ended, a new shell in it.
        ``login`` marks the one shell that runs ~/user_data/sh/login."""
        win = self.cur
        again = (
            isinstance(win, ShellWindow)
            and win.session is None
            and win.command is None
            and not (region or name or command)
        )
        if not again:
            self.shells += 1
            if command == MENU:
                win = MailWindow(self.shells, ['mail'])
                if region is None and self.win.h < 400:
                    region = self.win  # it needs all of a small screen
            else:
                win = ShellWindow(
                    self.shells, name, None if command and command[:3] == AEGIS else command
                )
            if command and command[3:4] == ['-c'] and command[-1].upper().split()[0] in IN_A_WINDOW:
                win.for_command()
            self.add_window(win, region)
        elif win.icon:
            self.open_window(win)
        else:
            self.go_view(win.inp)
        if self.startup:
            win.in_pad.lines[:] = [*self.startup, '']
            win.inp.go(len(self.startup), 0)
            self.startup = []
        q = self.events

        def out(text: str) -> None:
            q.put((win, text))
            self._wake()

        def ended(code: int) -> None:
            q.put((win, code))
            self._wake()

        try:
            win.session = ShellSession(
                out,
                ended,
                *win.text_size,
                command=command,
                token=win.token,
                pad=win.process,
                login=login,
            )
        except OSError:
            if not again:
                self.remove_window(win)
            raise
        self.dirty = True

    def _wake(self) -> None:
        if not self.wake_posted:
            self.wake_posted = True
            try:
                pygame.event.post(pygame.event.Event(_WAKE))
            except pygame.error:
                pass

    def end_session(self) -> None:
        for win in self.windows:
            self.keep_transcript(win)
            win.close()
        self.windows.clear()
        self.stack.clear()
        self.own_slots.clear()
        self.colors = 0
        self.band = self.desk = self.icon_press = None
        self.cur = self.last = self.source = None
        self.cmd_cms(None)
        self.old_mark = self.echo = self.flash = self.drag = None
        self.buffers.clear()
        self.waiting_commands.clear()

    @staticmethod
    def keep_transcript(win: Window) -> None:
        """A transcript that PN gave a name is written again when it closes."""
        if isinstance(win, ShellWindow) and win.out_pad.path:
            try:
                editpad.write_text(
                    win.out_pad.path, ''.join(s + '\n' for s in win.transcript.lines)
                )
            except OSError:
                pass

    def unsaved(self) -> list[Pad]:
        pads: list[Pad] = []
        for w in self.windows:
            if isinstance(w, EditWindow) and w.pad.modified and w.pad not in pads:
                pads.append(w.pad)
        return pads

    def rescue(self) -> list[str]:
        """IdaiOS is going down without being asked: keep unsaved pads."""
        kept = []
        folder = os.path.expanduser('~/user_data/dm/recover')
        for n, pad in enumerate(self.unsaved()):
            name = f'{time.strftime("%Y%m%d-%H%M%S")}-{n}-{os.path.basename(pad.path or "pad")}'
            try:
                os.makedirs(folder, mode=0o700, exist_ok=True)
                editpad.write_text(os.path.join(folder, name), pad.contents())
                kept.append(os.path.join(folder, name))
            except OSError:
                pass
        return kept

    # ------------------------------------------------------------------ windows
    def add_window(self, win: Window, region: pygame.Rect | None = None) -> None:
        at = self.windows.index(self.cur) + 1 if self.cur in self.windows else len(self.windows)
        self.windows.insert(at, win)
        self.stack.append(win)
        win.color = self.colors
        self.colors += 1
        self.place(win, region)
        self.fit(win)
        self.show(win)

    def show(self, win: Window) -> None:
        """Put the cursor in this window (or on this icon), where it was last."""
        if win is not self.cur:
            if self.cur in self.windows:
                self.last = self.cur
            self.cur = win
            self.echo = None
        self.focus = 'pad'
        self.leave_desk()
        self.dirty = True

    def go_view(self, view: View) -> None:
        """Put the cursor in this view, at its last place there."""
        if view is self.dm_view:
            self.focus = 'dm'
            return
        if view.win is not None and not view.win.on_screen:
            self.open_window(view.win)
        elif view.win is not None and view.win is not self.cur:
            self.show(view.win)
        self.focus = 'pad'
        self.leave_desk()
        win = self.cur
        if view.pad.kind == 'transcript':
            view.first_line()
            if win.new_output:  # a command has run since: start from the end
                view.go(view.pad.count, 0)
                view.col = len(view.pad.line(view.line))
                win.new_output = False
            view.follow = False  # hold still while the cursor is in it
        elif isinstance(win, ShellWindow) and win.active is win.out:
            win.out.follow = win.out.top >= win.out.last_top
        win.active = view

    def remove_window(self, win: Window) -> None:
        if win not in self.windows:  # closed already, while a question about it waited
            return
        other = self.next_best(win) if win is self.cur or self.cur is None else self.cur
        self.windows.remove(win)
        self.stack.remove(win)
        if self.band and self.band.win is win:
            self.band = None
        self.drop_marks(win)
        self.keep_transcript(win)
        win.close()
        if win is self.last:
            self.last = None
        if self.source is win:
            self.source = None
        if other is not None:
            if other is not self.cur:
                self.show(other)
                self.last = None
        else:
            self.cur = None
            self.desk = None
            hidden = next((w for w in self.windows if w.hidden), None)
            self.dm_output = (
                f'WI {hidden.name()} brings back an invisible window.'
                if hidden
                else 'No windows.  SHELL (Shift+F1) opens one.'
            )
            self.focus = 'dm'
        self.dirty = True

    # ------------------------------------------------------------------ the cursor's flash
    @property
    def cursor_lit(self) -> bool:
        return (time.monotonic() - self.flash_from) % (CURSOR_ON + CURSOR_OFF) < CURSOR_ON

    def until_flash(self) -> float:
        """Seconds until the cursor next comes or goes."""
        at = (time.monotonic() - self.flash_from) % (CURSOR_ON + CURSOR_OFF)
        return (CURSOR_ON if at < CURSOR_ON else CURSOR_ON + CURSOR_OFF) - at

    # ------------------------------------------------------------------ events
    def pump(self) -> None:
        """Take what the shells' reader threads have queued, and give waiting
        programs their next line."""
        self.wake_posted = False
        self.step_aside()
        self.let_messages_go()
        self.tell_news()
        self.status.mail = self.mail.unread
        if (
            self.status.changed()
            or self.cursor_lit != self.cursor_was_lit
            or self.card.shown != self.card.was_shown
        ):
            self.dirty = True
        ended: list[Window] = []
        while True:
            try:
                win, val = self.events.get_nowait()
            except queue.Empty:
                break
            if win not in self.windows:
                continue
            self.dirty = True
            if isinstance(val, str):
                before = win.transcript.total, win.transcript.partial_text
                win.feed(val)
                if (
                    before != (win.transcript.total, win.transcript.partial_text)
                    and self.unseen(win)
                    and not (win is self.cur and self.focus == 'pad')
                ):
                    self.ring(win)
            elif win.session and not win.session.alive:
                win.set_hold(False)
                # one that broke, or never got going, stays to show why
                close = win.autoclose and val >= 0 and win.session.used
                win.session.close()
                win.session = None
                if close:
                    ended.append(win)
                elif win is self.cur:
                    self.dm_output = (
                        'Shell ended.  SHELL (Shift+F1) starts a new one, EXIT closes the window.'
                    )
            else:
                continue
            cmds, win.transcript.dm_commands = win.transcript.dm_commands, []
            self.waiting_commands += [(win, c) for c in cmds]
        for win in ended:
            typing = self.focus == 'dm'
            self.remove_window(win)
            if typing:  # leave a half-typed DM command alone
                self.focus = 'dm'
        while (
            self.waiting_commands
            and self.state == 'session'
            and not (self.asking or self.band or self.lending or self.away)
        ):
            self.source, line = self.waiting_commands.pop(0)
            self.execute(line)
            self.source = None
            self.settle()
            self.dirty = True
        for win in self.windows:
            if isinstance(win, ShellWindow):
                win.forget_secret()
                if win.send_waiting():
                    self.dirty = True
                if win.alarm and (
                    (win is self.cur and self.focus == 'pad' and win.on_screen)
                    or not self.unseen(win)
                ):
                    win.alarm = 0  # seen
                    self.dirty = True
                if win.figures and (
                    win.session is None or (not win.hold and time.monotonic() > win.figures.until)
                ):
                    win.figures = None  # DSPST or NETMAP has gone without a word
                    self.dirty = True
            elif isinstance(win, ClockWindow) and not win.hidden and win.ticked():
                self.dirty = True

    def step_aside(self) -> None:
        """Hide, for ASIDE, but not before the key that gave the command is up.
        Windows would get the release instead of us, and on the way back the
        key would seem to be down still, and type a Return over and over."""
        key, when = self.key_down
        # it repeats while it is down
        if self.going_aside and (key is None or time.monotonic() - when > 0.6):
            self.going_aside = False
            pygame.display.iconify()
            if self.focus == 'dm' and not (self.dm_input or self.asking):
                self.home()  # where to go on typing, on the way back
                self.dirty = True

    def ring(self, win: ShellWindow) -> None:
        """The bells, for this window.  Alarms are answered in the order they came."""
        if not win.alarm:
            win.alarm = 1 + max(w.alarm for w in self.windows if isinstance(w, ShellWindow))

    def unseen(self, win: Window) -> bool:
        """Is some of this window out of sight?"""
        return not win.on_screen or self.covered(win)

    @property
    def lines_waiting(self) -> bool:
        return any(
            isinstance(w, ShellWindow) and w.waiting and not w.hold and w.session
            for w in self.windows
        )

    def settle(self) -> None:
        """After a command: sizes that depend on the text, and the cursor in view."""
        if self.cur is not None and self.cur.on_screen:
            self.fit(self.cur)
            for v in self.cur.panes:
                v.go(v.line, v.col)
            self.cur.active.show_cursor()
            if isinstance(self.cur, ShellWindow):
                self.cur.inp.show_cursor()
        self.show_covered_cursor()
        self.dm_view.cols = self.dm_room()
        self.dm_view.show_cursor()

    def handle(self, ev: pygame.event.Event) -> None:
        if self.timeout.takes(ev):
            return
        self.card.watch(
            ev,
            repeated=ev.type == pygame.KEYDOWN
            and self.key_down[0] == ev.key
            and time.monotonic() - self.key_down[1] < 0.6,
        )
        if ev.type in (pygame.TEXTINPUT, pygame.MOUSEBUTTONDOWN) or (
            ev.type == pygame.KEYDOWN and ev.key not in MODIFIERS
        ):
            self.just_raised, self.raised, self.through_pile = self.raised, None, False
        if ev.type in (pygame.KEYDOWN, pygame.TEXTINPUT, pygame.MOUSEBUTTONDOWN):
            self.flash_from = time.monotonic()  # it shows at once where it has gone
        if ev.type == pygame.KEYDOWN:
            now = time.monotonic()
            if self.going_aside and ev.key == self.key_down[0]:
                self.key_down = (ev.key, now)  # still down: only the keyboard repeating it
                return
            self.key_held = self.key_down[0] == ev.key and now - self.key_down[1] < 0.6
            self.key_down = (ev.key, now)
            self.on_key(ev)
            self.key_held = False
        elif ev.type == pygame.KEYUP:
            self.key_down = (None, 0.0)
            self.swallow_text = False
        elif ev.type == pygame.TEXTINPUT:
            self.on_text(ev.text)
        elif ev.type == pygame.MOUSEWHEEL:
            self.wheel(-3 * ev.y)
        elif ev.type == pygame.MOUSEMOTION:
            self.on_motion(ev)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (1, 2, 3):
            self.click(ev)
        elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            self.on_release()
        elif ev.type in RESIZED:
            self.on_resize()
        elif ev.type == pygame.QUIT:
            self.on_close()
        self.settle()
        self.just_raised = None
        self.dirty = True

    def on_resize(self) -> None:
        surf = pygame.display.get_surface()
        if surf is not None and not self.rotation:
            self.out_size = surf.get_size()
            self.set_scale(self.scale)

    def on_close(self) -> None:
        """The close button of the window that Linux or Windows puts around the DM."""
        if self.unsaved() and not self.quit_asked:
            self.quit_asked = True
            self.dm_output = 'Some pads are not saved.  Close again to lose the changes.'
        else:
            self.exit_action = 'shut'

    # ------------------------------------------------------------------ mouse
    def on_motion(self, ev: pygame.event.Event) -> None:
        self.move_pointer(ev)
        if self.band:
            self.band_to_pointer()
        elif self.icon_press and self.cur is not None:
            (x, y), (px, py) = self.pointer, self.icon_press
            if abs(x - px) + abs(y - py) > 4:  # dragged, not clicked: move it
                self.start_band('move', self.cur, button=True)
                self.band.press, self.band.origin = self.icon_press, self.band.rect.copy()
                self.icon_press = None
                self.band_to_pointer()
        elif self.focus == 'desk' and ev.buttons[0] and self.pointer[1] < self.cmd_rect.y:
            self.desk = (int(self.pointer[0]), int(self.pointer[1]))
        elif self.drag and not ev.buttons[0]:
            self.drag = None  # let go of where we could not see it
        elif self.drag:
            self.drag_to()

    def on_release(self) -> None:
        """The left button came up."""
        self.drag = None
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
            self._scroll(n, win.main)

    def click(self, ev: pygame.event.Event) -> None:
        """M1 puts the cursor there, and marks text when dragged; on the edge
        of a window it grows it, on the legend it moves it, on an icon it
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
            self.focus = 'dm'
            view, line, col = self.view_at(x, y)
            view.go(line, min(col, len(self.dm_input)))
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
                max(
                    0, int((x - self.cmd_rect.x - self.pad_x) // cw) - len(self.dm_prompt) + v.left
                ),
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
            x = self.cmd_rect.x + self.pad_x + (len(self.dm_prompt) + v.col - v.left) * self.font.w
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
        if not (self.own_pointer and self.pointer_shown and self.pointer):
            return
        x, y = int(self.pointer[0]), int(self.pointer[1])
        x -= len(ARROW[0]) - 1  # it leans to the right: the tip is its top right dot
        for dy, row in enumerate(ARROW):
            for dx, dot in enumerate(row):
                if dot != '.':
                    self.screen.set_at(
                        (x + dx, y + dy), (0, 0, 0) if dot == '#' else (255, 255, 255)
                    )

    # ------------------------------------------------------------------ keyboard
    @property
    def figures(self):
        """The statistics display or network map, if the cursor is in its window."""
        win = self.cur
        return (
            win.figures
            if self.focus == 'pad' and isinstance(win, ShellWindow) and win.on_screen
            else None
        )

    def figures_key(self, name: str) -> bool:
        """The keys DSPST and NETMAP have of their own.  True if this was one."""
        fig, win = self.figures, self.cur
        steps = {
            'L8': -1,
            'LE': 1,
            'L8S': -1,
            'LES': 1,
            'LD': -(fig.shown // 2 or 1),
            'LF': fig.shown // 2 or 1,
            'LDS': -(10**6),
            'LFS': 10**6,
            '^T': -(10**6),
            '^B': 10**6,
        }
        if name in steps:
            fig.scroll(steps[name])
        elif name in ('R5', 'R5S', '^Y', '^N', '^Q', '^Z', 'R4S'):
            if name == 'R4S':  # SAVE: leave the last figures in the transcript
                win.feed(fig.text())
            win.figures = None
            if win.session:
                win.session.interrupt()
        else:
            return False
        return True

    def mail_key(self, name: str) -> bool:
        """The keys the mail window has of its own.  True if this was one."""
        win = self.cur
        if not isinstance(win, MailWindow) or self.focus != 'pad' or not win.on_screen or self.band:
            return False
        if name == 'TAB':
            self.go_view(win.next_pane())  # prompt, message, transcript
        elif name in ('R5S', '^N'):  # ABORT: leave at once, and delete nothing
            self.remove_window(win)
        elif win.key(name):
            self.forget_drag()
            self.go_view(win.inp if name.startswith('F') else win.active)
        else:
            return False
        self.dm_output = ''
        return True

    def on_text(self, text: str) -> None:
        if self.swallow_text:
            self.swallow_text = False
            return
        if self.figures:
            self.dm_output = 'EXIT (F11) ends the display.'
            return
        if self.band:
            return  # letters mean nothing to an outline
        for ch in text:
            defn = self.keys.get(ch) if self.state == 'session' else None
            if defn:
                self.execute(defn, prompts=True)
            elif ch.isprintable():
                self.group += 1
                if self.focus == 'pad':  # on the DM line it may be for a command
                    self.forget_drag()
                try:
                    self.insert_text(ch)
                except DMError as exc:
                    self.complain(exc)

    def on_key(self, ev: pygame.event.Event) -> None:
        self.pointer_shown = False
        self.swallow_text = False
        self.flash = None
        if self.state != 'session':
            self.login_key(ev)
            return
        if ev.mod & pygame.KMOD_GUI:  # Windows and Command shortcuts are not ours
            self.swallow_text = True
            return
        name = keys.key_name(ev.key, ev.mod, getattr(ev, 'scancode', 0))
        # On the Linux console SDL types the letter of a Ctrl key too when it
        # repeats, or when Ctrl stays down for a second one.  (With AltGr, Ctrl
        # is part of a character on some keyboards.)
        ctrl = bool(
            ev.mod & pygame.KMOD_CTRL and not ev.mod & (pygame.KMOD_RALT | pygame.KMOD_MODE)
        )
        self.swallow_text = ctrl
        if name is None:
            return
        self.icon_press = None
        if name == 'ESC' and self.focus == 'dm':
            self.leave_dm_line()
            return
        self.swallow_text = ctrl or ev.key in keys.KEYPAD
        if self.figures and not self.band and self.figures_key(name):
            return
        if self.mail_key(name):
            return
        defn = self.keys.get(name)
        if defn:
            self.execute(defn, prompts=True)

    def login_key(self, ev: pygame.event.Event) -> None:
        """Before log-in only plain line editing works (nothing that could
        leave a password in a paste buffer), and the keypad types digits."""
        k = ev.key
        v = self.dm_view
        if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.cmd_en(None)
        elif k == pygame.K_F6 or (k == pygame.K_u and ev.mod & pygame.KMOD_CTRL):
            self.clear_dm_line()
        elif k == pygame.K_BACKSPACE:
            self.cmd_ee(None)
        elif k in (pygame.K_DELETE, pygame.K_F7):
            self.cmd_ed(None)
        elif k == pygame.K_LEFT:
            self.cmd_al(None)
        elif k == pygame.K_RIGHT:
            self.cmd_ar(None)
        elif k == pygame.K_HOME:
            v.col = 0
        elif k == pygame.K_END:
            v.col = len(self.dm_input)

    # ------------------------------------------------------------------ the DM line
    def home(self) -> None:
        """From the DM line, back to where the cursor was."""
        if self.desk:
            self.focus = 'desk'
        elif self.cur is not None:
            self.focus = 'pad'

    def leave_dm_line(self) -> None:
        """Back to the window, giving up any question."""
        self.home()
        self.clear_dm_line()
        if self.asking:
            self.asking = None
            self.dm_output = 'Nothing done.'
        self.dm_prompt = 'Command: '

    def start_ask(self, ask: Ask, resume: Callable[[], object]) -> None:
        self.asking = (ask, resume)
        self.dm_prompt = ask.prompt
        self.clear_dm_line()
        self.focus = 'dm'

    def dm_line_entered(self, line: str) -> None:
        if self.state == 'login':
            if not self.login_user:
                name = line.strip().split('.')[0].split()[0] if line.strip() else ''
                if not name:
                    return
                self.login_user = name
                self.dm_prompt = 'Password: '
                self.mask_dm = True
                return
            ok, msg = login.check_password(self.login_user, line)
            if ok:
                self.dm_output = f'Welcome to IdaiOS {__version__}'
                self.begin_session()
                self.greet()
            else:
                self.dm_output = f'?(login) {msg}'
                self.begin_login()
            return
        self.home()
        if self.asking:
            (ask, resume), self.asking = self.asking, None
            self.dm_prompt = 'Command: '
            try:
                ask.then(line)
            except Ask as another:
                self.start_ask(another, resume)
            except (DMError, PadError, OSError) as exc:
                self.complain(exc)
            else:
                resume()
            self.stay_if_leaving()
            return
        if line.strip():
            history = self.dm_view.history
            if history[-1:] != [line]:
                history.append(line)
            self.dm_view.hist_pos = len(history)
        self.dm_output = ''
        self.execute(line)
        self.stay_if_leaving()

    def stay_if_leaving(self) -> None:
        """SHUT and ASIDE from the DM line: the screen is drawn once more before
        it goes, and the cursor must not be seen to jump back to a window."""
        if self.exit_action or self.going_aside:
            self.focus = 'dm'

    # ------------------------------------------------------------------ drawing
    def draw(self) -> None:
        p = self.pal
        s = self.screen
        s.fill(p.desktop)
        self.cursor_was_lit = self.cursor_lit

        for i, win in enumerate(self.stack):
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
        self.draw_desk()
        self.draw_band()
        self.draw_strip()
        self.card.draw(self)
        self.draw_pointer()
        self.dirty = False

    def look_of(self, win: Window) -> tuple:
        """Everything a window without the cursor is drawn from.  While it
        stays the same, so does the picture; a Pi has better things to do."""
        parts: list = [win.rect.size, self.font_name, win.title(), win.color, self.flash]
        if isinstance(win, ClockWindow):
            parts.append(win.now())
        if isinstance(win, ShellWindow):
            parts += [
                id(win.figures),
                win.figures and win.figures.top,
                win.hold,
                win.autohold,
                win.hiding(),
            ]
        if isinstance(win, MailWindow):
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
        return self.pal.windows[win.color % len(self.pal.windows)]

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
        """The window's text, a dot to a character, over its label, all in the
        colour of the edge."""
        p, s = self.pal, self.screen
        border, pad = self.colors_of(win)
        edge = border if border not in (p.desktop, pad) else p.text
        pygame.draw.rect(s, pad, box)
        pygame.draw.rect(s, edge if pad != edge else p.legend_text, box, 1)
        label_h = self.font.h
        frame = pygame.Rect(box.x + 4, box.y + 4, box.w - 8, box.h - 6 - label_h)
        if isinstance(win, ClockWindow):
            draw_clock(s, frame.inflate(2, 2), edge)
        elif isinstance(win, MailWindow):
            draw_mail_icon(s, frame, edge, win.new > 0)
        elif isinstance(getattr(win, 'figures', None), Figures):
            draw_figures_icon(s, frame, edge)
        elif isinstance(getattr(win, 'figures', None), NetMap):
            draw_map_icon(s, frame, edge)
        elif isinstance(win, ShellWindow) and win.chatting():
            draw_ask_icon(s, frame, edge)
        elif isinstance(win, EditWindow) and win.is_mail():
            draw_mail_icon(s, frame, edge, False)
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
            pygame.draw.rect(s, (255, 255, 255), win.rect)
            if win is self.cur and self.focus == 'pad':
                pygame.draw.rect(s, (0, 0, 0), win.rect.inflate(-2, -2), 1)  # you are in it
            draw_clock(s, win.rect, (0, 0, 0), win.seconds)
            return
        border, paper = self.colors_of(win)
        legend = self.parts(win)[0]
        pygame.draw.rect(s, paper, win.rect)  # a thin line, and paper up to the legend
        pygame.draw.rect(s, border if border != p.desktop else p.legend_text, win.rect, 1)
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
        else:
            pad = win.active.pad
            modes = (('R', 11, pad.readonly), ('I', 11, pad.insert and not pad.readonly))
            line_txt = str(win.main.first_line() + 1)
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
        if isinstance(win, ShellWindow) and win.figures:
            win.figures.draw(self, win, area)  # over the input line too, as on the Apollo
            return
        if isinstance(win, MailWindow):
            win.draw(self, self.parts(win)[1], ink, paper)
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

        for i in range(top, min(v.pad.count, top + v.rows)):
            raw = v.pad.line(i)
            indent = v.indent(i)
            text = (v.prompt if indent else '') + ('' if hidden else editpad.expand(raw))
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
        x = r.x + self.pad_x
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
            status.draw(s, out_rect.inflate(-4 * self.pad_x, 0), f, p.text, self.status)
        f.draw(
            s,
            out_rect.x + self.pad_x,
            ty,
            self.dm_output[: max(0, (out_rect.w - 2 * self.pad_x) // cw)],
            p.text,
        )

    def strip_cells(self) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """The DM's input, alarm and output windows.  A long question or a
        long message borrows room from the others."""
        cw = self.font.w
        cmd, alarm, out = self.cmd_rect.copy(), self.alarm_rect.copy(), self.out_rect.copy()
        right = out.right
        if self.asking:
            cmd.w = min(right, max(cmd.w, (len(self.dm_prompt) + 9) * cw + 2 * self.pad_x))
        else:
            need = len(self.dm_output) * cw + 2 * self.pad_x
            typed = (len(self.dm_prompt) + len(self.dm_input) + 6) * cw
            if need > out.w:  # but never over what is being typed
                cmd.w = min(cmd.w, max(right - need - alarm.w, typed, 20 * cw))
        alarm.x = cmd.right
        alarm.w = max(0, min(alarm.w, right - alarm.x))
        out.x = alarm.right
        out.w = max(0, right - out.x)
        return cmd, alarm, out

    def dm_room(self) -> int:
        """Characters of the DM line that fit after its prompt."""
        return max(
            1, (self.strip_cells()[0].w - 2 * self.pad_x) // self.font.w - 4 - len(self.dm_prompt)
        )


def run(
    dm: DisplayManager, screenshot: str | None = None, screenshot_after: float = 1.5
) -> str | None:
    """The main loop.  Returns the exit action ('shut', 'desktop', 'poweroff')."""
    listen()
    started = time.monotonic()
    dm.status.start()
    dm.mail.start()
    try:
        loop(dm, screenshot, screenshot_after, started)
    finally:
        if dm.timeout.dark:  # leave a lit screen behind, whatever happened
            dm.timeout.wake()
    dm.end_session()
    return dm.exit_action


def listen() -> None:
    """Ask for keys the way we want them, each time the display is opened."""
    pygame.key.set_repeat(400, 35)
    pygame.key.start_text_input()


def loop(
    dm: DisplayManager, screenshot: str | None, screenshot_after: float, started: float
) -> None:
    while dm.exit_action is None:
        ev = pygame.event.wait(
            30
            if dm.lines_waiting
            else min(
                250,
                int(min(dm.card.until(), 1.0) * 1000) + 1,
                int(dm.until_flash() * 1000) + 1,
                int(dm.timeout.until_step() * 1000) + 1,
            )
        )
        if ev.type != pygame.NOEVENT:
            dm.handle(ev)
            for ev in pygame.event.get():
                dm.handle(ev)
        dm.pump()
        if dm.lending:
            with quiet_console():
                lend(dm)
            listen()
        dm.timeout.tick()
        if dm.dirty and not dm.timeout.hides:
            dm.draw()
            present(dm)
        if screenshot and time.monotonic() - started > screenshot_after:
            dm.pump()
            dm.draw()
            present(dm)
            pygame.image.save(pygame.display.get_surface(), screenshot)
            dm.exit_action = 'shut'


FRONT = '/sys/class/tty/tty0/active'  # the console in front, "tty1"


@contextmanager
def quiet_console():
    """While IdaiOS has no display its console shows through for a moment.
    Keep that blank, and keep keys typed then from reaching the Linux shell
    that IdaiOS was started from."""
    try:
        fd = sys.stdin.fileno()
        before = termios.tcgetattr(fd)
    except (termios.error, OSError, ValueError):
        yield
        return
    quiet = termios.tcgetattr(fd)
    quiet[3] &= ~termios.ECHO
    termios.tcsetattr(fd, termios.TCSANOW, quiet)
    os.write(fd, b'\x1b[2J\x1b[H')
    try:
        yield
    finally:
        termios.tcflush(fd, termios.TCIFLUSH)
        termios.tcsetattr(fd, termios.TCSANOW, before)


def lend(dm: DisplayManager) -> None:
    """Let go of the display and the keyboard and have the borrowed console
    shown; take them back when our own console is in front again, which is what
    Ctrl+E, the end of the program or Ctrl+Alt+F1 all come down to."""
    dm.lending = False
    dm.timeout.stir()
    shown = dm.shown
    scale = settings.load(dm.screen_name).get('appscale', '')
    try:
        scale = min(3.0, max(1.0, float(scale)))
    except ValueError:
        scale = borrow.default_scale(shown.panel, dm.scale)
    borrow.write_json(
        borrow.screen(),
        {
            'screen': dm.screen_name,
            'output': shown.output.name if shown.output else None,
            'mode': None if shown.panel else list(dm.out_size),
            'rotation': dm.rotation,
            'scale': scale,
            'timeout': settings.timeout(),
        },
    )
    trouble = ''
    dm.key_down = (None, 0.0)
    dm.card.put_away()
    dm.drag = dm.icon_press = None
    dm.away = True
    pygame.display.quit()  # shells and pads go on; only the screen closes
    try:
        with open(FRONT, 'rb', buffering=0) as front:
            ours = front.read()
            r = subprocess.run(
                ['sudo', '-n', borrow.HELPER, 'show'],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
            )
            if r.returncode:
                trouble = (r.stderr.strip().splitlines() or ['it could not be started'])[-1]
            wake = select.poll()  # the kernel reports a change of console this way
            wake.register(front, select.POLLPRI | select.POLLERR)
            while not trouble and dm.exit_action is None:
                front.seek(0)
                if front.read() == ours:
                    break
                wake.poll(30 if dm.lines_waiting else 250)
                dm.pump()
    except OSError as exc:
        trouble = str(exc)
    if trouble:
        borrow.refusal().write_text(f'The screen could not be lent: {trouble}')
    closed = make_room(dm)
    for left in range(50, -1, -1):  # the other side may still be letting go
        try:
            pygame.display.init()
            shown = dm.reopen()
            break
        except pygame.error:
            pygame.display.quit()
            if not left:
                raise
            time.sleep(0.1)
    dm.away = False
    dm.take_display(shown)
    dark.lights(True)  # the program may have ended in the dark
    dm.timeout.stir()
    if closed:
        dm.dm_output = f'{closed} was closed: out of screen memory'


ROOM_TIME = 3.0  # for the program's side to let go by itself
CLOSE_TIME = 20.0  # for the program to end


def make_room(dm: DisplayManager) -> str:
    """Wait until the display can be taken back safely.  If the program has
    all the screen memory, end it: better that than the DM and every pad.
    Returns the name of the program if it was ended."""
    closed = ''
    end = time.monotonic() + ROOM_TIME
    while not dm.fits():
        if time.monotonic() > end:
            if closed:
                raise pygame.error('there is not enough screen memory to take the display back')
            room = tryout.describe()
            closed = borrow.close_program(
                'It was closed because it had used up the memory for the screen'
                + (f' ({room})' if room else '')
                + '.  See HELP BORROW.'
            )
            end = time.monotonic() + CLOSE_TIME
        time.sleep(0.25)
        dm.pump()
    return closed


def present(dm: DisplayManager) -> None:
    """Put the drawn picture on the display, turned if the panel needs it."""
    out = pygame.display.get_surface()
    if out is not None and out is not dm.screen:
        pic = dm.screen
        if dm.scale > 1:
            w, h = pic.get_size()  # whole pixels, no smoothing: stays crisp
            pic = pygame.transform.scale(pic, (w * dm.scale, h * dm.scale))
        if dm.rotation:
            pic = pygame.transform.rotate(pic, -dm.rotation)
        out.fill((0, 0, 0))
        ow, oh = out.get_size()
        out.blit(pic, ((ow - pic.get_width()) // 2, (oh - pic.get_height()) // 2))
    pygame.display.flip()


def power_off() -> None:
    subprocess.run(['systemctl', 'poweroff'], check=False)


def go_to_desktop() -> int:
    return subprocess.run([DESKTOP_SWITCH, 'desktop'], check=False).returncode


__all__ = ['DisplayManager', 'go_to_desktop', 'power_off', 'present', 'run']
