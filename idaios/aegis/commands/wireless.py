"""WIFI and BLUETOOTH: join a network, pair a device, from a numbered list.

Both are extensions to Aegis.  They work through Linux's own programs, nmcli
(NetworkManager) and bluetoothctl (BlueZ), which remember what was joined.
"""

from __future__ import annotations

import fcntl
import getpass
import os
import re
import select
import shutil
import signal
import struct
import subprocess
import termios
import time
from dataclasses import dataclass

from ... import wsl
from ..opts import Parsed, parse
from ..shell import ERROR, OK, WARNING, Ctx, ShellError, command, lend_terminal

SCAN = 10  # seconds BLUETOOTH looks for devices
_ENV = {'LC_ALL': 'C.UTF-8', 'TERM': 'dumb'}


# ------------------------------------------------------------------ both
def _can_ask(ctx: Ctx) -> bool:
    try:
        return ctx.shell.tty_in.isatty()
    except ValueError:
        return False


def _answer(ctx: Ctx, prompt: str) -> str:
    ctx.stdout.write(prompt + ' ')
    ctx.stdout.flush()
    return ctx.shell.tty_in.readline().strip()


def _choose(ctx: Ctx, prompt: str, count: int) -> int | None:
    """A number from the list, counted from 0, or None for just Return."""
    while True:
        text = _answer(
            ctx,
            f'{prompt} (1 to {count}, or Return for none):'
            if count > 1
            else f'{prompt} (1, or Return for none):',
        )
        if not text or text.lower() in ('q', 'n'):
            return None
        if text.isdecimal() and 1 <= int(text) <= count:
            return int(text) - 1
        ctx.stdout.write('Type a number from the list.\n')


def _one_action(p: Parsed, names: tuple[str, ...], usage: str) -> str:
    """Which of the options that exclude each other was given."""
    given = [n for n in names if p.has(n)]
    if len(given) > 1 or (given and given[0] in ('ON', 'OFF', 'L') and p.rest) or len(p.rest) > 1:
        raise ShellError(f'Usage: {usage}')
    return given[0] if given else ''


def _plain(text: str) -> str:
    """A name that came over the air, without anything a terminal would act on."""
    return ''.join(c if c.isprintable() else '?' for c in text)


# ------------------------------------------------------------------ Wi-Fi
_WIFI = 'WIFI [name] [-HIDDEN] | WIFI -L | WIFI -FORGET name | WIFI -ON | WIFI -OFF'


@dataclass
class Network:
    ssid: str
    signal: int
    security: str
    here: bool = False


