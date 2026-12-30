"""SCRTO and the screen timeout: when the display is turned off, and what lights it again."""

import struct
import types

import pygame
import pytest
from driver import UCONSOLE, make

from idaios.borrow import runner
from idaios.dm import dark, settings
from idaios.dm.displays import Output

MONITOR = Output('card1', 'HDMI-A-1', True, (1920, 1080), 33)
PANEL = Output('card1', 'DSI-1', True, (720, 1280), 32)


def key(k, up=False):
    return pygame.event.Event(
        pygame.KEYUP if up else pygame.KEYDOWN, key=k, mod=0, scancode=0, unicode=''
    )


def text(ch):
    return pygame.event.Event(pygame.TEXTINPUT, text=ch)


def test_scrto(sh, monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    assert sh('scrto') == 'The screen timeout is set to 30 minutes\n'
    assert sh('scrto 10; screen_timeout') == 'The screen timeout is set to 10 minutes\n'
    assert sh('scrto 1; scrto') == 'The screen timeout is set to 1 minute\n'
    assert sh('scrto -none; scrto') == 'Screen timeout is currently turned off\n'
    assert settings.timeout() == 0
    for wrong in ('0', 'ten', '1.5', '10 20', '10 -none'):
        assert sh(f'scrto {wrong}') == '' and sh.errors
        assert settings.timeout() == 0


@pytest.fixture
def dm(monkeypatch, tmp_path):
    d = make(tmp_path, monkeypatch, **UCONSOLE).dm
    d.clock = 1000.0
    monkeypatch.setattr(dark.time, 'monotonic', lambda: d.clock)
    monkeypatch.setattr(dark.time, 'sleep', lambda s: None)
    light = tmp_path / 'backlight' / 'panel' / 'bl_power'
    light.parent.mkdir(parents=True)
    light.write_text('0')
    monkeypatch.setattr(dark, 'LIGHTS', light.parents[1])
    d.light, d.signals = light, []
    monkeypatch.setattr(
        dark,
        'signal',
        lambda out, on: out is not None and not out.panel and (d.signals.append(on) or True),
    )
    settings.save(timeout='15', saver='none')
    d.reopen = lambda: d.shown
    d.shown = types.SimpleNamespace(output=PANEL)
    d.timeout.looked = d.timeout.drawn = 0.0  # they were read from the real clock
    d.timeout.tick()
    d.timeout.stir()

    def later(minutes):
        d.clock += 60 * minutes
        d.timeout.tick()
        return d.timeout.dark

    d.later = later
    yield d
    d.end_session()
    pygame.quit()


def test_dark_after_15_minutes_and_any_input_lights_it(dm):
    assert not dm.later(14.9)
    assert dm.later(0.2) and dm.light.read_text() == '4'
    assert pygame.display.get_surface().get_bounding_rect().size and not any(
        pygame.transform.average_color(pygame.display.get_surface())[:3]
    )
    for ev in (
        pygame.event.Event(pygame.MOUSEMOTION, pos=(1, 1), rel=(1, 0), buttons=(0, 0, 0)),
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(1, 1), button=1),
        key(pygame.K_LSHIFT),
    ):
        dm.handle(ev)
        assert not dm.timeout.dark and dm.light.read_text() == '0' and dm.dirty
        assert not dm.later(14.9) and dm.later(0.2)
    dm.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(1, 1), rel=(0, 0), buttons=(0, 0, 0)))
    assert dm.timeout.dark  # nobody moved it
    assert dm.signals == []  # a panel keeps its signal


def test_the_key_that_lights_it_does_nothing_else(dm):
    line = lambda: dm.cur.in_pad.line(0)
    dm.later(16)
    for ev in (key(pygame.K_x), text('x'), key(pygame.K_x), text('x'), key(pygame.K_x, up=True)):
        dm.handle(ev)
    assert line() == ''
    for ev in (key(pygame.K_x), text('x'), key(pygame.K_x, up=True)):
        dm.handle(ev)
    assert line() == 'x'
    dm.later(16)
    for ev in (key(pygame.K_a), text('a'), key(pygame.K_b), text('b')):  # typed on quickly
        dm.handle(ev)
    assert line() == 'xb'


