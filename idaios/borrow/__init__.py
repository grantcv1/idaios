"""The borrowed screen: desktop programs (a browser, say) inside IdaiOS.

As on the Apollo, a big program started from a shell pad borrows the whole
display, Ctrl+E goes back to the DM with the program still running, and Return
on its prompt in the pad brings it up again.

Four parts, each a process of its own:

* ``client``   runs in the pad: the ``Firefox>`` prompt.
* the DM       closes its display, has the other console shown, and opens the
               display again when its own console is back in front.
* ``runner``   runs on that other console as a systemd service, with a log-in
               session of its own (that is what lets it be put aside and
               resumed), and starts Sway with the one program in it.
* ``install/idaios-app-root``  the few steps that need root: starting the
               service and changing consoles.

They meet in a private directory under ``$XDG_RUNTIME_DIR``.
"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path

#: The root half, put there by ``install.sh --apps``.
HELPER = '/usr/local/sbin/idaios-app-root'


def runtime() -> Path:
    base = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    d = Path(base) / 'idaios'
    d.mkdir(mode=0o700, exist_ok=True)
    return d


def request() -> Path:  # what to run: written by the client
    return runtime() / 'app.json'


def screen() -> Path:  # the display and how IdaiOS was using it: written by the DM
    return runtime() / 'screen.json'


def refusal() -> Path:  # why the DM could not lend the display
    return runtime() / 'refused'


def socket_path() -> Path:  # there while a program is running
    return runtime() / 'app.sock'


def locked() -> Path:  # there while the password is asked for: the program must not show
    return runtime() / 'locked'


def is_running() -> bool:
    try:
        return socket_path().exists()
    except OSError:  # no runtime directory, so no borrowed screen either
        return False


def keep_back(on: bool) -> None:
    """Keep the program's console from the front, or let it come again."""
    try:
        if on:
            locked().touch()
        else:
            locked().unlink(missing_ok=True)
    except OSError:
        pass  # as above


def write_json(path: Path, value: object) -> None:
    tmp = path.with_name(path.name + '.new')
    tmp.write_text(json.dumps(value))
    tmp.chmod(0o600)
    tmp.replace(path)


def close_program(why: str) -> str:
    """End the program that has the borrowed screen; its pad shows ``why``.
    Returns its name."""
    from . import programs

    try:
        name = programs.prompt_name(json.loads(request().read_text())['argv'][0])
    except (OSError, ValueError, LookupError):
        name = 'The program'
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(str(socket_path()))
            s.sendall(json.dumps({'quit': True, 'force': True, 'why': why}).encode() + b'\n')
    except OSError:
        pass  # it has ended already
    return name


def installed() -> bool:
    return os.access(HELPER, os.X_OK)


#: DM text size -> how much a desktop program is enlarged.  Web pages need more
#: room than an 80-column pad, so less than the DM's own whole-pixel sizes.
PANEL_SCALES = {1: 1.0, 2: 1.5, 3: 2.0, 4: 2.5}
MONITOR_SCALES = {1: 1.0, 2: 1.25, 3: 1.5, 4: 2.0}


def default_scale(panel: bool, dm_scale: int) -> float:
    return (PANEL_SCALES if panel else MONITOR_SCALES).get(dm_scale, 1.0)
