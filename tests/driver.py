"""Driving the DM the way a person does: keys, typed text and the mouse."""

import time

import pygame
import pygame.freetype

from idaios.dm import status

SHIFT, CTRL = pygame.KMOD_SHIFT, pygame.KMOD_CTRL


F = {n: getattr(pygame, f'K_F{n}') for n in range(1, 13)}


class Driver:
    def __init__(self, dm):
        self.dm = dm

    def key(self, k, mod=0, times=1):
        for _ in range(times):
            self.dm.handle(
                pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode='', scancode=0)
            )
        self.dm.draw()

    def ctrl(self, ch):
        self.key(ord(ch), CTRL)

    def type(self, text):
        self.dm.handle(pygame.event.Event(pygame.KEYUP, key=0, mod=0, unicode='', scancode=0))
        for i, part in enumerate(text.split('\n')):
            if i:
                self.key(pygame.K_RETURN)
            for ch in part:
                self.dm.handle(pygame.event.Event(pygame.TEXTINPUT, text=ch))

    def cmd(self, line):
        """CMD, a line, Return."""
        self.key(F[1])
        self.type(line + '\n')

    @property
    def lines(self):
        return self.dm.cur.active.pad.lines

    @property
    def at(self):
        v = self.dm.cur.active
        return v.line, v.col

    def wait(self, cond, timeout=10.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.dm.pump()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def prompt(self):
        t = self.dm.transcript

        def back() -> bool:
            # A line typed before the shell reads is sent later, so look at this each time
            sent = self.dm.cur._sent_at
            return (
                t.partial_text in ('$ ', 'OPD> ')
                and not self.dm.cur.waiting
                and (sent is None or t.total > sent[0])
            )

        return self.wait(back)


def make(tmp_path, monkeypatch, size=(1280, 1024), **kw):
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('IDAIOS_NODE_ID', '4e0')
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager

    return Driver(DisplayManager(pygame.display.set_mode(size), require_login=False, **kw))


UCONSOLE = {
    'size': (720, 1280),
    'rotation': 90,
    'scale': 'auto',
    'fullscreen': True,
    'screen_name': 'DSI-1',
}


class Mouse:
    def __init__(self, drv):
        self.dm = drv.dm

    def _ev(self, kind, xy, **kw):
        self.dm.handle(pygame.event.Event(kind, pos=xy, **kw))
        self.dm.draw()

    def down(self, xy, button=1):
        self._ev(pygame.MOUSEBUTTONDOWN, xy, button=button)

    def move(self, xy):
        self._ev(pygame.MOUSEMOTION, xy, rel=(0, 0), buttons=(1, 0, 0))

    def up(self, xy, button=1):
        self._ev(pygame.MOUSEBUTTONUP, xy, button=button)

    def click(self, xy, button=1):
        self.down(xy, button)
        self.up(xy, button)

    def drag(self, a, b):
        self.down(a)
        self.move(a)
        self.move(b)
        self.up(b)


def ink(dm):
    """How many dots of text are in the output window."""
    dm.draw()
    r = dm.strip_cells()[2].inflate(-4, -4)
    return sum(
        dm.screen.get_at((x, y))[:3] == dm.pal.text
        for x in range(r.x, r.right)
        for y in range(r.y, r.bottom)
    )


def later(dm, seconds=status.EVERY + 6):
    dm.said_at -= seconds
    dm.dirty = False
    dm.pump()
