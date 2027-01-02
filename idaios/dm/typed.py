"""The page that the type of a directory or a file makes of it, in a window.

An extension.  CV on a directory or a file that is of some type (see ``aegis/dirtypes.py``)
runs the type's script in an empty directory, with the name of the one it is about.  The script
writes ``index.md``, or another of the pages that a directory can have, and that is shown
as any page is.  It is gone with the window, and written anew by the next CV.

A link in it to ``?`` and some words leads to a further page of the same directory: the
script runs again, with these words as well.
"""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
from collections.abc import Callable

import pygame

from ..aegis import names
from ..aegis.dirtypes import ICON, DirectoryType, program_of
from .cssvalue import Screen
from .document import DocumentError
from .formatted import Formatted, FormattedWindow, format_of, index_in, needs
from .window import OWN_ENV

PATIENCE = 10  # seconds for a script; the files are better than a longer wait


class Script:
    """A type's script at work, with whatever it starts."""

    def __init__(self, path: str, about: list[str], folder: str, said) -> None:
        try:
            command = [*program_of(path), path, *about]
        except ValueError:
            raise DocumentError('has a first line that names no program') from None
        try:
            self.process = subprocess.Popen(
                command,
                cwd=folder,
                env={k: v for k, v in os.environ.items() if k not in OWN_ENV},
                stdin=subprocess.DEVNULL,
                stdout=said,
                stderr=said,
                start_new_session=True,  # so that all of it can be stopped
            )
        except OSError as exc:
            raise DocumentError(f'needs {command[0]}: {exc.strerror}') from None

    def kill(self) -> None:
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except OSError:
            pass  # it has ended


class MadePage(Formatted):
    """The page, once the script has written it."""

    def __init__(
        self,
        path: str,
        kind: DirectoryType,
        wake: Callable[[], object],
        screen: Screen | None = None,
        words: str = '',
    ) -> None:
        self.kind, self.words = kind, words
        self.folder = tempfile.TemporaryDirectory(prefix='idaios-type-', ignore_cleanup_errors=True)
        super().__init__(path, wake, screen)

    def _open(self) -> None:
        if not os.path.isfile(self.kind.script):
            raise DocumentError('has no script "show"')
        self._write()
        page = index_in(self.folder.name)
        if not page:
            raise DocumentError('wrote no index.md or index.html')
        if problem := needs(format_of(page) or ''):
            raise DocumentError(f"wrote a page that can't be shown.  {problem}")
        self.path = page
        super()._open()

    def _write(self) -> None:
        with tempfile.TemporaryFile() as said:
            about = [self.path, self.words] if self.words else [self.path]
            script = Script(self.kind.script, about, self.folder.name, said)
            self._running.add(script)
            if self._closed:  # while it was being started
                script.kill()
            try:
                status = script.process.wait(PATIENCE)
            except subprocess.TimeoutExpired:
                raise DocumentError(f'took more than {PATIENCE} seconds, and was stopped') from None
            finally:
                script.kill()  # also what it has left running
                self._running.discard(script)
            if status:
                raise DocumentError(f'failed{_last_line(said)}')


def _last_line(said) -> str:
    said.seek(max(0, said.seek(0, os.SEEK_END) - 2000))
    lines = said.read().decode('utf-8', 'replace').strip().splitlines()
    return f': {lines[-1].strip()[:200]}' if lines else ''


class TypeWindow(FormattedWindow):
    """The pad goes by the directory's name, since the page has none that would last."""

    def __init__(
        self,
        path: str,
        kind: DirectoryType,
        wake: Callable[[], object],
        screen: Screen | None = None,
        words: str = '',
    ) -> None:
        self.kind, self.words = kind, words  # these are for a further page
        super().__init__(path, wake, screen=screen)
        self.fixed = (
            'This page is made from the files in the directory.  OPD shows them.'
            if os.path.isdir(path)
            else 'This page is made from the file.  EDIT (F10) opens its text.'
        )

    @property
    def page(self) -> str:
        return self.doc.path

    def read(self) -> None:
        self.doc = MadePage(self.pad.path, self.kind, self.wake, self.screen, self.words)
        self.folder = self.doc.folder

    def read_again(self) -> bool:
        """The files may have changed, and there is no telling which of them count."""
        self.start = self.here()
        self._forget()
        self.read()
        return True

    def why_not(self) -> str:
        """What to say when there is no page, and so the files are shown."""
        return f'Type {self.kind.name} {self.doc.problem}.'

    def says(self, problem: str) -> str:
        return self.why_not()

    def title(self) -> str:
        about = f': {self.words}' if self.words else ''
        return f'{self.name()}  ({self.kind.name}{about})'

    def icon_label(self) -> str:
        return self.words or os.path.basename(names.to_aegis(self.pad.path)) or 'READ'


def draw_type_icon(s: pygame.Surface, area: pygame.Rect, ink: tuple, icon: tuple) -> None:
    """A dot for each # in the type's own drawing, as large as there is room for."""
    across, down = ICON
    k = max(1, min(area.w // across, area.h // down))
    x, y = area.centerx - across * k // 2, area.centery - down * k // 2
    for row, line in enumerate(icon):
        for col, char in enumerate(line):
            if char == '#':
                s.fill(ink, (x + col * k, y + row * k, k, k))
