"""Words beside names in the tree, which the type of a directory above them has found.

An extension.  A type (see ``dirtypes.py``) may have a script ``marks``.  It is given the
directory, and writes a line for each name that there is something to say about: a word,
a blank, and the name from that directory on.  ``dir/`` is for all that is in there too,
and ``.`` for the directory itself.

The scripts run on the side, and the tree shows what the last run found.  The prompt never
waits for one, however large the directory is.
"""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass, field

from ..net import peers
from . import names
from .dirtypes import DirectoryType, Registry, program_of

EVERY = 2.0  # seconds from one run to the next while you do nothing
REST = 20  # times as long as a run took, if that is more: a Pi has other things to do
PATIENCE = 10  # seconds for a script
LONGEST = 8  # letters of a word
MOST = 4_000_000  # bytes
AWAY = f'{peers.NET_MOUNTS}/'


@dataclass
class Run:
    """A script for one directory, and what it said last."""

    script: str
    place: str
    folder: str  # where it runs
    found: dict[str, str] = field(default_factory=dict)
    process: subprocess.Popen | None = None
    said: object = None
    began: float = 0.0
    took: float = 0.0
    again: bool = False  # something may have changed since it began

    def start(self) -> None:
        self.began, self.again = time.monotonic(), False
        self.said = tempfile.TemporaryFile()  # noqa: SIM115
        try:
            self.process = subprocess.Popen(
                [*program_of(self.script), self.script, self.place],
                cwd=self.folder,
                env={k: v for k, v in os.environ.items() if k not in ('IDAIOS_DM', 'IDAIOS_PAD')},
                stdin=subprocess.DEVNULL,
                stdout=self.said,
                stderr=subprocess.DEVNULL,
                start_new_session=True,  # Ctrl+Q is for your command, not for this
            )
        except (OSError, ValueError):
            self.found = {}  # the page is where a script's troubles are told

    def rested(self) -> bool:
        return time.monotonic() - self.began >= max(EVERY, REST * self.took)

    def ended(self) -> bool:
        """Is there news?  A script that takes too long is stopped, and has none."""
        if self.process is None:
            return False
        self.took = time.monotonic() - self.began
        status = self.process.poll()
        if status is None and self.took < PATIENCE:
            return False
        self.stop()
        before, self.found = self.found, {} if status != 0 else self._read()
        self.said.close()
        if self.again:
            self.start()
        return self.found != before

    def _read(self) -> dict[str, str]:
        self.said.seek(0)
        found = {}
        for line in os.fsdecode(self.said.read(MOST)).split('\n')[:-1]:
            word, _, name = line.partition(' ')
            if word and name and word.isprintable():
                found[name.removeprefix('./')] = word[:LONGEST]
        return found

    def stop(self) -> None:
        if self.process is None:
            return
        try:
            os.killpg(self.process.pid, signal.SIGKILL)  # also what it has left running
        except OSError:
            pass  # all of it has ended
        self.process.wait()
        self.process = None

    def word_for(self, name: str) -> str:
        """For a name from this directory on: its own word, or that of all around it."""
        if name in self.found:
            return self.found[name]
        while name:
            if f'{name}/' in self.found:
                return self.found[f'{name}/']
            name = name.rpartition('/')[0]
        return ''


class Marks:
    def __init__(self, kinds: Registry) -> None:
        self.kinds = kinds
        self._folder = tempfile.TemporaryDirectory(prefix='idaios-marks-')
        self._runs: dict[tuple[str, str], Run] = {}
        self._above: dict[str, Run | None] = {}  # for this look at the tree
        self._real: dict[str, str] = {}
        self._seen: set[tuple[str, str]] = set()

    def look(self) -> None:
        """The tree is about to ask for its rows."""
        self._above.clear()
        self._real.clear()
        self._seen.clear()

    def word(self, path: str, is_open: bool) -> str:
        """The word beside a name, or ''.  Only for what is on this node: for the rest the
        script would have to wait for another."""
        if not any(t.marks for t in self.kinds.types.values()):
            return ''
        if is_open:
            place = self._where(path)
            run = self._run_for(place)
            if run and run.place == place:
                return run.word_for('.')
        folder, name = os.path.split(path)
        folder = self._where(folder)
        run = self._run_for(folder) if name else None
        return run.word_for(os.path.relpath(f'{folder}/{name}', run.place)) if run else ''

    def _where(self, folder: str) -> str:
        if folder not in self._real:
            self._real[folder] = names.real(folder)
        return self._real[folder]

    def _run_for(self, folder: str) -> Run | None:
        """That of the nearest directory from here upwards whose type has marks."""
        if folder not in self._above:
            kind = None if folder.startswith(AWAY) else self._kind_of(folder)
            if kind:
                key = kind.path, folder
                self._seen.add(key)
                if key not in self._runs:
                    self._runs[key] = Run(kind.marks, folder, self._folder.name)
                self._above[folder] = self._runs[key]
            else:
                up = os.path.dirname(folder)
                self._above[folder] = None if up == folder else self._run_for(up)
        return self._above[folder]

    def _kind_of(self, folder: str) -> DirectoryType | None:
        return next((t for t in self.kinds.all_for(folder) if t.marks), None)

    def start(self, changed: bool) -> None:
        """Run what the tree has asked for; ``changed`` after a command, which may have
        made what was found before untrue."""
        for key in [k for k in self._runs if k not in self._seen]:
            self._runs.pop(key).stop()
        for run in self._runs.values():
            if run.process:
                run.again = run.again or changed
            elif changed or run.again or run.rested():
                run.start()

    @property
    def running(self) -> bool:
        return any(run.process for run in self._runs.values())

    def news(self) -> bool:
        ended = [run.ended() for run in self._runs.values()]  # each has to be asked
        return any(ended)

    def close(self) -> None:
        for run in self._runs.values():
            run.stop()
        self._folder.cleanup()
