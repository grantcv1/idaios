"""DSPST and the clock: the counting, the note to the DM, the pictures and their keys."""

import json
import os
import time

import pytest

from idaios.aegis.commands import stats

pygame = pytest.importorskip('pygame')

from test_pads import CTRL, SHIFT, F, d, make  # noqa: E402,F401


def proc(root, cpu, procs, disk=0, net=(0, 0, 0)):
    """A /proc: cpu is (busy, idle) ticks; procs {pid: (name, kernel?, ticks)}."""
    (root / 'net').mkdir(parents=True, exist_ok=True)
    for p in root.glob('[0-9]*'):
        (p / 'stat').unlink()
        p.rmdir()
    (root / 'stat').write_text(f'cpu {cpu[0]} 0 0 {cpu[1]} 0 0 0 0 0 0\n')
    for pid, (name, kernel, ticks) in procs.items():
        (root / str(pid)).mkdir()
        f = [
            'S',
            '1',
            '1',
            '1',
            '0',
            '0',
            str(0x200000 if kernel else 0),
            *['0'] * 4,
            str(ticks),
            '0',
            *['0'] * 6,
            str(pid),
        ]
        (root / str(pid) / 'stat').write_text(f'{pid} ({name}) ' + ' '.join(f) + ' 0 0\n')
    (root / 'diskstats').write_text(
        f'179 0 mmcblk0 {disk} 0 0 0 0 0 0\n179 1 mmcblk0p1 {disk} 0 0 0 0 0 0\n'
    )
    row = lambda n, a, b: f'  {n}: 0 {a} 0 0 0 0 0 0 0 {b} 0 0 0 0 0 0\n'  # noqa: E731
    (root / 'net/dev').write_text(
        'x\ny\n'
        + row('lo', net[2], net[2])
        + row('wlan0', net[0], net[1])
        + row('docker0', 9e9, 9e9).replace('9000000000.0', '900')
    )


def figures(s, i=0):
    return dict(s[i]['rows'])


def test_the_figures(tmp_path):
    a = {
        1: ('systemd', False, 5),
        2: ('kworker/0:1', True, 10),
        9: ('fire (fox)', False, 100),
        10: ('quiet', False, 3),
    }
    proc(tmp_path, (1000, 1000), a)
    c = stats.Statistics(proc=str(tmp_path))
    c.last.when -= 2.0
    a[2], a[9] = ('kworker/0:1', True, 30), ('fire (fox)', False, 150)
    a[11] = ('new', False, 10)  # started in between: all of it counts
    proc(tmp_path, (1100, 1100), a, disk=20, net=(40, 20, 6))
    s = c.next()
    assert figures(s) == {
        'Null Process': 50,
        'OS processes': 10,
        'fire (fox)': 25,
        'new': 5,
        'quiet': 0,
        'init': 0,
    }
    names = [n for n, _ in s[0]['rows']]
    assert names == ['Null Process', 'OS processes', 'fire (fox)', 'new', 'quiet', 'init']
    # not twice for a partition
    assert 9 <= figures(s, 1)['Winchester'] <= 10 and 28 <= figures(s, 1)['Network'] <= 30
    assert figures(s, 2)['Within the node'] == 3 and figures(s, 2)['Packets Out'] in (9, 10)

    c.each_os = c.missing = True
    a[2] = ('kworker/0:1', True, 40)
    del a[9]  # it ended, and what it used last is missing
    proc(tmp_path, (1200, 1200), a)
    rows = figures(c.next())
    assert rows['kworker'] == 5 and rows['Missing time'] == 45 and 'fire (fox)' not in rows


def test_scales_go_up_in_steps():
    assert [stats.full_scale([('', v)]) for v in (0, 100, 101, 250, 600, 1500, 4000)] == [
        100,
        100,
        200,
        500,
        1000,
        2000,
        5000,
    ]


def test_as_text(sh):
    out = sh('dspst -p')
    assert 'Null Process' in out and '%' in out and 'IO Type' not in out and '\x1b' not in out
    assert 'Process Name' not in sh('dspst -io')
    sh('dspst -r0')
    assert '1 to 3600' in sh.errors
    sh('dspst here')
    assert 'not an option' in sh.errors


