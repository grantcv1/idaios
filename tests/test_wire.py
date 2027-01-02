"""The cable, without one: addresses, which way is taken, and what LCNODE says.
(tests/two_nodes/nodes.sh has cables to pull.)"""

import os
import re
import signal
import subprocess

import pytest

from idaios.net import connect, info, join, mount, peers, remote, wire

ROUTES = """Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlan0\t00000000\t0100A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
eth0\t0000FEA9\t00000000\t0001\t0\t0\t100\t0000FFFF\t0\t0\t0
"""


@pytest.fixture
def cable(net, monkeypatch, tmp_path):
    """This node has a cable in, and 9e00 answers there while it is in ``there``."""
    (tmp_path / 'proc/net').mkdir(parents=True)
    (tmp_path / 'proc/net/route').write_text(ROUTES)
    port = tmp_path / 'sys/class/net/eth0'
    port.mkdir(parents=True)
    (port / 'carrier').write_text('1\n')
    (port / 'speed').write_text('1000\n')
    monkeypatch.setattr(wire, 'PROC', tmp_path / 'proc')
    monkeypatch.setattr(wire, 'SYS', tmp_path / 'sys')
    monkeypatch.setattr(wire, '_answered', {})
    monkeypatch.setattr(wire, 'has_address', lambda nid: True)

    class Cable:
        def __init__(self):
            self.there = {'9e00'}
            self.asked = []

        def plug(self, on):
            (port / 'carrier').write_text(f'{on:d}\n')

    c = Cable()

    def ping(nid, wait=0.4):
        c.asked.append(nid)
        return 0.4 if nid in c.there else None

    monkeypatch.setattr(wire, 'ping', ping)
    return c


def test_an_address_follows_from_the_node_id():
    assert wire.address('7ffa') == '169.254.127.250'
    assert wire.address('32d8') == '169.254.50.216'
    assert wire.address('c1d') == '169.254.12.29'


def test_every_node_id_has_an_address_that_may_be_used():
    for nid in ('0', '1', 'ff', '100', 'feff', 'ff00', 'ffff', '10000', 'ffffffff'):
        a, b, c, d = map(int, wire.address(nid).split('.'))
        assert (a, b) == (169, 254) and 1 <= c <= 254 and 0 <= d <= 255
    assert len({wire.address(f'{n:x}') for n in range(0x4E0, 0x4E4)}) == 4


def test_a_cable_counts_only_when_it_is_in(cable):
    assert wire.ports() == ['eth0'] and wire.speed('eth0') == 1000
    cable.plug(False)
    assert wire.ports() == [] and not wire.answers('9e00') and cable.asked == []


def test_the_cable_is_tried_first(cable, monkeypatch):
    connect.remember('9e00', '192.168.1.9', 22)
    assert next(connect.candidates('9e00')) == ('169.254.158.0', 22)
    cable.plug(False)
    assert next(connect.candidates('9e00')) == ('192.168.1.9', 22)


def test_the_other_address_is_kept_for_when_the_cable_is_out(cable):
    connect.remember('9e00', '192.168.1.9', 22)
    connect.remember('9e00', wire.address('9e00'), 22)
    connect.heard({'4e0': [wire.address('4e0'), 22]})  # from a node that is on the cable
    assert connect.addresses() == {'9e00': ['192.168.1.9', 22]}


def test_a_node_that_is_not_on_the_cable_is_not_asked_each_time(cable):
    cable.there = set()
    assert not wire.answers('9e00') and not wire.answers('9e00')
    assert len(cable.asked) == 1
    cable.there = {'9e00'}
    assert wire.ask('9e00') is not None and wire.answers('9e00')  # WIRE looks at once


def test_a_new_node_is_looked_for_on_the_cable(cable, monkeypatch):
    cable.there = {'4e0'}
    asked = []

    def run(argv, **kw):
        asked.append(argv[-1])
        return subprocess.CompletedProcess(argv, 0, f'{argv[-1]} ssh-ed25519 KEY\n', '')

    monkeypatch.setattr(join.subprocess, 'run', run)
    assert join.find('4e0') == ('169.254.4.224', 22, 'ssh-ed25519 KEY')
    assert asked == ['169.254.4.224']


