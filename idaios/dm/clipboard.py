"""What other programs have copied, and what they can paste.

PASTE gives what was copied last, here or in another program.  How the DM gets
at the other programs depends on what it is drawn on:

* In a window, which is what WSL gives it on a Windows PC, SDL has the
  clipboard that all windows share.
* On the console there is none.  The programs there are on the borrowed screen,
  and ``borrow.runner`` passes what is copied on, by way of two files.

A picture of the screen (CPSCR) goes to the other programs only.  SDL's clipboard
has no pictures, so in a window another program puts it there: on a PC,
Windows's own PowerShell.
"""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import threading
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import pygame

from .. import borrow, wsl

#: More than this is a file, not something to paste.
LIMIT = borrow.CLIP_LIMIT

#: What puts a picture on the clipboard of a Linux desktop.
WL_COPY = ['wl-copy', '--type', 'image/png']
XCLIP = ['xclip', '-selection', 'clipboard', '-t', 'image/png']


class TooLong(Exception):
    pass


def clean(text: str) -> str:
    """Only what could have been typed in a pad.  Web pages put blanks between
    words that aren't the blank a command needs, and characters that don't show;
    Windows ends its lines with two characters."""
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    odd: dict[int, str] = {}
    for ch in set(text):
        kind = unicodedata.category(ch)
        if kind in ('Zl', 'Zp'):
            odd[ord(ch)] = '\n'
        elif kind == 'Zs':
            odd[ord(ch)] = ' '
        elif not ch.isprintable() and ch not in '\n\t':
            odd[ord(ch)] = ''
    return text.translate(odd)


def _decode(data: bytes) -> str:
    if len(data) > LIMIT:
        raise TooLong
    return clean(data.decode('utf-8', 'replace'))


class Clipboard(Protocol):
    def put(self, text: str) -> None:
        """Let other programs paste this."""

    def put_picture(self, png: bytes, trouble: Callable[[str], None]) -> None:
        """Let them paste this PNG.  It may take a moment, and ``trouble`` is told, from
        another thread, if it can't be done."""

    def newer(self) -> str | None:
        """What another program has copied since the last of these calls, if anything."""

    def pass_over(self) -> None:
        """Something in the DM is newer than whatever is there now."""

    def changed(self) -> None:
        """SDL says that a program has copied something."""

    def forget(self) -> None:
        """Logging off."""


class Nothing:
    """No other programs: before there is a display, and in tests."""

    def put(self, text: str) -> None:
        pass

    def put_picture(self, png: bytes, trouble: Callable[[str], None]) -> None:
        pass

    def newer(self) -> str | None:
        return None

    def pass_over(self) -> None:
        pass

    def changed(self) -> None:
        pass

    def forget(self) -> None:
        pass


