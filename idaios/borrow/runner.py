"""Runs one desktop program on the borrowed console.

``idaios-app.service`` starts this as the node's owner, on a console and in a
log-in session of its own.  It starts Sway, a small window system with nothing
of its own on the screen, then the program, and does what the client in the pad
asks.  It ends when the program does, or when that pad has gone.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from ..dm import displays
from . import (
    CLIP_LIMIT,
    HELPER,
    can_copy,
    clip_for_program,
    clip_from_program,
    locked,
    programs,
    refusal,
    request,
    runtime,
    screen,
    socket_path,
)

PNG = b'\x89PNG\r\n\x1a\n'  # how such a file starts, and no text does
LINGER = 3.0  # a program may hand over to another process before its window opens

CONFIG = """\
# Written by IdaiOS each time a program borrows the screen.
default_border none
default_floating_border normal
hide_edge_borders --i3 both
# several windows of the program: one at a time, named along the top
workspace_layout tabbed
focus_on_window_activation focus
bindsym --inhibited --no-repeat Ctrl+e exec sudo -n {helper} hide
bindsym --inhibited --no-repeat Lock+Ctrl+e exec sudo -n {helper} hide
bindsym --no-repeat Alt+Tab focus next
exec echo "$WAYLAND_DISPLAY $DISPLAY" > {up}.new && mv {up}.new {up}
"""

#: Run each time something is copied, with it as input.  $1 is the file for the
#: DM, $2 what the DM copied last: that comes by here too, and is no news to it.
#: One byte over the limit is kept, so that the DM can say that it is too long.
KEEP = f"""\
umask 077
head -c {CLIP_LIMIT + 1} > "$1.$$"
if [ -s "$1.$$" ] && ! cmp -s "$1.$$" "$2"; then mv "$1.$$" "$1"; else rm "$1.$$"; fi
"""


class Sway:
    """As much of Sway's IPC as is needed here."""

    def __init__(self, path: str) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(path)

    def _exactly(self, n: int) -> bytes:
        data = b''
        while len(data) < n:
            part = self.sock.recv(n - len(data))
            if not part:
                raise ConnectionError('sway has gone')
            data += part
        return data

    def ask(self, kind: int, text: str = ''):
        body = text.encode()
        self.sock.sendall(b'i3-ipc' + struct.pack('=II', len(body), kind) + body)
        length, _ = struct.unpack('=II', self._exactly(14)[6:])
        return json.loads(self._exactly(length))

    def command(self, text: str) -> None:
        for r in self.ask(0, text):
            if not r.get('success'):
                print(f'sway: {text}: {r.get("error")}', file=sys.stderr)

    def outputs(self) -> list[dict]:
        return self.ask(3)

    def windows(self) -> list[int]:
        found: list[int] = []

        def walk(node: dict) -> None:
            if node.get('pid') and node.get('type') in ('con', 'floating_con'):
                found.append(node['id'])
            for n in node.get('nodes', []) + node.get('floating_nodes', []):
                walk(n)

        walk(self.ask(4))
        return found


def output_commands(want: dict, outputs: list[str]) -> list[str]:
    """Show the program where and the way IdaiOS was shown."""
    name = want.get('output')
    if name not in outputs:
        return [f'output * scale {want.get("scale", 1):g}']
    line = f'output {name} enable'
    if want.get('mode'):
        line += ' mode {}x{}'.format(*want['mode'])
    line += f' transform {want.get("rotation") or "normal"} scale {want.get("scale", 1):g}'
    return [line] + [f'output {o} disable' for o in outputs if o != name]


def keyboard() -> dict[str, str]:
    """The console's keyboard layout, as the settings Sway reads."""
    try:
        text = Path('/etc/default/keyboard').read_text()
    except OSError:
        return {}
    found = re.findall(r'^XKB(LAYOUT|VARIANT|OPTIONS|MODEL)="?([^"\n]*)"?', text, re.M)
    return {f'XKB_DEFAULT_{k}': v for k, v in found if v}


def lights(on: bool) -> None:
    from ..dm import dark  # brings pygame in, so only when needed

    dark.lights(on)