def _nmcli(*args: str, secret: str | None = None, timeout: int = 60) -> tuple[int, str, str]:
    if wsl.here():
        raise ShellError(
            "Windows looks after this node's Wi-Fi: use the network icon on its taskbar"
        )
    if shutil.which('nmcli') is None:
        raise ShellError(
            'this node has no nmcli.  WIFI works through NetworkManager (package network-manager)'
        )

    def go(argv: list[str], timeout: int | None = timeout) -> tuple[int, str, str]:
        # A password goes in on standard input: arguments show in PST.
        try:
            r = subprocess.run(
                argv,
                input=(secret or '') + '\n',
                capture_output=True,
                text=True,
                errors='replace',
                env=os.environ | _ENV,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return 3, '', 'no answer from NetworkManager'
        return r.returncode, r.stdout, r.stderr

    code, out, err = go(['nmcli', *args])
    if (
        code
        and re.search(r'not authorized|insufficient privileges', err, re.I)
        and shutil.which('sudo')
    ):
        with lend_terminal():  # a person is typing
            code, out, err = go(['sudo', '-p', 'Linux password for %p: ', 'nmcli', *args], None)
    return code, out, err


def _why(err: str, out: str = '', secret: str | None = None) -> str:
    """What nmcli said went wrong, as the end of a sentence."""
    lines = [s for s in (err.strip() or out.strip()).splitlines() if s.strip()]
    said = (
        re.sub(r'^Error: ', '', lines[-1].strip()).rstrip('.') if lines else 'nmcli did not say why'
    )
    return said.replace(secret, '...') if secret else said


def _fields(line: str) -> list[str]:
    """One line of nmcli -t: fields between colons, a colon in one as \\:"""
    return [re.sub(r'\\(.)', r'\1', f) for f in re.findall(r'(?:^|:)((?:\\.|[^:\\])*)', line)]


def _networks(rescan: bool = True) -> list[Network]:
    """The networks in range, strongest first, each name once."""

    def ask(how: str) -> tuple[int, str, str]:
        return _nmcli(
            '-t', '-f', 'IN-USE,SIGNAL,SECURITY,SSID', 'device', 'wifi', 'list', '--rescan', how
        )

    code, out, err = ask('yes' if rescan else 'no')
    if code and rescan:  # it looked a moment ago and won't again yet
        code, out, err = ask('auto')
    if code:
        raise ShellError(_why(err))
    found: dict[str, Network] = {}
    for line in out.splitlines():
        f = _fields(line)
        if len(f) != 4 or not f[3]:
            continue  # a hidden network has no name
        n = Network(
            f[3], int(f[1]) if f[1].isdecimal() else 0, '' if f[2] == '--' else f[2], f[0] == '*'
        )
        old = found.get(n.ssid)
        if old:
            n = Network(
                n.ssid, max(old.signal, n.signal), old.security or n.security, old.here or n.here
            )
        found[n.ssid] = n
    return sorted(found.values(), key=lambda n: (not n.here, -n.signal, n.ssid))


def _saved() -> dict[str, list[str]]:
    """The networks this node remembers: name to NetworkManager's connections."""
    code, out, err = _nmcli('-t', '-f', 'UUID,TYPE', 'connection', 'show')
    if code:
        raise ShellError(_why(err))
    got: dict[str, list[str]] = {}
    for line in out.splitlines():
        f = _fields(line)
        if len(f) == 2 and f[1] in ('802-11-wireless', 'wifi'):
            code, ssid, _ = _nmcli(
                '-t', '-f', '802-11-wireless.ssid', 'connection', 'show', 'uuid', f[0]
            )
            if code == 0 and ssid.strip():
                got.setdefault(':'.join(_fields(ssid.rstrip('\n'))[1:]), []).append(f[0])
    return got


def _need_radio() -> None:
    code, out, err = _nmcli('-t', '-f', 'DEVICE,TYPE', 'device')
    if code:
        raise ShellError(_why(err))
    if not any(_fields(s)[-1] == 'wifi' for s in out.splitlines()):
        raise ShellError('NetworkManager has no Wi-Fi on this node')
    code, out, _ = _nmcli('radio', 'wifi')
    if out.strip() == 'disabled':
        raise ShellError('Wi-Fi is off.  WIFI -ON turns it on')


def _kind(n: Network) -> str:
    return n.security or 'open'


def _show_networks(ctx: Ctx, nets: list[Network], saved: dict[str, list[str]]) -> None:
    ctx.stdout.write('  No.  Signal  Security          Network\n')
    for i, n in enumerate(nets, 1):
        note = '  (connected)' if n.here else '  (known)' if n.ssid in saved else ''
        ctx.stdout.write(f'{i:>5}  {n.signal:>5}%  {_kind(n):<16}  {_plain(n.ssid)}{note}\n')


@command('WIFI', 'WIFI', 'join a Wi-Fi network, picked from a list')
def cmd_wifi(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-L': 'flag', '-ON': 'flag', '-OFF': 'flag', '-FORGET': 'flag', '-HIDDEN': 'flag'},
        _WIFI,
    )
    what = _one_action(p, ('L', 'ON', 'OFF', 'FORGET', 'HIDDEN'), _WIFI)
    if what in ('FORGET', 'HIDDEN') and not p.rest:
        raise ShellError(f'-{what} needs the name of a network')
    if what in ('ON', 'OFF'):
        code, _, err = _nmcli('radio', 'wifi', what.lower())
        if code:
            raise ShellError(_why(err))
        ctx.stdout.write(f'Wi-Fi is {what.lower()}.\n')
        return OK
    name = str(p.rest[0]) if p.rest else None
    if what == 'FORGET':
        return _forget_network(ctx, name)
    _need_radio()
    saved = _saved()
    if what == 'HIDDEN':
        return _join(ctx, Network(name, 0, '?'), saved, hidden=True)
    ctx.stdout.write('Looking for networks ...\n')
    ctx.stdout.flush()
    nets = _networks()
    if name is not None:
        net = next((n for n in nets if n.ssid == name), None)
        if net is None:
            same = [n for n in nets if n.ssid.lower() == name.lower()]
            if len(same) != 1:
                raise ShellError(
                    f'"{name}" - no such network in range.  If it hides its name: WIFI "{name}" -HIDDEN'
                )
            net = same[0]
        return _join(ctx, net, saved)
    if not nets:
        ctx.stdout.write('No networks in range.\n')
        return WARNING
    _show_networks(ctx, nets, saved)
    if what == 'L' or not _can_ask(ctx):
        return OK
    k = _choose(ctx, 'Join which', len(nets))
    return OK if k is None else _join(ctx, nets[k], saved)


def _join(ctx: Ctx, net: Network, saved: dict[str, list[str]], hidden: bool = False) -> int:
    shown = _plain(net.ssid)
    if net.here:
        ctx.stdout.write(f'Already connected to {shown}.\n')
        return OK
    if '802.1X' in net.security:
        raise ShellError(
            f'"{shown}" asks for a user name as well as a password, which WIFI can\'t do.  '
            'Set it up on the Linux desktop (ASIDE), and WIFI can join it after that'
        )
    known = saved.get(net.ssid, [])
    if known:
        ctx.stdout.write(f'Joining {shown} ...\n')
        ctx.stdout.flush()
        code, out, err = _nmcli('--wait', '45', 'connection', 'up', 'uuid', known[0], timeout=60)
        if code == 0:
            return _joined(ctx, shown)
        if not re.search(r'secret|password', err + out, re.I):
            raise ShellError(f'"{shown}" - {_why(err, out)}')
        ctx.stdout.write("The password kept for it doesn't work.\n")
    password = None
    if net.security:
        if not _can_ask(ctx):
            raise ShellError(f'"{shown}" needs a password, and there is nobody here to ask')
        try:
            password = getpass.getpass("Wi-Fi password (it won't show): ")
        except EOFError:
            password = ''
        if not password and not hidden:
            ctx.stdout.write('Not joined.\n')
            return WARNING
    if password or not known:
        if (
            password
            and not hidden
            and 'WEP' not in net.security
            and not 8 <= len(password.encode()) <= 64
        ):
            raise ShellError('a Wi-Fi password has 8 to 63 characters.  Not joined')
        ctx.stdout.write(f'Joining {shown} ...\n')
        ctx.stdout.flush()
    argv = ['--wait', '45', 'device', 'wifi', 'connect', net.ssid] + (
        ['hidden', 'yes'] if hidden else []
    )
    if password:
        argv.insert(0, '--ask')
    code, out, err = _nmcli(*argv, secret=password, timeout=60)
    if code == 0 and not out.lstrip().startswith('Error'):
        return _joined(ctx, shown)
    if not known:  # nmcli keeps what it made even when it was wrong
        for uuid in _saved().get(net.ssid, []):
            _nmcli('connection', 'delete', 'uuid', uuid)
    said = _why(err, out, password)
    if re.search(r'secrets were required|property is invalid|no secrets', said, re.I):
        said = 'the password was not accepted'
    raise ShellError(f'"{shown}" - {said}.  Not joined')


def _joined(ctx: Ctx, shown: str) -> int:
    code, out, _ = _nmcli('-t', '-f', 'TYPE,STATE,DEVICE', 'device')
    dev = next(
        (f[2] for f in map(_fields, out.splitlines()) if f[0] == 'wifi' and f[1] == 'connected'),
        None,
    )
    at = ''
    if dev:
        code, out, _ = _nmcli('-g', 'IP4.ADDRESS', 'device', 'show', dev)
        if code == 0 and out.strip():
            at = f'  This node is {out.split("|")[0].split("/")[0].strip()}.'
    ctx.stdout.write(f'Connected to {shown}.{at}\n')
    return OK


def _forget_network(ctx: Ctx, name: str) -> int:
    uuids = _saved().get(name)
    if not uuids:
        raise ShellError(f'"{name}" - this node doesn\'t know that network')
    for uuid in uuids:
        code, _, err = _nmcli('connection', 'delete', 'uuid', uuid)
        if code:
            raise ShellError(_why(err))
    ctx.stdout.write(f'Forgot {_plain(name)}.\n')
    return OK


# ------------------------------------------------------------------ Bluetooth
_BT = 'BLUETOOTH [name | address] | BLUETOOTH -L | BLUETOOTH -FORGET name | BLUETOOTH -ON | BLUETOOTH -OFF'
_ADDR = re.compile(r'[0-9A-F]{2}(?::[0-9A-F]{2}){5}')
_KINDS = {
    'input-keyboard': 'keyboard',
    'input-mouse': 'mouse',
    'input-gaming': 'game pad',
    'input-tablet': 'tablet',
    'phone': 'phone',
    'computer': 'computer',
    'printer': 'printer',
}
_ERRORS = {
    'AuthenticationFailed': 'the code was wrong, or the device refused',
    'AuthenticationCanceled': 'the device called it off',
    'AuthenticationRejected': 'the device refused',
    'AuthenticationTimeout': "the device didn't answer in time",
    'ConnectionAttemptFailed': "it can't be reached.  Is it still in pairing mode?",
    'page-timeout': "it can't be reached.  Is it on, and near?",
    'profile-unavailable': 'nothing on this node can use it.  Sound needs a sound server, such as PipeWire',
    'not available': "it can't be found any more.  Is it still in pairing mode?",
}


@dataclass
class Device:
    addr: str
    name: str
    kind: str = ''
    paired: bool = False
    connected: bool = False
    trusted: bool = True  # it may connect by itself
    bonded: bool = True  # the pairing is kept over a restart

    @property
    def named(self) -> bool:
        return self.name.replace('-', ':').upper() != self.addr


def _btctl(*args: str) -> str:
    if shutil.which('bluetoothctl') is None:
        raise ShellError(
            'this node has no bluetoothctl.  BLUETOOTH works through BlueZ (package bluez)'
        )
    try:
        r = subprocess.run(
            ['bluetoothctl', *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors='replace',
            env=os.environ | _ENV,
            timeout=8,
        )
    except subprocess.TimeoutExpired:
        raise ShellError(
            "Bluetooth's service isn't answering.  Try: sudo systemctl start bluetooth"
        ) from None
    return _clean(r.stdout + r.stderr)


def _clean(text: str) -> str:
    return re.sub(r'\x1b\[[0-9;?]*[A-Za-z]|[\x01\x02\r]', '', text)


def _has(info: str, what: str) -> bool:
    """Is this line in it?  Newer ones add lines such as LE.Bonded: no."""
    return re.search(rf'^\s*{what}\s*$', info, re.M) is not None


def _devices() -> list[Device]:
    """Every device BlueZ knows of or has just seen."""
    got = {}
    for line in _btctl('devices').splitlines():
        m = re.match(rf'Device ({_ADDR.pattern}) (.*)', line.strip())
        if not m:
            continue
        info = _btctl('info', m[1])
        icon = re.search(r'^\s*Icon: (\S+)', info, re.M)
        kind = icon[1] if icon else ''
        got[m[1]] = Device(
            m[1],
            m[2],
            'sound' if kind.startswith('audio') else _KINDS.get(kind, ''),
            _has(info, 'Paired: yes'),
            _has(info, 'Connected: yes'),
            not _has(info, 'Trusted: no'),
            not _has(info, 'Bonded: no'),
        )
    return sorted(
        got.values(), key=lambda d: (not d.connected, not d.paired, d.name.lower(), d.addr)
    )


def _need_adapter() -> None:
    if 'Controller ' not in _btctl('list'):
        raise ShellError('this node has no Bluetooth that Linux can use')


def _power(on: bool) -> None:
    word = 'on' if on else 'off'
    out = _btctl('power', word)
    if 'succeeded' not in out and on and shutil.which('rfkill'):
        subprocess.run(['rfkill', 'unblock', 'bluetooth'], capture_output=True)
        time.sleep(1)
        out = _btctl('power', word)
    if 'succeeded' not in out:
        raise ShellError(f'Bluetooth would not turn {word}.  Try: sudo rfkill unblock bluetooth')


def _powered() -> bool:
    return 'Powered: yes' in _btctl('show')


class Talk:
    """bluetoothctl kept running: a scan and the answering of a device's
    questions last only as long as the program that started them."""

    def __init__(self) -> None:
        self.master, slave = os.openpty()
        # So wide that it never folds a line.  Echo stays on: without it,
        # bluetoothctl doesn't show its questions.
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 500, 0, 0))
        self.proc = subprocess.Popen(
            ['bluetoothctl', '--agent', 'KeyboardDisplay'],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=os.environ | _ENV,
            start_new_session=True,
        )
        os.close(slave)
        self.text = ''
        m = self.wait(r'Agent registered|Failed to register agent[^\n]*', 8)
        if m is None or m[0].startswith('Failed'):
            self.close()
            raise ShellError(
                "Bluetooth's service isn't answering properly.  Try: sudo systemctl restart bluetooth"
            )

    def say(self, line: str) -> None:
        os.write(self.master, line.encode() + b'\n')

    def wait(self, pattern: str, seconds: float) -> re.Match | None:
        """What it says next that fits, or None if it doesn't in time."""
        end = time.monotonic() + seconds
        while True:
            m = re.search(pattern, self.text)
            if m:
                self.text = self.text[m.end() :]
                return m
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.master], [], [], left)[0]:
                return None
            try:
                got = os.read(self.master, 4096)
            except OSError:
                got = b''
            if not got:
                raise ShellError('bluetoothctl stopped by itself')
            self.text = _clean(self.text + got.decode('utf-8', 'replace'))

    def close(self) -> None:
        try:
            self.say('quit')
            self.proc.wait(2)
        except (OSError, subprocess.TimeoutExpired):
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        os.close(self.master)


