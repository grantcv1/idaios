"""Pictures of the screen, as CPSCR leaves them: what they are called and where they are.

Shared by the DM, which makes them, and the shell, which may have no display.
"""

from __future__ import annotations

import os
import time

from .aegis import names
from .aegis.node import local_node

FOLDER = 'screens'
ENDING = '.png'


def folder() -> str:
    """Where a picture without a name goes: in the home that every node shares, so
    that a picture of one node's screen is at once within reach of the others."""
    try:
        home = names.account_home()
    except OSError:
        home = os.path.expanduser('~')  # the home's node is off: the one on this node
    return os.path.join(home, FOLDER)


def own_name() -> str:
    """A name for a picture that was given none: of which node, and when."""
    at = time.strftime('%Y%m%d_%H%M%S')
    return os.path.join(folder(), f'screen_{local_node().id}_{at}{ENDING}')


def with_type(path: str) -> str:
    return path if path.lower().endswith(ENDING) else path + ENDING


def short(path: str) -> str:
    """Its name for the DM line, which on a small screen has little room."""
    home = os.path.dirname(folder())
    if path.startswith(home + '/'):
        return '~' + path[len(home) :]
    return names.to_aegis(path)


def newest() -> str | None:
    """The last picture in the folder."""
    try:
        found = [e for e in os.scandir(folder()) if e.name.endswith(ENDING) and e.is_file()]
    except OSError:
        return None
    return max(found, key=lambda e: e.stat().st_mtime).path if found else None
