"""Doors: a node that can't be connected to, reached through the call it made.
(tests/two_nodes/nodes.sh can hide a node for real.)"""

import os
import socket
import threading

import pytest

from idaios.net import connect, doors, peers, remote, wire


@pytest.fixture
def door(net, monkeypatch):
    """Makes a door for 9e00, with somebody behind it who says ``greeting``."""
    monkeypatch.setattr(connect, 'candidates', lambda nid: [])
    open_ones = []

    def make(way, greeting=b'SSH-2.0-test\r\n'):
        path = doors.frame(f'9e00-{way}')['path']
        s = socket.socket(socket.AF_UNIX)
        s.bind(path)
        s.listen()
        open_ones.append(s)

        def serve():
            kept = []
            while True:
                try:
                    c, _ = s.accept()
                except OSError:
                    return
                kept.append(c)
                c.sendall(greeting)

        threading.Thread(target=serve, daemon=True).start()
        return path, s

    yield make
    for s in open_ones:
        s.close()


def test_a_door_is_for_a_node_in_the_catalogue(net):
    path = doors.frame('9e00-wire')['path']
    assert os.path.basename(path).startswith('9e00-wire-')
    assert os.stat(os.path.dirname(path)).st_mode & 0o777 == 0o700
    for name in ('32d8-wire', '9e00', '9e00-', '../9e00-wire', '9e00-wire/x'):
        with pytest.raises(peers.NetError):
            doors.frame(name)


def test_a_connection_goes_through_the_door_by_cable_first(door):
    door('other')
    door('wire')
    s, way = doors.enter('9e00')
    assert way == 'wire' and s.recv(4) == b'SSH-'  # looking at it took nothing away
    s.close()
    s = connect.connect('9e00')
    assert s.family == socket.AF_UNIX
    s.close()
    assert doors.is_open('9e00') == 'wire'


def test_a_call_that_ended_leaves_no_door(door):
    path, s = door('wire')
    s.shutdown(socket.SHUT_RDWR)
    s.close()
    assert doors.enter('9e00') is None and not os.path.exists(path)
    assert doors.is_open('9e00') == '' and connect.connect('9e00') is None


def test_a_caller_that_sleeps_is_not_waited_for_twice(door, monkeypatch):
    waits = []
    wait = socket.socket.settimeout

    class Quick(socket.socket):
        def settimeout(self, t):
            waits.append(t)
            wait(self, t and t / 20)

    asleep, _ = door('wire', b'')
    monkeypatch.setattr(doors.socket, 'socket', Quick)
    assert doors.enter('9e00') is None and doors.is_open('9e00') == ''
    assert waits == [3, 1]
    awake, _ = door('other')
    waits.clear()
    s, way = doors.enter('9e00')
    s.close()
    assert way == 'other' and waits == [3, None]
    assert os.path.exists(asleep)
    door('wire')  # it calls again
    assert not os.path.exists(asleep) and os.path.exists(awake)


def test_nobody_passes_on_the_near_end_of_a_door(net):
    connect.heard({'c1d': ['127.0.0.1', 22], '4e0': ['::1', 22], '32d8': ['192.168.1.5', 22]})
    assert set(connect.addresses()) == {'32d8'}


class Line:
    def __init__(self):
        self.ended = None

    def poll(self):
        return self.ended

    def terminate(self):
        self.ended = -15


def test_the_caller_keeps_a_line_to_every_node(net, monkeypatch):
    called, now, cable = [], [1000.0], set()

    def call(nid, way):
        called.append((nid, way))
        if nid == '32d8':
            raise peers.NetError('it is off')
        return Line()

    monkeypatch.setattr(doors, '_call', call)
    monkeypatch.setattr(doors.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(wire, 'wanted', lambda nid, purpose: nid in cable)
    peers.merge([{**peers.load()['nodes']['9e00'], 'id': '32d8'}])
    c = doors.Caller()

    def look(after=15):
        now[0] += after
        called.clear()
        c.look()
        return sorted(called)

    assert look() == [('32d8', 'other'), ('9e00', 'other')]
    assert look() == []
    assert look(60) == [('32d8', 'other')]  # tried again, but not all the time
    cable.add('9e00')
    assert look() == [('9e00', 'wire')]
    first = dict(c.lines['9e00'])
    assert set(first) == {'wire', 'other'}  # somebody may be using the older one
    first['other'].ended = 255
    assert look() == []
    cable.clear()
    assert ('9e00', 'other') in look(60) and first['wire'].ended
    line = c.lines['9e00']['other']
    peers.drop('9e00')
    look()
    assert line.ended and '9e00' not in c.lines


def test_the_call(net, monkeypatch):
    seen = []
    monkeypatch.setattr(remote, 'ask', lambda nid, argv, since: seen.append(argv) or {'path': '/d'})
    monkeypatch.setattr(doors.subprocess, 'Popen', lambda argv, **k: seen.append((argv, k['env'])))
    doors._call('9e00', 'wire')
    asked, (argv, env) = seen
    assert asked == ['--net-door', '7ffa-wire']
    assert argv[-1] == 'node-9e00' and argv[argv.index('-R') + 1] == '/d:127.0.0.1:22'
    assert 'ControlPath=none' in argv and env[wire.PURPOSE] == doors.PURPOSE