@command('BLUETOOTH', 'BLUETOOTH', 'connect a Bluetooth device, picked from a list')
def cmd_bluetooth(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'flag', '-ON': 'flag', '-OFF': 'flag', '-FORGET': 'flag'}, _BT)
    what = _one_action(p, ('L', 'ON', 'OFF', 'FORGET'), _BT)
    if what == 'FORGET' and not p.rest:
        raise ShellError('-FORGET needs the name or address of a device')
    _need_adapter()
    if what in ('ON', 'OFF'):
        _power(what == 'ON')
        ctx.stdout.write(f'Bluetooth is {what.lower()}.\n')
        return OK
    name = str(p.rest[0]) if p.rest else None
    if what == 'L':
        known = [d for d in _devices() if d.paired or d.connected]
        if known:
            _show_devices(ctx, known)
        else:
            ctx.stdout.write('No devices are paired with this node.\n')
        return OK
    if what == 'FORGET':
        d = _pick(name, [d for d in _devices() if d.paired])
        if 'removed' not in _btctl('remove', d.addr):
            raise ShellError(f'"{name}" - could not be forgotten')
        ctx.stdout.write(f'Forgot {_plain(d.name)}.\n')
        return OK
    if not _powered():
        _power(True)
    talk = Talk()
    try:
        return _find_and_connect(ctx, talk, name)
    finally:
        talk.close()


