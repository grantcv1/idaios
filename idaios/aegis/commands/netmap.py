"""NETMAP: a map of the Domain network.

Like DSPST, this half finds things out and hands them to the DM as a note
(``netmap``), and the DM draws them over the window the command was typed in
(``dm/pictures.py``).  Anywhere else it writes the map once, as text.
"""

from __future__ import annotations

import json
import time

from ...net.map import Mapper, as_text
from ...net.peers import NetError
from ..opts import parse
from ..shell import OK, Ctx, ShellError, command


@command("NETMAP", "NETWORK_MAP", "show a map of the nodes and their containers")
def cmd_netmap(ctx: Ctx) -> int:
    usage = "NETMAP [-Rn]"
    p = parse(ctx, {"-R": "num"}, usage)
    if p.rest:
        raise ShellError(f'"{p.rest[0]}" - not an option.  Usage: {usage}')
    every = p.int("R", 30)
    if not 5 <= every <= 3600:
        raise ShellError("-R takes 5 to 3600 seconds")
    try:
        pad = ctx.shell.under_dm and ctx.stdout.isatty()
    except ValueError:
        pad = False
    mapper = Mapper()
    try:
        if not pad:
            ctx.stdout.write(as_text(mapper.look()))
            return OK
        ctx.stdout.write("Asking the nodes ...\n")
        ctx.stdout.flush()
        while True:
            ctx.shell.dm_note("netmap", json.dumps({"every": every, "map": mapper.look()}))
            time.sleep(every)
    except NetError as exc:
        raise ShellError(str(exc)) from None
    except KeyboardInterrupt:
        if pad:
            ctx.stdout.write("\r  \r")             # over the terminal's ^C, so the prompt is on a clean line
        return OK
    finally:
        if pad:
            ctx.shell.dm_note("netmap", "")
