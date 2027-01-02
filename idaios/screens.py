"""Pictures of the screen, as CPSCR leaves them: what they are called and where they are.

Shared by the DM, which makes them, and the shell, which may have no display.
"""

from __future__ import annotations

import os
import time

from . import moved
from .aegis import names
from .aegis.node import local_node

FOLDER = 'user_data/screens'
ENDING = '.png'


def folder() -> tuple[str, str]:
    """Where a picture without a name goes: in the home that every node shares, so
    that a picture of one node's screen is at once within reach of the others.  If that
    home can't be reached, in the one on this node, and why."""
    home, why = names.home_to_use()
    try:
        moved.bring(home, 'screens')
    except OSError:
        pass  # older pictures stay where they are, and log-in says why
    return os.path.join(home, FOLDER), why


def own_name() -> str:
    """A name for a picture that was given none: of which node, and when."""
    at = time.strftime('%Y%m%d_%H%M%S')
    return f'screen_{local_node().id}_{at}{ENDING}'


def with_type(path: str) -> str:
    return path if path.lower().endswith(ENDING) else path + ENDING


def short(path: str) -> str:
    """Its name for the DM line, which on a small screen has little room."""
    home = names.account_place()
    if path.startswith(home + '/'):
        return '~' + path[len(home) :]
    return names.to_aegis(path)
