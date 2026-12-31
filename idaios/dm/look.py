"""Colors, fonts and small pictures that the screen is drawn with."""

from __future__ import annotations

from dataclasses import dataclass, replace

import pygame
import pygame.freetype


@dataclass
class Palette:
    desktop: tuple
    windows: tuple  # (border and legend, pad) for each new window in turn
    pad: tuple
    text: tuple
    legend_text: tuple
    cmd_pad: tuple
    cmd_border: tuple
    out_border: tuple
    msg_border: tuple
    cursor: tuple
    mark: tuple  # marked text, and the label of the icon the cursor is on
    clock: tuple = ((0, 0, 0), (255, 255, 255))  # the clock's hands and its face
    led: tuple = ((0, 0, 0), (255, 255, 255))  # the calculator's display and its digits


COLOR = Palette(
    desktop=(0, 0, 0),
    windows=(
        ((0x2A, 0x7A, 0x7A), (0xDB, 0xE8, 0xC9)),
        ((0x9A, 0x54, 0x12), (0xF2, 0xEA, 0xD0)),
        ((0x5F, 0x45, 0x96), (0xE6, 0xE1, 0xEE)),
        ((0x2D, 0x5D, 0x9A), (0xFB, 0xFB, 0xE6)),
        ((0x3D, 0x7A, 0x3D), (0xE9, 0xF6, 0xC8)),
        ((0x9A, 0x2D, 0x2D), (0xF4, 0xE2, 0xD6)),
    ),
    pad=(0xDB, 0xE8, 0xC9),
    text=(0x1B, 0x1B, 0x1B),
    legend_text=(255, 255, 255),
    cmd_pad=(0xF2, 0xEA, 0xD0),
    cmd_border=(0x9A, 0x54, 0x12),
    out_border=(0x2A, 0x7A, 0x7A),
    msg_border=(0x5F, 0x45, 0x96),
    cursor=(0x22, 0x2A, 0xB0),
    mark=(0x1B, 0x1B, 0x1B),
    led=((0x1C, 0x04, 0x06), (0xFF, 0x45, 0x35)),
)
MONO = Palette(
    desktop=(0, 0, 0),
    windows=(((0, 0, 0), (255, 255, 255)),),
    pad=(255, 255, 255),
    text=(0, 0, 0),
    legend_text=(255, 255, 255),
    cmd_pad=(255, 255, 255),
    cmd_border=(255, 255, 255),
    out_border=(255, 255, 255),
    msg_border=(255, 255, 255),
    cursor=(0, 0, 0),
    mark=(0, 0, 0),
)
#: Where a picture goes while the screen is drawn small, to be enlarged later.  The dots of
#: the picture itself go there after that.
HOLE = (255, 0, 254)

BLACK, GREY, WHITE = (0, 0, 0), (0xA8, 0xA8, 0xA8), (255, 255, 255)


def black_and_white(inv: bool = True, bgc: bool = False) -> Palette:
    """The screen after MONO.  ``inv`` is black on white windows, as Aegis had
    them unless told INV -OFF; ``bgc`` a grey desktop, not a black one."""
    p = MONO
    if not inv:
        p = Palette(
            desktop=BLACK,
            windows=((WHITE, BLACK),),
            pad=BLACK,
            text=WHITE,
            legend_text=BLACK,
            cmd_pad=BLACK,
            cmd_border=WHITE,
            out_border=WHITE,
            msg_border=WHITE,
            cursor=WHITE,
            mark=WHITE,
            clock=(WHITE, BLACK),
            led=(WHITE, BLACK),
        )
    elif bgc:  # white boxes on grey need a line around them
        p = replace(p, cmd_border=BLACK, out_border=BLACK, msg_border=BLACK)
    return replace(p, desktop=GREY) if bgc else p


# The cursor's flash, in seconds, as measured on a film of an HP Apollo 425t
# running SR10.4: shown for one second, gone for half of one.
CURSOR_ON, CURSOR_OFF = 1.0, 0.5


#: The DM's alarm: a program wrote to a window that is partly out of sight.
BELL = (
    '...#...',
    '..###..',
    '.#####.',
    '.#####.',
    '.#####.',
    '.#####.',
    '#######',
    '.......',
    '...#...',
)


class BitmapFont:
    """An X11 bitmap font (PCF) drawn pixel for pixel through FreeType."""

    def __init__(self, path: str) -> None:
        self.ft = pygame.freetype.Font(path, 0)
        sizes = self.ft.get_sizes()
        if sizes:
            _, height, width, _, _ = sizes[0]
            self.ft.size = (sizes[0][3], sizes[0][4]) if sizes[0][3] else height
            self.w, self.h = width, height
        else:  # pragma: no cover - scalable fallback
            self.ft.size = 13
            self.w, self.h = 7, 13
        self.ft.antialiased = False
        self.ft.pad = True
        self.ft.origin = False

    def draw(
        self,
        surf: pygame.Surface,
        x: int,
        y: int,
        text: str,
        color,
        bold: BitmapFont | None = None,
    ) -> None:
        if text:
            (bold or self).ft.render_to(surf, (x, y), text, color)


#: The mouse pointer, dot by dot.  A polygon this small comes out bent and
#: pinched, which shows as soon as SCALE makes the dots bigger.
ARROW = (
    '..........#',
    '.........##',
    '........#o#',
    '.......#oo#',
    '......#ooo#',
    '.....#oooo#',
    '....#ooooo#',
    '...#oooooo#',
    '..#ooooooo#',
    '.#oooooooo#',
    '#####ooooo#',
    '....#oo#oo#',
    '...#oo#.#o#',
    '...#oo#..##',
    '..#oo#....#',
    '..#oo#.....',
    '...##......',
)
