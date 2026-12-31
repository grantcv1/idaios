"""WSAVE: the windows there are, kept for the next log-in.

They are written as DM commands to ``~/user_data/windows_dm``, a file to read and
edit like ``startup_dm``.  While it is there it decides which windows open at
log-in.  ``startup_dm`` still sets keys, positions and colors, but a window that it
opened would be in both files, and there would be one more of it after every WSAVE.
"""

from __future__ import annotations

import os
import re
import shutil

import pygame

from ..aegis import names
from . import editpad, script
from .commands import DMError, split_cp
from .document import kind_of
from .formatted import FormattedWindow, format_of
from .mailwin import MailWindow
from .pictures import ClockWindow
from .picturewin import PictureWindow
from .script import Command, ScriptError
from .window import EditWindow, ShellWindow, Window

#: Programs whose windows come back: they only show something, and are IdaiOS's own.
COME_BACK = {'DSPST', 'NETMAP'}

SMALLEST = 200  # dots each way: a screen smaller than this is a mistake in the file

HEAD = """\
# The windows that WSAVE found, for your next log-in, the ones on top last.
# WSAVE writes this file anew, and keeps the one before it as windows_dm.bak.
# While this file is here, startup_dm opens no windows.  See HELP WSAVE.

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


class Saving:
    # Provided by DisplayManager: windows, stack, cur, win, own_slots ...

    def cmd_wsave(self, cmd: Command) -> None:
        """WSAVE: keep the windows for the next log-in.  WSAVE -FOR x y, in the
        file, says which screen it is about; open_saved has read it already."""
        if cmd.options == ['-FOR'] and len(cmd.args) == 2:
            return
        if cmd.words:
            raise DMError('WSAVE takes nothing after it')
        kept, left = self.write_windows()
        self.dm_output = f'{kept} window{"s" * (kept != 1)} kept' + (
            f', {left} not (HELP WSAVE).' if left else '.'
        )

    # -------------------------------------------------------------- writing the file
    def write_windows(self) -> tuple[int, int]:
        """Returns how many windows are in the file, and how many aren't."""
        lines, programs, kept = self._window_lines()
        text = HEAD + f'wsave -for {self.win.w} {self.win.h}\n\n' + ''.join(s + '\n' for s in lines)
        if programs:
            text += PROGRAMS + ''.join(f'# {s}\n' for s in programs)
        if here := self._cursor_line():
            text += f'\n# The window that the cursor was in.\n{here}\n'
        path = windows_file()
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
            key: object = w
            if isinstance(w, EditWindow) and w.pad.path:
                key = type(w), w.pad.path
            line = entries.pop(key, '')
            if line.endswith(('; icon', '; wi')):  # CC needs the cursor in the one before
                entries[key] = line
                continue
            line = f'{line}; {self._region(w)} cc' if line else f'{self._region(w)} {body}'
            entries[key] = line + state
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
        if isinstance(win, ClockWindow):
            return 'clock -s' if win.seconds else 'clock'
        if isinstance(win, MailWindow):
            return 'cp mail -menu' if win.session else ''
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
        return line if win.autoclose else line + '; wc -s'

    @staticmethod
    def _folder_of(win: ShellWindow) -> str:
        """The shell's own directory, whatever it is running, also on another
        node; '' for the home, which a shell finds by itself."""
        try:
            path = os.readlink(f'/proc/{win.session.proc.pid}/cwd')
            if not os.path.isdir(path) or '\n' in path:
                return ''
        except OSError:
            return ''  # it has just ended, or the directory's node is off
        try:
            if os.path.realpath(names.account_home()) == path:
                return ''
        except OSError:
            pass  # the home's node is off: then this isn't the home
        return names.to_aegis(path)

    @staticmethod
    def _file_line(win: EditWindow) -> str:
        path = win.pad.path
        if not path or '\n' in path or not os.path.exists(path) or win.pad.mail:
            return ''  # help, an alarm, a draft, or a pad that was never saved
        name = quoted(names.to_aegis(path))
        if isinstance(win, (PictureWindow, FormattedWindow)):
            return f'cv {name}'
        if not win.pad.readonly:
            line = f'ce {name}'
        elif kind_of(path) or format_of(path):  # CV would show it, not its text
            line = f'ce {name}; ro -on'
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
            text = script.strip_comments(editpad.read_text(path))
        except (editpad.PadError, OSError) as exc:
            self.complain(exc)
            return None
        return [s for s in text.split('\n') if s.strip()]

    def folder_to_start_in(self, lines: list[str] | None) -> str | None:
        name = first_folder(lines or [])
        try:
            path = self.path(name) if name else ''
        except (DMError, OSError):
            return None  # said when the line is run
        return path if os.path.isdir(path) else None

    def open_saved(self, lines: list[str], first: Window | None) -> None:
        """Open the windows in the file.  ``first`` is the shell you log in to,
        which becomes the first shell in it.  A line that fails doesn't keep the
        others from opening."""
        said = self.dm_output
        self._drop_all_but(first)
        here, slots, size = self.win, self.own_slots, screen_in(lines)
        place = first.rect.copy() if first else None
        if size:
            self.win = pygame.Rect(0, 0, *size)
        self.first_shell = first if first in self.windows else None
        self.missing = []
        try:
            for line in lines:
                if not self.execute(line) and any(
                    c.name for c in commands_in(line) or [Command('?')]
                ):
                    self.missing.append(self.dm_output)
        finally:
            missing, self.missing = self.missing, None
            untouched, self.first_shell = self.first_shell, None
            was, self.win = self.win, here
        if was != here:
            self.rescale(was)
            self.own_slots = slots  # they are for this screen already
            if untouched:  # and so is its place, since the file has no shell
                self.set_rect(untouched, place)
        for w in self.windows:
            fits = (n for n in range(1, 6) if w.rect == self.clamp(w, self.slot_rect(n)))
            w.slot = next(fits, 0)  # so that a new window doesn't go on top of it
        if isinstance(self.cur, ShellWindow) and self.cur.on_screen:
            inp = self.cur.inp  # the point was for a line that had its prompt already
            self.go_view(inp)
            inp.go(inp.pad.count - 1, len(inp.pad.line(inp.pad.count - 1)))
        if self.asking:  # startup_dm has a question
            self.focus = 'dm'
        self.dm_output = said
        if missing:
            more = f"  {len(missing) - 1} more didn't open." if len(missing) > 1 else ''
            self.dm_output = missing[0] + more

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