NOTE = {
    'title': 'Statistics Display',
    'font': 'auto',
    'every': 4,
    'sections': [
        {
            'name': 'Process Name',
            'axis': 'CPU Percentage',
            'max': 100,
            'rows': [['Null Process', 75.0], ['OS processes', 0.0]]
            + [[f'p{i}', 0.5] for i in range(60)],
        },
        {'name': 'IO Type', 'axis': 'IO per second', 'rows': [['Network', 50], ['Winchester', 0]]},
    ],
}


def test_the_icon(d):  # noqa: F811
    """A bar chart while DSPST runs, whatever its figures; the shell's own icon after it."""
    assert d.prompt()
    dm, win = d.dm, d.dm.cur
    d.cmd('icon')
    assert win.icon and win.icon_label() == 'SHELL'

    def seen():
        dm.draw()
        return pygame.image.tobytes(dm.screen.subsurface(dm.box(win)), 'RGB')

    shell = seen()
    win.take_note('stats', json.dumps(NOTE))
    chart = seen()
    assert win.icon_label() == 'DSPST' and chart != shell
    box = dm.box(win)
    ink = dm.colors_of(win)[0]  # as the edge
    runs = []
    for y in range(box.y + 4, box.bottom - 3 - dm.font.h):
        n = sum(dm.screen.get_at((x, y))[:3] == ink for x in range(box.x + 4, box.right - 4))
        if n > 4 and (not runs or runs[-1] != n):
            runs.append(n)
    assert len(runs) == 6 and runs[0] == max(runs)
    win.take_note('stats', json.dumps({**NOTE, 'sections': NOTE['sections'][1:]}))
    assert seen() == chart
    win.take_note('stats', '')
    assert win.icon_label() == 'SHELL' and seen() == shell


def test_the_picture(d):  # noqa: F811
    assert d.prompt()
    dm, win = d.dm, d.dm.cur
    ink = dm.colors_of(win)[0]
    win.take_note('stats', json.dumps(NOTE))
    dm.draw()

    def longest(y):
        run = best = 0
        for x in range(win.rect.x + 150, win.rect.right - 3):
            run = run + 1 if dm.screen.get_at((x, y))[:3] == ink else 0
            best = max(best, run)
        return best

    rule = max(longest(win.rect.y + y) for y in range(40, 62))
    bars = [longest(y) for y in range(win.rect.y + 62, win.rect.bottom - 4)]
    assert (
        abs(max(bars) - rule) <= 1
        and any(abs(b - rule * 3 / 4) < 3 for b in bars)
        and any(abs(b - rule / 2) < 3 for b in bars)
    )

    fig = win.figures
    assert 5 < fig.shown < 62
    d.key(pygame.K_PAGEDOWN)
    d.key(pygame.K_DOWN)
    assert fig.top == fig.shown // 2 + 1
    win.take_note('stats', json.dumps(NOTE))  # new figures, the same place in the list
    assert win.figures.top == fig.top
    d.key(pygame.K_PAGEDOWN, SHIFT)
    assert win.figures.top == 62 - win.figures.shown
    d.type('x')
    assert 'EXIT' in dm.dm_output and win.in_pad.lines == ['']
    for bad in ('{', '{}', '[]', '{"title": 1, "sections": [3]}'):
        win.take_note('stats', bad)
        assert win.figures is None
    win.take_note('stats', json.dumps(NOTE))
    win.figures.until = 0
    dm.pump()
    assert win.figures is None  # it went without a word


@pytest.mark.parametrize('size', [(640, 360), (300, 250), (1920, 1080)])
@pytest.mark.parametrize('font', ['auto', 'large', 'small'])
def test_the_picture_fits_any_window(tmp_path, monkeypatch, size, font):
    drv = make(tmp_path, monkeypatch, size=size)
    try:
        win = drv.dm.cur
        win.take_note('stats', json.dumps(NOTE | {'font': font}))
        drv.dm.draw()
        assert win.figures.shown >= 3
        w, h = drv.dm.smallest(win)
        drv.dm.set_rect(win, pygame.Rect(0, 0, w, h))
        drv.dm.draw()
        drv.cmd('icon')
    finally:
        drv.dm.end_session()
        pygame.quit()


