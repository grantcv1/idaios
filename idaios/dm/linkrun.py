"""Action links: a link to a command runs it, and a link to a layout of windows opens them.
The menu of links and the tree show what any other link leads to.

An extension.  Only links do this: a script or a layout itself is shown, like any file.
"""

from __future__ import annotations

import os

from .. import SYS_DIR
from ..aegis import names
from .savewin import is_layout


def verb_for(path: str) -> str:
    """The DM command for a name that was picked: CPO, CMDF or CV.  No other node is asked."""
    if names.leads_away(os.path.dirname(path)) or not os.path.islink(path):
        return 'cv'
    place = names.real(path)
    commands = (os.path.expanduser('~/com'), str(SYS_DIR / 'COM'))
    if os.path.dirname(place) in map(names.real, commands):
        return 'cpo'
    return 'cmdf' if not names.leads_away(place) and is_layout(place) else 'cv'
