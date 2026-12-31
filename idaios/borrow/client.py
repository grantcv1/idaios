"""The part of a borrowed-screen program that stays in the pad.

It asks the DM for the display, then waits at a prompt such as ``Firefox>``:
Return alone goes back to the program, an address or file name is opened in it,
and QUIT ends it.  When the pad goes away, so does the program.
"""

from __future__ import annotations

import json
import os
import select
import shlex
import signal
import socket
import sys
import time

from .. import DN_HOME
from ..aegis import names
from ..aegis.shell import PAD_ENV, dm_note
from . import (
    can_copy,
    installed,
    programs,
    refusal,
    request,
    runtime,
    screen,
    socket_path,
    write_json,
)

START_TIME = 45.0  # a snap's first start is slow
QUIT_TIME = 10.0
NOT_SET_UP = f"needs the whole screen, which isn't set up here.  Run this once:\n  {DN_HOME}/install/install.sh --apps"
NO_COPYING = (
    "Copy and paste between it and IdaiOS isn't set up yet.  Run this once:\n"
    f'  {DN_HOME}/install/install.sh --apps'
)

#: The pad's own settings, and the console session's, are not the program's.
_LEAVE_OUT = {
    *PAD_ENV,
    'IDAIOS_DM',
    'IDAIOS_STARTED',
    'PYTHONPATH',
    'SDL_VIDEODRIVER',
    'SDL_AUDIODRIVER',
    'PYGAME_HIDE_SUPPORT_PROMPT',
    'DISPLAY',
    'WAYLAND_DISPLAY',
    'SWAYSOCK',
    'INVOCATION_ID',
    'PWD',
    'OLDPWD',
    'SHLVL',
    '_',
}


class Gone(Exception):
    pass


