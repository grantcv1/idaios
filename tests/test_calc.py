"""CALC: the arithmetic, the keys typed and clicked, and the window among the others."""

import pygame
import pytest
from driver import CTRL, SHIFT, UCONSOLE, F, Mouse, make

from idaios.dm.calculator import Calculator
from idaios.dm.calcwin import KEYS, LETTERS


@pytest.fixture
def start(tmp_path, monkeypatch):
    drivers = []

    def go(**kw):
        d = make(tmp_path, monkeypatch, **kw)
        drivers.append(d)
        assert d.prompt()
        return d

    yield go
    for d in drivers:
        d.dm.end_session()


@pytest.fixture
def d(start):
    d = start()
    d.cmd('calc')
    return d


def shown(d):
    return d.dm.calc_window.calc.text()


def reckon(text):
    """Press keys: long numbers digit by digit."""
    calc = Calculator()
    for word in text.split():
        for key in word if word[0].isdigit() else [word]:
            calc.press(key)
    return calc.text()


# ------------------------------------------------------------------ the arithmetic
@pytest.mark.parametrize(
    'keys, want',
    [
        ('3 + 4 * 5 =', '23'),
        ('2 * 3 ^ 2 =', '18'),
        ('10 - 4 - 3 =', '3'),
        ('( 1 + 2 + 3 ) * ( 4 + 5 + 6 ) =', '90'),
        ('( ( 2 + 3 ) * 4 =', '20'),  # = closes what is open
        ('2 ( 3 + 4 ) =', '14'),
        ('5 = ( 3 + 4 ) =', '7'),  # but a result is over and done with
        ('( - 3 ) =', '-3'),
        ('2 + 3 * - 1 =', '4'),  # the last of two operators counts
        ('5 + =', '5'),
        ('1.1 - 1 - 0.1 =', '0'),
        ('1 / 3 =', '0.333333333'),
        ('1 / 3 * 3 - 1 =', '0'),
        ('2 sqrt x2 - 2 =', '0'),
        ('80 + 5 percent =', '84'),
        ('80 * 5 percent =', '4'),
        ('2.3 sign ee 4 sign', '-2.3E-4'),
        ('9999999999 + 1 =', '1E10'),
        ('1 / 30000 =', '3.3333333E-5'),
        ('0.00005 =', '0.00005'),
        ('12345678901', '1234567890'),  # ten digits are all there is room for
        ('30 sin', '0.5'),
        ('180 sin', '0'),
        ('90 cos', '0'),
        ('45 tan', '1'),
        ('drg pi sin', '0'),
        ('drg drg 100 sin', '1'),
        ('0.5 inv sin', '30'),
        ('0.5 inv cos', '60'),
        ('1 inv tan', '45'),
        ('45 inv drg', '0.785398163'),
        ('3 inv log', '1000'),
        ('1 inv ln ln', '1'),
        ('27 inv ^ 3 =', '3'),
        ('8 sign ^ 3 =', '-512'),
        ('5 fact', '120'),
        ('69 fact', '1.7112245E98'),
        ('4 recip', '0.25'),
        ('5 sto 3 sum rcl', '8'),
        ('5 sto 3 inv sum rcl', '2'),
        ('5 sto 3 exc + rcl =', '8'),
        ('5 sto ac rcl', '0'),
        ('5 sto 1 clear clear rcl', '5'),
        ('2 + 3 clear 4 =', '6'),
        ('2 + 3 clear clear 4 =', '4'),
        ('12 back 5', '15'),
        ('5 ee 3 back back 7', '57'),
    ],
)
def test_sums(keys, want):
    assert reckon(keys) == want


@pytest.mark.parametrize(
    'keys',
    ['1 / 0 =', '90 tan', '0 log', '70 fact', '2.5 fact', '4 sign sqrt', '2 inv sin', '9 ee 99 x2'],
)
def test_what_has_no_answer_says_so_until_it_is_cleared(keys):
    assert reckon(keys) == reckon(keys + ' + 5 =') == 'Error'
    assert reckon(keys + ' clear 2 + 2 =') == '4'


# ------------------------------------------------------------------ the window
def test_typing_a_sum(d):
    assert d.dm.cur is d.dm.calc_window
    d.type('3+4*5\n')
    assert shown(d) == '23'
    d.type('a30s')
    assert shown(d) == '0.5'
    d.type('Sa7')
    d.key(pygame.K_BACKSPACE)
    assert shown(d) == '0'
    d.type('w')
    assert 'HELP CALC' in d.dm.dm_output and shown(d) == '0'


