"""Alarms: a line of text on another screen, from SEND_ALARM.

Nothing is kept.  The DM listens at a socket in its private directory; an alarm
for this node goes straight there, and one for another node goes over ssh to
``aegis --net-alarm``, which takes it to the DM on that side.  Either way the
answer says whether it was shown, so the sender knows.

On the Apollo a program of its own, the alarm server, waited for these and had
to be started first.  Here the DM does it.
"""

from __future__ import annotations

import getpass
import json
import os
import queue
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from . import borrow

LONGEST = 1000  # characters; Aegis had one line of 80


def socket_path() -> str:
    return str(borrow.runtime() / 'alarm.sock')


@dataclass
class Alarm:
    text: str
    by: str
    node: str


def arrives(message: dict) -> dict:
    """Take a message to the DM on this node.  ``{"shown": user}`` or ``{"why": ...}``."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            s.connect(socket_path())
            s.sendall(json.dumps(message).encode() + b'\n')
            return json.loads(s.makefile().readline())
    except (OSError, ValueError):  # no DM, or one that is just leaving
        return {'why': 'nobody is logged in at its screen'}


class Listener:
    """The DM's side.  ``ready`` tells if there is a session to show it in."""

    def __init__(self, ready: Callable[[], bool], wake: Callable[[], None]) -> None:
        self.ready, self.wake = ready, wake
        self.waiting: queue.Queue[Alarm] = queue.Queue()
        self.sock: socket.socket | None = None

    def start(self) -> None:
        try:
            path = socket_path()
            if os.path.exists(path):
                os.unlink(path)  # from a DM that was killed
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.bind(path)
            os.chmod(path, 0o600)
            self.sock.listen()
        except OSError:
            self.sock = None  # no private directory here: IdaiOS works without alarms
            return
        threading.Thread(target=self._listen, name='alarms', daemon=True).start()

    def stop(self) -> None:
        if self.sock is not None:
            sock, self.sock = self.sock, None
            sock.close()

    def _listen(self) -> None:
        while (sock := self.sock) is not None:
            try:
                conn, _ = sock.accept()
            except OSError:
                return  # closed: the DM is leaving
            with conn:
                try:
                    conn.settimeout(3)
                    answer = self.take(json.loads(conn.makefile().readline(100_000)))
                    conn.sendall(json.dumps(answer).encode() + b'\n')
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    pass  # whoever it was hears nothing, and says so

    def take(self, m: dict) -> dict:
        me = getpass.getuser()
        if m['to'] is not None and me not in m['to']:
            return {'why': f'{me} is logged in there'}
        if not self.ready():
            return {'why': 'nobody is logged in at its screen'}
        self.waiting.put(Alarm(' '.join(str(m['text']).split()), str(m['by']), str(m['node'])))
        self.wake()
        return {'shown': me}


def now() -> str:
    return time.strftime('%H:%M')
