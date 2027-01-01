"""EDFONT: its commands, its files, and the mouse that types them."""

import driver
import pygame
import pytest

from idaios import SYS_DIR, bdf, dots
from idaios.aegis import dirtypes
from idaios.aegis.fontedit import EditError, Editor, Quit, character, standard_for, turn
from idaios.dm import iconfont
from idaios.dm.glyphpane import MENUS, TOOLS, TYPES, strokes
from idaios.dm.window import EditWindow

E_ACUTE = """STARTFONT 2.1
COMMENT kept as it is
FONT -x-y
SIZE 8 75 75
FONTBOUNDINGBOX 8 8 0 -2
CHARS 2
STARTCHAR A
ENCODING 65
SWIDTH 500 0
DWIDTH 6 0
BBX 3 2 1 0
BITMAP
A0
40
ENDCHAR
STARTCHAR B
ENCODING 66
SWIDTH 500 0
DWIDTH 7 0
BBX 1 1 0 -2
BITMAP
80
ENDCHAR
ENDFONT
"""


@pytest.fixture
def ed(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    said = []
    e = Editor(lambda name: str(tmp_path / name), said.append)
    e.said, e.home = said, tmp_path
    return e


def black(e):
    f = e.font
    return {(x, y) for y in range(f.h) for x in range(f.w) if e.rows()[y] >> f.w - 1 - x & 1}


def do(e, *lines):
    for line in lines:
        assert e.command(line), e.said[-1:]


# ---------------------------------------------------------------------- the files
def test_a_font_from_elsewhere_keeps_what_was_not_drawn(ed):
    (ed.home / 'f').write_text(E_ACUTE)
    do(ed, 'open f')
    assert ed.ch == 'A' and black(ed) == {(1, 4), (3, 4), (2, 5)}
    do(ed, 'pixel 0 0', 'save')
    text = (ed.home / 'f').read_text()
    assert E_ACUTE.partition('CHARS')[0] in text and 'DWIDTH 6 0' in text
    assert E_ACUTE[E_ACUTE.index('STARTCHAR B') :] in text
    do(ed, 'close', 'open f')
    assert black(ed) == {(0, 0), (1, 4), (3, 4), (2, 5)}
    do(ed, 'undo') if ed.before else None
    do(ed, 'pixel 0 0', 'save')
    assert not ed.changed


@pytest.mark.parametrize(
    'text, why',
    [
        ('hello', 'not a BDF font'),
        (E_ACUTE.partition('40')[0], 'ends in the middle'),
        (E_ACUTE.replace('A0', 'zz'), 'line 13'),
        (E_ACUTE.replace('BBX 3 2 1 0', 'BBX 9 2 1 0'), 'too short'),
        (E_ACUTE.replace('8 8 0 -2', '8 8000 0 -2'), 'out of range'),
    ],
)
def test_a_file_that_is_wrong_is_said_to_be(ed, text, why):
    (ed.home / 'f').write_text(text)
    assert not ed.command('open f') and why in ed.said[-1] and ed.font is None


@pytest.mark.parametrize('name', ['icons', 'icons.small'])
def test_the_standard_icons_stay_and_yours_hold_only_what_differs(ed, name):
    std = iconfont.std_path('small' in name)
    before = std.read_text()
    do(ed, f'open {name}', 'select $', 'pixel 0 0', 'select e', 'box 1 1 9 9', 'save')
    own = iconfont.user_path('small' in name)
    assert set(bdf.parse(own.read_text()).glyphs) == {'$', 'e'} and std.read_text() == before
    font, problem = iconfont.load('small' in name)
    assert not problem and font.glyphs == ed.font.glyphs
    assert not ed.command('select !') or not ed.command('delete')
    assert 'stays' in ed.said[-1]
    do(ed, 'select $', 'delete', 'select e', 'delete', 'save')
    assert not own.exists() and not ed.changed
    assert standard_for(own) == std


def test_changes_are_not_lost_without_a_word(ed):
    do(ed, 'open -new 8 8 f', 'pixel 1 1')
    for line in ('close', 'quit', 'open icons'):
        assert not ed.command(line) and 'the font has changed' in ed.said[-1]
    with pytest.raises(Quit):
        ed.command('quit -save')
    assert bdf.parse((ed.home / 'f').read_text()).glyphs['A'][1] == 0x40
    assert not ed.command('open -new 8 8 f') and 'there already' in ed.said[-1]
    assert not ed.command('save icons.bdf/x')


# ---------------------------------------------------------------------- drawing
def test_the_default_mask_makes_white_on_black_and_a_line_crosses_itself_once(ed):
    do(ed, 'open -new 20 20 f', 'line 1 1 5 1 3 1')
    assert black(ed) == {(x, 1) for x in range(1, 6)}
    do(ed, 'pixel 3 1 3 1')
    assert (3, 1) not in black(ed)
    do(ed, 'undo')
    assert (3, 1) in black(ed)
    do(ed, 'set mask=clear', 'box 0 0 19 19', 'set fill=black', 'box 0 0 19 19')
    assert not black(ed)


def test_every_fill_and_mask_draws(ed):
    do(ed, 'open -new 20 20 f')
    seen = set()
    for fill in dots.FILLS:
        do(ed, f'set fill={fill}', 'box 2 2 17 17')
        seen.add(tuple(ed.rows()))
        do(ed, 'undo')
    assert len(seen) == len(dots.FILLS) == 13 and len(dots.MASKS) == 16
    table = {tuple(f(s, d) & 1 for s in (0, 1) for d in (0, 1)) for f in dots.MASKS.values()}
    assert len(table) == 16


def test_drawing_outside_the_cell_is_cut_off_and_far_outside_refused(ed):
    do(ed, 'open -new 10 10 f', 'circle 0 0 4')
    assert black(ed) and all(x < 6 and y < 6 for x, y in black(ed))
    assert not ed.command('line 0 0 999999999 3') and 'too far' in ed.said[-1]
    assert not ed.command('circle 1 1 -1') and not ed.command('box 1 2 3')


def test_cut_paste_copy_and_rotate(ed):
    do(ed, 'open -new 20 20 f', 'line 2 2 6 2', 'cut 2 2 6 3 -keep', 'paste 2 10')
    assert {(x, 10) for x in range(2, 7)} < black(ed) and (2, 2) in black(ed)
    do(ed, 'cut 0 0 19 5')
    assert black(ed) == {(x, 10) for x in range(2, 7)}
    do(ed, 'rotate 90')
    assert black(ed) == {(4, y) for y in range(8, 13)}
    do(ed, 'select B', 'copy A')
    assert black(ed) == {(4, y) for y in range(8, 13)}
    do(ed, 'select C', 'copy A', 'next')
    assert ed.ch == 'A'
    do(ed, 'previous')
    assert ed.ch == 'C'


def test_a_quarter_turn_loses_no_dots_and_four_come_back():
    shape = {(0, 0), (1, 0), (2, 0), (5, 0), (0, 1), (0, 3)}
    once = turn(shape, 90)
    assert len(once) == len(shape)
    back = turn(turn(turn(once, 90), 90), 90)
    dx, dy = min(back)[0] - 0, min(y for _, y in back)
    assert {(x - dx, y - dy) for x, y in back} == shape


def test_undo_goes_back_ten_changes_of_this_character(ed):
    do(ed, 'open -new 20 20 f', *(f'pixel {x} 0' for x in range(12)), *['undo'] * 10)
    assert black(ed) == {(0, 0), (1, 0)}
    assert not ed.command('undo')


def test_characters_by_number():
    assert [character(w) for w in ('A', '65', '0101', '0x41')] == ['A'] * 4
    for wrong in ('AB', '0x', '99', '0x110000'):
        with pytest.raises(EditError):
            character(wrong if wrong != '99' else '099')


def test_a_piece_of_transcript_draws_the_same_again(ed):
    lines = ['set fill=black', 'circle 9 9 5', 'set mask=clear', 'line 1 9 18 9']
    do(ed, 'open -new 20 20 f', *lines)
    first = ed.rows()
    piece = '\n'.join(f'Edfont> {line}' for line in lines) + '\nsomething that was said\n'
    (ed.home / 'again').write_text(piece)
    do(ed, 'select B', 'set fill=outline', 'set mask=src ^ dst', 'source again')
    assert ed.rows() == first
    (ed.home / 'loop').write_text('source loop\n')
    assert not ed.command('source loop') and any('call each other' in s for s in ed.said)


def test_edfont_in_a_script(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    (tmp_path / 'draw').write_text('open -new 8 8 f\npixel 2 2\nquit -save\n')
    sh('edfont <draw')
    assert sh.status == 0 and bdf.parse((tmp_path / 'f').read_text()).glyphs['A'][2] == 0x20
    (tmp_path / 'draw').write_text('pixel 3 3\n')
    out = sh('edfont f <draw')
    assert sh.status != 0 and 'not saved' in out
    sh('edfont nothing')
    assert sh.status != 0 and 'nothing' in sh.errors


# ---------------------------------------------------------------------- the window
@pytest.fixture(params=[(1280, 1024), (640, 360)])
def d(tmp_path, monkeypatch, request):
    d = driver.make(tmp_path, monkeypatch, size=request.param)
    d.home = tmp_path
    d.prompt()
    d.type(f'edfont icons{".small" if d.dm.icon_h < 60 else ""}\n')
    assert d.wait(lambda: d.dm.cur.glyph) and ready(d)
    return d


def ready(d):
    w = d.dm.cur
    return d.wait(
        lambda: (
            not w.waiting
            and w.transcript.partial_text == 'Edfont> '
            and (w._sent_at is None or w.transcript.total > w._sent_at[0])
        )
    )


def mouse(d, *events):
    kinds = {'down': pygame.MOUSEBUTTONDOWN, 'up': pygame.MOUSEBUTTONUP}
    for what, at in events:
        if what == 'move':
            ev = pygame.event.Event(pygame.MOUSEMOTION, pos=at, rel=(0, 0), buttons=(1, 0, 0))
        else:
            ev = pygame.event.Event(kinds[what], pos=at, button=1)
        d.dm.handle(ev)
        d.dm.draw()


def areas(d):
    w = d.dm.cur
    area = d.dm.parts(w)[1]
    return w.glyph, area, w.top_places(area, d.dm.font.h)[0]


def menu(d, name, item):
    pane, area, out = areas(d)
    at = dict(pane.menu_rects(area, d.dm))[name].center
    mouse(d, ('down', at), ('up', at))
    at = dict(pane.item_rects(area, out, d.dm))[item].center
    mouse(d, ('down', at), ('up', at))
    assert ready(d)


def dot(d, x, y):
    pane, area, out = areas(d)
    box = pane.places(area, out, d.dm)['canvas']
    left, top, w, _ = pane.view()
    size = (box.w - 1) // w
    return box.x + (x - left) * size + size // 2, box.y + (y - top) * size + size // 2


def drag(d, *points):
    at = [dot(d, *p) for p in points]
    mouse(d, ('down', at[0]), *(('move', p) for p in at[1:]), ('up', at[-1]))
    assert ready(d)


def typed(d):
    return [
        s.removeprefix('Edfont> ') for s in d.dm.cur.transcript.lines if s.startswith('Edfont> ')
    ]


def test_every_move_of_the_mouse_is_a_command(d):
    drag(d, (2, 3), (3, 3), (4, 3), (4, 5))
    menu(d, 'Draw', 'Line')
    drag(d, (1, 1), (9, 4))
    menu(d, 'Fill', '50% gray')
    menu(d, 'Mask', 'src | dst')
    menu(d, 'Draw', 'Box')
    drag(d, (12, 12), (5, 6))
    menu(d, 'Draw', 'Circle')
    drag(d, (20, 10), (24, 10))
    menu(d, 'Draw', 'Copy')
    drag(d, (1, 1), (6, 6))
    drag(d, (10, 0))  # the tool is PASTE now
    menu(d, 'Tools', 'Grid')
    menu(d, 'Draw', 'Zoom')
    drag(d, (4, 4), (19, 15))
    menu(d, 'Draw', 'Pixel')
    drag(d, (8, 9))
    menu(d, 'Draw', 'Unzoom')
    menu(d, 'Commands', 'Rotate glyph')
    assert typed(d) == [
        'line 2 3 4 3 4 5',
        'line 1 1 9 4',
        'set fill=50% gray',
        'set mask=src | dst',
        'box 12 12 5 6',
        'circle 20 10 4',
        'cut 1 1 6 6 -keep',
        'paste 10 0',
        'grid off',
        'zoom 4 4 19 15',
        'pixel 8 9',
        'unzoom',
        'rotate 90',
    ]
    assert not any('?(edfont)' in s for s in d.dm.cur.transcript.lines)


def test_ctrl_e_leaves_the_prompt_and_return_brings_the_drawing_back(d):
    w, rows = d.dm.cur, d.dm.cur.out.rows
    spot = dot(d, 5, 5)
    d.ctrl('e')
    assert w.bare and w.out.rows > rows and w.inp.prompt == 'Edfont> '
    mouse(d, ('down', spot), ('up', spot))
    d.key(pygame.K_ESCAPE)
    d.type('pixel 5 5\n')
    assert ready(d) and w.bare
    d.type('\n')
    assert not w.bare and w.out.rows == rows and typed(d) == ['pixel 5 5']
    assert w.glyph.d['changed']


def test_saving_changes_the_icons_on_the_screen(d):
    w = d.dm.cur
    old = d.dm.icons.glyphs['$']
    d.type('select $\n')
    assert ready(d)
    drag(d, (0, 0), (3, 0))
    d.type('quit\n')
    assert ready(d) and w.glyph and 'has changed' in w.transcript.lines[-1]
    d.type('quit -save\n')
    assert d.wait(lambda: w.glyph is None) and d.prompt()
    assert d.wait(lambda: d.dm.icons.glyphs['$'] != old) and w.on_screen


def test_a_menu_that_needs_more_types_only_the_beginning(d):
    pane, area, out = areas(d)
    at = dict(pane.menu_rects(area, d.dm))['Font'].center
    mouse(d, ('down', at), ('up', at))
    at = dict(pane.item_rects(area, out, d.dm))['Select...'].center
    mouse(d, ('down', at), ('up', at))
    assert d.dm.cur.in_pad.lines == ['select '] and typed(d) == []
    d.type('?\n')
    assert ready(d) and typed(d) == ['select ?'] and pane.d['ch'] == ord('?')


def test_a_shell_command_and_nonsense_from_a_program(d):
    w = d.dm.cur
    d.type('!args hello\n')
    assert ready(d) and 'hello' in w.transcript.lines
    before = w.glyph.d
    for note in ('{', '{}', '[]', '{"file": "x", "w": 9}'):
        w.take_note('edfont', note)
    assert w.glyph.d is before


def test_every_item_of_the_menus_does_something():
    items = {i for name in ('Font', 'Commands', 'Draw') for i in MENUS[name]}
    assert items - set(TOOLS) == set(TYPES)


def test_a_long_stroke_fits_the_terminals_lines():
    path = [(100 + i % 7, 100 + i * i % 50) for i in range(2000)]
    lines = strokes(path)
    assert len(lines) > 1 and all(len(s) < 4000 for s in lines)


# ---------------------------------------------------------------------- the icon of a type
PICTURE = '#' * 24 + '\n' + ('#' + '.' * 22 + '#\n') * 16 + '#' * 24 + '\n'


@pytest.fixture
def photos(tmp_path):
    folder = tmp_path / 'user_data' / 'types' / 'photos'
    folder.mkdir(parents=True)
    (folder / 'type').write_text('Photos\n')
    (folder / 'show').write_text('args "# Photos" >index.md\n')
    return folder


def test_a_types_icon_is_drawn_and_stays_the_text_it_was(ed, photos):
    name = 'user_data/types/photos/icon'
    (photos / 'icon').write_text(PICTURE)
    do(ed, f'open {name}', 'pixel 1 1', 'save')
    lines = PICTURE.splitlines()
    lines[1] = '##' + lines[1][2:]
    assert (photos / 'icon').read_text().splitlines() == lines and not ed.changed
    assert not ed.command('select a') and 'one picture' in ed.said[-1]
    do(ed, 'copy $ icons.small', 'save', 'close', 'open -new 24 18 f', f'copy i {name}', 'save')
    types = dirtypes.types_in(str(ed.home))
    assert any('#' in line for line in types['photos'].icon)
    assert len(types['photos'].icon) == 18 and {len(s) for s in types['photos'].icon} == {24}


def test_a_type_without_an_icon_gets_one_and_a_short_one_is_filled_up(ed, photos):
    do(ed, 'open user_data/types/photos/icon', 'pixel 0 0', 'save')
    assert (photos / 'icon').read_text().splitlines()[0] == '#' + '.' * 23
    (photos / 'icon').write_text('.#\n\n#' + '.' * 30 + '#\n')
    do(ed, 'close', 'open user_data/types/photos/icon')
    assert black(ed) == {(1, 0), (0, 2)}


def test_the_types_that_come_with_idaios_stay(ed):
    icon = SYS_DIR / 'TYPES/notes/icon'
    before = icon.read_text()
    do(ed, f'open {icon}', 'pixel 0 0')
    assert not ed.command('save') and 'CPT' in ed.said[-1] and icon.read_text() == before


def test_a_character_may_follow_the_font_as_in_1987(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    (tmp_path / 'draw').write_text('pixel 0 0\nquit -save\n')
    sh('edfont icons $ <draw')
    own = bdf.parse((tmp_path / 'user_data/fonts/icons').read_text())
    assert sh.status == 0 and set(own.glyphs) == {'$'}
    sh('edfont icons nonsense <draw')
    assert sh.status != 0


def test_the_next_cv_shows_the_new_icon(tmp_path, monkeypatch, photos):
    d = driver.make(tmp_path, monkeypatch)
    d.home = tmp_path
    d.prompt()
    (photos / 'icon').write_text(PICTURE)
    (tmp_path / 'album').mkdir()
    (tmp_path / 'album/index.type').write_text('photos\n')
    d.type('edfont ~/user_data/types/photos/icon\n')
    shell = d.dm.cur
    assert d.wait(lambda: shell.glyph) and ready(d)
    drag(d, (3, 3), (9, 9))
    d.type('quit -save\n')
    d.prompt()
    d.cmd('cv ~/album')
    assert d.dm.cur.kind.icon[4][4] == '#' and d.dm.cur is not shell
    d.cmd('icon')
    d.dm.draw()


def test_help_opens_the_page_in_a_window(d):
    d.type('help\n')
    assert d.wait(lambda: isinstance(d.dm.cur, EditWindow))
    assert d.dm.cur.pad.lines[0].startswith('EDFONT')


def test_the_drawing_covers_a_tree_and_gives_it_back(tmp_path, monkeypatch):
    """A name selected in the tree isn't meant while the drawing or Ctrl+E hides it."""
    d = driver.make(tmp_path, monkeypatch)
    d.home = tmp_path
    (tmp_path / 'a.txt').write_text('a')
    d.prompt()
    d.type('opd; sel a.txt\n')
    w = d.dm.cur
    assert d.wait(lambda: w.tree and w.tree.selected)
    d.prompt()
    d.ctrl('e')
    d.cmd('link hidden')
    assert (tmp_path / 'user_data/links/hidden').readlink() == tmp_path
    d.type('\n')
    d.cmd('link seen')
    assert (tmp_path / 'user_data/links/seen').readlink() == tmp_path / 'a.txt'
    d.type('edfont icons\n')
    assert d.wait(lambda: w.glyph) and ready(d) and w.on_top() is w.glyph
    d.type('quit\n')
    d.prompt()
    assert w.on_top() is w.tree and w.tree.selected
