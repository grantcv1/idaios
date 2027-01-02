"""DM commands on files of another node, while that node makes up its mind, and on files in
a large archive, while that is read.

A node that is switched off takes ten seconds and more to be given up on, and the DM has
only one thread for all it shows.  So a command never waits itself.  It runs with
``mount.no_waiting``, and where it needs a node that hasn't just answered, it stops there
with ``NotYet``.  A thread asks the node.  If that is quick, the command starts again at
once and nobody notices.  If not, the DM says what it is waiting for, you go on working, and
the command starts again, in the window where it was given, when there is an answer.

A command that has already done something it can't do twice keeps that in ``Command.kept``.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..aegis import names, versions
from ..net import mount
from . import editpad
from .editpad import Mark, Pad, PadError
from .window import ShellWindow, View, Window

if TYPE_CHECKING:
    from .cpo import Job

AT_ONCE = 0.2  # seconds that nobody minds
AT_THE_END = 2.0  # and those that SHUT may take for what is still to be written


class Question(threading.Thread):
    """Is this node there?  Or what is in this archive?"""

    def __init__(self, about: mount.NotYet, wake: Callable[[], object]) -> None:
        super().__init__(name='question', daemon=True)
        self.about = about
        self.wake = wake
        self.start()

    def run(self) -> None:
        self.about.wait()
        self.wake()


@dataclass
class Spot:
    """Where the cursor was, and what was marked."""

    cur: Window | None
    last: Window | None
    source: Window | Job | None
    source_folder: str
    focus: str
    view: View | None
    line: int
    col: int
    marks: list[Mark] = field(default_factory=list)
    old_mark: Mark | None = None
    echo: Mark | None = None

    def same_place(self, other: Spot) -> bool:
        mine, its = ((s.cur, s.focus, s.view, s.line, s.col, len(s.marks)) for s in (self, other))
        return mine == its


@dataclass
class Held:
    """A command that waits for a node, and what comes after it."""

    question: Question
    spot: Spot
    step: Callable[[], object]
    then: Callable[[], object]
    rescue: Callable[[], object] | None  # if there is no time left


class LastWrite(threading.Thread):
    """The transcript of a window that has closed, on its way to another node."""

    def __init__(self, path: str, text: str, wake: Callable[[], object]) -> None:
        super().__init__(name='last write', daemon=True)
        self.path, self.text, self.wake = path, text, wake
        self.said = ''
        self.start()

    def run(self) -> None:
        try:
            names.reach(self.path)
            editpad.write_text(self.path, self.text)
        except OSError as exc:
            self.keep_here(str(exc))
        self.wake()

    def keep_here(self, why: str) -> None:
        folder = os.path.expanduser('~/user_data/dm/recover')
        name = f'{time.strftime("%Y%m%d-%H%M%S")}-{os.path.basename(self.path)}'
        path = os.path.join(folder, name)
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            editpad.write_text(path, self.text)
            self.said = f'{why}.  The transcript is in {names.to_aegis(path)}'
        except OSError as exc:
            self.said = f'{why}, and the transcript is lost: {exc.strerror or exc}'


class KeptVersions:
    """SAVE's versions are kept in a thread: with the home on another node, Git there may
    take its time.  One after the other, so that they come in the right order."""

    def __init__(self, wake: Callable[[], object]) -> None:
        self.wake = wake
        self.todo: queue.Queue = queue.Queue()
        self.said: list[str] = []
        self.thread: threading.Thread | None = None

    def keep(self, path: str, data: bytes, when: float) -> None:
        self.todo.put((path, data, when))
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name='versions', daemon=True)
            self.thread.start()

    def _run(self) -> None:
        while True:
            path, data, when = self.todo.get()
            try:
                names.reach(path)
                versions.keep(path, data, when)
            except (OSError, ValueError) as exc:
                why = getattr(exc, 'strerror', None) or exc
                self.said.append(f'"{names.to_aegis(path)}" - no older version is kept: {why}')
                self.wake()
            finally:
                self.todo.task_done()

    def finish(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while self.todo.unfinished_tasks and time.monotonic() < until:
            time.sleep(0.02)


class Waiting:
    # Mixed into the DisplayManager, like Commands.

    def attempt(self, step: Callable[[], object], then: Callable[[], object]) -> bool:
        """Do a step of a command.  False if it isn't finished: it has asked something, or
        waits for a node.  Then ``then`` is done after it, whenever that is."""
        from .commands import Ask

        while True:
            spot = self.spot()
            try:
                with mount.no_waiting():
                    step()
                return True
            except Ask as ask:
                self.start_ask(ask, then)
                return False
            except mount.NotYet as wait:
                self.go_to_spot(spot)
                question = self.question_for(wait)
                question.join(AT_ONCE)
                if question.is_alive():
                    rescue = getattr(wait, 'rescue', None)
                    self.held.append(Held(question, spot, step, then, rescue))
                    self.take_marks([])
                    self.dm_output = self.waiting_for()
                    return False

    def question_for(self, wait: mount.NotYet) -> Question:
        for held in self.held:
            if held.question.about.what == wait.what and held.question.is_alive():
                return held.question
        return Question(wait, self._wake)

    def waiting_for(self) -> str:
        what = dict.fromkeys(names.to_aegis(h.question.about.what) for h in self.held)
        return f'Waiting for {" and ".join(what)} ...  You can go on.'

    # -------------------------------------------------------------- there and back
    def spot(self) -> Spot:
        view = self.dm_view if self.focus == 'dm' else self.cur.active if self.cur else None
        return Spot(
            self.cur,
            self.last,
            self.source,
            self.source_folder,
            self.focus,
            view,
            view.line if view else 0,
            view.col if view else 0,
            list(self.marks),
            self.old_mark,
            self.echo,
        )

    def go_to_spot(self, spot: Spot) -> None:
        self.cur, self.last, self.focus = spot.cur, spot.last, spot.focus
        self.source, self.source_folder = spot.source, spot.source_folder
        if spot.view:
            if spot.view is not self.dm_view:
                self.cur.active = spot.view
            spot.view.go(spot.line, spot.col)
        self.take_marks(spot.marks)
        self.old_mark, self.echo = spot.old_mark, spot.echo

    def take_marks(self, marks: list[Mark]) -> None:
        for m in self.marks:
            m.pad.followers.remove(m)
        self.marks[:] = marks
        for m in marks:
            m.pad.followers.append(m)
        self.echo = None

    # -------------------------------------------------------------- the answer
    def busy_with_you(self) -> bool:
        """Would something that happens by itself get in the way of what you are doing?"""
        return bool(
            self.state != 'session'
            or self.asking
            or self.band
            or self.marks
            or self.drag
            or self.lending
            or self.away
        )

    def go_on_with_held(self) -> None:
        """Start those again whose node has answered, or has been given up on."""
        for held in [h for h in self.held if not h.question.is_alive()]:
            if self.busy_with_you() or (self.focus == 'dm' and self.dm_input):
                return
            if self.dm_output.startswith('Waiting for '):
                self.dm_output = ''
            self.held.remove(held)
            self.start_again(held)
            self.settle()
            self.dirty = True

    def start_again(self, held: Held) -> None:
        from .commands import DMError

        spot, here = held.spot, self.spot()
        if spot.cur and spot.cur not in self.windows:
            self.dm_output = 'The window was closed, so its last command was not done.'
            return
        if spot.last not in self.windows:
            spot.last = None
        moved = not here.same_place(spot) and not (here.cur is spot.cur and spot.marks)
        self.go_to_spot(spot)
        try:
            if self.attempt(held.step, held.then):
                held.then()
        except (DMError, PadError, OSError) as exc:
            self.complain(exc)
            self.take_marks([])
        self.source, self.source_folder = None, ''
        if moved and not self.asking and (here.cur is None or here.cur in self.windows):
            here.marks = []
            self.go_to_spot(here)

    # -------------------------------------------------------------- windows that close
    def keep_transcript(self, win: Window) -> None:
        """A transcript that PN gave a name is written again when it closes."""
        if not isinstance(win, ShellWindow) or not win.out_pad.path:
            return
        path, text = win.out_pad.path, ''.join(s + '\n' for s in win.transcript.lines)
        if names.leads_away(path):
            self.last_writes.append(LastWrite(path, text, self._wake))
            return
        try:
            editpad.write_text(path, text)
        except OSError as exc:
            self.dm_output = f'"{path}" not saved: {exc.strerror or exc}'

    def keep_version(self, pad: Pad) -> None:
        """After SAVE: what it has written, and before that what it replaced, which another
        program may have put there."""
        if pad.mail:
            return
        if pad.replaced:
            self.kept_versions.keep(pad.path, *pad.replaced)
            pad.replaced = None
        data = pad.contents().encode('utf-8', 'surrogateescape')
        self.kept_versions.keep(pad.path, data, time.time())

    def last_writes_news(self) -> None:
        for said in self.kept_versions.said:
            self.dm_output = said
            self.dirty = True
        self.kept_versions.said.clear()
        for write in [w for w in self.last_writes if not w.is_alive()]:
            self.last_writes.remove(write)
            if write.said:
                self.dm_output = write.said
                self.dirty = True

    def give_up_held(self) -> None:
        """At the end of the session."""
        for held in self.held:
            if held.rescue:
                held.rescue()
        self.held.clear()

    def finish_writes(self) -> None:
        """IdaiOS ends: what another node hasn't taken by now is kept on this one."""
        until = time.monotonic() + AT_THE_END
        self.kept_versions.finish(AT_THE_END)
        for write in self.last_writes:
            write.join(max(0, until - time.monotonic()))
            if write.is_alive():
                write.keep_here(f'"{names.to_aegis(write.path)}" - its node does not answer')
            if write.said:
                sys.stderr.write(f'dm: {write.said}\n')
