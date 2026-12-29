"""Is there room to take the display back?

On a Raspberry Pi whatever goes to the screen has to come from a part of
memory set aside for it (CMA), and a browser can use nearly all of that.  When
it runs out the graphics library doesn't report an error: it crashes, and
would take the DM and every pad with it.  So when little is left, a process of
its own opens the display first.  If something has to crash, it is that one.

``python -m idaios.dm.tryout '{"display": ..., "mode": ..., "rotate": ...}'``
is that process.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MEMINFO = Path('/proc/meminfo')
_NO_ROOM = re.compile(r'allocate|memory|CREATE_DUMB', re.I)


def reserve() -> tuple[int, int] | None:
    """Screen memory (free, total) in bytes; None if the machine has no such part."""
    try:
        found = dict(re.findall(r'^(Cma\w+):\s+(\d+) kB', MEMINFO.read_text(), re.M))
        free, total = int(found['CmaFree']) * 1024, int(found['CmaTotal']) * 1024
    except (OSError, KeyError):
        return None
    return (free, total) if total else None


def low(size: tuple[int, int]) -> bool:
    """Is it worth trying first?  A screen needs three pictures; the count of
    free memory is rough, and it may be in pieces, so allow four times that."""
    r = reserve()
    return r is not None and r[0] < 4 * 3 * 4 * size[0] * size[1]


def describe() -> str:
    r = reserve()
    return '' if r is None else f'{r[0] >> 20} MB free of {r[1] >> 20} MB'


def fits(ns) -> bool:
    """Open the display in another process.  False only if memory ran out:
    anything else that is wrong is for the DM itself to meet and report."""
    how = json.dumps({'display': ns.display, 'mode': ns.mode, 'rotate': ns.rotate})
    root = str(Path(__file__).resolve().parents[2])
    env = {
        **os.environ,
        'PYTHONPATH': os.pathsep.join(filter(None, [root, os.environ.get('PYTHONPATH')])),
    }
    try:
        r = subprocess.run(
            [sys.executable, '-m', 'idaios.dm.tryout', how],
            env=env,
            timeout=15,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors='replace',
        )
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return True
    return r.returncode >= 0 and not (r.returncode and _NO_ROOM.search(r.stderr))


def main() -> int:
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    import pygame

    from .main import open_screen

    try:
        pygame.display.init()
        shown = open_screen(argparse.Namespace(**json.loads(sys.argv[1])), True)
        for _ in range(4):  # the pictures are only made as they are shown
            shown.surface.fill((0, 0, 0))
            pygame.display.flip()
        pygame.display.quit()
    except pygame.error as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
