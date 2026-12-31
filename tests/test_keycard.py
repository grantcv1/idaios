"""The key card: F1 to F12 along the bottom while Ctrl or Shift is held by itself."""

import time

import pygame
import pytest

from idaios.dm import keycard, keys, settings
from idaios.dm.mailwin import MailWindow


def press(dm, key, mod=0, up=False):
    dm.handle(
        pygame.event.Event(
            pygame.KEYUP if up else pygame.KEYDOWN, key=key, mod=mod, unicode='', scancode=0
        )
    )


def hold_ctrl(dm):
    press(dm, pygame.K_LCTRL, pygame.KMOD_LCTRL)


def wait_out(dm):
    dm.card.due -= keycard.DELAY


def legends(dm):
    return {name: row for name, _, row in dm.card.rows(dm)}


def test_shown_after_a_moment_and_gone_on_release(dm):
    windows = [w.rect.copy() for w in dm.windows]
    dm.draw()
    before = pygame.image.tobytes(dm.screen, 'RGB')
    hold_ctrl(dm)
    assert not dm.card.shown and 0 < dm.card.until() <= keycard.DELAY
    wait_out(dm)
    dm.dirty = False
    dm.pump()
    assert dm.dirty  # it comes by itself, without another event
    dm.draw()
    assert dm.card.shown and pygame.image.tobytes(dm.screen, 'RGB') != before
    press(dm, pygame.K_LCTRL, up=True)
    dm.flash_from = time.monotonic()
    dm.draw()
    assert not dm.card.shown and [w.rect for w in dm.windows] == windows
    assert pygame.image.tobytes(dm.screen, 'RGB') == before


def test_ctrl_combinations_never_show_it(dm):
    hold_ctrl(dm)
    press(dm, pygame.K_c, pygame.KMOD_LCTRL)
    wait_out(dm)
    assert not dm.card.shown
    press(dm, pygame.K_c, pygame.KMOD_LCTRL, up=True)
    assert not dm.card.shown
    press(dm, pygame.K_LCTRL, up=True)
    hold_ctrl(dm)
    dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1))
    wait_out(dm)
    assert not dm.card.shown


def test_a_repeating_ctrl_does_not_start_over(dm):
    hold_ctrl(dm)
    due = dm.card.due
    hold_ctrl(dm)
    assert dm.card.due == due


def test_keys_do_the_same_with_it_in_view(dm):
    dm.keys.define('F1', "es 'hello'", keep=False)
    hold_ctrl(dm)
    wait_out(dm)
    press(dm, pygame.K_F1, pygame.KMOD_LCTRL)
    assert dm.shell_window.in_pad.line(0) == 'hello'
    assert dm.card.shown  # until Ctrl is let go


def test_not_before_log_in(dm):
    dm.execute('lo')
    dm.draw()
    dm.flash_from = time.monotonic()
    dm.draw()
    before = pygame.image.tobytes(dm.screen, 'RGB')
    hold_ctrl(dm)
    wait_out(dm)
    dm.flash_from = time.monotonic()
    dm.draw()
    assert pygame.image.tobytes(dm.screen, 'RGB') == before


def test_legends_follow_the_definitions(dm):
    rows = legends(dm)
    assert list(rows) == ['Shift', '']  # nothing is on Ctrl+F1 to F10
    assert rows[''] == [
        'CMD',
        'COPY',
        'PASTE',
        'GROW',
        'MARK',
        'LINE DEL',
        'CHAR DEL',
        'AGAIN',
        'READ',
        'EDIT',
        'EXIT',
        'HOLD',
    ]
    assert rows['Shift'][5:8] == ['KEY CARD', 'REDO', 'LAST CMD']
    dm.keys.define('R2', 'wp', keep=False)  # another key's work
    dm.keys.define('R3', '', keep=False)  # taken away
    dm.keys.define('F1', "es 'ld -a'; en", keep=False)
    dm.keys.define('F9', 'cp netmap', keep=False)
    rows = legends(dm)
    assert rows[''][7:9] == ['POP', '']
    assert rows['Ctrl'][0] == 'ld -a' and rows['Ctrl'][9] == 'cp netmap'


def test_mail_has_its_own_card(dm):
    win = MailWindow(9, ['mail'])
    dm.add_window(win, None)
    assert legends(dm)['Ctrl'][:8] == [
        'NEXT',
        'REPLY',
        'WRITE',
        'FORWARD',
        'DELETE',
        'FIND',
        'LIST',
        'QUIT',
    ]
    dm.focus = 'dm'
    assert 'Ctrl' not in legends(dm)


