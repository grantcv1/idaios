"""Who has left the cable, for the DM to say.

An extension to Aegis.  On Apollo's ring a node that lost the one before it told
all the others, so that people knew where to look ("beaconing").  With a switch
nobody else is cut off, but it is still good to know.  Each node finds out for
itself, by asking the ones it knows at their address on the cable; nothing is
sent to the others.

It has a thread of its own, since a node that is off keeps whoever asks waiting.
Nothing is asked while the node has no cable, or nobody could see the message.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .. import wsl
from ..dm import settings
from . import doors, peers, wire

EVERY = 10.0  # seconds between looks
AGAIN = 2.0  # and while somebody doesn't answer
SURE = 4.0  # seconds without an answer before a node counts as gone
#: The same where a PC is at either end.  After sleep it needs a while to get back.
SURE_PC = 90.0
SLEPT = 45.0  # a look that comes this late means that this node was asleep
NAMED = 2  # more nodes than this are only counted


class Roll:
    def __init__(self) -> None:
        self.resting = False  # set by the DM: nobody is looking at the screen
        self.lock = threading.Lock()  # between the thread and the DM
        self.thread: threading.Thread | None = None
        self.looked = time.time()
        self.forget()

    def forget(self) -> None:
        """Start again: what is found next is how things are, and no news."""
        with self.lock:
            self.own: bool | None = None  # has this node a cable in?
            self.there: dict[str, bool] = {}  # who is on it
            self.own_said: bool | None = None  # the same two, as the person knows them
            self.said: dict[str, bool] = {}
        self.silent: dict[str, float] = {}  # who gave no answer, and since when
        self.next: dict[str, float] = {}  # when to ask those again that aren't there
        self.doors: list[str] = []  # the newest last
        self.callers: set[str] = set()  # who has had one

    def start(self) -> None:
        if self.thread is None:
            self.thread = threading.Thread(target=self._watch, name='cable', daemon=True)
            self.thread.start()

    def _watch(self) -> None:
        while True:
            try:
                wait = self.look()
            except Exception:  # a node's files may be half written; there is a next time
                wait = EVERY
            time.sleep(wait)

    # -------------------------------------------------------------- finding out
    def look(self) -> float:
        """Ask round, if it is time.  Returns the seconds until the next look."""
        late, self.looked = time.time() - self.looked, time.time()
        nodes = list(peers.load()['nodes'])
        if not nodes or not settings.cable_messages():
            self.forget()
            return EVERY
        if late > SLEPT:
            self.forget()  # the network may not be back yet, and it's old news anyway
        if self.resting:
            self.silent.clear()
            return EVERY
        if not self._own_cable():
            return AGAIN if self.silent else EVERY
        return self._ask(nodes)

    def _own_cable(self) -> bool:
        up = wire.up()
        if up == self.own:
            self.silent.pop('', None)
            return up
        # A cable that is pushed in or settles comes and goes for a moment.
        if self.own is not None and not self._sure('', SURE):
            return False
        self.silent.clear()
        self.next.clear()
        with self.lock:
            if self.own is None:
                self.own_said = up
            self.own = up
            # Without a cable nobody can be seen, which isn't to say that they left.
            self.there, self.said = {}, {}
        return up

    def _sure(self, node_id: str, after: float) -> bool:
        now = time.monotonic()
        return now - self.silent.setdefault(node_id, now) >= after

    def _ask(self, nodes: list[str]) -> float:
        self._look_at_doors()
        now = time.monotonic()
        due = [n for n in nodes if self.there.get(n) or now >= self.next.get(n, 0)]
        if due:
            with ThreadPoolExecutor(len(due)) as pool:
                found = dict(zip(due, pool.map(self._answers, due)))
        else:
            found = {}
        if not wire.up():
            return AGAIN  # it was this node's own cable
        soon = False
        with self.lock:
            for n in set(self.there) - set(nodes):  # UCTNODE took it out
                del self.there[n], self.said[n]
                self.silent.pop(n, None)
            for n, here in found.items():
                if here:
                    self.silent.pop(n, None)
                elif self.there.get(n):
                    after = SURE_PC if wsl.here() or n in self.callers else SURE
                    if not self._sure(n, after):
                        soon = soon or after == SURE
                        continue
                    self.silent.pop(n)
                if not here:
                    self.next[n] = time.monotonic() + (
                        wire.SILENT if wire.ports() else wire.SILENT_WSL
                    )
                self.there[n] = here
                self.said.setdefault(n, here)
        return AGAIN if soon else EVERY

    def _look_at_doors(self) -> None:
        """Keep them in the order in which they came.  A PC that changes over may
        leave the old one behind, and the newest tells how it is reached now."""
        now = doors.waiting()
        old = [d for d in self.doors if d in now]
        self.doors = old + [d for d in now if d not in old]
        self.callers |= {d.split('-')[0] for d in now}

    def _door(self, node_id: str) -> str:
        """The way that node's last call came, "wire" or "other", or ""."""
        ways = [d.split('-')[1] for d in self.doors if d.split('-')[0] == node_id]
        return ways[-1] if ways else ''

    def _answers(self, node_id: str) -> bool:
        way = self._door(node_id)
        return way == 'wire' if way else wire.ping(node_id, 1) is not None

    # -------------------------------------------------------------- saying so
    def news(self) -> str:
        """What has changed since this was last asked, in a line, or ''.  Whoever
        left and came back in between is not worth a word."""
        if self.resting:
            return ''  # it keeps until somebody is there to read it
        with self.lock:
            if self.own != self.own_said:
                self.own_said = self.own
                return f'This node is {"on" if self.own else "off"} the cable.'
            changed = [n for n, here in self.there.items() if here != self.said[n]]
            left = [n for n in changed if not self.there[n]]
            for n in left or changed:
                self.said[n] = self.there[n]
            if left and not any(self.there.values()) and (len(left) > 1 or wsl.here()):
                # More likely one cable than all of them: this node's, or the switch's.
                return 'No other node answers on the cable.'
        return _sentence(left, 'left') if left else _sentence(changed, 'joined')


def _sentence(ids: list[str], what: str) -> str:
    if not ids:
        return ''
    names = [f'//node_{n}' for n in sorted(ids, key=lambda n: int(n, 16))]
    who = ' and '.join(names) if len(names) <= NAMED else f'{len(names)} nodes'
    return f'{who} {"has" if len(names) == 1 else "have"} {what} the cable.'
