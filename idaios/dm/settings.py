"""IdaiOS screen settings that stick: ``~/user_data/dm/settings``.

A plain text file of ``name = value`` lines, written when you use the DM's SCALE, FONT,
STATUS, SAVER, KEYCARD or PAPER commands or the shell's SCRTO and WIRE, and read when ``dm`` starts.
Command-line options and the IDAIOS_SCALE / IDAIOS_FONT environment variables win over it.
"""

from __future__ import annotations

import os
from pathlib import Path

#: Minutes, when nobody has said otherwise.  Aegis turned the display off after
#: 15; half an hour leaves the moving line some time first.
TIMEOUT = 30
SAVER = 10


def path() -> Path:
    return Path(os.path.expanduser('~')) / 'user_data' / 'dm' / 'settings'


def load(screen: str | None = None) -> dict[str, str]:
    """All settings; with ``screen``, only that screen's own values (written
    as ``scale@hdmi-a-1 = 1``), so a choice made on the uConsole's panel
    doesn't follow you to a monitor."""
    raw = _read()
    if screen is None:
        return raw
    tail = '@' + screen.lower()
    return {k[: -len(tail)]: v for k, v in raw.items() if k.endswith(tail)}


def save(screen: str | None = None, **values: str) -> None:
    cur = _read()
    suffix = '@' + screen.lower() if screen else ''
    cur.update({k + suffix: str(v) for k, v in values.items()})
    _write(cur)


def timeout() -> int:
    """Minutes without input until the display is turned off; 0 is never."""
    return _minutes('timeout', TIMEOUT)


def saver() -> int:
    """Minutes without input until the screen saver starts; 0 is never."""
    return _minutes('saver', SAVER)


def lock() -> bool:
    """Does it take the password to get the screen back?"""
    return _read().get('lock') != 'off'


def cable_messages() -> bool:
    """Does the DM say who leaves the cable, and who joins it?"""
    return _read().get('cable') != 'off'


def white_paper() -> bool:
    """Are documents on white paper, and not on the color of their pad?"""
    return _read().get('paper') == 'white'


def key_card() -> tuple[tuple[str, ...], float, str]:
    """The keys that bring the key card up when they are held, the seconds that
    takes (0: the usual time for each key), and which keypad has a card as well:
    '' for none."""
    raw = _read()
    said = raw.get('keycard', 'ctrl shift').upper().split()
    try:
        wait = float(raw.get('keycardwait', '0'))
    except ValueError:
        wait = 0.0
    pad = raw.get('keycardpad', '')
    return (
        tuple(k for k in ('CTRL', 'SHIFT', 'ALT') if k in said),
        wait if 0 < wait <= 10 else 0.0,
        pad if pad in ('on', 'k0') else '',
    )


def _minutes(name: str, usual: int) -> int:
    said = _read().get(name, '')
    if said == 'none':
        return 0
    return int(said) if said.isdecimal() and int(said) else usual


def _read() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = path().read_text()
    except OSError:
        return out
    for line in text.splitlines():
        line = line.split('#', 1)[0]
        if '=' in line:
            k, v = line.split('=', 1)
            out[k.strip().lower()] = v.strip()
    return out


def _write(cur: dict[str, str]) -> None:
    p = path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            '# IdaiOS screen settings (SCALE, FONT, STATUS, SAVER, KEYCARD, PAPER, SCRTO and WIRE write this)\n'
            + ''.join(f'{k} = {v}\n' for k, v in sorted(cur.items()))
        )
    except OSError:
        pass  # a full or read-only disk: the setting holds until dm ends
