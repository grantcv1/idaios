"""The transcript pad: the text a shell has written, kept as lines.

Output from the shell's terminal arrives as text with control characters in
it.  :class:`Transcript` turns that into lines the way a 1980s pad would:
newline ends a line, carriage return goes back to the start of the line,
backspace steps back, tabs go to every eighth column.  Terminal escape
sequences (colours, cursor movement) are dropped in Phase 1, except IdaiOS's
own sequence that asks the DM to run a DM command (see ``XDMC``).
"""

from __future__ import annotations

import re

#: A note from the shell: this pad's token, a kind, and text (see aegis.shell.dm_note).
DM_OSC = re.compile(r'\x1b\]idaios;([^;\x07\x1b]*);([a-z]+);([^\x07\x1b]*)(?:\x07|\x1b\\)')
_NOTE_START = '\x1b]idaios;'
_NOTE_MAX = 4_000_000
_CSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
_OSC = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)')
_OTHER_ESC = re.compile(r'\x1b[()][A-Za-z0-9]|\x1b[=>78DEHMNOZc]')


class Asked(str):
    """A DM command from a shell, and the directory that its names start from."""

    folder = ''


class Transcript:
    def __init__(self, max_lines: int = 20000, token: str = '') -> None:
        self.token = token  # notes without it are only text from a file
        self.lines: list[str] = []
        self.partial: list[str] = []  # the line still being written (the prompt, usually)
        self.col = 0
        self.max_lines = max_lines
        self._pending = ''  # an escape sequence cut off at a chunk boundary
        self.dm_commands: list[str] = []
        self._folder = ''  # what XDMC says of the command after it
        self.notes: list[tuple[str, str]] = []  # the other kinds of note
        self.total = 0  # lines ever finished
        self.trimmed = 0  # lines dropped from the top

    # ------------------------------------------------------------------
    @property
    def partial_text(self) -> str:
        return ''.join(self.partial)

    def _trim(self) -> None:
        extra = len(self.lines) - self.max_lines
        if extra > 0:
            del self.lines[:extra]
            self.trimmed += extra

    # ------------------------------------------------------------------
    def feed(self, text: str) -> None:
        text = self._pending + text
        self._pending = ''
        # Keep an unfinished escape sequence for the next chunk.
        esc = text.rfind('\x1b')
        room = _NOTE_MAX if text.startswith(_NOTE_START, esc) else 64
        if esc >= 0 and esc > len(text) - room:
            tail = text[esc:]
            complete = any(p.match(tail) for p in (DM_OSC, _CSI, _OSC, _OTHER_ESC))
            if not complete and len(tail) < room and '\n' not in tail:
                self._pending = tail
                text = text[:esc]
        for m in DM_OSC.finditer(text):
            token, kind, what = m.groups()
            if token != self.token:
                continue
            if kind == 'from':
                self._folder = what
            elif kind == 'dm':
                asked = Asked(what)
                asked.folder, self._folder = self._folder, ''
                self.dm_commands.append(asked)
            else:
                self.notes.append((kind, what))
        text = DM_OSC.sub('', text)
        text = _OSC.sub('', text)
        text = _CSI.sub('', text)
        text = _OTHER_ESC.sub('', text)
        for ch in text:
            if ch == '\n':
                self.lines.append(''.join(self.partial).rstrip())
                self.total += 1
                self.partial.clear()
                self.col = 0
            elif ch == '\r':
                self.col = 0
            elif ch == '\b':
                self.col = max(0, self.col - 1)
            elif ch == '\t':
                n = 8 - (self.col % 8)
                for _ in range(n):
                    self._put(' ')
            elif ch < ' ' or ch == '\x7f':
                continue
            else:
                self._put(ch)
        self._trim()

    def _put(self, ch: str) -> None:
        if self.col < len(self.partial):
            self.partial[self.col] = ch
        else:
            while len(self.partial) < self.col:
                self.partial.append(' ')
            self.partial.append(ch)
        self.col += 1
