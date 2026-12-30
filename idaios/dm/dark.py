"""When nobody has touched the node for a while: first the screen saver (SAVER),
then the display is turned off (SCRTO).

What goes dark depends on the screen.  A built-in panel has a light behind it,
which Linux switches through /sys/class/backlight (install.sh lets the video
group write there).  A monitor sleeps when its signal stops: the kernel stops
it when a connector's DPMS property is set.  Only the program that holds the
display may set that, so it is done on the descriptor SDL has opened.

The picture is made black first, and stays so if neither of the two works.  A
panel's signal is never stopped, only its light: not every panel comes back.
"""

from __future__ import annotations

import ctypes
import fcntl
import os
import struct
import time
from pathlib import Path

import pygame

from . import settings
from .saver import STEP, TrailingLine

LIGHTS = Path('/sys/class/backlight')
_LIT, _UNLIT = '0', '4'  # bl_power: FB_BLANK_UNBLANK, FB_BLANK_POWERDOWN

# From the kernel's drm.h and drm_mode.h
_GET_PROPERTIES = 0xC02064B9
_GET_PROPERTY = 0xC04064AA
_SET_PROPERTY = 0xC01064AB
_CONNECTOR = 0xC0C0C0C0
_DPMS_ON, _DPMS_OFF = 0, 3


# ------------------------------------------------------------------ the hardware
def lights(on: bool, root: Path | None = None) -> bool:
    """Switch the light behind the built-in panel.  False if there is none, or
    it isn't ours to switch."""
    done = False
    for f in sorted((root or LIGHTS).glob('*/bl_power')):
        try:
            f.write_text(_LIT if on else _UNLIT)
            done = True
        except OSError:
            pass
    return done


def _dpms_property(fd: int, connector: int) -> int | None:
    """The number of the connector's DPMS property."""
    ask = bytearray(struct.pack('=QQIIII', 0, 0, 0, connector, _CONNECTOR, 0))
    fcntl.ioctl(fd, _GET_PROPERTIES, ask)
    n = struct.unpack('=QQIIII', ask)[2]
    ids, values = (ctypes.c_uint32 * n)(), (ctypes.c_uint64 * n)()
    ask = bytearray(
        struct.pack(
            '=QQIIII', ctypes.addressof(ids), ctypes.addressof(values), n, connector, _CONNECTOR, 0
        )
    )
    fcntl.ioctl(fd, _GET_PROPERTIES, ask)
    for prop in ids:
        about = bytearray(struct.pack('=QQII32sII', 0, 0, prop, 0, b'', 0, 0))
        fcntl.ioctl(fd, _GET_PROPERTY, about)
        if struct.unpack('=QQII32sII', about)[4].rstrip(b'\0') == b'DPMS':
            return prop
    return None


def signal(output, on: bool) -> bool:
    """Stop or start the signal to a monitor.  False if that can't be done."""
    if output is None or output.panel or output.cid is None:
        return False
    for name in os.listdir('/proc/self/fd'):
        try:
            if os.readlink(f'/proc/self/fd/{name}') != f'/dev/dri/{output.card}':
                continue
            prop = _dpms_property(int(name), output.cid)
            if prop is not None:
                fcntl.ioctl(
                    int(name),
                    _SET_PROPERTY,
                    struct.pack('=QII', _DPMS_ON if on else _DPMS_OFF, prop, output.cid),
                )
                return True
        except OSError:
            continue
    return False


# ------------------------------------------------------------------ the DM's side
GRACE = 5.0  # seconds in which a key brings the picture back without a password
LOCKED_FOR = 1  # minutes that the question for it stays on the screen
SETTLE = 0.5  # seconds after SAVER is typed, for the hand to leave the keyboard
_INPUT = (
    pygame.KEYDOWN,
    pygame.KEYUP,
    pygame.TEXTINPUT,
    pygame.MOUSEBUTTONDOWN,
    pygame.MOUSEBUTTONUP,
    pygame.MOUSEWHEEL,
    pygame.MOUSEMOTION,
)


