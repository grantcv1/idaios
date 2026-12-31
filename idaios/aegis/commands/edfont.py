"""EDFONT: draw the characters of a font, such as the icons.

It reads commands at an ``Edfont>`` prompt (``aegis/fontedit.py`` does them) and tells
the DM what to show above the transcript, as a note.  Without a pad it is a line editor
that a script can use.
"""

from __future__ import annotations

import json

from .. import names
from ..fontedit import PROMPT, EditError, Editor, Quit
from ..opts import parse
from ..shell import ERROR, OK, Ctx, ShellError, command
from .help import show_help


class Session:
    def __init__(self, ctx: Ctx) -> None:
        self.ctx, self.told = ctx, ''
        try:
            self.typed = ctx.stdin.isatty()
            self.shown = ctx.shell.under_dm and self.typed and ctx.stdout.isatty()
        except ValueError:
            self.typed = self.shown = False
        self.ed = Editor(self.place, self.say)
        self.ed.show = lambda path: names.to_aegis(str(path))

    def place(self, name: str) -> str:
        return self.ctx.path(name)

    def say(self, text: str) -> None:
        self.ctx.stdout.write(text + '\n')
        self.ctx.stdout.flush()

    def tell(self) -> None:
        if not self.shown:
            return
        state = json.dumps(self.ed.state())
        if state != self.told:
            self.ctx.shell.dm_note('edfont', state)
            self.told = state

    def line(self, line: str) -> bool:
        line = line.strip()
        if line.startswith('!'):
            words = line[1:].split()
            if words and words[0].upper() == 'EDFONT':
                self.say('?(edfont) this is EDFONT already.  OPEN takes another font')
                return False
            status = self.ctx.shell.run_toplevel(line[1:])
            self.told = ''  # whatever ran may have used the window
            return status == OK
        if line.lower() == 'help' and self.shown:
            return show_help(self.ctx, 'EDFONT')
        before = self.ed.saved
        try:
            return self.ed.command(line)
        finally:  # also after QUIT -SAVE
            if self.shown and self.ed.saved is not before and self.ed.standard:
                self.ctx.shell.dm_command('icon -r')  # the DM's icons are these

    def run(self) -> int:
        status, ends = OK, 0
        try:
            while True:
                try:
                    self.tell()
                    if self.typed:
                        self.ctx.stdout.write(PROMPT)
                        self.ctx.stdout.flush()
                    line = self.ctx.stdin.readline()
                    if not line:  # Ctrl+Z
                        ends += 1
                        if not self.ed.changed:
                            return status
                        if ends > 1 or not self.typed:
                            self.say('?(edfont) the changes are not saved')
                            return ERROR
                        self.say(
                            '\n?(edfont) the font has changed: quit -save, or quit -nosave.  '
                            'Another Ctrl+Z loses the changes'
                        )
                        continue
                    ends = 0
                    if not self.line(line):
                        status = ERROR
                except KeyboardInterrupt:
                    self.say('')
        except Quit:
            return OK if self.typed else status
        finally:
            if self.shown:
                self.ctx.shell.dm_note('edfont', '')


@command('EDFONT', 'EDIT_FONT', 'draw the characters of a font, such as the icons')
def cmd_edfont(ctx: Ctx) -> int:
    p = parse(ctx, {'-V': 'flag'}, 'EDFONT [fontfile [character]] | -V')
    if p.has('V'):
        from ... import __version__

        ctx.stdout.write(f'edfont, IdaiOS {__version__}\n')
        return OK
    if len(p.rest) > 2:
        raise ShellError('takes a font and a character.  Usage: EDFONT [fontfile [character]] | -V')
    session = Session(ctx)
    if p.rest:
        try:
            session.ed.open_font(str(p.rest[0]))
        except (EditError, OSError) as exc:
            why = exc.strerror if isinstance(exc, OSError) else exc
            ctx.err(f'"{p.rest[0]}" - {why}' if isinstance(exc, OSError) else str(why))
            return ERROR
        if len(p.rest) > 1 and not session.ed.command(f'select {p.rest[1]}'):
            return ERROR
    return session.run()