def _find_and_connect(ctx: Ctx, talk: Talk, name: str | None) -> int:
    if name is not None:  # one it knows needs no looking for
        known = [d for d in _devices() if d.paired]
        if any(_fits(name, d) for d in known):
            return _connect(ctx, talk, _pick(name, known))
    ctx.stdout.write(
        f'Looking for devices, {SCAN} seconds.  A new one has to be in pairing mode ...\n'
    )
    ctx.stdout.flush()
    talk.say('scan on')
    m = talk.wait(r'Discovery started|Failed to start discovery[^\n]*', 5)
    if m is None or m[0].startswith('Failed'):
        raise ShellError('Bluetooth would not start looking.  Try again in a moment')
    time.sleep(SCAN)
    found = _devices()
    if name is not None:
        d = _pick(name, found)
    else:
        show = [d for d in found if d.named or d.paired]
        if show:
            _show_devices(ctx, show)
        rest = len(found) - len(show)
        if rest:
            ctx.stdout.write(f'{rest} more did not give a name.\n')
        if not show:
            ctx.stdout.write('Nothing found.\n')
            return WARNING
        if not _can_ask(ctx):
            return OK
        k = _choose(ctx, 'Connect which', len(show))
        if k is None:
            return OK
        d = show[k]
    talk.say('scan off')  # connecting goes better when it isn't looking
    talk.wait(r'Discovery stopped|Failed to stop', 3)
    return _connect(ctx, talk, d)