class ScreenTimeout:
    def __init__(self, dm) -> None:
        self.dm = dm
        self.dark = False  # the display is off
        self.line: TrailingLine | None = None  # the screen saver, while it runs
        self.since = self.drawn = time.monotonic()  # the last input, or change to the windows
        self.asked = 0.0  # when SAVER was typed
        self.hidden_at = 0.0  # when the DM's picture went
        self.look()
        self.no_signal = False  # we stopped the monitor's signal
        self.woke_by: int | None = None  # the key that did, until another is pressed
        self.windows: list[tuple] = []

    def look(self) -> None:
        """SCRTO in any shell, here or over the network, writes the settings."""
        self.looked = time.monotonic()
        self.minutes, self.saver = settings.timeout(), settings.saver()
        self.locks = settings.lock()

    @property
    def hides(self) -> bool:
        """Is the DM's own picture off the screen?"""
        return self.dark or self.line is not None

    def stir(self) -> None:
        """Something happened: count from now, and show the DM's picture."""
        self.since = time.monotonic()
        if self.dark:
            self.wake()
        if self.line:
            self.line = None
            self.dm.dirty = True

    def takes(self, ev: pygame.event.Event) -> bool:
        """Look at an event before the DM does.  True if it only brought the
        picture back: nobody can see what a key typed in the dark would do."""
        if ev.type not in _INPUT or (ev.type == pygame.MOUSEMOTION and not any(ev.rel)):
            return False
        if self.hides:
            if (
                ev.type in (pygame.KEYUP, pygame.MOUSEBUTTONUP)
                or time.monotonic() - self.asked < SETTLE
            ):
                # still from typing SAVER
                return ev.type not in (pygame.KEYUP, pygame.MOUSEBUTTONUP)
            self.stir()
            self.woke_by = ev.key if ev.type == pygame.KEYDOWN else None
            return True
        self.stir()
        if self.woke_by is not None:
            if ev.type == pygame.TEXTINPUT or (
                ev.type == pygame.KEYDOWN and ev.key == self.woke_by
            ):
                return True  # what that key types, and its repeats
            if ev.type in (pygame.KEYDOWN, pygame.KEYUP):
                self.woke_by = None
        return False

    def tick(self) -> None:
        """Is it time?  In a window the desktop looks after its own screen."""
        dm, now = self.dm, time.monotonic()
        before, self.windows = (
            self.windows,
            [(id(w), w.icon, w.hidden, tuple(dm.box(w))) for w in dm.stack],
        )
        if [w for w in before if w in self.windows] != self.windows:
            self.stir()  # one was made, popped, moved or grown; not: closed
        if now - self.looked >= 1:
            self.look()
        if dm.reopen is None or dm.away:
            self.since = now
        idle = (now - self.since) / 60
        if self.dark:
            if not self.minutes:
                self.stir()
        elif self.minutes and idle >= self.minutes:
            self.sleep()
        elif self.line is None and self.saver and idle >= self.until_saver():
            self.start_line()
        if self.hides and self.locks and dm.proved and now - self.hidden_at >= GRACE:
            dm.lock()
        if self.line and now - self.drawn >= STEP:
            self.drawn = now
            self.line.step()
            self.line.draw(pygame.display.get_surface())
            pygame.display.flip()

    def start_saver(self) -> None:
        self.look()
        self.start_line()
        self.asked = self.hidden_at
        self.hidden_at -= GRACE  # whoever types SAVER is leaving

    def start_line(self) -> None:
        self.hidden_at = time.monotonic()
        self.line = TrailingLine(pygame.display.get_surface().get_size())
        self.forget_password()

    def until_saver(self) -> int:
        return min(self.saver, LOCKED_FOR) if self.dm.state == 'locked' else self.saver

    def forget_password(self) -> None:
        """Half of one, left behind, would spoil the next."""
        if self.dm.state == 'locked':
            self.dm.clear_dm_line()

    def until_step(self) -> float:
        """Seconds until the line moves on."""
        return max(0.0, self.drawn + STEP - time.monotonic()) if self.line else 1.0

    def sleep(self) -> None:
        if not self.hides:
            self.hidden_at = time.monotonic()
        self.forget_password()
        self.dark, self.line = True, None
        surface = pygame.display.get_surface()
        for _ in range(2):  # both of the display's buffers
            surface.fill((0, 0, 0))
            pygame.display.flip()
        lights(False)
        time.sleep(0.05)  # let the last picture reach the screen
        self.no_signal = signal(self.output, False)

    def wake(self) -> None:
        self.dark = False
        self.dm.dirty = True
        if self.no_signal:
            from .screen import listen

            self.no_signal = False
            if not signal(self.output, True):  # opening the display again starts it too
                pygame.display.quit()
                pygame.display.init()
                self.dm.take_display(self.dm.reopen())
                listen()
        lights(True)

    @property
    def output(self):
        return self.dm.shown.output if self.dm.shown else None
