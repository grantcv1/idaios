"""What the DM says about who leaves the cable.
(tests/two_nodes/nodes.sh has cables to pull.)"""

import pygame
import pytest
from driver import make
from records import record

from idaios.dm import settings
from idaios.net import doors, peers, roll, wire


class Lan:
    """A cable, a clock, and who answers."""

    def __init__(self):
        self.up, self.pc = True, False
        self.there = {'9e00', '32d8', '4e0'}
        self.doors = []
        self.now = 1000.0
        self.asked = []

    def ping(self, nid, wait=0.4):
        self.asked.append(nid)
        return 0.4 if nid in self.there and self.up else None


@pytest.fixture
def lan(net, monkeypatch, tmp_path):
    """This node knows 9e00, 32d8 and 4e0, and all are on the cable."""
    monkeypatch.setenv('HOME', str(tmp_path))
    peers.merge([record('9e00'), record('32d8'), record('4e0')])
    c = Lan()
    monkeypatch.setattr(wire, 'ping', c.ping)
    monkeypatch.setattr(wire, 'up', lambda: c.up or c.pc)
    monkeypatch.setattr(wire, 'ports', lambda: ['eth0'] if c.up and not c.pc else [])
    monkeypatch.setattr(roll.wsl, 'here', lambda: c.pc)
    monkeypatch.setattr(doors, 'waiting', lambda: c.doors)
    monkeypatch.setattr(roll.time, 'monotonic', lambda: c.now)
    monkeypatch.setattr(roll.time, 'time', lambda: c.now)
    c.roll = roll.Roll()

    def after(seconds):
        """Look as often as the thread would, and collect what there is to say."""
        said, end = [], c.now + seconds
        while c.now < end:
            wait = c.roll.look()
            while line := c.roll.news():
                said.append(line)
            c.now += wait
        return said

    c.after = after
    return c


def test_how_things_are_at_first_is_no_news(lan):
    lan.there = {'9e00'}
    assert lan.after(120) == []


def test_a_node_leaves_and_comes_back(lan):
    lan.after(20)
    lan.there -= {'32d8'}
    assert lan.after(20) == ['//node_32d8 has left the cable.']
    assert lan.after(300) == []  # once is enough
    lan.there |= {'32d8'}
    assert lan.after(40) == ['//node_32d8 has joined the cable.']


def test_one_lost_answer_is_not_leaving(lan):
    lan.after(20)
    lan.there -= {'32d8'}
    lan.roll.look()
    lan.there |= {'32d8'}
    lan.now += 2
    assert lan.after(60) == []


def test_several_at_once_share_a_line(lan):
    peers.merge([record('4e1'), record('4e2')])
    lan.there |= {'4e1', '4e2'}
    lan.after(20)
    lan.there -= {'4e1', '4e0'}
    assert lan.after(20) == ['//node_4e0 and //node_4e1 have left the cable.']
    lan.there |= {'4e1', '4e0'}
    lan.after(40)
    lan.there -= {'4e1', '4e0', '4e2'}
    assert lan.after(20) == ['3 nodes have left the cable.']


def test_this_nodes_own_cable_speaks_for_itself_alone(lan):
    lan.after(20)
    lan.up = False
    assert lan.after(60) == ['This node is off the cable.']
    asked = len(lan.asked)
    assert lan.after(60) == [] and len(lan.asked) == asked  # nobody to ask
    lan.there -= {'32d8'}
    lan.up = True
    assert lan.after(60) == ['This node is on the cable.']


def test_a_cable_pulled_while_the_others_are_asked(lan, monkeypatch):
    lan.after(20)

    def ping(nid, wait=0.4):
        lan.up = False

    monkeypatch.setattr(wire, 'ping', ping)
    assert lan.after(60) == ['This node is off the cable.']


def test_all_of_them_at_once_is_one_cable(lan):
    lan.after(20)
    lan.there = set()
    assert lan.after(20) == ['No other node answers on the cable.']


def test_the_last_one_to_leave_is_named(lan):
    lan.there = {'9e00'}
    lan.after(20)
    lan.there = set()
    assert lan.after(20) == ['//node_9e00 has left the cable.']


def test_a_node_that_is_taken_out_or_added_is_no_news(lan):
    lan.after(20)
    peers.drop('32d8')
    peers.merge([record('4e1')])
    lan.there = {'9e00', '4e0', '4e1'}
    assert lan.after(60) == []