def test_a_monitor_loses_its_signal(dm):
    dm.shown.output = MONITOR
    dm.later(16)
    assert dm.signals == [False]
    dm.handle(key(pygame.K_a))
    assert dm.signals == [False, True]


def test_opens_the_display_again_if_the_signal_stays_away(dm, monkeypatch):
    dm.shown.output = MONITOR
    dm.later(16)
    again = []
    monkeypatch.setattr(dark, 'signal', lambda out, on: False)
    monkeypatch.setattr(dm, 'take_display', again.append)
    dm.reopen = lambda: 'display'
    dm.handle(key(pygame.K_a))
    assert again == ['display'] and not dm.timeout.dark


def test_windows_light_it_but_output_does_not(dm):
    dm.later(16)
    dm.cur.feed('something a program wrote\n')
    dm.timeout.tick()
    assert dm.timeout.dark
    dm.execute('cp /bin/cat')
    dm.timeout.tick()
    assert not dm.timeout.dark
    new = dm.cur
    dm.later(16)
    dm.remove_window(new)
    dm.timeout.tick()
    assert dm.timeout.dark


def test_scrto_counts_at_once(dm):
    settings.save(timeout='2')
    dm.later(0.1)
    assert not dm.later(1) and dm.later(1.1)
    settings.save(timeout='none')
    assert not dm.later(1) and dm.light.read_text() == '0'
    assert not dm.later(600)


def test_not_in_a_window_nor_while_a_program_has_the_display(dm):
    dm.away = True
    assert not dm.later(600)
    dm.away, dm.reopen = False, None
    assert not dm.later(600)


def test_signal_sets_dpms(monkeypatch, tmp_path):
    """Against a stand-in for the kernel; the ioctl numbers are drm.h's."""
    import ctypes

    calls, names = [], {5: b'EDID', 7: b'DPMS'}

    def ioctl(fd, request, arg):
        assert (request >> 16) & 0x3FFF == len(arg)
        if request == dark._GET_PROPERTIES:
            ids, _values, n, cid, kind, _ = struct.unpack('=QQIIII', arg)
            assert (cid, kind) == (33, 0xC0C0C0C0)
            if n:
                (ctypes.c_uint32 * n).from_address(ids)[:] = list(names)
            struct.pack_into('=I', arg, 16, len(names))
        elif request == dark._GET_PROPERTY:
            struct.pack_into('=32s', arg, 24, names[struct.unpack_from('=I', arg, 16)[0]])
        else:
            calls.append((fd, request & 0xFFFF, *struct.unpack('=QII', arg)))

    monkeypatch.setattr(dark.fcntl, 'ioctl', ioctl)
    monkeypatch.setattr(dark.os, 'listdir', lambda p: ['0', '9'])
    monkeypatch.setattr(
        dark.os, 'readlink', lambda p: '/dev/dri/card1' if p.endswith('/9') else '/dev/null'
    )
    assert dark.signal(MONITOR, False) and dark.signal(MONITOR, True)
    assert calls == [(9, 0x64AB, 3, 7, 33), (9, 0x64AB, 0, 7, 33)]
    assert not dark.signal(PANEL, False) and not dark.signal(None, False)
    assert len(calls) == 2


