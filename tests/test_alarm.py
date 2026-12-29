"""SEND_ALARM, and the window it brings up."""

import getpass
import io

import pygame
import pytest
from driver import make

from idaios import alarm
from idaios.aegis.commands import alarm as send
from idaios.aegis.shell import Shell

ME = getpass.getuser()


@pytest.fixture
def dm(tmp_path, monkeypatch):
    run = tmp_path / 'run'
    run.mkdir()
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(run))
    d = make(tmp_path, monkeypatch)
    d.dm.alarms.start()
    yield d
    d.dm.alarms.stop()
    d.dm.end_session()
    pygame.quit()


def run(line):
    out, err = io.StringIO(), io.StringIO()
    status = Shell(io.StringIO(), out, err).run_toplevel(line)
    return out.getvalue(), err.getvalue(), status


def window(d):
    return next((w for w in d.dm.windows if w.name() == 'Alarm'), None)


def test_alarm_comes_up_and_leaves_the_cursor_where_it_was(dm):
    assert dm.prompt()
    here = dm.dm.cur
    dm.type('half a li')
    out, err, status = run("send_alarm 'The build is done.' -me -l")
    assert (err, status) == ('', 0) and out == f'//node_4e0  {ME}\n'
    assert dm.wait(lambda: window(dm))
    win = window(dm)
    assert win.pad.lines[-1].strip() == 'The build is done.'
    assert f'from {ME} on //node_4e0' in win.pad.lines[0]
    assert dm.dm.cur is here and dm.dm.focus == 'pad' and dm.dm.stack[-1] is win
    dm.type('ne')
    assert dm.lines == ['half a line']
    dm.dm.draw()


def test_alarms_share_one_window_and_the_last_is_in_view(dm):
    for n in range(9):
        run(f'send_alarm number {n} -myn')
    assert dm.wait(lambda: window(dm) and any('number 8' in s for s in window(dm).pad.lines))
    win = window(dm)
    assert win.active.first_line() + win.active.rows >= win.pad.count
    win.icon = True
    run('send_alarm more -me')
    assert dm.wait(lambda: not win.icon)
    dm.cmd('wc alarm')
    assert window(dm) is None and dm.dm.windows


def test_alarm_says_when_nobody_gets_it(dm, monkeypatch):
    _, err, status = run('send_alarm hello -user nobody_here')
    assert 'nobody_here: not delivered' in err and status
    _, err, status = run(f'send_alarm hello -user nobody_here {ME}')
    assert 'nobody_here: not delivered' in err and status
    dm.dm.state = 'login'
    assert 'not delivered' in run('send_alarm hello -myn')[1]
    dm.dm.alarms.stop()
    assert 'not delivered' in run('send_alarm hello -me')[1]


@pytest.mark.parametrize(
    'line', ['send_alarm', 'send_alarm -me', 'send_alarm hi', 'send_alarm hi -di 9']
)
def test_alarm_needs_a_text_and_somebody(dm, line):
    _, err, status = run(line)
    assert 'Usage' in err and status


def test_alarm_goes_to_other_nodes(dm, monkeypatch):
    asked = {}

    def ask_all(ids, argv, timeout=10, data='', since=''):
        asked.update(dict.fromkeys(ids, argv))
        return {
            n: {'shown': ME} if n == '9e00' else send.NetError(f'//node_{n} does not answer')
            for n in ids
        }

    monkeypatch.setattr(send, 'ask_all', ask_all)
    monkeypatch.setattr(
        send.peers, 'load', lambda: {'nodes': {'9e00': {}, '32d8': {}}, 'homes': {}}
    )
    out, err, _ = run('send_alarm hi -alln -l')
    assert out.splitlines() == [f'//node_4e0  {ME}', f'//node_9e00  {ME}'] and not err
    assert asked == {'9e00': ['--net-alarm'], '32d8': ['--net-alarm']}


def test_listener_survives_nonsense(dm):
    assert 'why' in alarm.arrives({'text': 'no address'})
    assert 'why' in alarm.arrives([])
    assert 'shown' in alarm.arrives({'text': 'x', 'by': 'y', 'node': 'z', 'to': None})
