"""A browser that runs a page's JavaScript out of sight, for BROWSE.

An extension.  Chrome and those made from it can load a page without a window, wait until
its programs have done their work, and write down the page that came of it.  It is started
for one page and has a profile of its own, so it knows nothing of your browser: no log-ins,
no cookies, no history.
"""

from __future__ import annotations

import os
import pwd
import shutil
import tempfile

from .. import wsl
from ..aegis import names
from .document import DocumentError

LINUX = ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge')
NEEDS = 'BROWSE needs Chromium or Chrome here: run install/install.sh --chromium (HELP BROWSE)'
SNAPS = '/snap/bin'  # not in PATH until the log-in after the first snap

SWITCHES = (
    '--headless',
    # The page's own clock: waiting costs no time, except for what is fetched.
    '--virtual-time-budget=10000',
    '--window-size=1280,4000',  # many pages only fill in what is in view
    '--blink-settings=imagesEnabled=false',  # the window fetches them itself
    '--no-first-run',
    '--disable-extensions',
    '--disable-sync',
    '--deny-permission-prompts',
    '--mute-audio',
)


def found() -> str:
    """The browser's name, or '' if there is none.  On a PC any Windows will do: Edge
    comes with it."""
    here = next((path for path in map(_which, LINUX) if path), '')
    return here or ('windows' if wsl.here() else '')


def _which(name: str) -> str:
    return shutil.which(name) or shutil.which(name, path=SNAPS) or ''


def _home() -> str:
    """The account's home on this node, which is where a snap keeps its files."""
    return pwd.getpwuid(os.getuid()).pw_dir


def _is_snap(path: str) -> bool:
    # Ubuntu's chromium-browser is a script that starts the snap
    return path.startswith(SNAPS + '/') or (
        path.endswith('/chromium-browser') and bool(shutil.which('chromium', path=SNAPS))
    )


def profile() -> tempfile.TemporaryDirectory:
    """A new folder for one page.  A snap has a /tmp of its own that only root can clear,
    so there the folder is in the one place that both it and we can write in."""
    place = None
    if _is_snap(found()):
        place = os.path.join(_home(), 'snap/chromium/common')
        os.makedirs(place, exist_ok=True)
    return tempfile.TemporaryDirectory(
        prefix='idaios-browser-', dir=place, ignore_cleanup_errors=True
    )


def file_address(path: str) -> str:
    """A file here, as the browser has to be asked for it."""
    if found() == 'windows':
        path = wsl.windows_name(path).replace('\\', '/')
        return 'file:' + names.file_address(path if path.startswith('//') else f'/{path}')[7:]
    if _is_snap(found()) and not _in_home(path):
        raise DocumentError(
            "can't be read by Chromium, which as a snap sees only your home on this node, "
            'without hidden files.  CV shows it'
        )
    return names.file_address(path)


def _in_home(path: str) -> bool:
    below = os.path.relpath(os.path.realpath(path), os.path.realpath(_home()))
    return not any(part.startswith('.') for part in below.split(os.sep))


def command(address: str, folder: str) -> list[str]:
    """What writes the page to standard output.  ``folder`` is for its profile, which
    a browser in Windows doesn't use: it is slow on Linux's files, and makes its own."""
    name = found()
    if name == 'windows':
        return wsl.browser(SWITCHES, address)
    # A snap doesn't start with $HOME outside /home, such as one on another node.
    start = ['env', '-C', '/', f'HOME={_home()}'] if _is_snap(name) else []
    return [*start, name, *SWITCHES, f'--user-data-dir={folder}', '--dump-dom', address]
