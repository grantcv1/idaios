"""SYHDIR: make a user's homes on two nodes the same.

* :mod:`.look`     what is in a home, and what in it belongs to the node alone
* :mod:`.plan`     what has to be done, which touches nothing
* :mod:`.carry`    doing it
* :mod:`.history`  what the two had in common the last time
* :mod:`.letters`  the mailbox, whose files are numbered on each node by itself

Three rules keep files from being lost:

* Without a history that both homes have, nothing is deleted.  A file that is on one side
  only may be new there or deleted on the other, and only the history tells.  A home that was
  emptied, replaced or restored doesn't have it.
* Every file is written beside the home's own, and put in place whole.  Before that, and
  before a file is deleted, it is looked at again: has somebody changed it in the meantime?
* The history is written last.  When a node goes away in the middle, the old one still holds,
  and what was done by then is simply found to be the same the next time.
"""

from __future__ import annotations

import errno
import os
from dataclasses import dataclass, field
from typing import NamedTuple

from ..net import mount

#: Where SYHDIR keeps its own files, in each home.  Nothing in user_data is carried.
OWN = 'user_data/syhdir'

#: The disk, and so every file after this one.
_DISK = (errno.ENOSPC, errno.EDQUOT, errno.EROFS)


class HomesError(Exception):
    """The whole run ends here, and the person should be told why."""


class Thing(NamedTuple):
    """One object in a home."""

    kind: str  # "f", "d" or "l"
    size: int = 0
    when: int = 0  # modified, in whole seconds: sshfs knows no more
    to: str = ''  # where a link leads, the same for both homes
    mode: int = 0
    text: str = ''  # what the link says


@dataclass
class Home:
    node: str
    top: str  # its Linux path on the node where this runs
    path: str  # and on its own
    far: bool = False
    clock: int = 0  # what time its node had when the look at it began
    things: dict[str, Thing] = field(default_factory=dict)
    #: Directories that stay as they are, with the reason if the person should know it.
    closed: dict[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f'//node_{self.node}'

    def at(self, rel: str) -> str:
        return os.path.join(self.top, rel)


def check(homes: list[Home], exc: OSError) -> None:
    """Something failed.  If it wasn't about that one file, everything stops."""
    if exc.errno in _DISK:
        raise HomesError(os.strerror(exc.errno).lower()) from None
    for home in homes:
        if home.far and (problem := mount.problem_with(home.node)):
            raise HomesError(problem) from None
