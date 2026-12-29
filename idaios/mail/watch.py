"""Watching the mailbox for the DM: a message as mail arrives, and how much is
unread for the sign beside the Wi-Fi bars.

It has a thread of its own, because the mailbox may be on another node, and
Linux can wait a long time for a file on a node that has just gone.
"""

from __future__ import annotations

import queue
import threading
import time

from ..aegis.node import local_node
from . import box, post

HERE, AWAY = 3.0, 15.0          # seconds between looks at a mailbox on this node, and on another
MANY = 3                        # more new messages than this are only counted


class Watch:
    def __init__(self) -> None:
        self.unread = 0
        self.news: queue.Queue[str] = queue.Queue()      # what the DM should say
        self.known: set[int] | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread is None:
            self.thread = threading.Thread(target=self._watch, name="mail", daemon=True)
            self.thread.start()

    def _watch(self) -> None:
        try:
            if post.waiting():
                post.keep_trying()         # left from before the node was switched off
        except OSError:
            pass
        while True:
            try:
                self.look()
            except Exception:              # one bad file must not end the watch
                pass
            time.sleep(HERE if box.home_node() == local_node().id else AWAY)

    def look(self) -> None:
        try:
            mailbox = box.mine()
            now = mailbox.unread()
        except OSError:                    # its node is off: nothing is known
            self.unread = 0
            return
        fresh = sorted(now - self.known) if self.known is not None else []
        self.known = now | (self.known or set())
        self.unread = len(now)
        if len(fresh) > MANY:
            self.news.put(f"{len(fresh)} new messages.")
            return
        for n in fresh:
            try:
                m = mailbox.message(n)
            except OSError:
                continue
            self.news.put(f"Mail from {m.who}: {box.one_line(m.subject)}"[:100])

    def deliver(self, item: dict) -> None:
        """Send without holding up the screen."""
        def work() -> None:
            try:
                self.news.put(post.deliver(item))
            except OSError as exc:
                self.news.put(f"The mail waits here: {exc.strerror or exc}.")

        threading.Thread(target=work, name="post", daemon=True).start()
