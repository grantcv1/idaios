"""CPSCR: what is on the screen, as a picture in a file.

Aegis wrote a GMF or GPR file, which only Apollo's own programs could read.  A
PNG file can be printed with PRF, mailed, and put on a web page.
"""

from __future__ import annotations

import os
import struct
import sys
import zlib

import pygame

from .. import __version__, screens
from .viewer import enlarged


def picture(dm, inverse: bool = False) -> pygame.Surface:
    """The screen as it is seen: upright, whatever way the panel is built in, and
    as large as on the screen, dot for dot.  It has the name IdaiOS at the bottom, which
    the screen hasn't, so that nobody takes it for a picture of an Apollo."""
    dm.signed = True
    try:
        dm.draw()
    finally:
        dm.signed = False
    dm.dirty = True  # the display itself still has the picture from before
    pic = enlarged(dm).copy()  # it may be the one that is drawn on
    if inverse:
        turned = pygame.Surface(pic.get_size())
        turned.fill((255, 255, 255))
        turned.blit(pic, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        pic = turned
    return pic


def save_here(pic: pygame.Surface, name: str) -> None:
    """In the home on this node, when the session ends before the usual one has answered."""
    folder = os.path.expanduser(f'~/{screens.FOLDER}')
    try:
        os.makedirs(folder, exist_ok=True)
        save(pic, os.path.join(folder, name))
    except (OSError, pygame.error) as exc:
        sys.stderr.write(f'dm: the picture {name} is lost: {exc}\n')


def save(pic: pygame.Surface, path: str) -> None:
    """Whole or not at all: somebody may be waiting for the file to appear."""
    unfinished = f'{path}.{os.getpid()}.png'  # the end tells pygame what to write
    try:
        pygame.image.save(pic, unfinished)
        sign(unfinished)
        os.replace(unfinished, path)
    except BaseException:
        if os.path.exists(unfinished):
            os.unlink(unfinished)
        raise


def sign(path: str) -> None:
    """Say in the PNG file too what made it, where programs that show details look."""
    with open(path, 'rb') as f:
        png = f.read()
    body = b'tEXtSoftware\0' + f'IdaiOS {__version__}'.encode('ascii')
    chunk = struct.pack('>I', len(body) - 4) + body + struct.pack('>I', zlib.crc32(body))
    end = 8 + 25  # the signature and IHDR, which is always first and as long as this
    with open(path, 'wb') as f:
        f.write(png[:end] + chunk + png[end:])