def test_who_is_not_there_is_seldom_asked(lan):
    lan.there = {'9e00', '4e0'}
    lan.after(120)
    assert lan.asked.count('32d8') == 4 and lan.asked.count('9e00') == 12


def test_nobody_is_asked_while_nobody_looks(lan):
    lan.after(20)
    asked = len(lan.asked)
    lan.roll.resting = True
    lan.there -= {'32d8'}
    assert lan.after(600) == [] and len(lan.asked) == asked
    lan.roll.resting = False
    assert lan.after(20) == ['//node_32d8 has left the cable.']


def test_news_found_just_before_the_screen_went_dark_is_kept(lan):
    lan.after(20)
    lan.there -= {'32d8'}
    for _ in range(4):
        lan.now += lan.roll.look()
    lan.roll.resting = True
    assert lan.roll.news() == ''
    lan.roll.resting = False
    assert lan.roll.news() == '//node_32d8 has left the cable.'


def test_waking_up_is_a_new_start(lan):
    lan.after(20)
    lan.now += 3600
    lan.there = set()  # the network isn't back yet
    lan.now += lan.roll.look()
    lan.there = {'9e00'}
    assert '//node_32d8 has left the cable.' not in lan.after(60)


# ------------------------------------------------------------------ a PC
def test_a_pc_is_there_while_its_call_is(lan):
    peers.merge([record('c1d')])
    lan.doors = ['c1d-wire-00']
    lan.after(20)
    assert 'c1d' not in lan.asked  # it can't be
    lan.doors = []
    lan.after(60)
    lan.doors = ['c1d-wire-01']  # it slept, and called again
    assert lan.after(120) == []
    lan.doors = ['c1d-other-02', 'c1d-wire-01']  # on Wi-Fi; the old one never heard
    assert lan.after(120) == ['//node_c1d has left the cable.']
    lan.doors = ['c1d-other-02', 'c1d-wire-03']
    assert lan.after(60) == ['//node_c1d has joined the cable.']


def test_a_pc_cannot_tell_its_own_cable_from_the_others(lan):
    lan.pc = True
    lan.there = {'9e00'}
    lan.after(20)
    lan.there = set()
    assert lan.after(60) == []
    assert lan.after(60) == ['No other node answers on the cable.']


def test_the_doors_that_are_open(net, tmp_path, monkeypatch):
    import os
    import socket

    ends = {}
    for way in ('wire', 'other'):
        path = doors.frame(f'9e00-{way}')['path']
        ends[way] = socket.socket(socket.AF_UNIX)
        ends[way].bind(path)
        ends[way].listen()
    assert [n.split('-')[1] for n in doors.waiting()] == ['other', 'wire']
    os.utime(path, (0, 0))  # somebody went in, and nobody spoke
    assert [n.split('-')[1] for n in doors.waiting()] == ['wire']
    ends['wire'].close()  # an ended call leaves its door behind
    assert doors.waiting() == []
    ends['other'].close()


# ------------------------------------------------------------------ WIRE -MSG, and the screen
def test_wire_msg(lan, net):
    lan.after(20)
    net('wire -msg off')
    assert not settings.cable_messages() and 'does not say' in net('wire')
    asked = len(lan.asked)
    lan.there -= {'32d8'}
    assert lan.after(60) == [] and len(lan.asked) == asked
    net('wire -msg on')
    assert lan.after(60) == [] and 'does not say' not in net('wire')
    for wrong in ('wire -msg', 'wire -msg maybe', 'wire on'):
        net(wrong)
        assert net.status


def test_the_dm_says_it_but_not_over_a_question(lan, tmp_path, monkeypatch):
    d = make(tmp_path, monkeypatch)
    try:
        d.dm.cable = lan.roll
        d.dm.dm_output = ''
        lan.after(20)
        lan.there -= {'32d8'}
        for _ in range(4):
            lan.now += lan.roll.look()
        d.dm.asking = (object(), None)
        d.dm.tell_news()
        assert d.dm.dm_output == ''
        d.dm.asking = None
        d.dm.tell_news()
        assert d.dm.dm_output == '//node_32d8 has left the cable.'
    finally:
        d.dm.asking = None
        d.dm.end_session()
        pygame.quit()
