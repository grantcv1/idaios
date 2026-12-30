"""What other programs have copied, and what they can paste.

PASTE gives what was copied last, here or in another program.  How the DM gets
at the other programs depends on what it is drawn on:

* In a window, which is what WSL gives it on a Windows PC, SDL has the
  clipboard that all windows share.
* On the console there is none.  The programs there are on the borrowed screen,
  and ``borrow.runner`` passes what is copied on, by way of two files.
"""

from __future__ import annotations

import ctypes
import unicodedata
from typing import Protocol

import pygame

from .. import borrow

#: More than this is a file, not something to paste.
LIMIT = borrow.CLIP_LIMIT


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

    def _read(self) -> str:
        at = self._get()
        if not at:
            return ''
        try:
            return _decode(ctypes.string_at(at))
        finally:
            self._free(at)

    def put(self, text: str) -> None:
        text = clean(text)
        self._set(text.encode('utf-8', 'replace'))
        self.ours = self.known = text
        self.news = False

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

    def put(self, text: str) -> None:
        try:
            borrow.write_private(borrow.clip_for_program(), text.encode('utf-8', 'replace'))
        except OSError:
            pass  # no runtime directory, so no borrowed screen either
        self.pass_over()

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
