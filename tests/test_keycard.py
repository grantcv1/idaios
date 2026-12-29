"""The key card: F1 to F12 along the bottom while Ctrl or Shift is held by itself."""

import time

import pytest

pygame = pytest.importorskip('pygame')

from idaios.dm import keycard, keys  # noqa: E402
from idaios.dm.mailwin import MailWindow  # noqa: E402
from test_dm import dm  # noqa: E402,F401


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


def test_shown_after_a_moment_and_gone_on_release(dm):  # noqa: F811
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


def test_ctrl_combinations_never_show_it(dm):  # noqa: F811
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


def test_a_repeating_ctrl_does_not_start_over(dm):  # noqa: F811
    hold_ctrl(dm)
    due = dm.card.due
    hold_ctrl(dm)
    assert dm.card.due == due


def test_keys_do_the_same_with_it_in_view(dm):  # noqa: F811
    dm.keys.define('F1', "es 'hello'", keep=False)
    hold_ctrl(dm)
    wait_out(dm)
    press(dm, pygame.K_F1, pygame.KMOD_LCTRL)
    assert dm.shell_window.in_pad.line(0) == 'hello'
    assert dm.card.shown  # until Ctrl is let go


def test_not_before_log_in(dm):  # noqa: F811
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


def test_legends_follow_the_definitions(dm):  # noqa: F811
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
    assert rows['Shift'][5:8] == ['', '', 'LAST CMD']
    dm.keys.define('R2', 'wp', keep=False)  # another key's work
    dm.keys.define('R3', '', keep=False)  # taken away
    dm.keys.define('F1', "es 'ld -a'; en", keep=False)
    dm.keys.define('F9', 'cp netmap', keep=False)
    rows = legends(dm)
    assert rows[''][7:9] == ['POP', '']
    assert rows['Ctrl'][0] == 'ld -a' and rows['Ctrl'][9] == 'cp netmap'


def test_mail_has_its_own_card(dm):  # noqa: F811
    win = MailWindow(9, ['mail'])
    dm.add_window(win, None)
    assert dm.card.application(dm) == 'MAIL'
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
    assert dm.card.application(dm) == 'DM' and 'Ctrl' not in legends(dm)


def test_every_name_fits_the_smallest_screen_and_is_a_key(dm):  # noqa: F811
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


def test_the_standard_definitions_are_known_without_a_file_of_ones_own(dm):  # noqa: F811
    assert not keys.user_keys_path().exists() and dm.keys.standard['R6S'] == 'help dm_keys'


def test_it_has_the_colours_of_its_window(dm):  # noqa: F811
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


def test_shift_shows_it_too_a_little_later(dm):  # noqa: F811
    hold_shift(dm)
    assert keycard.DELAY < dm.card.until() <= keycard.SHIFT_DELAY
    dm.card.due -= keycard.SHIFT_DELAY
    assert dm.card.shown and dm.card.lit() == 'Shift'
    press(dm, pygame.K_F1, pygame.KMOD_LSHIFT)  # SHELL
    assert dm.card.shown and len(dm.windows) == 2
    press(dm, pygame.K_LSHIFT, up=True)
    assert not dm.card.shown


@pytest.mark.parametrize('in_view', [False, True])
def test_typing_with_shift_puts_it_away_until_shift_is_pressed_again(dm, in_view):  # noqa: F811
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


def test_shift_with_the_mouse_never_shows_it(dm):  # noqa: F811
    hold_shift(dm)
    dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1))
    dm.card.due -= keycard.SHIFT_DELAY
    assert not dm.card.shown


def test_ctrl_and_shift_together(dm):  # noqa: F811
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


def test_the_line_of_the_held_key_stands_out(dm):  # noqa: F811
    hold_shift(dm)
    dm.card.due -= keycard.SHIFT_DELAY
    dm.draw()
    ink, paper = dm.colors_of(dm.cur)
    ch = dm.font.h + 1
    foot = dm.cmd_rect.y - ch - 4  # the F1 to F12 line; above it plain, then Shift
    assert tuple(dm.screen.get_at((1, foot - ch - ch // 2)))[:3] == ink
    assert tuple(dm.screen.get_at((1, foot - ch // 2)))[:3] == paper
