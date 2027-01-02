"""Key names and key definitions.

Keys carry the names they had on the low-profile Apollo keyboard, so key
definitions look the way they did: ``L5`` is CMD, ``R4`` is EDIT, ``S`` on the
end means shifted and ``^`` in front means Ctrl.  IdaiOS's F1-F12 row carries
those DM keys; the Apollo's own F1-F8 are Ctrl+F1 ... Ctrl+F8.

The numeric keypad has the Apollo's names too, ``NP0`` ... ``NP9``.  Standing on
the left it is the Apollo's left-hand block: a keypad key with no definition of
its own does what the key in ``STANDS_FOR`` does.  F13 to F24, which no PC
keyboard has but a programmable one can send, stand for more DM keys that way.

The definitions themselves are DM commands in ``/SYS/DM/STD_KEYS``; a user's
own, made with KD on the DM line, are kept in ``~/user_data/key_defs``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pygame

from .. import SYS_DIR
from . import script

#: F1..F12 -> the Apollo key whose legends that key carries.
F_ROW = ['L5', 'L1A', 'L2A', 'L3A', 'L1', 'L2', 'L3', 'R2', 'R3', 'R4', 'R5', 'R6']

_KEYS = {
    pygame.K_UP: 'L8',
    pygame.K_DOWN: 'LE',
    pygame.K_LEFT: 'LA',
    pygame.K_RIGHT: 'LC',
    pygame.K_HOME: 'L4',
    pygame.K_END: 'L6',
    pygame.K_PAGEUP: 'LD',
    pygame.K_PAGEDOWN: 'LF',
    pygame.K_INSERT: 'INS',
    pygame.K_DELETE: 'DEL',
    pygame.K_BACKSPACE: 'BS',
    pygame.K_RETURN: 'CR',
    pygame.K_TAB: 'TAB',
    pygame.K_ESCAPE: 'ESC',
    pygame.K_KP0: 'NP0',
    pygame.K_KP1: 'NP1',
    pygame.K_KP2: 'NP2',
    pygame.K_KP3: 'NP3',
    pygame.K_KP4: 'NP4',
    pygame.K_KP5: 'NP5',
    pygame.K_KP6: 'NP6',
    pygame.K_KP7: 'NP7',
    pygame.K_KP8: 'NP8',
    pygame.K_KP9: 'NP9',
    pygame.K_KP_PERIOD: 'NP.',
    pygame.K_KP_DIVIDE: 'NP/',
    pygame.K_KP_MULTIPLY: 'NP*',
    pygame.K_KP_MINUS: 'NP-',
    pygame.K_KP_PLUS: 'NP+',
    pygame.K_KP_ENTER: 'NPE',
    pygame.K_PRINTSCREEN: 'PRTSC',
    pygame.K_PAUSE: 'PAUSE',
    pygame.K_SCROLLLOCK: 'SCROLL',
    pygame.K_MENU: 'MENU',
}
_SCANCODE = 1 << 30  # SDL's code for a key without a character
_KEYS[_SCANCODE | 154] = 'PRTSC'  # what the Linux console calls Print Screen
_KEYS[_SCANCODE | 101] = 'MENU'  # what most keyboards send for it
#: pygame names only F1 to F15, so these go by scancode.
_KEYS.update({_SCANCODE | (104 + n): f'F{13 + n}' for n in range(12)})

#: Keys that may also type something, which is not wanted when they are DM keys.
KEYPAD = {k for k, name in _KEYS.items() if name.startswith('NP')}

#: What a key does when neither STD_KEYS nor the user defines it: the same as this one.
STANDS_FOR = {
    # where the Apollo had them: L4 L5 L6 / L7 L8 L9 / LA LB LC / LD LE LF
    'F17': 'L4',
    'NP/': 'L5',
    'NP*': 'L6',
    'NP7': 'L7',
    'NP8': 'L8',
    'NP9': 'L9',
    'NP4': 'LA',
    'NP5': 'LB',
    'NP6': 'LC',
    'NP1': 'LD',
    'NP2': 'LE',
    'NP3': 'LF',
    # around them, the rest of the left-hand block
    'NP0': 'L1',
    'NP.': 'L3',
    'NP-': 'L3A',
    'NP+': 'L1A',
    'NPE': 'L2A',
    'F18': 'L2',
    # the keypad's top row and macro keys, once they are programmed
    'F13': 'R3',
    'F14': 'R4',
    'F15': 'R5',
    'F16': 'R6',
    'F19': 'R1',
    'F24': 'R2',
}

#: Legends people may use in KD instead of the names above.
LEGENDS = {
    'CMD': 'L5',
    'SHELL': 'L5S',
    'COPY': 'L1A',
    'CUT': 'L1AS',
    'PASTE': 'L2A',
    'UNDO': 'L2AS',
    'REDO': 'L3S',
    'GROW': 'L3A',
    'MOVE': 'L3AS',
    'MARK': 'L1',
    'AGAIN': 'R2',
    'READ': 'R3',
    'EDIT': 'R4',
    'SAVE': 'R4S',
    'EXIT': 'R5',
    'ABORT': 'R5S',
    'HOLD': 'R6',
    'HELP': 'R6S',
    'POP': 'R1',
}

#: Enough to work with if STD_KEYS is missing or damaged.
FALLBACK = {
    'CR': 'en',
    'BS': 'ee',
    'DEL': 'ed',
    'L5': 'tdm',
    'L5S': 'cp',
    'ESC': 'ti',
    'L8': 'au',
    'LE': 'ad',
    'LA': 'al',
    'LC': 'ar',
    'L4': 'tl',
    'L6': 'tr',
    'LD': 'pp -.5',
    'LB': 'tn',
    'LF': 'pp .5',
    'R4S': 'pw',
    'R5': 'pw;wc -q',
    'R5S': 'wc -q',
}


_DECORATED = re.compile(r'(\^?)(.+?)(S?)')


def key_name(key: int, mod: int, scancode: int = 0) -> str | None:
    """The Apollo name of a key press, or None for one that just types."""
    if key in (0, _SCANCODE):  # X11 has no symbol for F19 and F24
        key = _SCANCODE | scancode
    shift = bool(mod & pygame.KMOD_SHIFT)
    ctrl = bool(mod & pygame.KMOD_CTRL)
    if pygame.K_F1 <= key <= pygame.K_F12:
        n = key - pygame.K_F1
        if ctrl:
            return f'F{n + 1}' + ('S' if shift else '') if n < 8 else {8: 'F0', 9: 'F9'}.get(n)
        return F_ROW[n] + ('S' if shift else '')
    name = _KEYS.get(key)
    if name:
        return ('^' if ctrl else '') + name + ('S' if shift else '')
    if ctrl and 32 < key < 127:
        return '^' + chr(key).upper()
    return None


def is_print_screen(key: int) -> bool:
    return _KEYS.get(key) == 'PRTSC'


def canonical(name: str) -> str:
    """A key name as typed in KD.  Single printable characters keep their case."""
    if len(name) == 1:
        return name
    up = name.upper()
    return LEGENDS.get(up, up)


def std_keys_path() -> Path:
    return SYS_DIR / 'DM' / 'STD_KEYS'


def user_keys_path() -> Path:
    return Path(os.path.expanduser('~')) / 'user_data' / 'key_defs'


def _read(path: Path) -> tuple[dict[str, str], str]:
    """The definitions in a file, up to the first mistake, and a complaint or ''."""
    found: dict[str, str] = {}
    try:
        text = script.strip_comments(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        return found, f'?(dm) cannot read {path.name}: {exc}'
    i = 0
    try:
        while True:
            cmd, i = script.next_command(text, i)
            if cmd is None:
                return found, ''
            if cmd.name != 'KD' or len(cmd.args) != 2:
                raise script.ScriptError('only KD ... KE lines belong here')
            found[canonical(cmd.args[0])] = cmd.args[1]
    except script.ScriptError as exc:
        return found, f'?(dm) {path.name}: {exc}'


class KeyTable:
    def __init__(self) -> None:
        self.defs: dict[str, str] = {}
        self.user: dict[str, str] = {}
        self.standard: dict[str, str] = {}  # as they come, before the user's

    def get(self, name: str) -> str | None:
        """What a key does.  An empty definition takes the key's own away."""
        if name in self.defs:
            return self.defs[name] or None
        m = _DECORATED.fullmatch(name)
        if m and m.group(2) in STANDS_FOR:
            return self.get(m.group(1) + STANDS_FOR[m.group(2)] + m.group(3))
        return None

    def load(self) -> str:
        """Read the standard and the user's definitions.  Returns a complaint or ''."""
        problem = ''
        self.defs = dict(FALLBACK)
        self.user = {}
        for path, into in ((std_keys_path(), None), (user_keys_path(), self.user)):
            if into is not None:
                self.standard = dict(self.defs)
            try:
                found, wrong = _read(path)
            except FileNotFoundError:
                if into is None:
                    problem = '?(dm) /SYS/DM/STD_KEYS is missing; only the basic keys work'
                continue
            problem = wrong or problem
            self.defs.update(found)
            if into is not None:
                into.update(found)
        return problem

    def define(self, name: str, body: str, keep: bool) -> None:
        self.defs[name] = body
        if keep:
            p = user_keys_path()
            try:
                found, wrong = _read(p)
            except FileNotFoundError:
                found, wrong = {}, ''
            if not wrong:  # SYHDIR may have brought other definitions since log-in
                self.user = found
                self.defs.update({**found, name: body})
            self.user[name] = body
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                '# Your key definitions.  KD on the DM line writes this file.\n'
                + ''.join(
                    f"kd '{k}' {script.escape_definition(v)} ke\n"
                    for k, v in sorted(self.user.items())
                ),
                encoding='utf-8',
            )
