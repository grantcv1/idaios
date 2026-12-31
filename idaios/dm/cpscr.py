"""CPSCR: what is on the screen, as a picture in a file.

Aegis wrote a GMF or GPR file, which only Apollo's own programs could read.  A
PNG file can be printed with PRF, mailed, and put on a web page.
"""

from __future__ import annotations

import os
import sys

import pygame

from .. import screens
from .viewer import enlarged


def picture(dm, inverse: bool = False) -> pygame.Surface:
    """The screen as it is seen: upright, whatever way the panel is built in, and
    as large as on the screen, dot for dot."""
    dm.draw()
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
        os.replace(unfinished, path)
    except BaseException:
        if os.path.exists(unfinished):
            os.unlink(unfinished)
        raise
