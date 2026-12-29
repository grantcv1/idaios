"""NETMAP: who is on which network, the note to the DM, and the picture."""

import json

import pytest

from idaios.net import connect, info, map as netmap, peers, remote
from test_network import answers, net  # noqa: F401


def node(network, *containers):
    return {
        'net': network,
        'containers': [{'id': c + '0' * 60, 'name': n, 'image': ''} for c, n in containers],
    }


OFF = peers.NetError('does not answer')
HOME = '192.168.1.0/24'


def where(m):
    return [(n['name'], [(x['id'], x['state']) for x in n['nodes']]) for n in m['networks']]


def test_nodes_go_by_where_they_were_reached(net):  # noqa: F811
    """Two sites can both be 192.168.1; a node counts as here only if it answered here."""
    found = {
        '7ffa': node(HOME),
        '9e00': node(HOME, ('5dc4', 'web')),
        '4e0': node(HOME),
        '1a2c': node(HOME),
        '5b07': node('10.8.0.0/16'),
        '8e4': {'containers': []},
        '32d8': OFF,
    }
    at = {
        '9e00': ['192.168.1.9', 22],
        '4e0': ['100.64.0.4', 22],
        '1a2c': ['2001:db8::5', 22],
        '5b07': ['10.8.1.1', 22],
        '8e4': ['100.64.0.5', 22],
        '32d8': ['192.168.1.32', 22],
    }
    m = netmap.Mapper().make(found, {'77': {}, '9e00': {}}, at)
    assert where(m) == [
        (HOME, [('1a2c', 'up'), ('7ffa', 'here'), ('9e00', 'up')]),
        (HOME, [('4e0', 'up')]),
        ('', [('8e4', 'up')]),
        ('10.8.0.0/16', [('5b07', 'up')]),
    ]
    assert m['silent'] == ['32d8'] and m['new'] == ['77']
    assert m['networks'][0]['nodes'][2]['containers'] == [['docker_5dc4', 'web']]


def test_a_node_that_goes_keeps_its_place(net):  # noqa: F811
    maps = netmap.Mapper()
    at = {'9e00': ['192.168.1.9', 22]}
    maps.make({'7ffa': node(HOME), '9e00': node(HOME, ('5dc4', 'web'))}, {}, at)
    m = maps.make({'7ffa': node(HOME), '9e00': OFF}, {}, at)
    assert where(m) == [(HOME, [('7ffa', 'here'), ('9e00', 'silent')])] and not m['silent']
    m = maps.make({'7ffa': node(''), '9e00': OFF}, {}, at)  # this node is off the network now
    assert where(m)[0] == ('', [('7ffa', 'here')])


def test_own_network(monkeypatch):
    link = [
        {'addr_info': [{'local': '172.17.0.1', 'prefixlen': 16}]},
        {'addr_info': [{'local': '192.168.4.20', 'prefixlen': 22}]},
    ]
    monkeypatch.setattr(
        connect.subprocess, 'run', lambda *a, **k: type('R', (), {'stdout': json.dumps(link)})
    )
    monkeypatch.setattr(connect, 'own_address', lambda: '192.168.4.20')
    assert connect.own_network() == '192.168.4.0/22'
    monkeypatch.setattr(connect, 'own_address', lambda: '')
    assert connect.own_network() == ''


def test_as_text(net, answers, monkeypatch):  # noqa: F811
    monkeypatch.setattr(connect, 'own_network', lambda: HOME)
    monkeypatch.setattr(connect, 'browse', lambda: {'32d8': {}, '9e00': {}})
    monkeypatch.setattr(connect, 'addresses', lambda: {'9e00': ['192.168.1.9', 22]})
    assert net('netmap') == (
        f'{HOME}\n  //node_7ffa  (this node)\n  //node_9e00\n    //docker_5dc4  web\n\n'
        'Not in the catalogue (CTNODE adds them)\n  //node_32d8\n'
    )
    net('netmap -r2')
    assert '5 to 3600' in net.errors
    net('netmap 9e00')
    assert 'not an option' in net.errors


pygame = pytest.importorskip('pygame')

from test_pads import CTRL, SHIFT, F, d, make  # noqa: E402,F401

NOTE = {
    'every': 30,
    'map': {
        'networks': [
            {
                'name': HOME,
                'nodes': [
                    {
                        'id': '4e0',
                        'state': 'up',
                        'containers': [['docker_5dc4', 'pihole'], ['docker_a01b', 'postgres']],
                    },
                    {'id': '7ffa', 'state': 'here', 'containers': []},
                    {'id': '9e00', 'state': 'silent', 'containers': []},
                ],
            },
            {'name': '10.0.0.0/24', 'nodes': [{'id': '1a2c', 'state': 'up', 'containers': []}]},
        ],
        'silent': ['5b07'],
        'new': ['8e4'],
    },
}