class Client:
    def __init__(self, path: str, args: list[str]) -> None:
        self.path, self.args = path, args
        self.name = programs.prompt_name(path)
        self.sock: socket.socket | None = None
        self.buf = b''
        self.said: list[str] = []
        self.prompting = False

    # ------------------------------------------------------------------ talking
    @staticmethod
    def ask_dm() -> None:
        """Have the DM lend the display."""
        note = dm_note(os.environ.get('IDAIOS_DM', ''), 'dm', 'BORROW')
        sys.stdout.flush()
        with open('/dev/tty', 'w') as tty:
            tty.write(note)

    def connect(self) -> bool:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(str(socket_path()))
        except OSError:
            s.close()
            return False
        self.sock = s
        return True

    def send(self, **what: object) -> None:
        try:
            self.sock.sendall(json.dumps(what).encode() + b'\n')
        except OSError:
            raise Gone from None

    def receive(self) -> None:
        """Take what the runner says.  Raises Gone when it has ended."""
        try:
            data = self.sock.recv(65536)
        except OSError:
            data = b''
        self.buf += data
        while b'\n' in self.buf:
            line, self.buf = self.buf.split(b'\n', 1)
            msg = json.loads(line)
            if 'say' in msg:
                self.said.append(msg['say'])
            if 'ended' in msg:
                self.code = msg['ended']
                raise Gone
        if not data:
            raise Gone

    code: int | None = None  # what the program ended with, once the runner has said it

    def last_words(self) -> int:
        """It is over.  Show what the runner said, and the program's status."""
        try:
            while self.code is None:  # it may have said it while we were busy
                self.receive()
        except Gone:
            pass
        if self.code is None:  # it went without a word, or before it knew this pad
            why = f'{self.name} is gone.  {runtime()}/sway.log may say why.'
            self.said.append(refusal().read_text() if refusal().exists() else why)
            self.code = 1
        for line in self.said:
            print(line)
        return self.code

    # ------------------------------------------------------------------ the start
    def start(self) -> int | None:
        if self.connect():  # one is running already
            running = json.loads(request().read_text())
            if os.path.basename(running['argv'][0]) != os.path.basename(self.path):
                other = programs.prompt_name(running['argv'][0])
                sys.stderr.write(f'{other} has the borrowed screen.  QUIT at its prompt ends it.\n')
                return 1
            self.send(open=self.absolute(self.args), new=not self.args)
            self.ask_dm()
            return 0
        env = {
            k: v for k, v in os.environ.items() if k not in _LEAVE_OUT and not k.startswith('XDG_')
        }
        write_json(request(), {'argv': [self.path, *self.args], 'cwd': os.getcwd(), 'env': env})
        refusal().unlink(missing_ok=True)
        print(f'Ctrl+E comes back here.  Then Return goes to {self.name} again, and QUIT ends it.')
        if not can_copy():
            print(NO_COPYING)
        self.ask_dm()
        end = time.monotonic() + START_TIME
        while not self.connect():
            if refusal().exists():
                sys.stderr.write(refusal().read_text() + '\n')
                return 1
            if time.monotonic() > end:
                sys.stderr.write(f'{self.name} did not start.  {runtime()}/sway.log may say why.\n')
                return 1
            time.sleep(0.1)
        self.send(owner=True)
        return None

    def absolute(self, args: list[str]) -> list[str]:
        """The program was started in another directory: name files in full."""
        out = []
        for a in args:
            try:
                path = names.to_linux(a, os.getcwd(), os.path.expanduser('~'))
            except OSError:
                path = a
            out.append(
                os.path.abspath(path) if not a.startswith('-') and os.path.exists(path) else a
            )
        return out

    # ------------------------------------------------------------------ the prompt
    def loop(self) -> int:
        prompt = f'{self.name}> '
        print(prompt, end='', flush=True)
        while True:
            self.prompting = True
            ready, _, _ = select.select([sys.stdin, self.sock], [], [])
            if self.sock in ready:
                self.receive()
                for line in self.said:
                    print(f'\n{line}')
                if self.said:
                    self.said.clear()
                    print(prompt, end='', flush=True)
            if sys.stdin in ready:
                line = sys.stdin.readline()
                self.prompting = False
                self.do(line)
                print(prompt, end='', flush=True)

    def do(self, line: str) -> None:
        text = line.strip()
        word = text.lower()
        if not line:  # Ctrl+Z
            print()
            self.quit(False)
        elif not text:
            self.ask_dm()
        elif word in ('quit', 'exit', 'q', 'quit -f', 'exit -f'):
            self.quit(word.endswith('-f'))
        elif word.split()[0] == 'scale':
            self.scale(word.split()[1:])
        elif word in ('help', '?'):
            print(
                f'Return goes to {self.name}.  An address or file name is opened there.\n'
                'SCALE 1.5 (1 to 3) sets its size.  QUIT ends it, QUIT -F without asking.'
            )
        else:
            try:
                args = shlex.split(text)
            except ValueError:
                args = text.split()
            self.send(open=self.absolute(args))
            self.ask_dm()

    def scale(self, words: list[str]) -> None:
        from ..dm import settings

        now = json.loads(screen().read_text())
        if words:
            try:
                want = float(words[0])
            except ValueError:
                want = 0
            if not 1 <= want <= 3:
                print('Say SCALE and a number from 1 to 3, such as 1.5.')
                return
            settings.save(now['screen'], appscale=f'{want:g}')
            now['scale'] = want
            write_json(screen(), now)
        print(f'{self.name} is enlarged {now["scale"]:g} times on this screen.')

    def quit(self, force: bool) -> None:
        self.send(quit=True, force=force)
        end = time.monotonic() + QUIT_TIME
        while time.monotonic() < end:
            if select.select([self.sock], [], [], 0.2)[0]:
                self.receive()
        print(
            f'{self.name} is still open, and may be asking something.\n'
            'Return goes there to look.  QUIT -F ends it anyway.'
        )

    def run(self) -> int:
        if not installed():
            sys.stderr.write(f'{self.name} {NOT_SET_UP}\n')
            return 1
        try:
            done = self.start()
            return self.loop() if done is None else done
        except Gone:
            if self.prompting:
                print()
            return self.last_words()


def main() -> int:
    signal.signal(signal.SIGHUP, signal.SIG_DFL)
    try:
        return Client(sys.argv[1], sys.argv[2:]).run()
    except KeyboardInterrupt:  # Ctrl+Q: the runner ends the program when we go
        print()
        return 130


if __name__ == '__main__':
    sys.exit(main())
