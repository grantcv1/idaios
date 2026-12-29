"""Which Linux programs need the whole screen: those with an entry among the
desktop's applications that doesn't ask for a terminal."""

from __future__ import annotations

import os
import shlex
from pathlib import Path

#: Named in entries only to start something else.
_CARRIERS = {
    'sh',
    'bash',
    'dash',
    'python3',
    'python',
    'perl',
    'env',
    'sudo',
    'pkexec',
    'flatpak',
    'snap',
    'systemctl',
    'xdg-open',
    'gio',
    'gapplication',
    'dbus-send',
}
_TEXT_ONLY = {'--version', '--help', '-h', '-V', '-version', '-help'}


def _folders() -> list[Path]:
    data = os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
    home = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    dirs = [home, *data.split(':'), '/usr/local/share', '/usr/share', '/var/lib/snapd/desktop']
    return [Path(d) / 'applications' for d in dict.fromkeys(dirs) if d]


def _entry(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return out
    inside = False
    for line in lines:
        if line.startswith('['):
            inside = line.strip() == '[Desktop Entry]'
        elif inside and '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            out.setdefault(k.strip(), v.strip())
    return out


def _runs(command: str) -> str:
    """The program that an Exec line starts, or '' if only a part of one."""
    try:
        words = shlex.split(command)
    except ValueError:
        return ''
    if words and os.path.basename(words[0]) == 'env':
        words = words[1:]
        while words and ('=' in words[0] or words[0].startswith('-')):
            words = words[1:]
    if not words:
        return ''
    # "tool subcommand" says nothing about what plain "tool" does
    if len(words) > 1 and not words[1].startswith(('-', '%', '/')):
        return ''
    name = os.path.basename(words[0])
    return '' if name in _CARRIERS else name


def title(name: str) -> str | None:
    """The program's prompt name if it is a desktop program, else None."""
    for folder in _folders():
        try:
            files = sorted(folder.glob('*.desktop'))
        except OSError:
            continue
        for f in files:
            e = _entry(f)
            if (
                e.get('Type', 'Application') == 'Application'
                and e.get('Terminal', '').lower() != 'true'
                and e.get('NoDisplay', '').lower() != 'true'
                and _runs(e.get('Exec', '')) == name
            ):
                return prompt_name(name)
    return None


def prompt_name(name: str) -> str:
    name = os.path.basename(name)
    return name[:1].upper() + name[1:]


def only_prints(args: list[str]) -> bool:
    """``firefox --version`` has nothing to show on a screen."""
    return any(a in _TEXT_ONLY for a in args)