def _show_devices(ctx: Ctx, devs: list[Device]) -> None:
    ctx.stdout.write('  No.  Kind       Device\n')
    names = [d.name.lower() for d in devs]
    for i, d in enumerate(devs, 1):
        state = ['connected'] if d.connected else ['paired'] if d.paired else []
        if d.paired and not d.bonded:
            state.append('pairing not saved')
        elif d.paired and not d.trusted:
            state.append('not trusted')
        note = f'  ({", ".join(state)})' if state else ''
        if names.count(d.name.lower()) > 1:  # two with one name: tell them apart
            note = f'  {d.addr}{note}'
        ctx.stdout.write(f'{i:>5}  {d.kind or "-":<9}  {_plain(d.name)}{note}\n')


def _fits(name: str, d: Device) -> bool:
    return name.lower() == d.name.lower() or name.upper() == d.addr


def _pick(name: str, devs: list[Device]) -> Device:
    fit = [d for d in devs if _fits(name, d)]
    if not fit:
        raise ShellError(f'"{name}" - no such device')
    if len(fit) > 1:
        raise ShellError(
            f'"{name}" - more than one has that name.  Give the address: '
            + ', '.join(d.addr for d in fit)
        )
    return fit[0]


def _reason(line: str) -> str:
    for word, said in _ERRORS.items():
        if word in line:
            return said
    return line.split('org.bluez.Error.')[-1].strip() or 'it did not say why'