@pytest.mark.parametrize('size', [(1280, 1024), (640, 360), (300, 250)])
def test_the_picture(tmp_path, monkeypatch, size):
    drv = make(tmp_path, monkeypatch, size=size)
    try:
        dm, win = drv.dm, drv.dm.cur
        many = json.loads(json.dumps(NOTE))
        many['map']['networks'][0]['nodes'] *= 12
        for note in (NOTE, many):
            win.take_note('netmap', json.dumps(note))
            dm.draw()
            # nothing is drawn outside the window, however tall the map
            below = dm.screen.subsurface(
                (win.rect.x, win.rect.bottom, win.rect.w, dm.win.bottom - win.rect.bottom)
            )
            assert all(
                below.get_at((x, y))[:3] == dm.pal.desktop
                for x in range(below.get_width())
                for y in range(below.get_height())
            )
        fig = win.figures
        drv.key(pygame.K_PAGEDOWN)
        dm.draw()
        assert fig.top > 0
        drv.key(pygame.K_PAGEDOWN, SHIFT)
        dm.draw()
        end = fig.top
        drv.key(pygame.K_DOWN)
        dm.draw()
        assert fig.top == end  # and no further than the end
        win.take_note('netmap', json.dumps(many))  # a new map, the same place in it
        assert win.figures is not fig and win.figures.top == end
        w, h = dm.smallest(win)
        dm.set_rect(win, pygame.Rect(0, 0, w, h))
        dm.draw()
        for bad in ('{', '[]', '{"every": 3, "map": {"networks": [1]}}'):
            win.take_note('netmap', bad)
            assert win.figures is None
    finally:
        drv.dm.end_session()
        pygame.quit()


def test_this_node_is_filled(d):  # noqa: F811
    dm, win = d.dm, d.dm.cur
    ink, pad = dm.colors_of(win)

    def inked(state):
        win.take_note(
            'netmap',
            json.dumps(
                {
                    'every': 30,
                    'map': {
                        'silent': [],
                        'new': [],
                        'networks': [
                            {
                                'name': HOME,
                                'nodes': [{'id': '9e00', 'state': state, 'containers': []}],
                            }
                        ],
                    },
                }
            ),
        )
        dm.draw()
        return sum(
            dm.screen.get_at((x, y))[:3] == ink
            for x in range(win.rect.x + 3, win.rect.x + 100)
            for y in range(win.rect.y + 50, win.rect.y + 110)
        )

    assert inked('here') > inked('up') > inked('silent')


def test_netmap_in_a_pad(d):  # noqa: F811
    assert d.prompt()
    win = d.dm.cur
    d.type('netmap\n')
    assert d.wait(lambda: win.figures) and win.figures.networks[0]['nodes'][0]['state'] == 'here'
    d.key(F[10], SHIFT)  # SAVE
    assert win.figures is None and d.wait(lambda: d.dm.transcript.partial_text == '$ ')
    assert any('(this node)' in s for s in win.transcript.lines)


@pytest.mark.parametrize('program', ['netmap', 'dspst -r1'])
def test_in_a_window_of_its_own(d, program):  # noqa: F811
    assert d.prompt()
    first = d.dm.cur
    d.cmd(f'cp {program}')
    win = d.dm.cur
    assert win is not first and d.wait(lambda: win.figures)
    d.key(F[11])
    assert d.wait(lambda: d.dm.windows == [first])


def test_a_window_that_shows_nothing_stays_to_say_why(d):  # noqa: F811
    assert d.prompt()
    d.cmd('cp netmap 9e00')
    win = d.dm.cur
    assert d.wait(lambda: win.session is None) and win in d.dm.windows
    assert any('not an option' in s for s in win.transcript.lines)


@pytest.mark.parametrize('size', [(1280, 1024), (640, 360)])
def test_the_icon(tmp_path, monkeypatch, size):
    """A small network while NETMAP runs, whatever is on the map; the shell's own icon after it."""
    drv = make(tmp_path, monkeypatch, size=size)
    try:
        assert drv.prompt()
        dm, win = drv.dm, drv.dm.cur
        drv.cmd('icon')

        def seen():
            dm.draw()
            return pygame.image.tobytes(dm.screen.subsurface(dm.box(win)), 'RGB')

        shell = seen()
        win.take_note('netmap', json.dumps(NOTE))
        network = seen()
        assert win.icon and win.icon_label() == 'NETMAP' and network != shell
        box, ink = dm.box(win), dm.colors_of(win)[0]  # as the edge
        rows = [
            sum(dm.screen.get_at((x, y))[:3] == ink for x in range(box.x + 4, box.right - 4))
            for y in range(box.y + 4, box.bottom - 2 - dm.font.h)
        ]
        first = next(i for i, n in enumerate(rows) if n)
        assert rows[first] == box.w - 8 and rows[first + 3] == 6  # the line, and three nodes on it
        assert rows[-1] == 0  # clear of the label
        win.take_note(
            'netmap', json.dumps({**NOTE, 'map': {'networks': [], 'silent': [], 'new': []}})
        )
        assert seen() == network
        win.take_note('netmap', '')
        assert win.icon_label() == 'SHELL' and seen() == shell
    finally:
        drv.dm.end_session()
        pygame.quit()