def test_dspst_in_a_pad(d):  # noqa: F811
    assert d.prompt()
    win = d.dm.cur
    for end in (lambda: d.key(F[11]), lambda: d.ctrl('q'), lambda: d.key(F[10], SHIFT)):
        d.type('dspst -r1\n')
        assert d.wait(lambda: win.figures)
        rows = [n for n, _ in win.figures.sections[0][3]]
        assert (
            rows[:3] == ['Null Process', 'OS processes', '(dspst)']
            and len(win.figures.sections) == 3
        )
        first = win.figures
        assert d.wait(lambda: win.figures is not first)
        end()
        assert win.figures is None and d.wait(lambda: d.dm.transcript.partial_text == '$ ')
        d.dm.pump()
        assert win.figures is None and win in d.dm.windows
    assert any('Null Process' in s for s in win.transcript.lines)  # SAVE kept them
    d.key(F[1], SHIFT)
    assert d.prompt()
    d.type('dspst -r1 -p\n')
    assert d.wait(lambda: d.dm.cur.figures)
    assert (
        'pad0000' in [n for n, _ in d.dm.cur.figures.sections[0][3]]
        and len(d.dm.cur.figures.sections) == 1
    )


def test_clock(d, monkeypatch):  # noqa: F811
    from idaios.dm import pictures

    assert d.prompt()
    dm, shell = d.dm, d.dm.cur
    d.type('clock\n')
    assert d.wait(lambda: len(dm.windows) == 2)
    clock = dm.windows[-1] if dm.windows[0] is shell else dm.windows[0]
    assert (
        dm.cur is shell
        and clock.rect.w == clock.rect.h
        and dm.win.contains(clock.rect)
        and clock.name() == 'Clock'
    )
    dm.draw()
    assert dm.screen.get_at(clock.rect.topleft)[:3] == (255, 255, 255)  # no border, no legend
    assert dm.screen.get_at(clock.rect.center)[:3] == (0, 0, 0)
    assert dm.grab(clock, *clock.rect.center) == ('move', 0, 0)
    assert dm.grab(clock, *clock.rect.topleft) == ('grow', -1, -1)
    now = time.time()
    clock.ticked()
    monkeypatch.setattr(pictures.time, 'time', lambda: now + 60)
    dm.dirty = False
    dm.pump()
    assert dm.dirty
    d.cmd('clock -s')
    assert len(dm.windows) == 2 and clock.seconds and dm.cur is shell
    d.cmd('clock 5')
    assert 'only -S' in dm.dm_output
    d.cmd('icon clock')
    dm.draw()
    assert clock.icon and clock.icon_label() == time.strftime('%H:%M')
    d.cmd('(100,100)dr; (400,400) clock')
    assert clock.on_screen and clock.rect.size == (300, 300) and not clock.seconds
    d.cmd('wc clock')
    assert dm.windows == [shell] and not dm.unsaved()


def test_from_another_node(d, tmp_path, monkeypatch):  # noqa: F811
    """-N: the other node counts, and this one shows it."""
    import io
    import sys

    from idaios.aegis.commands import network
    from idaios.aegis.shell import Shell
    from idaios.net import remote

    node = type('N', (), {'id': '9e00', 'path': '//node_9e00'})()
    monkeypatch.setattr(network, 'node_named', lambda n: node)
    monkeypatch.setattr(network, '_there', lambda n: None)
    monkeypatch.setattr(
        remote,
        'ssh',
        lambda i, argv, *o: [
            sys.executable,
            '-m',
            'idaios.aegis.main',
            '-c',
            remote.unpack(argv[2])['command'],
        ],
    )
    monkeypatch.setenv(
        'PYTHONPATH', os.path.dirname(os.path.dirname(stats.__file__)).rsplit('/idaios', 1)[0]
    )
    out, err = io.StringIO(), io.StringIO()
    Shell(io.StringIO(), out, err).run_toplevel('dspst -n 9e00 -p')
    assert 'Null Process' in out.getvalue(), err.getvalue()
