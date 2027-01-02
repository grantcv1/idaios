"""The Display Manager: its events, the keyboard, and the loop that runs it.

Windows (shell pads, and pads on files) and icons lie over the black desktop,
with the DM strip along the bottom: the ``Command:`` input, the DM output area
and the message area.  Every key runs the DM commands it is defined as (see
``keys.py`` and ``/SYS/DM/STD_KEYS``); the commands themselves are in
``commands.py`` and, for windows, in ``wm.py``.  The mouse is in ``mouse.py``,
and what the screen looks like in ``draw.py`` and ``look.py``.
"""

from __future__ import annotations

import functools
import os
import queue
import select
import subprocess
import sys
import termios
import time
from collections.abc import Callable
from contextlib import contextmanager

import pygame
import pygame.freetype

from .. import DN_HOME, __version__, alarm, borrow, wsl
from ..aegis.node import local_node
from ..mail.watch import Watch
from ..net.away import Watch as Away
from ..net.roll import Roll
from . import clipboard, dark, editpad, iconfont, keys, login, settings, status, tryout
from .calcwin import Calculating
from .commands import AEGIS, DESKTOP_SWITCH, IN_A_WINDOW, MENU, Ask, Commands, DMError
from .completing import Choices, Completing, Search
from .cpo import Job, Jobs
from .draw import Drawing
from .editpad import Mark, Pad, PadError
from .glyphpane import GlyphMouse
from .keycard import CTRL, SHIFT, KeyCard
from .linkmenu import LinkMenu, LinkMenus
from .links import Links
from .lock import Lock
from .look import BitmapFont
from .mailwin import MailWindow
from .mouse import Mouse
from .pictures import (
    ClockWindow,
)
from .reader import Reading
from .savewin import LateLine, Saving
from .session import ShellSession
from .treewin import Press, TreeMouse
from .viewer import Viewing, enlarged
from .waiting import Held, KeptVersions, LastWrite, Waiting
from .window import AlarmWindow, EditWindow, ShellWindow, View, Window
from .wm import Band, WindowManager

FONT_DIR = DN_HOME / 'fonts'

_WAKE = pygame.USEREVENT + 1
MODIFIERS = (*CTRL, *SHIFT, pygame.K_LALT, pygame.K_RALT)

SAID_FOR = 10.0  # seconds a message stays before the indicators come back
READ_FOR = 4.0  # and before news of mail may take its place

#: The window around the DM has another size.  Which of these comes depends on pygame.
RESIZED = (
    pygame.VIDEORESIZE,
    getattr(pygame, 'WINDOWRESIZED', -1),
    getattr(pygame, 'WINDOWSIZECHANGED', -1),
)


