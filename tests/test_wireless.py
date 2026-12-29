"""WIFI and BLUETOOTH, with stand-ins for nmcli and bluetoothctl."""

import io
import os

import pytest

from idaios.aegis.commands import wireless
from idaios.ask import gate


class Typed(io.StringIO):
    def isatty(self):
        return True


def program(path, text):
    path.write_text('#!/bin/sh\n' + text)
    path.chmod(0o755)


@pytest.fixture
def bin(tmp_path, monkeypatch):
    d = tmp_path / 'bin'
    d.mkdir()
    monkeypatch.setenv('PATH', f'{d}:{os.environ["PATH"]}')
    monkeypatch.setenv('LOG', str(tmp_path / 'log'))
    return d


NMCLI = r"""
echo "$*" >> "$LOG"
case "$*" in
  *"wifi list"*) printf '%s\n' ' :80:WPA2:Home\: Net' ' :30:WPA2:Home\: Net' '*:60::Cafe' ' :50:WPA2 802.1X:Work' ' :90:WPA2:' ' :40:WPA2:Known' ;;
  *"UUID,TYPE"*) echo u1:802-11-wireless; echo u2:802-3-ethernet ;;
  *"show uuid u1"*) echo 802-11-wireless.ssid:Known ;;
  "-t -f DEVICE,TYPE device") echo wlan0:wifi ;;
  "-t -f TYPE,STATE,DEVICE device") echo wifi:connected:wlan0 ;;
  *IP4.ADDRESS*) echo 10.0.0.7/24 ;;
  "radio wifi") echo enabled ;;
  *"wifi connect"*) read -r pw; [ "$pw" = "right one" ] || { echo "Error: Secrets were required, but not provided." >&2; exit 4; } ;;
esac
"""


@pytest.fixture
def wifi(sh, bin):
    program(bin / 'nmcli', NMCLI)
    return sh


def test_the_list(wifi):
    out = wifi('wifi -l').splitlines()
    assert [s.split(None, 2)[2] for s in out[2:]] == [
        'open              Cafe  (connected)',
        'WPA2              Home: Net',
        'WPA2 802.1X       Work',
        'WPA2              Known  (known)',
    ]
    assert wifi('wifi') == '\n'.join(out) + '\n'  # nobody to ask: only the list


def test_joining_by_number_keeps_the_password_off_the_command_line(wifi, tmp_path, monkeypatch):
    wifi.shell.tty_in = Typed('7\n2\n')
    monkeypatch.setattr(wireless.getpass, 'getpass', lambda prompt: 'right one')
    out = wifi('wifi')
    assert 'Type a number from the list.' in out
    assert out.endswith('Connected to Home: Net.  This node is 10.0.0.7.\n')
    log = (tmp_path / 'log').read_text()
    assert 'device wifi connect Home: Net' in log and 'right one' not in log


def test_a_wrong_password(wifi, monkeypatch):
    wifi.shell.tty_in = Typed('')
    monkeypatch.setattr(wireless.getpass, 'getpass', lambda prompt: 'wrong one')
    wifi('wifi "home: net"')
    assert 'the password was not accepted.  Not joined' in wifi.errors
    monkeypatch.setattr(wireless.getpass, 'getpass', lambda prompt: 'short')
    wifi('wifi "home: net"')
    assert '8 to 63' in wifi.errors


def test_a_known_network_and_the_rest(wifi, tmp_path):
    assert 'Connected to Known' in wifi('wifi known')
    assert 'connection up uuid u1' in (tmp_path / 'log').read_text()
    assert wifi('wifi -forget Known') == 'Forgot Known.\n'
    assert wifi('wifi cafe').endswith('Already connected to Cafe.\n')
    wifi('wifi work')
    assert 'user name' in wifi.errors
    wifi('wifi nowhere')
    assert 'no such network' in wifi.errors
    wifi('wifi -on -off')
    assert 'Usage' in wifi.errors


