"""CPO: a program without a window, started from the DM line or a key.

As in Aegis it reads nothing and what it writes goes nowhere, and it ends when you log
off.  Ours: if it fails, its last words are shown on the DM's output line.
"""

from __future__ import annotations

import os
import queue
import secrets
import signal
import subprocess
import threading

from ..aegis.commands.help import dm_entries
from ..aegis.complete import SHELL, spell
from ..aegis.shell import AEGIS, PAD_ENV, load_commands, lookup_command
from .commands import DMError, split_cp
from .pad import Transcript
from .script import Command


class Job:
    """A program that runs without a window.  Its shell can still talk to the DM, which
    is how CPSCR gets its picture."""

    def __init__(self, words: list[str], cwd: str | None, extra: dict[str, str], news) -> None:
        self.name = words[0]
        self.transcript = Transcript(max_lines=50, token=secrets.token_hex(8))
        self.output: queue.SimpleQueue[str | int] = queue.SimpleQueue()
        self.news = news
        env = os.environ | PAD_ENV | extra | {'IDAIOS_DM': self.transcript.token, 'IDAIOS_CPO': '1'}
        # through the shell, which knows its own commands, scripts and Linux's programs
        line = ' '.join(spell(w, SHELL) for w in words)
        self.proc = subprocess.Popen(
            [*AEGIS, '-c', line],
            cwd=cwd or os.path.expanduser('~'),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        threading.Thread(target=self._read, name='cpo', daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout
        while data := self.proc.stdout.read1(65536):
            self.output.put(data.decode('utf-8', 'replace'))
            self.news()
        self.output.put(self.proc.wait())
        self.news()

    def close(self) -> None:
        try:
            os.killpg(self.proc.pid, signal.SIGHUP)
        except OSError:
            pass  # it has ended by itself


class Jobs:
    # Mixed into the DisplayManager, like Commands.

    def cmd_cpo(self, cmd: Command) -> None:
        """CPO [-WD directory] [-N name] program [arguments]"""
        folder, _, words = split_cp(cmd.words)
        if not words:
            raise DMError('CPO needs a program: cpo cpscr ~/user_data/screens/desk')
        cwd = self.start_directory(folder, False)[0] if folder else None
        if not self.standing_in:
            self.jobs.append(Job(words, cwd, self.env, self._wake))

    def jobs_news(self) -> None:
        for job in list(self.jobs):
            while not job.output.empty():
                said = job.output.get()
                if isinstance(said, str):
                    job.transcript.feed(said)
                    continue
                self.jobs.remove(job)
                last = next((t for t in reversed(job.transcript.lines) if t.strip()), '')
                if said and self.state == 'session':
                    self.dm_output = (
                        last.strip() or f'?({job.name.lower()}) ended with status {said}'
                    )
                    self.dirty = True
            asked, job.transcript.dm_commands = job.transcript.dm_commands, []
            self.waiting_commands += [(job, line) for line in asked]
            job.transcript.notes.clear()

    def end_jobs(self) -> None:
        for job in self.jobs:
            job.close()
        self.jobs.clear()


def not_here(name: str) -> str:
    """What to say to a word on the DM line that the DM has no command for."""
    load_commands()
    if lookup_command(name) is None or name in dm_entries():
        return f'"{name}" - not a DM command'
    return f'"{name}" - is a shell command.  Type it at the $ prompt, or put CPO or CP in front'
