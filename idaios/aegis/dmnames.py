"""DM commands typed at the $ prompt: what to say.

In Aegis the shell works on things and the DM on the screen, and each command has one
place.  A shell reaches the DM's through XDMC.  Aegis only had no such name in the shell;
saying where the command is instead is ours.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import TYPE_CHECKING

from . import names, wild

if TYPE_CHECKING:
    from .shell import Shell

#: Those that worked at the $ prompt until 0.69, with their long names.  A Linux program
#: with one of these names (xdg-utils has a "browse") is not what somebody is after.
MOVED = {
    'ASIDE': 'ASIDE',
    'BROWSE': 'BROWSE',
    'CALC': 'CALCULATOR',
    'CE': 'CREATE_EDIT',
    'CLOCK': 'CLOCK',
    'CV': 'CREATE_VIEW',
    'KEYCARD': 'KEY_CARD',
    'LO': 'LOG_OFF',
    'SAVER': 'SCREEN_SAVER',
    'SCALE': 'SCALE',
    'SHUT': 'SHUT',
    'STATUS': 'STATUS',
}
_LONG = {long: name for name, long in MOVED.items()}
#: Those that leave the DM.
_LEAVE = {'ASIDE', 'EX', 'LO', 'SHUT'}
#: Those that take one name.
_ONE_NAME = {'BROWSE', 'CE', 'CV'}
#: Where Linux keeps its own programs.  Anything else on the search rules is yours.
_LINUX = ('/usr/', '/bin/', '/sbin/', '/snap/', '/mnt/')


def moved(name: str) -> str:
    """The short name of a command that is the DM's alone, or ''."""
    name = name.upper()
    return name if name in MOVED else _LONG.get(name, '')


def is_linux(path: str) -> bool:
    return os.path.realpath(path).startswith(_LINUX)


def linux_link_refuses(args: Sequence[str]) -> bool:
    """Linux has a LINK too, which takes two names of files.  With fewer it only complains, so
    then the DM's was meant, and with a web address too."""
    if any(names.web_address(a) for a in args):
        return True
    return len(args) < 2 and not any(a.startswith('--') for a in args)


def linux_ex_refuses(args: Sequence[str]) -> bool:
    """Linux has an EX too, an old editor that is hard to get out of.  Somebody who means
    that one names a file."""
    return all(a.upper() == '-F' for a in args)


def advice(typed: str, args: Sequence[str], shell: Shell) -> str:
    """Why this DM command doesn't run here, and what to type instead."""
    name = moved(typed) or typed.upper()
    if not shell.under_dm:
        said = f'"{typed}" - is a DM command, and there is no DM here'
        return said + ('.  Ctrl+D ends this shell' if name in ('LO', 'SHUT') else '')
    if shell.remote and name in _LEAVE:
        return (
            f'"{typed}" - is a DM command, for the node you sit at.  Ctrl+Z ends this node\'s shell'
        )
    if name == 'LINK' and any(names.web_address(a) for a in args):
        return f'"{typed}" - is a DM command, for what is in a window.  CRL links to an address'
    if name == 'LINK':
        # XDMC would link this shell's directory
        return (
            f'"{typed}" - is a DM command.  With the cursor in the window that the link is for, '
            'press CMD (F1) and type it'
        )
    return (
        f'"{typed}" - is a DM command.  Press CMD (F1) and type it there, '
        f'or type: {_with_xdmc(typed, name, args)}'
    )


def _with_xdmc(typed: str, name: str, args: Sequence[str]) -> str:
    if name in _ONE_NAME and (len(args) != 1 or args[0].startswith('*') or _wild(args[0])):
        words = ['name']  # XDMC passes on one name, and wildcards as they are
    else:
        words = [for_xdmc(str(a)) for a in args]
    return ' '.join(['xdmc', typed, *words])


def _wild(arg: str) -> bool:
    return getattr(arg, 'wild', wild.has_wildcards(arg))


def for_xdmc(name: str) -> str:
    """A name as it is typed after XDMC and a DM command.  The shell takes off one set of
    quotes, and the DM reads what is left."""
    from .complete import DM_LINE, SHELL, spell

    # The DM's commands put several words together to one name again, with a blank between them
    whole = ' '.join(name.split()) == name and ' -' not in name
    return spell(name if whole and not set(name) & set("'@;") else spell(name, DM_LINE), SHELL)