def test_every_name_fits_the_smallest_screen_and_is_a_key(dm):
    assert all(len(n) <= 8 and dm.keys.standard.get(k) for k, n in keycard.NAMES.items())
    dm.out_size = (1280, 720)
    dm.set_scale(2)
    assert dm.screen.get_size() == (640, 360) and dm.font.w == 6
    hold_ctrl(dm)
    wait_out(dm)
    cells = []
    draw = keycard.centred
    keycard.centred = lambda f, s, cell, y, text, c: (
        cells.append((cell.copy(), text)),
        draw(f, s, cell, y, text, c),
    )
    try:
        dm.draw()
    finally:
        keycard.centred = draw
    assert {'LINE DEL', 'CHAR DEL', 'LAST CMD', 'THIS ONE'} <= {t for _, t in cells}
    assert max(c.right for c, _ in cells) <= 640


def test_the_standard_definitions_are_known_without_a_file_of_ones_own(dm):
    assert (
        not keys.user_keys_path().exists() and dm.keys.standard['R6S'] == 'cv /SYS/HELP/DM_KEYS.HLP'
    )


def test_it_has_the_colours_of_its_window(dm):
    dm.add_window(MailWindow(9, ['mail']), None)
    mail, shell = dm.cur, dm.windows[0]
    assert dm.colors_of(mail) != dm.colors_of(shell)
    hold_ctrl(dm)
    wait_out(dm)

    def colours():
        dm.draw()
        y = dm.cmd_rect.y - 3
        return tuple(dm.screen.get_at((dm.screen.get_width() - 3, y)))[:3], tuple(
            dm.screen.get_at((3, y))
        )[:3]

    assert colours() == dm.colors_of(mail)
    dm.go_view(shell.inp)
    assert colours() == dm.colors_of(shell)
    dm.focus = 'dm'
    assert colours() == (dm.pal.cmd_border, dm.pal.cmd_pad)


def hold_shift(dm):
    press(dm, pygame.K_LSHIFT, pygame.KMOD_LSHIFT)


def test_shift_shows_it_too_a_little_later(dm):
    hold_shift(dm)
    assert keycard.DELAY < dm.card.until() <= keycard.SHIFT_DELAY
    dm.card.due -= keycard.SHIFT_DELAY
    assert dm.card.shown and dm.card.lit() == 'Shift'
    press(dm, pygame.K_F1, pygame.KMOD_LSHIFT)  # SHELL
    assert dm.card.shown and len(dm.windows) == 2
    press(dm, pygame.K_LSHIFT, up=True)
    assert not dm.card.shown


@pytest.mark.parametrize('in_view', [False, True])
def test_typing_with_shift_puts_it_away_until_shift_is_pressed_again(dm, in_view):
    hold_shift(dm)
    if in_view:
        dm.card.due -= keycard.SHIFT_DELAY
    press(dm, pygame.K_a, pygame.KMOD_LSHIFT)
    dm.handle(pygame.event.Event(pygame.TEXTINPUT, text='A'))
    press(dm, pygame.K_a, pygame.KMOD_LSHIFT, up=True)
    dm.card.due -= keycard.SHIFT_DELAY
    assert not dm.card.shown and dm.shell_window.in_pad.line(0) == 'A'
    press(dm, pygame.K_LSHIFT, up=True)
    hold_shift(dm)
    dm.card.due -= keycard.SHIFT_DELAY
    assert dm.card.shown


def test_shift_with_the_mouse_never_shows_it(dm):
    hold_shift(dm)
    dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1))
    dm.card.due -= keycard.SHIFT_DELAY
    assert not dm.card.shown


def test_ctrl_and_shift_together(dm):
    both = pygame.KMOD_LCTRL | pygame.KMOD_LSHIFT
    hold_ctrl(dm)
    wait_out(dm)
    assert dm.card.lit() == 'Ctrl'
    press(dm, pygame.K_LSHIFT, both)
    assert dm.card.shown and dm.card.lit() is None
    press(dm, pygame.K_LCTRL, pygame.KMOD_LSHIFT, up=True)
    assert dm.card.shown and dm.card.lit() == 'Shift'
    press(dm, pygame.K_LSHIFT, up=True)
    assert not dm.card.shown