class DisplayManager(
    WindowManager,
    Commands,
    Completing,
    Jobs,
    Viewing,
    Reading,
    Calculating,
    Links,
    LinkMenus,
    Mouse,
    TreeMouse,
    GlyphMouse,
    Drawing,
    Lock,
    Saving,
    Waiting,
):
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
        self.mono_at_login = mono
        self.white_paper = settings.white_paper()
        self.usual_colors()
        self.env: dict[str, str] = {}  # what ENV has set, for the shells to come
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
        self.tree_press: Press | None = None  # or in the directory on top of a shell
        self.glyph_press: ShellWindow | None = None  # or on the character in EDFONT
        self.link_menu: LinkMenu | None = None  # what LINKS -MENU shows
        self.own_slots: dict[int, pygame.Rect] = {}  # default positions set with WDF
        self.starting = False  # while startup_dm runs
        self.standing_in = False  # and its windows are only for the commands after them
        self.first_shell: ShellWindow | None = None  # for the first CP in the windows WSAVE kept
        self.missing: list[str] | None = None  # while those open: what went wrong
        self.late: list[LateLine] = []  # those whose files are on a node that hasn't answered yet
        self.held: list[Held] = []  # commands that wait for one
        self.last_writes: list[LastWrite] = []
        self.kept_versions = KeptVersions(self._wake)
        self.colors = 0  # windows given a colour so far
        self.cur: Window | None = None  # the window (or icon) the cursor is in
        self.last: Window | None = None  # the one before it (TLW)
        self.source: Window | Job | None = None  # the shell an XDMC command came from
        self.source_folder = ''  # and the directory that shell was in
        self.jobs: list[Job] = []  # what CPO started
        # the key that is down, and since when
        self.key_down: tuple[int | None, float] = (None, 0.0)
        self.card = KeyCard()  # what the DM keys do, while Ctrl or Shift is held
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
        self.cable = Roll()  # who leaves the cable
        self.nodes_off = Away()
        self.alarms = alarm.Listener(lambda: self.state != 'login', self._wake)
        self.dm_output = f'IdaiOS {__version__}   {self.node.path}'
        self.signed = False  # a picture is being made, which has the name in it
        self.asking: tuple[Ask, Callable[[], object]] | None = None
        self.waiting_commands: list[tuple[Window | Job, str]] = []
        self.mask_dm = False

        self.marks: list[Mark] = []
        self.old_mark: Mark | None = None  # for RM
        self.echo: Mark | None = None  # highlight from here to the cursor
        self.echo_rect = False
        self.flash: tuple[Pad, int, int] | None = None  # a character to point out (BL)
        self.drag: tuple[View, int, int] | None = None
        self.panning: tuple | None = None  # a picture, held by the mouse
        self.marking: tuple | None = None  # or the text of a PDF: window, spot, where pressed
        self.drag_from = (0.0, 0.0)  # where the button went down
        self.drag_mark: Mark | None = None  # made by dragging: typing or a click drops it
        self.buffers: dict[str, str] = {}
        self.clipboard = clipboard.find()  # what other programs copy and paste
        self.picture_news: queue.Queue[str] = queue.Queue()  # one that they can't have
        self.from_outside = False  # what is in the paste buffer was copied there
        self.group = 0  # one number for each step UNDO takes back
        self.search: Search | None = None  # for the names that fit a word (COMPLETE)
        self.choices: Choices | None = None  # the names COMPLETE shows
        self.last_search: str | None = None
        self.last_sub: tuple[str, str] | None = None
        self.search_case = False
        self.tabs = [0]
        self.tab_repeat = 5
        self.script_depth = 0

        self.state = 'login' if require_login else 'session'
        self.login_user = ''
        self.usual_lock()
        self.shown = None  # main.Shown: the display and how we use it
        self.reopen: Callable[[], object] | None = None  # takes the display again; None in a window
        self.fits: Callable[[], bool] = lambda: True  # is there memory to take it again?
        self.lending = False  # a program has asked for the display
        self.away = False  # it has it: there is nothing to draw on
        self.timeout = dark.ScreenTimeout(self)
        self.exit_action: str | None = None  # None, 'exit', 'desktop' or 'poweroff'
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
        """Say what the clipboard, the mail and the cable have to say, but not in the middle of
        something, and not before the last message could be read."""
        if (
            self.away
            or self.band
            or self.asking
            or self.state != 'session'
            or (
                self.dm_output not in ('', 'Sending ...')
                and time.monotonic() - self.said_at < READ_FOR
            )
        ):
            return
        for told in (self.picture_news, self.mail.news, self.nodes_off.news):
            if not told.empty():
                news = told.get_nowait()
                break
        else:
            news = self.cable.news()
        if news:
            self.dm_output = news
            self.dirty = True

    def show_alarms(self) -> None:
        """SEND_ALARM's messages, in a small window at the top left.  You go on
        typing where you were."""
        while not self.alarms.waiting.empty() and self.state == 'session':
            a = self.alarms.waiting.get_nowait()
            win = next((w for w in self.windows if isinstance(w, AlarmWindow)), None)
            if win is None:
                win = AlarmWindow()
                self.windows.append(win)
                self.stack.append(win)
                win.color = self.colors
                self.colors += 1
                w = win.COLS * self.font.w + 4 + 2 * self.pad_x
                h = win.ROWS * self.font.h + 12 + self.legend_h
                at = self.win.x + self.margin, self.win.y + self.margin
                self.place(win, pygame.Rect(*at, w, h))
                self.fit(win)
            win.icon = win.hidden = False
            self.pop(win)
            win.add(f'{alarm.now()}  from {a.by} on {a.node}', a.text)
            self.timeout.stir()  # it is no use on a dark screen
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
        self.link_menu = None
        self.margin = 8 if W >= 1000 else 4  # between windows; they go up to the edges
        self.win = pygame.Rect(0, 0, W, H - self.strip_h - self.margin)
        self.legend_h = ch + 5
        self.input_h = ch + 8
        self.pad_x = 3
        self.icon_w, self.icon_h = (60, 60) if H >= 600 else (52, 40)
        self.read_icons()
        # What a shell window that fills the screen holds: a transcript over one input line.
        self.cols = max(20, (self.win.w - 4 - 2 * self.pad_x) // cw)
        body = self.win.h - 4 - self.legend_h - 8
        self.rows = max(3, (body - self.input_h - 1) // ch)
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
        pad.forget_changes()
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
        self.proved = False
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

    def usual_colors(self) -> None:
        """As at log-in: what MONO, INV and BGC changed is for one session."""
        self.mono, self.inv, self.bgc = self.mono_at_login, True, False
        self.take_colors()

    def begin_session(self) -> None:
        self.state = 'session'
        borrow.keep_back(False)  # a DM that was killed may have left it
        self.usual_colors()
        self.dm_prompt = 'Command: '
        self.mask_dm = False
        self.clear_dm_line()
        problem = self.keys.load() or self.read_icons()
        kept = settings.load()
        self.status.on = kept.get('status') != 'off'
        self.status.hours = 24 if kept.get('hours') == '24' else 12
        self.white_paper = settings.white_paper()
        self.card.load()
        problem = problem or self.tidy_home()
        own = os.path.expanduser('~/user_data/startup_dm')
        self.preset_env(own)
        kept_windows = self.saved_windows()
        cwd, wd = self.folder_to_start_in(kept_windows)
        self.start_shell(login=True, cwd=cwd, wd=wd)
        first = self.cur
        if os.path.isfile(own):
            self.starting = True  # WDF in there places the first shell too
            self.standing_in = kept_windows is not None
            try:
                self.run_script(own)
            except (DMError, PadError, OSError) as exc:
                self.complain(exc)
            finally:
                self.starting = self.standing_in = False
        if kept_windows is not None:
            self.open_saved(kept_windows, first)
        if problem:
            self.dm_output = problem

    def read_icons(self) -> str:
        """Read the icons' font, the user's own too.  Returns a complaint or ''."""
        self.icons, problem = iconfont.load(small=self.icon_h < 60)
        return problem

    def start_shell(
        self,
        region: pygame.Rect | None = None,
        name: str = '',
        command: list[str] | None = None,
        login: bool = False,
        cwd: str | None = None,
        wd: str | None = None,
    ) -> None:
        """A program in a new window (the Aegis shell unless ``command`` says
        otherwise); or, if the shell in this window has ended, a new shell in it.
        ``login`` marks the one shell that runs ~/user_data/sh/login, and ``wd`` is
        where an Aegis shell goes by itself."""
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
        if self.standing_in:
            return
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
                cwd=cwd,
                command=command,
                token=win.token,
                pad=win.process,
                login=login,
                wd=wd,
                extra=self.env,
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
        self.give_up_held()
        for win in self.windows:
            self.keep_transcript(win)
            win.close()
        self.windows.clear()
        self.stack.clear()
        self.own_slots.clear()
        self.colors = 0
        self.band = self.desk = self.icon_press = self.tree_press = self.glyph_press = None
        self.link_menu = None
        self.cur = self.last = self.source = None
        self.cmd_cms(None)
        self.old_mark = self.echo = self.flash = self.drag = self.marking = None
        self.buffers.clear()
        self.clipboard.forget()
        self.env.clear()
        self.end_jobs()
        self.waiting_commands.clear()
        self.late.clear()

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
            except OSError as exc:
                sys.stderr.write(f'dm: the changes in {pad.path or name} are lost: {exc}\n')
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

    # ------------------------------------------------------------------ events
    def pump(self) -> None:
        """Take what the shells' reader threads have queued, and give waiting
        programs their next line."""
        self.wake_posted = False
        self.step_aside()
        self.let_messages_go()
        self.cable.resting = self.away or self.timeout.hides or self.state != 'session'
        self.tell_news()
        self.show_alarms()
        self.names_found()
        self.call_user()
        self.status.mail = self.mail.unread
        if (
            self.status.changed()
            or (self.focus != 'desk' and self.cursor_lit != self.cursor_was_lit)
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
                win.take_tree('')
                if close:
                    ended.append(win)
                elif win is self.cur and self.state == 'session':
                    self.dm_output = (
                        'Shell ended.  SHELL (Shift+F1) starts a new one, EXIT closes the window.'
                    )
            else:
                continue
            cmds, win.transcript.dm_commands = win.transcript.dm_commands, []
            self.waiting_commands += [(win, c) for c in cmds]
        self.jobs_news()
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
            self.source_folder = getattr(line, 'folder', '')
            self.execute(line)
            self.source, self.source_folder = None, ''
            self.settle()
            self.dirty = True
        self.open_late()
        self.go_on_with_held()
        self.last_writes_news()
        self.pictures_news()
        self.formatted_news()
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
        if ev.type == pygame.MOUSEBUTTONDOWN and not self.own_pointer:
            self.move_pointer(ev)
        if self.card.takes(ev, self.pointer):
            self.dirty = True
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
            self.calc_up()
        elif ev.type == pygame.TEXTINPUT:
            self.on_text(ev.text)
        elif self.link_menu_mouse(ev):
            pass
        elif ev.type == pygame.MOUSEWHEEL and self.state == 'session':
            self.wheel(-3 * ev.y)
        elif ev.type == pygame.MOUSEMOTION:
            self.on_motion(ev)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (1, 2, 3):
            self.click(ev)
        elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            self.on_release()
        elif ev.type in RESIZED:
            self.on_resize()
        elif ev.type == pygame.CLIPBOARDUPDATE:
            self.clipboard.changed()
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
            self.exit_action = 'exit'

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

    def write_out(self, ev: pygame.event.Event) -> None:
        """Ctrl and Shift together: the mail window writes out what is typed."""
        win = self.cur
        both = (ev.key in CTRL or ev.mod & pygame.KMOD_CTRL) and (
            ev.key in SHIFT or ev.mod & pygame.KMOD_SHIFT
        )
        if both and isinstance(win, MailWindow) and self.focus == 'pad' and win.on_screen:
            self.forget_drag()
            self.dm_output = win.write_out()
            self.dirty = True

    def on_text(self, text: str) -> None:
        if self.swallow_text:
            self.swallow_text = False
            return
        if self.link_menu:
            self.link_menu.letter(self, text)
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
            elif self.picture_letter(ch) or self.calc_letter(ch):
                pass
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
        if ev.key in CTRL + SHIFT:
            self.write_out(ev)
        if name is None:
            return
        self.icon_press = None
        if self.link_menu_key(name):
            self.swallow_text = ctrl or ev.key in keys.KEYPAD
            return
        if name == 'ESC' and self.focus == 'dm':
            self.leave_dm_line()
            return
        self.swallow_text = ctrl or ev.key in keys.KEYPAD
        if self.figures and not self.band and self.figures_key(name):
            return
        if self.mail_key(name) or self.calc_pad(name) or self.tree_key(name):
            return
        defn = self.marked_key(name, self.page_key(name, self.keys.get(name)))
        if defn and not self.tree_file_key(defn):
            self.execute(defn, prompts=True)

    def marked_key(self, name: str, defn: str | None) -> str | None:
        """Delete takes away what was dragged over, as LINE DEL does a line.  CHAR DEL and
        a mark made with MARK stay the Apollo's."""
        dragged = self.drag_mark is not None and self.marks[-1:] == [self.drag_mark]
        here = name == 'DEL' and dragged and defn == self.keys.standard.get(name)
        return 'xd -here' if here else defn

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
        if ask.said:
            self.dm_view.pad.lines[:] = [ask.said]
            self.dm_view.go(0, len(ask.said))
        self.focus = 'dm'

    def dm_line_entered(self, line: str) -> None:
        if self.state == 'locked':
            self.password_entered(line)
            return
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
                self.proved = True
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
                if self.attempt(functools.partial(ask.then, line), resume):
                    resume()
            except (DMError, PadError, OSError) as exc:
                self.complain(exc)
            self.stay_if_leaving()
            return
        if line.strip():
            self.remember_line(line)
        self.dm_output = ''
        self.execute(line)
        self.stay_if_leaving()

    def remember_line(self, line: str) -> None:
        history = self.dm_view.history
        if history[-1:] != [line]:
            history.append(line)
        self.dm_view.hist_pos = len(history)

    def stay_if_leaving(self) -> None:
        """EX, SHUT and ASIDE from the DM line: the screen is drawn once more before
        it goes, and the cursor must not be seen to jump back to a window."""
        if self.exit_action or self.going_aside:
            self.focus = 'dm'


def run(
    dm: DisplayManager, screenshot: str | None = None, screenshot_after: float = 1.5
) -> str | None:
    """The main loop.  Returns the exit action ('exit', 'desktop', 'poweroff')."""
    listen()
    started = time.monotonic()
    dm.status.start()
    dm.mail.start()
    dm.cable.start()
    dm.nodes_off.start()
    dm.alarms.start()
    try:
        loop(dm, screenshot, screenshot_after, started)
    finally:
        if dm.timeout.dark:  # leave a lit screen behind, whatever happened
            dm.timeout.wake()
        dm.alarms.stop()
    dm.end_session()
    dm.finish_writes()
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
            dm.exit_action = 'exit'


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
            'lock': dm.locks,
        },
    )
    trouble = ''
    dm.key_down = (None, 0.0)
    dm.card.put_away()
    dm.drag = dm.panning = dm.marking = dm.icon_press = None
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
    if borrow.locked().exists():  # nobody was there: the program's side gave the screen back
        dm.lock(back_to_program=True)
        dm.timeout.sleep()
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
        pic = enlarged(dm)
        if dm.rotation:
            pic = pygame.transform.rotate(pic, -dm.rotation)
        out.fill((0, 0, 0))
        ow, oh = out.get_size()
        out.blit(pic, ((ow - pic.get_width()) // 2, (oh - pic.get_height()) // 2))
    pygame.display.flip()


def power_off() -> None:
    if wsl.here():
        try:
            wsl.shut_down()
        except (KeyError, wsl.WindowsError):
            pass  # Windows can't be asked, so Linux has to do it
    subprocess.run(['systemctl', 'poweroff'], check=False)


def go_to_desktop() -> int:
    return subprocess.run([DESKTOP_SWITCH, 'desktop'], check=False).returncode


__all__ = ['DisplayManager', 'go_to_desktop', 'power_off', 'present', 'run']