_ASKS = (
    r'\[agent\] (?:Passkey: (?P<key>\d{6})|PIN code: (?P<pin>\S+)\s*\n|Confirm passkey (?P<confirm>\d+) \(yes/no\):'
    r'|(?P<enter>Enter (?:PIN code|passkey)[^:]*):|(?P<allow>(?:Accept pairing|Authorize service)[^\n]*?\(yes/no\):))'
)


def _pair(ctx: Ctx, talk: Talk, d: Device) -> None:
    ctx.stdout.write(f'Pairing with {_plain(d.name)} ...\n')
    ctx.stdout.flush()
    talk.say(f'pair {d.addr}')
    told = None
    asked: set[str] = set()
    while True:
        m = talk.wait(
            rf'{_ASKS}|(?P<ok>Pairing successful)|(?P<no>Failed to pair:[^\n]*\n|Device \S+ not available)',
            60,
        )
        if m is None:
            talk.say(f'cancel-pairing {d.addr}')
            raise ShellError(f'"{_plain(d.name)}" - it didn\'t answer in time')
        if m['ok']:
            return
        if m['no']:
            if 'AlreadyExists' in m['no']:
                return
            raise ShellError(f'"{_plain(d.name)}" - {_reason(m["no"])}')
        code = m['key'] or m['pin']
        if not code:
            if m[0] in asked:  # the same question, drawn again
                continue
            asked.add(m[0])
        if code:
            if code != told:  # it says it again for every key that is typed
                told = code
                ctx.stdout.write(f'On the device, type  {code}  and press Enter.\n')
                ctx.stdout.flush()
        elif m['confirm']:
            yes = _can_ask(ctx) and ctx.query(f'Does the device show {m["confirm"]}? (y/n)') in (
                'y',
                'g',
            )
            talk.say('yes' if yes else 'no')
        elif m['enter']:
            if not _can_ask(ctx):
                raise ShellError(
                    f'"{_plain(d.name)}" - it asks for a code, and there is nobody here to ask'
                )
            code = _answer(ctx, 'The code the device shows, or that came with it (often 0000):')
            if not re.fullmatch(r'[\x21-\x7e]{1,16}', code):
                raise ShellError("that can't be a code.  Not paired")
            talk.say(code)
        else:
            yes = _can_ask(ctx) and ctx.query(
                f'Let {_plain(d.name)} pair with this node? (y/n)'
            ) in ('y', 'g')
            talk.say('yes' if yes else 'no')


