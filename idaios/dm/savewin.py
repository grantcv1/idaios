"""WSAVE: the windows there are, kept for the next log-in.

They are written as DM commands to ``~/user_data/windows_dm``, a file to read and
edit like ``startup_dm``.  While it is there it decides which windows open at
log-in.  ``startup_dm`` still sets keys, positions and colors, but a window that it
opened would be in both files, and there would be one more of it after every WSAVE.

Neither WSAVE nor log-in may wait for another node here.  One that is switched off takes
ten seconds and more to be given up on, each time, and the DM stands still for that long.
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import pygame

from .. import moved
from ..aegis import names
from . import editpad, script
from .calcwin import CalcWindow
from .commands import DMError, split_cp
from .document import kind_in
from .formatted import FormattedWindow, format_of
from .mailwin import MailWindow
from .pictures import ClockWindow
from .picturewin import PictureWindow
from .script import Command, ScriptError
from .typed import TypeWindow
from .web import is_address
from .webwin import WebWindow
from .window import EditWindow, ShellWindow, Window

#: Programs whose windows come back: they only show something, and are IdaiOS's own.
COME_BACK = {'DSPST', 'NETMAP'}

PATIENCE = 1.0  # seconds that log-in gives other nodes, so that windows open in their order

START = 8192  # bytes of a file in which its first command has to come

SMALLEST = 200  # dots each way: a screen smaller than this is a mistake in the file

HEAD = """\
# The windows that WSAVE found, for your next log-in, the ones on top last.
# WSAVE writes this file anew, and keeps the one before it as windows_dm.bak.
# While this file is here, startup_dm opens no windows.  See HELP WSAVE.

# The screen that the places below are for.  On another one they are adapted.
"""

OWN_HEAD = """\
# Windows that WSAVE kept in this file.  CMDF opens them, and so does a link to the
# file among your links.  See HELP LINKS.