def test_the_line_of_the_held_key_stands_out(dm):
    hold_shift(dm)
    dm.card.due -= keycard.SHIFT_DELAY
    dm.draw()
    ink, paper = dm.colors_of(dm.cur)
    ch = dm.font.h + 1
    foot = dm.cmd_rect.y - ch - 4  # the F1 to F12 line; above it plain, then Shift
    assert tuple(dm.screen.get_at((1, foot - ch - ch // 2)))[:3] == ink
    assert tuple(dm.screen.get_at((1, foot - ch // 2)))[:3] == paper


def test_keycard_shows_it_to_stay_and_sends_it_away(dm):
    dm.execute('keycard')
    press(dm, pygame.K_a)
    dm.handle(pygame.event.Event(pygame.TEXTINPUT, text='a'))
    press(dm, pygame.K_a, up=True)
    assert dm.card.shown and dm.shell_window.in_pad.line(0) == 'a'
    dm.execute('keycard')
    assert not dm.card.shown


def test_shift_f6_keeps_the_card_that_shift_brought(dm):
    hold_shift(dm)
    dm.card.due -= keycard.SHIFT_DELAY
    press(dm, pygame.K_F6, pygame.KMOD_LSHIFT)
    press(dm, pygame.K_LSHIFT, up=True)
    assert dm.card.shown
    hold_shift(dm)
    press(dm, pygame.K_F6, pygame.KMOD_LSHIFT)
    assert not dm.card.shown


@pytest.mark.parametrize('size', [(1280, 1024), (640, 360)])
@pytest.mark.parametrize('pad', ['', 'on', 'k0'])
def test_a_card_that_stays_never_hides_the_cursor(dm, size, pad):
    dm.screen = pygame.Surface(size)
    dm.out_size = size
    dm.set_scale(1)
    dm.card.pad = pad
    dm.execute('keycard')
    W = dm.screen.get_width()
    for x in range(5, W - 5, 60):
        for y in range(5, dm.cmd_rect.y - 5, 40):
            dm.focus, dm.desk = 'desk', (x, y)
            dm.draw()
            assert not any(r.collidepoint(x, y) for r in dm.card.rects)
            assert all(dm.screen.get_rect().contains(r) for r in dm.card.rects)


def test_the_card_takes_no_line_more_than_its_own(dm):
    rows = dm.card.rows(dm)
    low, high = (dict(dm.card.spots(dm, rows))[top, 0][0] for top in (0, 1))
    assert high.y == 0 and low.bottom == dm.cmd_rect.y
    assert low.h == high.h == (len(rows) + 1) * (dm.font.h + 1) + 4


def test_a_click_on_a_card_that_stays_only_sends_it_away(dm):
    dm.execute('keycard')
    dm.draw()
    before = dm.focus, dm.desk
    at = dm.card.rects[0].center
    dm.pointer = list(at)
    dm.handle(
        pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, pos=(at[0] * dm.scale, at[1] * dm.scale), button=1
        )
    )
    assert not dm.card.shown and (dm.focus, dm.desk) == before


def test_only_the_keys_that_were_chosen_bring_it_up(dm):
    dm.execute('keycard -hold alt -wait .3')
    assert dm.dm_output == 'Key card when you hold Alt for 0.3 s.'
    for key, mod in ((pygame.K_LCTRL, pygame.KMOD_LCTRL), (pygame.K_LSHIFT, pygame.KMOD_LSHIFT)):
        press(dm, key, mod)
        assert dm.card.due == float('inf')
        press(dm, key, up=True)
    press(dm, pygame.K_LALT, pygame.KMOD_LALT)
    assert 0 < dm.card.until() <= 0.3
    dm.card.due -= 0.3
    assert dm.card.shown
    press(dm, pygame.K_LALT, up=True)
    assert not dm.card.shown
    dm.execute('keycard -off')
    hold_ctrl(dm)
    assert dm.card.due == float('inf')
    dm.execute('keycard -on -wait')
    assert settings.key_card() == (('CTRL', 'SHIFT'), 0.0, '')


def test_the_settings_are_kept_for_the_next_log_in(dm):
    dm.execute('keycard -hold ctrl -wait 1.5 -pad k0')
    assert keycard.KeyCard().holds == ('CTRL',)
    assert (keycard.KeyCard().wait, keycard.KeyCard().pad) == (1.5, 'k0')
    dm.execute('keycard -npad')
    assert keycard.KeyCard().pad == ''


@pytest.mark.parametrize(
    'line', ['-hold', '-hold fn', '-wait 0', '-wait soon', '-pad q9', '-colour', 'ctrl', '-on 3']
)
def test_what_keycard_does_not_know_changes_nothing(dm, line):
    dm.execute('keycard ' + line)
    assert dm.dm_output.startswith('?') or 'say KEYCARD' in dm.dm_output or '-WAIT' in dm.dm_output
    assert settings.key_card() == (('CTRL', 'SHIFT'), 0.0, '')


def test_the_keypad_has_the_legends_of_its_keys(dm):
    card = dm.card
    assert card.pad_legends(dm, 'NP/') == ('SHELL', 'CMD')
    assert card.pad_legends(dm, 'NP5') == ('', 'NEXTWNDW')
    assert card.pad_legends(dm, 'NP1') == ('TOP LINE', 'PAGE UP')
    hold_ctrl(dm)
    assert card.pad_legends(dm, 'NP8') == ('LAST CMD', 'UP')
    press(dm, pygame.K_LCTRL, up=True)
    dm.keys.define('NP5', 'cp netmap', keep=False)
    assert card.pad_legends(dm, 'NP5') == ('', 'cp netmap')
    for name, *_ in keycard.K0_MAX:
        assert card.pad_legends(dm, name)[1]  # every key on it does something
        assert all(len(t) <= 9 for t in card.pad_legends(dm, name))


def test_no_two_keys_of_a_keypad_overlap():
    for grid in keycard.PADS.values():
        cells = [(x + i, y + j) for _, _, x, y, w, h in grid for i in range(w) for j in range(h)]
        assert len(cells) == len(set(cells))
