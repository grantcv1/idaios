"""A browser that runs a page's JavaScript out of sight, for BROWSE.

An extension.  Chrome and those made from it can load a page without a window, wait until
its programs have done their work, and write down the page that came of it.  It is started
for one page and has a profile of its own, so it knows nothing of your browser: no log-ins,
no cookies, no history.
"""

from __future__ import annotations

import shutil

from .. import wsl
from ..aegis import names

LINUX = ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge')
NEEDS = 'BROWSE needs Google Chrome or Chromium on this node (HELP BROWSE)'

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
    here = next((name for name in LINUX if shutil.which(name)), '')
    return here or ('windows' if wsl.here() else '')


def file_address(path: str) -> str:
    """A file here, as the browser has to be asked for it."""
    if found() == 'windows':
        path = wsl.windows_name(path).replace('\\', '/')
        return 'file:' + names.file_address(path if path.startswith('//') else f'/{path}')[7:]
    return names.file_address(path)


def command(address: str, profile: str) -> list[str]:
    """What writes the page to standard output.  ``profile`` is a folder for it, which
    a browser in Windows doesn't use: it is slow on Linux's files, and makes its own."""
    name = found()
    if name == 'windows':
        return wsl.browser(SWITCHES, address)
    return [name, *SWITCHES, f'--user-data-dir={profile}', '--dump-dom', address]