def test_a_network_with_only_a_cable_has_a_name(cable, monkeypatch):
    monkeypatch.setattr(connect, 'own_address', lambda: '')
    assert connect.own_network() == '169.254.0.0/16'


# ------------------------------------------------------------------ changing over
@pytest.fixture
def ran(monkeypatch):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', run)
    return calls


def test_commands_change_over(cable, ran):
    wire.connected('9e00', by_wire=False)
    remote.ssh('9e00', ['date'])
    assert ran[-1][-3:] == ['-O', 'stop', 'node-9e00']  # what runs there may finish
    wire.connected('9e00', by_wire=True)
    remote.ssh('9e00', ['date'])
    assert len(ran) == 1  # it goes the right way already
    cable.plug(False)
    remote.ssh('9e00', ['date'])
    assert ran[-1][-3:] == ['-O', 'exit', 'node-9e00']


def test_files_change_over(cable, ran, monkeypatch):
    monkeypatch.setenv(wire.PURPOSE, 'files')
    wire.connected('9e00', by_wire=False)
    mount._change_over('9e00', '/net/node-9e00')
    assert ran == [['fusermount3', '-u', '/net/node-9e00']]  # not by force
    wire.connected('9e00', by_wire=True)
    mount._change_over('9e00', '/net/node-9e00')
    assert len(ran) == 1


def test_a_cable_that_is_pulled_ends_only_our_ssh(cable, monkeypatch, tmp_path):
    ended = []
    monkeypatch.setattr(os, 'kill', lambda pid, sig: ended.append((pid, sig)))
    wire._note('9e00', 'files').write_text('wire 77')
    cable.plug(False)
    mount._change_over('9e00', '/net/node-9e00')  # that ssh has ended by itself
    (tmp_path / 'proc/77').mkdir()
    (tmp_path / 'proc/77/cmdline').write_bytes(b'vi\0node-9e00\0')  # its number was used again
    mount._change_over('9e00', '/net/node-9e00')
    assert ended == []
    (tmp_path / 'proc/77/cmdline').write_bytes(b'/usr/bin/ssh\0-x\0node-9e00\0-s\0sftp\0')
    mount._change_over('9e00', '/net/node-9e00')
    assert ended == [(77, signal.SIGTERM)]


def test_a_busy_cable_is_not_given_up(cable, monkeypatch):
    wire._note('9e00', 'files').write_text('wire 77')
    monkeypatch.setattr(wire, 'ping', lambda nid, wait=0.4: 900.0 if wait > 1 else None)
    assert wire.wanted('9e00', 'files') and not wire.wanted('9e00', 'commands')


# ------------------------------------------------------------------ LCNODE
def test_lcnode_says_who_is_on_the_cable(cable, net, monkeypatch):
    about = info.this()
    monkeypatch.setattr(
        info, 'survey', lambda: {n: about | {'id': n} for n in ('7ffa', '9e00', '32d8')}
    )
    monkeypatch.setattr(connect, 'browse', dict)
    peers.merge([peers.load()['nodes']['9e00'] | {'id': '32d8'}])

    def ways():
        rows = {ln.split()[0].lower(): ln for ln in net('lcnode').splitlines() if '//node_' in ln}
        assert 'cable' not in rows['7ffa'] and 'Wi-Fi' not in rows['7ffa']
        return [re.split('  +', rows[n].strip())[4] for n in ('9e00', '32d8')]

    assert ways() == ['cable', 'Wi-Fi or router']
    cable.plug(False)
    cable.asked.clear()
    assert ways() == ['Wi-Fi or router'] * 2 and cable.asked == []


def test_lcnode_before_the_installer_ran(cable, net, monkeypatch):
    monkeypatch.setattr(wire, 'has_address', lambda nid: False)
    assert 'run install.sh again' in net('lcnode -me')