# The screen that the places below are for.  On another one they are adapted.
"""

PROGRAMS = """
# Programs aren't started again by themselves.  Without its # a line does it,
# until the next WSAVE.
"""


def windows_file() -> str:
    return os.path.expanduser('~/user_data/windows_dm')


def quoted(word: str) -> str:
    """A word as the DM reads it back, in quotes only if it needs them."""
    if re.fullmatch(r'[\w/.+=,:-]+', word):
        return word
    return "'" + word.replace('@', '@@').replace("'", "@'") + "'"


def commands_in(line: str) -> list[Command]:
    """The commands in a line, or none if there is a mistake in it."""
    out: list[Command] = []
    i = 0
    try:
        while True:
            cmd, i = script.next_command(line, i)
            if cmd is None:
                return out
            out.append(cmd)
    except ScriptError:
        return []  # said when the line is run


def first_folder(lines: list[str]) -> str:
    """Where the first plain shell in the file is to start: that is the shell you
    log in to, which is there before the file is run."""
    for line in lines:
        for cmd in commands_in(line):
            if cmd.name == 'CP':
                folder, name, program = split_cp(cmd.words)
                if not name and not program:
                    return folder
    return ''


def files_in(line: str) -> list[str]:
    """The names in a line that the DM itself has to look at.  A shell finds the way
    to its folder without it."""
    out = []
    for cmd in commands_in(line):
        name = ' '.join(cmd.args)
        if cmd.name in ('CE', 'CV', 'BROWSE') and not is_address(name):
            out.append(name)
        elif cmd.name == 'CP':
            folder, _, program = split_cp(cmd.words)
            out += [folder, program[0]] if program else []
    return [name for name in out if name]


def scaled(line: str, size: tuple[int, int], screen: pygame.Rect) -> str:
    """The points in a line, for a screen of another size."""

    def one(m: re.Match) -> str:
        if m[0].startswith("'"):
            return m[0]
        x = m[1] and screen.x + round(int(m[1]) * screen.w / size[0])
        y = m[2] and screen.y + round(int(m[2]) * screen.h / size[1])
        return f'({x},{y})'

    return re.sub(r"'(?:@.|[^'@])*'|\((\d*),(\d*)\)", one, line)


def for_this_screen(text: str, screen: pygame.Rect) -> str:
    """A file of DM commands, its points moved if WSAVE -FOR in it names another size."""
    lines = text.split('\n')
    size = screen_in(lines)
    return '\n'.join(scaled(line, size, screen) for line in lines) if size else text


class Look(threading.Thread):
    """Looks at files on another node, so that only this thread waits for it."""

    def __init__(self, wake: Callable[[], object]) -> None:
        super().__init__(daemon=True)
        self.names: list[str] = []
        self.wake = wake
        self.problem: OSError | None = None  # the node can't be reached

    def run(self) -> None:
        for name in self.names:
            try:
                os.stat(names.to_linux(name, '/', names.account_place()))
            except names.NameError_ as exc:
                self.problem = exc
                break
            except OSError:
                pass  # opening it says what is wrong
        self.wake()


@dataclass
class LateLine:
    number: int
    text: str
    look: Look


def screen_in(lines: list[str]) -> tuple[int, int] | None:
    """The size that WSAVE -FOR gives."""
    for line in lines:
        for cmd in commands_in(line):
            if (
                cmd.name == 'WSAVE'
                and cmd.options == ['-FOR']
                and len(cmd.args) == 2
                and all(a.isdecimal() and SMALLEST <= int(a) < 100000 for a in cmd.args)
            ):
                return int(cmd.args[0]), int(cmd.args[1])
    return None


def is_layout(path: str) -> bool:
    """Is this a file of DM commands that begins with WSAVE -FOR, as WSAVE writes them?"""
    try:
        if not os.path.isfile(path):
            return False
        with open(path, 'rb') as f:
            start = f.read(START).decode('utf-8', 'replace')
    except OSError:
        return False  # opening it says what is wrong
    lines = (s.strip() for s in start.split('\n'))
    first = next((s for s in lines if s and not s.startswith('#')), '')
    return screen_in([first]) is not None


class Saving:
    # Provided by DisplayManager: windows, stack, cur, win, own_slots ...

    def cmd_wsave(self, cmd: Command) -> None:
        """WSAVE [pathname]: keep the windows for the next log-in, or in a file of their own,
        for CMDF or an action link to open when they are wanted.  WSAVE -FOR x y, in the
        file, says which screen it is about; open_saved has read it already."""
        if cmd.options == ['-FOR'] and len(cmd.args) == 2:
            return
        if cmd.options:
            raise DMError('say WSAVE, or WSAVE and a pathname')
        name = ' '.join(cmd.args)
        path = self.path(name) if name else windows_file()
        if name and os.path.exists(path) and not is_layout(path):
            raise DMError(f'"{name}" - is there already, and has no windows in it')
        kept, left = self.write_windows(path, OWN_HEAD if name else HEAD)
        self.dm_output = (
            f'{kept} window{"s" * (kept != 1)} kept'
            + (f' in {name}' * bool(name))
            + (f', {left} not (HELP WSAVE).' if left else '.')
        )

    # -------------------------------------------------------------- writing the file
    def write_windows(self, path: str, head: str) -> tuple[int, int]:
        """Returns how many windows are in the file, and how many aren't."""
        lines, programs, kept = self._window_lines()
        text = head + f'wsave -for {self.win.w} {self.win.h}\n\n' + ''.join(s + '\n' for s in lines)
        if programs:
            text += PROGRAMS + ''.join(f'# {s}\n' for s in programs)
        if here := self._cursor_line():
            text += f'\n# The window that the cursor was in.\n{here}\n'
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            shutil.copy2(path, path + '.bak')
        editpad.write_text(path, text)
        return kept, len(self.windows) - kept

    def _window_lines(self) -> tuple[list[str], list[str], int]:
        """The lines for the windows, those for programs, and how many windows
        the first ones bring back.

        Windows go from the bottom of the pile to the top, and icons last, in
        the order that they stand in at the right side of the screen."""
        shown = [w for w in self.stack if w.on_screen]
        icons = [w for w in self.stack if w.icon and not w.hidden]
        icons.sort(key=lambda w: (-w.icon_xy[0], w.icon_xy[1]))
        entries: dict[object, str] = {}
        shut = set()  # those whose line ends with an icon or an invisible window
        programs = []
        kept = 0
        for w in shown + icons + [w for w in self.stack if w.hidden]:
            if isinstance(w, ShellWindow) and w.session and self._is_program(w):
                programs.append(f'{self._region(w)} cp {self._cp_words(w)}')
                continue
            body = self._opened_by(w)
            if not body:
                continue
            state = '; wi' if w.hidden else '; icon' if w.icon else ''
            if state == '; icon' and w.icon_char:
                state += f' -c @{w.icon_char}'
            key: object = w
            if isinstance(w, WebWindow):
                key = type(w), w.address
            elif isinstance(w, EditWindow) and w.pad.path:
                key = type(w), w.pad.path
            line = entries.pop(key, '')
            if key in shut:  # CC needs the cursor in the one before
                entries[key] = line
                continue
            line = f'{line}; {self._region(w)} cc' if line else f'{self._region(w)} {body}'
            entries[key] = line + state
            if state:
                shut.add(key)
            kept += 1
        return list(entries.values()), programs, kept

    @staticmethod
    def _region(win: Window) -> str:
        r = win.rect
        return f'({r.left},{r.top})dr; ({r.right},{r.bottom})'

    @staticmethod
    def _is_program(win: ShellWindow) -> bool:
        return bool(win.program) and win.program[0].upper() not in COME_BACK

    @staticmethod
    def _cp_words(win: ShellWindow) -> str:
        numbered = win.process == f'pad{win.number - 1:04d}'
        named = [] if numbered else ['-n', win.process]
        return ' '.join(map(quoted, named + win.program))

    def _opened_by(self, win: Window) -> str:
        """The command that opens this window again, or '' if none can."""
        if isinstance(win, CalcWindow):
            return 'calc'
        if isinstance(win, ClockWindow):
            return 'clock -s' if win.seconds else 'clock'
        if isinstance(win, MailWindow):
            return 'cp mail -menu' if win.session else ''
        if isinstance(win, ShellWindow) and win.links and win.session:
            return 'links'
        if isinstance(win, ShellWindow):
            return self._shell_line(win) if win.session else ''
        if isinstance(win, EditWindow):
            return self._file_line(win)
        return ''

    def _shell_line(self, win: ShellWindow) -> str:
        line = f'cp {self._cp_words(win)}'.rstrip()
        if win.program:
            return line
        folder = self._folder_of(win)
        if folder:
            line = f'cp -wd {quoted(folder)}{line[2:]}'
        line = line if win.autoclose else line + '; wc -s'
        return f"{line}; es 'opd'; en" if win.tree else line

    @staticmethod
    def _folder_of(win: ShellWindow) -> str:
        """The shell's own directory, whatever it is running, also on another
        node; '' for the home, which a shell finds by itself."""
        try:
            path = os.readlink(f'/proc/{win.session.proc.pid}/cwd')
        except OSError:
            return ''  # it has just ended
        if '\n' in path or path.endswith(' (deleted)') or path == names.account_place():
            return ''
        return names.to_aegis(path)

    def _file_line(self, win: EditWindow) -> str:
        if win.addresses:
            if isinstance(win, WebWindow):
                return f'{"browse" if win.run else "cv"} {quoted(win.address)}'
            return f'cv {quoted(win.pad.title)}'
        path = win.pad.path
        if win.folder and (not isinstance(win, TypeWindow) or win.words):
            return ''  # made for a page, and goes with it
        if not path or '\n' in path or win.pad.new_file or win.pad.mail:
            return ''  # help, an alarm, a draft, or a pad that was never saved
        name = quoted(names.to_aegis(path))
        if isinstance(win, FormattedWindow) and win.run:
            return f'browse {name}'
        if isinstance(win, (PictureWindow, FormattedWindow)):
            return f'cv {name}'
        if not win.pad.readonly:
            line = f'ce {name}'
        elif (
            format_of(path)
            or self.made_by_cv(path)
            or kind_in('\n'.join(win.pad.lines[:200]).encode())
        ):
            line = f'ce {name}; ro -on'  # CV would show it, not its text
        else:
            line = f'cv {name}'
        return line + (f'; [{win.active.line + 1},1]' if win.active.line else '')

    def _cursor_line(self) -> str:
        """A point in the window that the cursor is in, and the place in its file."""
        win = self.cur
        if win is None or not win.on_screen or not self._opened_by(win):
            return ''
        if isinstance(win, ShellWindow) and self._is_program(win):
            return ''
        text = type(win) is EditWindow
        xy = self.cursor_pixel(win.active)
        if self.window_at(*xy) is not win:  # scrolled out of sight
            xy = next(
                (p for p in (win.rect.center, win.rect.topleft) if self.window_at(*p) is win), None
            )
        if xy is None:
            return ''
        line = f'({xy[0]},{xy[1]})'
        return line + (f'; [{win.active.line + 1},{win.active.col + 1}]' if text else '')

    # -------------------------------------------------------------- at log-in
    def saved_windows(self) -> list[str] | None:
        """The lines of the file, or None without one."""
        path = windows_file()
        if not os.path.isfile(path):
            return None
        try:
            text = moved.in_windows(editpad.read_text(path), names.account_place())
            text = script.strip_comments(text)
        except (editpad.PadError, OSError) as exc:
            self.complain(exc)
            return None
        return [s for s in text.split('\n') if s.strip()]

    def folder_to_start_in(self, lines: list[str] | None) -> tuple[str | None, str | None]:
        """For the shell you log in to, as start_directory gives it."""
        folder = first_folder(lines or [])
        self.missing = []  # what is wrong with it is said when the line is run
        try:
            return self.start_directory(folder, shell=True) if folder else (None, None)
        finally:
            self.missing = None

    def open_saved(self, lines: list[str], first: Window | None) -> None:
        """Open the windows in the file.  ``first`` is the shell you log in to,
        which becomes the first shell in it.  A line that fails doesn't keep the
        others from opening, and nor does one whose file is on a node that doesn't
        answer: it is left for open_late."""
        said = self.dm_output
        self._drop_all_but(first)
        lines = for_this_screen('\n'.join(lines), self.win).split('\n')
        looks = self._look_at_files(lines)
        until = time.monotonic() + PATIENCE
        self.first_shell = first if first in self.windows else None
        self.missing = []
        try:
            for n, line in enumerate(lines):
                look = looks.get(n)
                if look:
                    look.join(max(0, until - time.monotonic()))
                    if look.is_alive():
                        self.late.append(LateLine(n, line, look))
                        continue
                self._run_saved(n, line, look)
        finally:
            missing, self.missing, self.first_shell = self.missing, None, None
        if isinstance(self.cur, ShellWindow) and self.cur.on_screen:
            inp = self.cur.inp  # the point was for a line that had its prompt already
            self.go_view(inp)
            inp.go(inp.pad.count - 1, len(inp.pad.line(inp.pad.count - 1)))
        if self.asking:  # startup_dm has a question
            self.focus = 'dm'
        self.dm_output = said
        self._say_missing(missing)

    def _look_at_files(self, lines: list[str]) -> dict[int, Look]:
        """One look for each other node, and the lines that wait for it."""
        nodes: dict[str, Look] = {}
        looks = {}
        for n, line in enumerate(lines):
            for name in files_in(line):
                node = names.node_of(name)
                if node:
                    looks[n] = nodes.setdefault(node, Look(self._wake))
                    looks[n].names.append(name)
        for look in nodes.values():
            look.start()
        return looks

    def _run_saved(self, number: int, line: str, look: Look | None = None) -> None:
        """Run a line of the file.  Its windows get their place in the pile."""
        first, before = self.first_shell, list(self.windows)
        if look and look.problem:
            self.missing.append(f'?(dm) {look.problem}')
            return
        if not self.execute(line):
            cmds = commands_in(line) or [Command('?')]
            if any(c.name for c in cmds):  # not the one for the cursor
                self.missing.append(self.dm_output)
        taken = first if self.first_shell is None else None
        for win in [w for w in self.windows if w is taken or w not in before]:
            win.saved_as = number
            fits = (n for n in range(1, 6) if win.rect == self.clamp(win, self.slot_rect(n)))
            win.slot = next(fits, 0)  # so that a new window doesn't go on top of it
            self.into_pile(win)

    def into_pile(self, win: Window) -> None:
        """Below the windows that came after it in the file and are there already."""
        above = next((w for w in self.stack if w.saved_as > win.saved_as >= 0), None)
        if above:
            self.stack.remove(win)
            self.stack.insert(self.stack.index(above), win)

    def _say_missing(self, missing: list[str]) -> None:
        if missing:
            more = f"  {len(missing) - 1} more didn't open." if len(missing) > 1 else ''
            self.dm_output = missing[0] + more

    def open_late(self) -> None:
        """Open what had to wait for another node, once that node has answered or
        has been given up on.  You go on with what you were doing."""
        ready = [late for late in self.late if not late.look.is_alive()]
        if not ready or self.busy_with_you():
            return
        self.late = [late for late in self.late if late not in ready]
        here, last, focus, said = self.cur, self.last, self.focus, self.dm_output
        self.missing = []
        try:
            for late in ready:
                self._run_saved(late.number, late.text, late.look)
        finally:
            missing, self.missing = self.missing, None
        if here in self.windows:
            self.cur, self.last, self.focus = here, last, focus
        self.dm_output = said
        self._say_missing(missing)
        self.settle()
        self.dirty = True

    def _drop_all_but(self, first: Window | None) -> None:
        """Take away what startup_dm opened.  Nothing runs in it (see start_shell)."""
        for w in [w for w in self.windows if w is not first]:
            self.drop_marks(w)
            self.windows.remove(w)
            self.stack.remove(w)
            w.close()
        self.colors = self.shells = len(self.windows)
        self.cur, self.last = first if self.windows else None, None
        self.focus = 'pad' if self.windows else 'dm'

    def take_first_shell(self, region: pygame.Rect | None) -> None:
        """A plain CP in the file, the first one: the shell is there already."""
        win, self.first_shell = self.first_shell, None
        if region is not None:
            self.set_rect(win, region)
        self.pop(win)
        self.show(win)