def test_every_key_can_be_typed_and_clicked(d):
    keys = {key for row in KEYS for key, _ in row}
    assert keys == set(LETTERS.values())
    dm, m = d.dm, Mouse(d)
    win = dm.calc_window
    places = {k: r for k, _, r in win.places(dm.calc_area(win), dm.font.h)[1]}
    for key in '12*(3+4)=':
        m.click(places[key].center)
    assert shown(d) == '84'
    m.down(places['sqrt'].center)
    assert win.held == 'sqrt' and shown(d) == '9.16515139'
    m.up(places['sqrt'].center)
    assert not win.held


def test_the_keypad_types_numbers_here_and_only_here(d):
    for k in (pygame.K_KP4, pygame.K_KP2, pygame.K_KP_DIVIDE, pygame.K_KP8, pygame.K_KP_ENTER):
        d.key(k)
    assert shown(d) == '5.25'
    d.key(pygame.K_TAB, CTRL)
    assert d.dm.calc_window is None
    win = d.dm.cur
    d.key(pygame.K_KP5)  # NEXT WNDW
    assert d.dm.cur is not win


def test_copy_paste_and_undo_are_the_dms_own(d):
    d.type('2r')
    d.key(F[2])  # COPY
    assert d.dm.buffers[''] == '1.414213562'
    d.key(F[6])  # LINE DEL clears, and copies nothing
    assert shown(d) == '0' and d.dm.buffers[''] == '1.414213562'
    d.key(F[3], SHIFT)
    assert shown(d) == '1.414213562'
    d.key(F[7], SHIFT)
    assert shown(d) == '0'
    d.type('10*')
    d.key(F[3])  # PASTE
    d.type('=')
    assert shown(d) == '14.14213562'
    d.dm.buffers[''] = ' 1,250.50 * -(2 + 3)\n'
    d.key(F[3])
    assert "isn't a number" in d.dm.dm_output and shown(d) == '14.14213562'
    d.dm.buffers[''] = ' 1,250.50 * -2 =\n'
    d.key(F[3])
    assert shown(d) == '-2501'
    d.key(F[3], SHIFT)  # all of the paste at once
    assert shown(d) == '14.14213562'


@pytest.mark.parametrize('text', ['hello', '1 2', '1,2', '3 +* 4 -', '', '1' * 2000])
def test_paste_takes_no_other_text(d, text):
    d.type('7')
    d.dm.buffers[''] = text
    d.key(F[3])
    assert shown(d) == '7' and "isn't a number" in d.dm.dm_output


def test_it_is_a_window_like_the_others(d):
    dm = d.dm
    shell, win = dm.windows[0], dm.calc_window
    assert dm.grab(win, win.rect.centerx, win.rect.y + 8) == ('move', 0, 0)
    d.type('42')
    d.cmd('icon calc')
    dm.draw()
    assert win.icon and win.icon_label() == 'CALC'
    dm.show(shell)
    d.type('xdmc calc\n')
    assert d.wait(lambda: dm.cur is win and win.on_screen)
    assert shown(d) == '42' and len(dm.windows) == 2
    d.cmd('(100,100)dr; (500,700) calc')
    assert win.rect == pygame.Rect(100, 100, 400, 600)
    d.cmd('calc 5')
    assert 'DCALC' in dm.dm_output
    d.key(F[10])  # EDIT asks for a name, as anywhere
    d.key(pygame.K_ESCAPE)
    d.cmd('s/a/b/')
    assert 'for text' in dm.dm_output
    d.key(F[11])  # EXIT
    assert dm.windows == [shell] and dm.cur is shell


def test_nothing_overlaps_or_sticks_out_at_the_smallest_size(start):
    d = start(**UCONSOLE)
    d.cmd('calc')
    dm, win = d.dm, d.dm.calc_window
    assert dm.win.contains(win.rect)
    dm.set_rect(win, pygame.Rect(0, 0, 1, 1))
    dm.draw()
    area = dm.calc_area(win)
    display, keys = win.places(area, dm.font.h)
    rects = [display, *(r for _, _, r in keys)]
    for i, r in enumerate(rects):
        assert area.contains(r) and r.collidelist(rects[:i]) < 0
    for _, label, r in keys:
        assert r.w >= len(label.replace('^', '')) * dm.font.w and r.h >= dm.font.h
