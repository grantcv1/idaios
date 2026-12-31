"""A node that is off keeps people waiting once, and not again until it is back."""

import getpass
import json
import os
import time

import pygame
import pytest
from driver import make
from records import record

from idaios.aegis import names
from idaios.aegis.shell import Shell
from idaios.net import away, connect, join, mount, peers

OFF = '//node_32d8 does not answer'


@pytest.fixture
def off(far, monkeypatch):
    """The node of the home is off, and has just been found to be."""
    monkeypatch.setattr(connect, 'glance', lambda node: False)
    monkeypatch.setattr(connect, 'alive', lambda node: False)
    far.off = True
    far.answers.set()
    with pytest.raises(peers.NetError):
        mount.reach('32d8')
    far.asked = 0
    return far


def grow_old(seconds=away.STALE + 1):
    path = peers.ssh_dir() / 'off-32d8'
    then = time.time() - seconds
    os.utime(path, (then, then))


def new_shell(capsys, first=False):
    sh = Shell()
    sh.go_home('sh', first=first)
    return sh, capsys.readouterr().err


def test_a_node_that_is_off_is_not_waited_for_again(off):
    off.answers.clear()  # whoever asked it would wait
    began = time.monotonic()
    for _ in range(3):
        with pytest.raises(peers.NetError, match=OFF):
            mount.reach('32d8')
        with mount.no_waiting(), pytest.raises(peers.NetError, match=OFF):
            mount.reach('32d8')
    assert time.monotonic() - began < 1


def test_after_a_while_a_program_looks_whether_it_is_back(off, monkeypatch):
    looks = []
    monkeypatch.setattr(connect, 'glance', lambda node: bool(looks.append(node)))
    grow_old()
    for _ in range(2):
        with pytest.raises(peers.NetError):
            mount.reach('32d8')
    assert looks == ['32d8']  # and the next one goes by that
    monkeypatch.setattr(connect, 'glance', lambda node: True)
    off.off = False
    grow_old()
    mount.reach('32d8')
    assert not away.is_off('32d8')


def test_files_that_say_nothing_are_not_waited_for_because_the_node_is_there(off, monkeypatch):
    away.went('32d8', quiet=True)
    monkeypatch.setattr(connect, 'glance', lambda node: pytest.fail('it would say yes'))
    grow_old()
    with pytest.raises(peers.NetError):
        mount.reach('32d8')


def test_what_is_wrong_otherwise_does_not_count_as_off(far, monkeypatch):
    def ensure(node):
        raise peers.NetError('sshfs is not installed')

    monkeypatch.setattr(mount, 'ensure', ensure)
    with pytest.raises(peers.NetError, match='sshfs'):
        mount.reach('32d8')
    assert not away.is_off('32d8')


def test_shells_say_it_once(off, capsys):
    sh, said = new_shell(capsys)
    assert OFF in said and sh.nd == os.path.expanduser('~')
    assert new_shell(capsys)[1] == ''
    assert OFF in new_shell(capsys, first=True)[1]  # after log-in it is news again
    assert new_shell(capsys)[1] == ''
    away.came('32d8')
    time.sleep(0.01)
    away.went('32d8')
    assert OFF in new_shell(capsys)[1]  # it was back in between


def test_a_shell_that_was_not_to_wait_spares_the_next_one(far, monkeypatch, capsys):
    def quits():
        raise KeyboardInterrupt

    monkeypatch.setattr(names, 'account_home', quits)
    new_shell(capsys)
    assert away.is_off('32d8')


def test_the_dm_says_when_it_is_back(off, capsys, monkeypatch):
    new_shell(capsys)
    watch = away.Watch()
    monkeypatch.setattr(join, 'tell', lambda ids: [])
    watch.look()
    assert watch.news.empty() and away.is_off('32d8')
    monkeypatch.setattr(connect, 'glance', lambda node: True)
    off.off = False
    watch.look()
    assert watch.news.get_nowait() == '//node_32d8 is back.  New shells start in your home there.'
    assert not away.is_off('32d8')
    watch.look()
    assert watch.news.empty()


def test_a_node_that_nobody_missed_comes_back_unannounced(off, monkeypatch):
    monkeypatch.setattr(join, 'tell', lambda ids: [])
    monkeypatch.setattr(connect, 'glance', lambda node: True)
    off.off = False
    watch = away.Watch()
    watch.look()
    assert not away.is_off('32d8') and watch.news.empty()


def test_what_a_node_missed_is_passed_on_when_it_is_back(off, monkeypatch):
    asked = []

    def ask_all(ids, argv, timeout=10, **more):
        asked.extend(ids)
        if off.off:
            return {n: peers.NetError(f'//node_{n} does not answer') for n in ids}
        return {n: {'nodes': [], 'gone': {}, 'homes': {}, 'places': {}} for n in ids}

    monkeypatch.setattr(join, 'ask_all', ask_all)
    monkeypatch.setattr(join, 'letter', lambda: '')
    monkeypatch.setattr(peers, 'this_node', lambda: record('7ffa'))
    monkeypatch.setenv('IDAIOS_NODE_ID', '7ffa')
    peers.set_home('7ffa', getpass.getuser(), '/home/grant')
    assert join.pass_on() == ['32d8'] and not asked  # known to be off: no wait for it
    watch = away.Watch()
    watch.look()
    assert not asked
    monkeypatch.setattr(connect, 'glance', lambda node: True)
    off.off = False
    watch.look()
    assert asked == ['32d8']
    watch.look()
    assert asked == ['32d8']  # once will do


def test_the_latest_home_wins_also_from_a_node_whose_clock_is_slow(far, monkeypatch):
    monkeypatch.setenv('IDAIOS_NODE_ID', '7ffa')
    me, later = getpass.getuser(), time.time() + 9999
    data = json.loads((peers.ssh_dir() / 'nodes.json').read_text())
    data['homes'][me]['since'] = later
    (peers.ssh_dir() / 'nodes.json').write_text(json.dumps(data))
    peers.set_home('7ffa', me, '/home/grant')
    peers.merge([], homes={me: data['homes'][me]})
    assert peers.load()['homes'][me]['id'] == '7ffa'


def test_a_look_goes_every_way_at_once(monkeypatch):
    monkeypatch.setattr(connect.doors, 'is_open', lambda node: '')
    monkeypatch.setattr(connect.wire, 'answers', lambda node: False)
    monkeypatch.setattr(connect, '_ping_where_it_was', lambda node, wait: wait == 1)
    assert connect.glance('32d8')
    monkeypatch.setattr(connect, '_ping_where_it_was', lambda node, wait: False)
    assert not connect.glance('32d8')


def test_the_dm_uses_the_home_here_at_once(off, tmp_path, monkeypatch):
    d = make(tmp_path, monkeypatch)
    try:
        off.answers.clear()
        (tmp_path / 'notes').mkdir()
        for line in (f'cv {tmp_path}/notes', 'ce ~/new'):
            d.cmd(line)
            assert not d.dm.held and 'Waiting' not in d.dm.dm_output, line
        assert OFF in d.dm.dm_output  # and says where the file is
    finally:
        d.dm.end_session()
        pygame.quit()