def test_a_borrowed_screen_goes_dark_too(monkeypatch, tmp_path):
    r = runner.Runner.__new__(runner.Runner)
    monkeypatch.setattr(runner, 'locked', lambda: tmp_path / 'locked')
    r.dir, r.dark, said, light = tmp_path, False, [], []
    r.front, r.idle, r.idle_after, r.want = True, None, 0, {}
    r.sway = types.SimpleNamespace(
        command=said.append,
        outputs=lambda: [
            {'name': 'DSI-1', 'active': True},
            {'name': 'HDMI-A-1', 'active': True},
            {'name': 'DP-1', 'active': False},
        ],
    )
    monkeypatch.setattr(runner, 'lights', light.append)
    front = [False]
    monkeypatch.setattr(runner, 'in_front', lambda: front[0])
    (tmp_path / 'dark').touch()
    r.follow_idle()
    assert said == light == []  # IdaiOS is in front, and in use
    front[0] = True
    r.follow_idle()
    assert said == light == []  # that was counted while nobody could see it
    (tmp_path / 'dark').touch()
    r.follow_idle()
    r.follow_idle()
    (tmp_path / 'dark').unlink()
    r.follow_idle()
    assert said == ['output HDMI-A-1 power off', 'output HDMI-A-1 power on'] and light == [
        False,
        True,
    ]


# ------------------------------------------------------------------ the screen saver
def shown():
    return pygame.image.tobytes(pygame.display.get_surface(), 'RGB')


def usual(dm):
    settings.path().unlink()
    dm.later(0.1)
    dm.timeout.stir()


def test_the_line_comes_after_10_minutes_and_goes_after_30(dm):
    usual(dm)
    assert not dm.later(9.9) and not dm.timeout.hides
    assert not dm.later(0.2) and dm.timeout.line and dm.timeout.hides
    first = shown()
    assert set(first) == {0, 255} and dm.light.read_text() == '0'
    dm.later(0.01)
    assert shown() != first and len(dm.timeout.line.trail) == 3
    assert dm.later(20) and dm.timeout.line is None and dm.light.read_text() == '4'
    dm.handle(key(pygame.K_x))
    assert not dm.timeout.hides and dm.dirty


def test_saver_now_and_the_key_that_ends_it(dm):
    dm.execute('saver')
    dm.timeout.tick()
    assert dm.timeout.line
    dm.handle(key(pygame.K_RETURN, up=True))  # let go of after typing SAVER
    dm.clock += 0.1
    dm.handle(key(pygame.K_RETURN))  # and held a little too long
    assert dm.timeout.line
    dm.clock += 1
    dm.handle(key(pygame.K_x))
    dm.handle(text('x'))
    assert not dm.timeout.hides and dm.cur.in_pad.line(0) == ''
    dm.reopen = None  # in a window too, when asked
    dm.execute('saver')
    dm.timeout.tick()
    assert dm.timeout.line


def test_saver_settings(dm):
    usual(dm)
    none = '  No password: there was no log-in.'
    for said, minutes, answer in (
        ('saver -s', 10, 'Screen saver after 10 minutes.' + none),
        ('saver 1', 1, 'Screen saver after 1 minute.' + none),
        ('saver off', 0, 'The screen saver is off.' + none),
    ):
        dm.execute(said)
        assert (settings.saver(), dm.dm_output) == (minutes, answer)
    for wrong in ('saver 0', 'saver soon', 'saver 5 off', 'saver -x'):
        dm.execute(wrong)
        assert 'say SAVER' in dm.dm_output and settings.saver() == 0
    dm.later(0.1)
    assert not dm.later(29) and not dm.timeout.hides
    settings.save(timeout='5', saver='10')  # the display goes off first
    dm.timeout.stir()
    dm.later(0.1)
    assert dm.later(5) and dm.timeout.line is None


@pytest.mark.parametrize('size', [(1280, 1024), (720, 1280), (320, 200)])
def test_the_line_stays_on_the_screen(size):
    import random

    from idaios.dm.saver import LINES, TrailingLine

    line = TrailingLine(size, random.Random(1))
    for _ in range(2000):
        line.step()
        assert all(0 <= v <= size[i % 2] - 1 for i, v in enumerate(line.at))
    assert len(line.trail) == LINES