class Shared(Nothing):
    """The clipboard that the windows on this screen share.

    pygame has functions for it, but Ubuntu's older one has others than
    pygame-ce, and they don't work in every kind of window.  Both have SDL's."""

    def __init__(self) -> None:
        # Looked up through pygame, so that it is the SDL with our window.
        sdl = ctypes.CDLL(pygame.base.__file__)
        self._get, self._set, self._free = (
            sdl.SDL_GetClipboardText,
            sdl.SDL_SetClipboardText,
            sdl.SDL_free,
        )
        self._get.argtypes, self._get.restype = [], ctypes.c_void_p
        self._set.argtypes, self._set.restype = [ctypes.c_char_p], ctypes.c_int
        self._free.argtypes, self._free.restype = [ctypes.c_void_p], None
        self.ours = ''  # what we put there last
        self.known = ''  # what was there when we last looked
        self.news = False  # the same text may have been copied once more
        self.picture: Path | None = None  # on its way to Windows
        self.one_picture = threading.Lock()

    def _read(self) -> str:
        at = self._get()
        if not at:
            return ''
        try:
            return _decode(ctypes.string_at(at))
        finally:
            self._free(at)

    def put(self, text: str) -> None:
        self.forget()  # a picture that gets there later would take this one's place
        text = clean(text)
        self._set(text.encode('utf-8', 'replace'))
        self.ours = self.known = text
        self.news = False

    def put_picture(self, png: bytes, trouble: Callable[[str], None]) -> None:
        self.forget()
        try:
            if wsl.here():
                self.picture = wsl.picture_file(png)
                work = self._to_windows, (self.picture, trouble)
            else:
                # SDL is asked here, as the display may be closed while the thread is at work
                wayland = pygame.display.get_driver().lower() == 'wayland'
                work = _to_linux_windows, (WL_COPY if wayland else XCLIP, png, trouble)
        except OSError as exc:
            trouble(str(exc.strerror))
            return
        threading.Thread(target=work[0], args=work[1], daemon=True).start()

    def _to_windows(self, file: Path, trouble: Callable[[str], None]) -> None:
        """Starting PowerShell takes a second or two."""
        try:
            with self.one_picture:  # so that the last one is there last
                if file.exists():
                    wsl.copy_picture(file)
        except wsl.WindowsError as exc:
            if file.exists():
                trouble(str(exc))
        finally:
            file.unlink(missing_ok=True)

    def forget(self) -> None:
        if self.picture:
            self.picture.unlink(missing_ok=True)  # which calls it off
            self.picture = None

    def newer(self) -> str | None:
        text = self._read()
        new = text != self.known or (self.news and text != self.ours)
        self.known, self.news = text, False
        return text if text and new else None

    def pass_over(self) -> None:
        try:
            self.known = self._read()
        except TooLong:
            self.known = ''
        self.news = False

    def changed(self) -> None:
        self.news = True


def _to_linux_windows(argv: list[str], png: bytes, trouble: Callable[[str], None]) -> None:
    """To the other windows on a Linux desktop."""
    if not shutil.which(argv[0]):
        trouble(f'{argv[0]} is not installed')
        return
    try:
        # it stays behind, to hand the picture out, until something else is copied
        subprocess.run(
            argv,
            input=png,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        trouble(f'{argv[0]} failed')


class Borrowed(Nothing):
    """The programs on the borrowed screen.  Each copy there writes the file
    again, so its time says whether there is anything new."""

    def __init__(self) -> None:
        self.seen: tuple[int, int] | None = None

    @staticmethod
    def _stamp() -> tuple[int, int] | None:
        try:
            st = borrow.clip_from_program().stat()
        except OSError:
            return None
        return st.st_mtime_ns, st.st_ino

    @staticmethod
    def _offer(data: bytes) -> None:
        try:
            borrow.write_private(borrow.clip_for_program(), data)
        except OSError:
            pass  # no runtime directory, so no borrowed screen either

    def put(self, text: str) -> None:
        self._offer(text.encode('utf-8', 'replace'))
        self.pass_over()

    def put_picture(self, png: bytes, trouble: Callable[[str], None]) -> None:
        self._offer(png)

    def newer(self) -> str | None:
        stamp = self._stamp()
        if stamp is None or stamp == self.seen:
            return None
        self.seen = stamp
        try:
            return _decode(borrow.clip_from_program().read_bytes()) or None
        except OSError:
            return None

    def pass_over(self) -> None:
        self.seen = self._stamp()

    def forget(self) -> None:
        for path in (borrow.clip_for_program, borrow.clip_from_program):
            try:
                path().unlink(missing_ok=True)
            except OSError:
                pass  # as in put()


def find() -> Clipboard:
    """The one for the display that is open."""
    driver = (pygame.display.get_driver() if pygame.display.get_init() else '').lower()
    if driver in ('x11', 'wayland', 'windows', 'cocoa'):
        try:
            return Shared()
        except (OSError, AttributeError):
            return Nothing()  # an SDL that can't be reached by name
    return Borrowed() if driver == 'kmsdrm' else Nothing()