def _connect(ctx: Ctx, talk: Talk, d: Device) -> int:
    shown = _plain(d.name)
    already = d.connected and d.paired
    if not d.paired:
        _pair(ctx, talk, d)
    # Without this, BlueZ refuses a keyboard that calls after a restart.
    talk.say(f'trust {d.addr}')
    talk.wait(r'trust succeeded|Failed to set trust[^\n]*|Device \S+ not available', 5)
    if not already:
        talk.say(f'connect {d.addr}')
        m = talk.wait(
            r'Connection successful|Failed to connect:[^\n]*\n|Device \S+ not available', 30
        )
        if m is None or not m[0].startswith('Connection'):
            if (m and 'AlreadyConnected' in m[0]) or _has(_btctl('info', d.addr), 'Connected: yes'):
                pass  # a keyboard may get there first by itself
            else:
                ctx.err(
                    f'"{shown}" - it is paired, but not connected: '
                    + (_reason(m[0]) if m else "it didn't answer in time")
                )
                return ERROR
    return _will_return(ctx, d, 'is connected already' if already else 'is connected')


def _will_return(ctx: Ctx, d: Device, so: str) -> int:
    """Say if the device will connect by itself, from what BlueZ has on it."""
    shown = _plain(d.name)
    info = _btctl('info', d.addr)
    if _has(info, 'Bonded: no'):
        why = f'the pairing was not saved.  Type BLUETOOTH -FORGET {d.addr}, and pair it again'
    elif not _has(info, 'Trusted: yes'):
        why = f'it could not be trusted.  Try: bluetoothctl trust {d.addr}'
    else:
        ctx.stdout.write(f'{shown} {so}, and will connect by itself from now on.\n')
        return OK
    ctx.stdout.write(f"{shown} {so}, but won't connect by itself after a restart: {why}\n")
    return WARNING