def in_front() -> bool:
    """Is the console we run on the one that shows?"""
    try:
        return os.ttyname(0) == '/dev/' + Path('/sys/class/tty/tty0/active').read_text().strip()
    except OSError:
        return True


def hide() -> bool:
    """Give the screen back to the DM, as Ctrl+E does."""
    try:
        r = subprocess.run(['sudo', '-n', HELPER, 'hide'], stdin=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def drop_ambient() -> None:
    """A log-in at the machine may be given a capability (setting alarms) that
    its programs inherit, and browsers' sandboxes refuse to start with one."""
    PR_CAP_AMBIENT, CLEAR_ALL = 47, 4
    ctypes.CDLL(None).prctl(PR_CAP_AMBIENT, CLEAR_ALL, 0, 0, 0)


class Runner:
    def __init__(self) -> None:
        self.req = json.loads(request().read_text())
        self.name = programs.prompt_name(self.req['argv'][0])
        self.dir = runtime()
        self.log = self.dir / 'app.log'
        self.children: list[subprocess.Popen] = []
        self.sway_proc: subprocess.Popen | None = None
        self.screen_time = 0.0
        self.want: dict = {}
        self.clip_watch: subprocess.Popen | None = None
        self.clip_time = 0  # of what the DM copied last
        self.idle: subprocess.Popen | None = None
        self.idle_after = 0  # minutes
        self.dark = False
        self.front = True
        self.empty_since: float | None = None
        self.quitting: float | None = None
        self.owner: socket.socket | None = None
        self.stop = self.asked = False
        self.code = 0
        self.why = ''  # the DM had to end it
        self.started = time.monotonic()

    # ------------------------------------------------------------------ start
    def start(self) -> None:
        up, ipc = self.dir / 'up', self.dir / 'sway.sock'
        for f in (up, ipc, self.dir / 'dark'):
            f.unlink(missing_ok=True)
        config = self.dir / 'sway.config'
        config.write_text(CONFIG.format(helper=HELPER, up=up))
        base = {**os.environ, 'SWAYSOCK': str(ipc), **keyboard()}
        base.setdefault('DBUS_SESSION_BUS_ADDRESS', f'unix:path={self.dir.parent}/bus')
        with (self.dir / 'sway.log').open('w') as log:
            self.sway_proc = subprocess.Popen(
                ['sway', '-c', str(config)],
                env=base,
                cwd=os.path.expanduser('~'),
                stdout=log,
                stderr=log,
            )
        end = time.monotonic() + 30
        while not up.exists():
            if self.sway_proc.poll() is not None or time.monotonic() > end:
                raise RuntimeError('the window system (sway) did not start')
            time.sleep(0.05)
        wayland, _, x11 = up.read_text().strip().partition(' ')
        self.sway = Sway(str(ipc))
        self.idle_env = {**base, 'WAYLAND_DISPLAY': wayland}
        self.fit_screen()
        self.env = {
            **base,
            **self.req['env'],
            'WAYLAND_DISPLAY': wayland,
            'XDG_SESSION_TYPE': 'wayland',
            'XDG_CURRENT_DESKTOP': 'sway',
        }
        if x11:
            self.env['DISPLAY'] = x11
        self.log.write_text('')
        self.share_clipboard()
        self.run(self.req['argv'])

    def run(self, argv: list[str]) -> None:
        with self.log.open('a') as log:
            self.children.append(
                subprocess.Popen(
                    argv,
                    env=self.env,
                    cwd=self.req['cwd'],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                )
            )
        self.empty_since = None

    def fit_screen(self) -> None:
        """Follow what the DM (or SCALE at the prompt) last said about the screen."""
        try:
            changed = screen().stat().st_mtime
            if changed == self.screen_time:
                return
            want = json.loads(screen().read_text())
        except (OSError, ValueError):
            return
        self.screen_time = changed
        for c in output_commands(want, [o['name'] for o in self.sway.outputs()]):
            self.sway.command(c)
        self.want = want
        if want.get('timeout', 0) != self.idle_after:
            self.watch_idle(want.get('timeout', 0))

    def share_clipboard(self) -> None:
        """What is copied in the program is for the pads too.  Sway lets a
        program without a window watch for that."""
        if not can_copy():
            return
        try:
            # the last program's: what was copied in it can be pasted in this one
            if clip_from_program().stat().st_mtime_ns > self.dm_copied():
                os.replace(clip_from_program(), clip_for_program())
        except OSError:
            pass  # nothing has been copied yet
        self.clip_watch = subprocess.Popen(
            [
                *('wl-paste', '--type', 'text', '--watch', 'sh', '-c', KEEP, 'sh'),
                *(clip_from_program(), clip_for_program()),
            ],
            env=self.idle_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    @staticmethod
    def dm_copied() -> int:
        """When something was last copied in a pad."""
        try:
            return clip_for_program().stat().st_mtime_ns
        except OSError:
            return 0

    def follow_clipboard(self) -> None:
        """Offer the program what was copied in a pad, or CPSCR's picture."""
        when = self.dm_copied()
        if self.clip_watch is None or when == self.clip_time:
            return
        self.clip_time = when
        try:
            # unbuffered, or wl-copy would begin where the buffer ended
            with clip_for_program().open('rb', buffering=0) as f:
                picture = f.read(len(PNG)) == PNG
                f.seek(0)
                # it stays behind, to hand the text out, until something else is copied
                subprocess.run(
                    ['wl-copy', '--type', 'image/png' if picture else 'text/plain;charset=utf-8'],
                    env=self.idle_env,
                    stdin=f,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                )
        except (OSError, subprocess.TimeoutExpired):
            pass  # logged off meanwhile, or sway is on its way out

    def watch_idle(self, minutes: int) -> None:
        """The screen timeout (SCRTO) while the program has the display.  Only
        the window system knows when a key was last pressed, or that a film is
        playing, and swayidle asks it; a file says what it found."""
        self.idle_after = minutes
        self.end_idle()
        if minutes and shutil.which('swayidle'):
            flag = shlex.quote(str(self.dir / 'dark'))
            self.idle = subprocess.Popen(
                [
                    'swayidle',
                    '-w',
                    'timeout',
                    str(60 * minutes),
                    f'touch {flag}',
                    'resume',
                    f'rm -f {flag}',
                ],
                env=self.idle_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def end_idle(self) -> None:
        if self.idle:
            self.idle.terminate()
            self.idle.wait()
            self.idle = None
        (self.dir / 'dark').unlink(missing_ok=True)
        self.darken(False)

    def follow_idle(self) -> None:
        # Behind IdaiOS there is never any input; the screen is not ours then.
        front, before = in_front(), self.front
        self.front = front
        if front and not before:
            self.watch_idle(self.idle_after)  # it has counted the time back there
        idle = front and (self.dir / 'dark').exists()
        if idle and self.want.get('lock'):
            locked().touch()
        if front and locked().exists():
            if hide():
                return  # the DM turns the display off, and asks for the password
            locked().unlink(missing_ok=True)
        self.darken(idle)

    def darken(self, dark: bool) -> None:
        """A panel loses its light, a monitor its signal, as in dm/dark.py."""
        if dark == self.dark:
            return
        self.dark = dark
        lights(not dark)
        try:
            for o in self.sway.outputs():
                if o.get('active') and not o['name'].startswith(displays.PANEL_KINDS):
                    self.sway.command(f'output {o["name"]} power {"off" if dark else "on"}')
        except (OSError, ValueError):
            pass  # sway has gone, and its hold on the screen too

    # ------------------------------------------------------------------ run
    def loop(self) -> None:
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        socket_path().unlink(missing_ok=True)
        listener.bind(str(socket_path()))
        listener.listen()
        clients: dict[socket.socket, bytes] = {}
        while not self.stop:
            for s in select.select([listener, *clients], [], [], 0.25)[0]:
                if s is listener:
                    clients[s.accept()[0]] = b''
                    continue
                try:
                    data = s.recv(65536)
                except OSError:
                    data = b''
                clients[s] += data
                while b'\n' in clients[s]:
                    line, clients[s] = clients[s].split(b'\n', 1)
                    self.take(s, json.loads(line))
                if not data:
                    del clients[s]
                    s.close()
                    if s is self.owner:  # the pad has gone
                        self.owner = None
                        self.quit(force=True)
            if (
                self.owner is None
                and self.quitting is None
                and time.monotonic() - self.started > 60
            ):
                self.quit(force=True)
            if self.sway_proc.poll() is not None:
                raise RuntimeError('the window system (sway) stopped')
            self.fit_screen()
            self.follow_idle()
            self.follow_clipboard()
            self.look()

    def take(self, s: socket.socket, msg: dict) -> None:
        if msg.get('owner'):
            self.owner = s
        if msg.get('open') or msg.get('new'):
            self.run([self.req['argv'][0], *msg['open']])
        if msg.get('quit'):
            self.why = msg.get('why', '')
            self.quit(bool(msg.get('force')))

    def quit(self, force: bool) -> None:
        """Close its windows, which lets it ask about unsaved work; ``force``
        gives it a moment and then ends it."""
        self.asked = True
        for w in self.sway.windows():
            self.sway.command(f'[con_id={w}] kill')
        if force:
            self.quitting = time.monotonic() + 3

    def look(self) -> None:
        """Has the program ended?"""
        now = time.monotonic()
        for p in self.children[:]:
            if p.poll() is not None:
                self.children.remove(p)
                self.code = p.returncode if p.returncode >= 0 else 128 - p.returncode
        if self.quitting is not None and now > self.quitting:
            self.stop = True
        elif self.sway.windows() or (self.children and not self.asked):
            self.empty_since = None  # (asked to quit, some stay on without a window)
        elif self.empty_since is None:
            self.empty_since = now
        elif self.owner is None and self.quitting is None and now - self.empty_since < 10:
            pass  # the pad is about to ask how it went
        elif self.children and now - self.empty_since < 2:
            pass
        elif (
            self.quitting is not None or self.asked or self.code or now - self.empty_since > LINGER
        ):
            self.stop = True

    # ------------------------------------------------------------------ end
    def finish(self, problem: str = '') -> None:
        self.end_idle()
        if self.clip_watch:
            self.clip_watch.terminate()
            self.clip_watch.wait()
        for p in self.children:
            p.terminate()
        end = time.monotonic() + 3  # it may have things to save
        while any(p.poll() is None for p in self.children) and time.monotonic() < end:
            time.sleep(0.05)
        if self.sway_proc and self.sway_proc.poll() is None:
            self.sway_proc.terminate()
            try:
                self.sway_proc.wait(5)
            except subprocess.TimeoutExpired:
                self.sway_proc.kill()
        said = f'{self.name} ended: {problem}.' if problem else ''
        if self.code and not self.asked and not problem:
            last = [s for s in self.log.read_text(errors='replace').splitlines() if s.strip()][-5:]
            said = '\n'.join([*last, f'{self.name} ended with status {self.code}.'])
        said = self.why or said
        if self.owner:
            try:
                self.owner.sendall(
                    json.dumps({'ended': self.code, **({'say': said} if said else {})}).encode()
                    + b'\n'
                )
            except OSError:
                pass  # the pad that started it is closed: nobody to tell
        elif problem:
            refusal().write_text(f'{self.name} could not start: {problem}.')
        socket_path().unlink(missing_ok=True)


def main() -> int:
    if not shutil.which('sway'):
        print('idaios-app: sway is not installed', file=sys.stderr)
        return 1

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    drop_ambient()
    r = Runner()
    try:
        with open('/dev/tty', 'w') as tty:
            tty.write(f'\x1b[2J\x1b[H\x1b[?25lStarting {r.name} ...\n')
    except OSError:
        pass
    problem = ''
    try:
        r.start()
        r.loop()
    except (RuntimeError, OSError, ValueError) as exc:
        problem = str(exc)
        print(f'idaios-app: {problem}', file=sys.stderr)
        r.code = r.code or 1
    finally:
        r.finish(problem)
    return 0


if __name__ == '__main__':
    sys.exit(main())