# Asks and tells as bluetoothctl 5.72 does.
BTCTL = r"""
A=AA:BB:CC:DD:EE
case "$1" in
  list) echo "Controller 00:01:02:03:04:05 node [default]" ;;
  show) echo "	Powered: yes" ;;
  devices) echo "Device $A:01 Keys"; echo "Device $A:02 Phone"; echo "Device $A:03 AA-BB-CC-DD-EE-03" ;;
  info) echo "	Icon: input-keyboard"
    if [ -f "$LOG.$2.old" ]; then echo "	Paired: yes"; echo "	Connected: yes"; else echo "	Paired: no"; echo "	Connected: no"; fi
    [ -f "$LOG.$2.lost" ] && echo "	Bonded: no"
    echo "	LE.Bonded: no"
    if [ -f "$LOG.$2.trusted" ]; then echo "	Trusted: yes"; else echo "	Trusted: no"; fi ;;
  --agent)
    echo "Agent registered"
    while read -r word addr; do
      case "$word $addr" in
        "scan on") echo "Discovery started" ;;
        "scan off") echo "Discovery stopped" ;;
        "pair $A:01") for k in 1 2; do printf '\033[0;91m[agent]\033[0m Passkey: 012345\n'; done; echo "Pairing successful" ;;
        "pair $A:02") echo "Request confirmation"; printf '\033[0;94m[agent]\033[0m Confirm passkey 004711 (yes/no): '
           read -r yes; if [ "$yes" = yes ]; then echo "Pairing successful"
           else echo "Failed to pair: org.bluez.Error.AuthenticationFailed"; fi ;;
        trust*) [ -f "$LOG.stuck" ] || : > "$LOG.$addr.trusted"; echo "Changing $addr trust succeeded" ;;
        connect*) echo "Connection successful" ;;
        quit*) exit 0 ;;
      esac
    done ;;
esac
"""


@pytest.fixture
def bluetooth(sh, bin, monkeypatch):
    program(bin / 'bluetoothctl', BTCTL)
    monkeypatch.setattr(wireless, 'SCAN', 0)
    return sh


def test_a_keyboard_with_a_code(bluetooth):
    bluetooth.shell.tty_in = Typed('1\n')
    out = bluetooth('bluetooth')
    assert '    1  keyboard   Keys\n' in out and '1 more did not give a name.' in out
    assert out.count('On the device, type  012345  and press Enter.') == 1
    assert out.endswith('Keys is connected, and will connect by itself from now on.\n')


@pytest.mark.parametrize('answer, status', [('y', 0), ('n', 3)])
def test_a_phone_that_shows_a_code(bluetooth, answer, status):
    bluetooth.shell.tty_in = Typed(answer + '\n')
    bluetooth('bluetooth phone')
    assert bluetooth.errors.count('Does the device show 004711?') == 1
    assert bluetooth.status == status


def test_one_connected_already_is_trusted_too(bluetooth, tmp_path):
    (tmp_path / 'log.AA:BB:CC:DD:EE:01.old').touch()
    assert 'Keys  (connected, not trusted)' in bluetooth('bluetooth -l')
    assert (
        bluetooth('bluetooth keys')
        == 'Keys is connected already, and will connect by itself from now on.\n'
    )
    assert (tmp_path / 'log.AA:BB:CC:DD:EE:01.trusted').exists()
    assert 'Keys  (connected)' in bluetooth('bluetooth -l')


@pytest.mark.parametrize(
    'mark, said',
    [('AA:BB:CC:DD:EE:01.lost', 'pairing was not saved'), ('stuck', 'could not be trusted')],
)
def test_it_says_when_a_device_will_not_come_back(bluetooth, tmp_path, mark, said):
    (tmp_path / f'log.{mark}').touch()
    out = bluetooth('bluetooth keys')
    assert "won't connect by itself" in out and said in out
    assert bluetooth.status == wireless.WARNING


def test_two_with_one_name_show_their_addresses():
    out = io.StringIO()
    ctx = type('C', (), {'stdout': out})
    wireless._show_devices(
        ctx,
        [
            wireless.Device('AA:01', 'Pad', paired=True),
            wireless.Device('AA:02', 'Pad'),
            wireless.Device('AA:03', 'Mouse'),
        ],
    )
    assert 'Pad  AA:01  (paired)\n' in out.getvalue() and 'Pad  AA:02\n' in out.getvalue()
    assert 'Mouse\n' in out.getvalue()


def test_no_bluetooth(sh, bin):
    program(bin / 'bluetoothctl', 'exit 0\n')
    sh('bluetooth')
    assert 'no Bluetooth' in sh.errors


def test_names_from_the_air_are_made_plain():
    assert wireless._plain('a\x1b]0;x\x07b') == 'a?]0;x?b'


def test_a_model_asks_every_time():
    for line in ('wifi', 'bluetooth'):
        v = gate.check(line, '/')
        assert v.ask and not v.may_repeat
