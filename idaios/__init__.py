"""IdaiOS: a Domain/OS-style environment for Linux.

The package has eight parts, the first three layers, mirroring Domain/OS after SR10:

* ``idaios.aegis``  the Aegis shell: command language, commands, names.
* ``idaios.dm``     the Display Manager: the screen, pads and keys.
* ``idaios.net``    the Domain network: the other nodes under ``//``.
* ``idaios.mail``   mail between the nodes.
* ``idaios.bak``    backups, and the nightly one.
* ``idaios.homes``  making the homes on two nodes the same.
* ``idaios.borrow`` desktop programs on the borrowed screen.
* ``idaios.ask``    ASK and the MCP server: a language model that can work here.
"""

from __future__ import annotations

import os
from pathlib import Path

# The double quotes stay: idaios-update on every installed node looks for them.
__version__ = "0.101.0"  # fmt: skip

#: The install folder (the cloned repository).  Shown inside IdaiOS as /SYS.
DN_HOME = Path(os.environ.get('IDAIOS_HOME', Path(__file__).resolve().parent.parent))

#: Where /SYS points.
SYS_DIR = DN_HOME / 'SYS'
