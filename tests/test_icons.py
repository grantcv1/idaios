"""The icons of a shell on another node, of ASK, and of a message in a pad; and their font."""

import pytest

from idaios.dm import iconfont


@pytest.fixture(params=[(1280, 1024), (640, 360)])
def d(folder, start, request):
    return start(size=request.param)


def picture(dm, win):
    """The icon's picture, without the label under it."""
    dm.draw()
    box = dm.box(win)
    paper = dm.colors_of(win)[1]  # each window has a colour of its own
    return [
        [dm.screen.get_at((x, y))[:3] != paper for x in range(box.x + 2, box.right - 2)]
        for y in range(box.y + 2, box.bottom - 2 - dm.font.h)
    ]


def test_crp_has_the_other_nodes_id(d):
    win = d.dm.cur
    assert win.icon_label() == 'SHELL'
    d.type('crp //node_4e0\n')
    assert d.wait(lambda: win.session.where and win.node == '//node_4e0')
    assert win.icon_label() == '4E0'
    d.type('lo\n')
    assert d.wait(lambda: not win.node)
    assert win.icon_label() == 'SHELL'
    win.take_note('node', '//docker_5dc4')
    assert win.icon_label() == 'DOC 5DC4'
    win.take_note('ask', 'on')
    assert win.icon_label() == 'ASK'
    win.take_note('node', '')  # it was lost with ASK running there
    assert win.icon_label() == 'SHELL'


def test_ask_has_a_question_mark(d, monkeypatch):
    win, notes = d.dm.cur, []
    take = win.take_note
    monkeypatch.setattr(
        win, 'take_note', lambda kind, what: (notes.append((kind, what)), take(kind, what))
    )
    d.type('ask\n')  # there is no key, so it ends at once
    assert d.wait(lambda: ('ask', '') in notes)
    assert notes.index(('ask', 'on')) < notes.index(('ask', ''))
    d.cmd('icon')
    shell = picture(d.dm, win)
    win.take_note('ask', 'on')
    assert win.icon and win.icon_label() == 'ASK' and picture(d.dm, win) != shell
    win.take_note('ask', '')
    assert win.icon_label() == 'SHELL' and picture(d.dm, win) == shell


def test_a_message_is_a_mailbox(d, folder, tmp_path):
    pics = []
    (tmp_path / '7').write_text((folder / '2').read_text())
    for line, label in (
        ('mail 1', 'READ'),
        ('mail 2', 'READ'),
        ('mail grant', 'EDIT'),
        (f'cv {tmp_path}/7', 'READ'),
    ):
        shell = d.dm.cur
        d.type(line + '\n')
        assert d.wait(lambda: d.dm.cur is not shell)
        win = d.dm.cur
        d.cmd('icon')
        assert win.icon and win.icon_label() == label
        pics.append(picture(d.dm, win))
        d.cmd('wp pad0000')
    assert pics[0] == pics[1] == pics[2] != pics[3]  # a file elsewhere is only a file


def own_icon(small, w=0, h=0, code='x', rows=('FF', '81', 'FF')):
    """The user's own font: one character, cut close, 2 dots from the left and 1 from the bottom."""
    std = iconfont.parse(iconfont.std_path(small).read_text())
    path = iconfont.user_path(small)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'STARTFONT 2.1\nFONTBOUNDINGBOX {w or std.w} {h or std.h} 0 0\nCHARS 1\n'
        f'STARTCHAR own\nENCODING {ord(code)}\nBBX 8 {len(rows)} 2 1\nBITMAP\n'
        + '\n'.join(rows)
        + '\nENDCHAR\nENDFONT\n'
    )


@pytest.mark.parametrize('small', [False, True])
def test_the_standard_icons_are_all_there(small):
    font = iconfont.parse(iconfont.std_path(small).read_text())
    assert set(font.glyphs) == set('!$&+?mt')
    assert all(len(rows) == font.h and any(rows) for rows in font.glyphs.values())


def test_icon_c_picks_a_picture(d):
    win = d.dm.cur
    d.cmd('icon')
    shell = picture(d.dm, win)
    d.cmd('icon -c $')
    calc = picture(d.dm, win)
    assert win.icon and calc != shell  # it stays an icon
    d.cmd("icon pad0000 -c '&'")
    assert win.icon and picture(d.dm, win) not in (shell, calc)
    d.cmd('icon')
    assert not win.icon
    d.cmd('icon -c')
    assert 'one character' in d.dm.dm_output and not win.icon
    d.cmd('icon -c z')
    assert 'no icon "z"' in d.dm.dm_output and '$' in d.dm.dm_output and not win.icon


def test_your_own_icons_go_over_the_standard_ones(d):
    win, small = d.dm.cur, d.dm.icon_h < 60
    d.cmd('icon -c $')
    calc = picture(d.dm, win)
    own_icon(small)
    d.cmd('icon -c x')  # no need to log in again
    assert sum(map(sum, picture(d.dm, win))) == 8 + 2 + 8
    d.cmd('icon -c $')
    assert picture(d.dm, win) == calc
    own_icon(small, code='$')
    d.cmd('icon -c $')
    assert picture(d.dm, win) != calc


def test_a_bad_file_of_icons_is_said_and_the_standard_ones_stay(d):
    win, small = d.dm.cur, d.dm.icon_h < 60
    d.cmd('icon -c $')
    calc = picture(d.dm, win)
    for make, said in (
        (lambda: own_icon(small, w=20, h=20), '20 by 20'),
        (lambda: own_icon(small, rows=('FF', 'oops')), 'cannot read'),
        (lambda: iconfont.user_path(small).write_text('hello\n'), 'not a BDF font'),
        (lambda: iconfont.user_path(small).write_bytes(b'\xff\xfe\x00'), 'cannot read'),
    ):
        make()
        d.cmd('icon -c $')
        assert said in d.dm.dm_output
        assert win.icon and picture(d.dm, win) == calc


def test_a_font_that_ends_too_soon_or_asks_for_too_much():
    text = iconfont.std_path(False).read_text()
    with pytest.raises(iconfont.IconFontError, match='ends in the middle'):
        iconfont.parse('\n'.join(text.splitlines()[:20]))
    with pytest.raises(iconfont.IconFontError, match='out of range'):
        iconfont.parse('FONTBOUNDINGBOX 99999999 99999999 0 0\n')
