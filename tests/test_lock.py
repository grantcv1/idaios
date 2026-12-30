"""The password after the screen saver, and the ways around it."""

import types

import pygame
import pytest
from driver import UCONSOLE, F, Mouse, make
from test_dark import key, shown

from idaios import borrow
from idaios.borrow import runner
from idaios.dm import clipboard, dark, lock, login, screen, settings


@pytest.fixture
def d(monkeypatch, tmp_path):
    """Logged in with a password, on a uConsole, with a clock of our own."""
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(tmp_path))
    monkeypatch.setattr(login, 'can_check', lambda: True)
    monkeypatch.setattr(
        login, 'check_password', lambda user, word: (word == 'apollo', 'wrong name or password')
    )
    monkeypatch.setattr(dark, 'LIGHTS', tmp_path / 'none')
    drv = make(tmp_path, monkeypatch, **UCONSOLE)
    dm = drv.dm
    dm.end_session()
    dm.begin_login()
    drv.type('grant\napollo\n')
    assert dm.state == 'session' and dm.proved
    assert drv.prompt()
    clock = [1000.0]
    fake = types.SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: None)
    monkeypatch.setattr(dark, 'time', fake)
    monkeypatch.setattr(lock, 'time', fake)
    dm.reopen = lambda: dm.shown
    dm.shown = types.SimpleNamespace(output=None)
    dm.timeout.looked = dm.timeout.drawn = 0.0
    dm.timeout.tick()
    dm.timeout.stir()

    def later(seconds):
        clock[0] += seconds
        dm.timeout.tick()

    def leave():
        later(10 * 60 + 1)
        later(6)
        assert dm.timeout.line and dm.state == 'locked'

    drv.later, drv.leave = later, leave
    yield drv
    dm.end_session()
    pygame.quit()


def touch(d):
    """The key that lights the screen."""
    d.dm.handle(key(pygame.K_SPACE))
    d.dm.handle(key(pygame.K_SPACE, up=True))
    assert not d.dm.timeout.hides


def test_the_password_brings_everything_back(d):
    dm = d.dm
    d.type('half a li')
    before = dm.cur, dm.focus
    d.leave()
    touch(d)
    assert (dm.dm_prompt, dm.mask_dm, dm.state) == ('Password: ', True, 'locked')
    d.type('sesame\n')
    assert dm.state == 'locked' and 'wrong' in dm.dm_output and dm.dm_input == ''
    d.type('\n')
    assert dm.state == 'locked'
    d.type('apollo\n')
    assert dm.state == 'session' and (dm.cur, dm.focus) == before
    assert dm.dm_prompt == 'Command: ' and not dm.mask_dm
    d.type('ne')
    assert dm.cur.in_pad.line(0) == 'half a line'
    kept = [*dm.dm_view.history, *dm.dm_view.pad.lines, *dm.buffers.values()]
    assert not any('apollo' in s for s in kept)


def test_a_question_on_the_dm_line_is_asked_again(d):
    dm = d.dm
    d.cmd('shut -poweroff')
    d.type('y')
    prompt = dm.dm_prompt
    assert dm.asking
    d.leave()
    touch(d)
    assert not dm.asking
    d.type('apollo\n')
    assert dm.asking and (dm.dm_prompt, dm.dm_input, dm.focus) == (prompt, 'y', 'dm')
    assert dm.exit_action is None


def test_nothing_of_the_windows_shows(d):
    dm = d.dm
    d.leave()
    touch(d)
    dm.draw()
    first = pygame.image.tobytes(dm.screen, 'RGB')
    dm.windows[0].feed('a secret\n' * 50)
    dm.cursor_was_lit = True
    dm.flash_from = 1e12  # the cursor as it was
    dm.draw()
    second = pygame.image.tobytes(dm.screen, 'RGB')
    top = 3 * dm.screen.get_width() * dm.cmd_rect.y
    assert first[:top] == second[:top] and len(set(first[: top // 2])) <= 3


def test_no_key_or_click_gets_past_it(d):
    dm = d.dm
    windows = list(dm.windows)
    d.leave()
    touch(d)
    m = Mouse(d)
    for k in (*F.values(), pygame.K_ESCAPE, pygame.K_TAB, pygame.K_UP, pygame.K_INSERT):
        for mod in (0, pygame.KMOD_SHIFT, pygame.KMOD_CTRL):
            d.key(k, mod)
    for ch in 'abcdefghijklmnopqrstuvwxyz':
        d.ctrl(ch)
    dm.pointer = [50, 50]
    for button in (1, 2, 3):
        m.click((50, 50), button)
    dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1))
    dm.pump()
    assert dm.state == 'locked' and dm.windows == windows and dm.focus == 'dm'
    assert dm.exit_action is None and not dm.lending and not dm.buffers


def test_a_moment_too_late_needs_no_password(d):
    d.later(10 * 60 + 1)
    d.later(3)
    assert d.dm.timeout.line
    touch(d)
    d.later(10)
    assert d.dm.state == 'session'


def test_saver_locks_at_once(d):
    d.cmd('saver')
    d.later(0.01)
    assert d.dm.state == 'locked' and d.dm.timeout.line


def test_the_display_off_locks_too(d):
    settings.save(saver='none', timeout='15')
    d.later(2)
    d.later(15 * 60 + 1)
    d.later(6)
    assert d.dm.timeout.dark and d.dm.state == 'locked'


def test_the_question_does_not_stay_and_forgets_half_a_password(d):
    d.leave()
    touch(d)
    d.type('apo')
    d.later(61)
    assert d.dm.timeout.line and d.dm.dm_input == ''
    touch(d)
    d.type('apollo\n')
    assert d.dm.state == 'session'


def test_programs_wait_but_may_light_the_screen_once(d):
    dm = d.dm
    d.leave()
    n = len(dm.windows)
    dm.waiting_commands += [(dm.windows[0], 'cp'), (dm.windows[0], 'borrow')]
    dm.pump()
    assert not dm.timeout.hides and len(dm.windows) == n and 'waiting' in dm.dm_output
    d.later(61)
    dm.pump()
    assert dm.timeout.line  # not a second time
    touch(d)
    d.type('apollo\n')
    dm.pump()
    assert len(dm.windows) == n + 1


def test_a_shell_that_ends_leaves_the_cursor_on_the_password(d):
    dm = d.dm
    d.leave()
    dm.remove_window(dm.windows[0])
    dm.focus = 'dm'
    touch(d)
    d.type('apollo\n')
    assert dm.state == 'session'
    d.cmd('cp')
    assert len(dm.windows) == 1


def test_nobody_is_locked_out(d, monkeypatch):
    dm = d.dm
    d.leave()
    touch(d)
    monkeypatch.setattr(login, 'can_check', lambda: False)
    d.type('anything\n')
    assert dm.state == 'session' and "can't be checked" in dm.dm_output
    dm.proved = False  # dm --no-login
    d.cmd('saver')
    d.later(0.01)
    d.later(60)
    assert dm.timeout.line and dm.state == 'session'
    touch(d)
    d.cmd('saver -s')
    assert 'no log-in' in dm.dm_output


def test_a_new_log_in_has_to_be_proved_again(d):
    d.cmd('lo -f')
    assert d.dm.state == 'login' and not d.dm.proved
    d.cmd('')
    d.later(10 * 60 + 1)
    d.later(6)
    assert d.dm.timeout.line and d.dm.state == 'login'


def test_saver_nolock(d):
    d.cmd('saver -nolock')
    assert d.dm.dm_output == 'Screen saver after 10 minutes.  No password.'
    d.cmd('saver')
    d.later(0.01)
    d.later(60)
    assert d.dm.timeout.line and d.dm.state == 'session'
    touch(d)
    d.cmd('saver -lock')
    assert settings.lock() and 'password brings' in d.dm.dm_output
    assert settings.saver() == 10


def test_a_borrowed_screen_comes_back_after_the_password(d, monkeypatch):
    """The runner hands the screen back; what lend() does then."""
    dm = d.dm
    borrow.socket_path().touch()
    borrow.locked().touch()
    dm.lock(back_to_program=True)
    dm.timeout.sleep()
    assert dm.timeout.dark and set(shown()) == {0}
    touch(d)
    d.type('apollo\n')
    assert dm.lending and not borrow.locked().exists()
    dm.lending = False
    dm.lock(back_to_program=True)
    borrow.socket_path().unlink()  # it ended meanwhile
    d.type('apollo\n')
    assert dm.state == 'session' and not dm.lending


def test_no_runtime_directory(d, monkeypatch):
    monkeypatch.setenv('XDG_RUNTIME_DIR', '/nonexistent')
    d.leave()
    touch(d)
    d.type('apollo\n')
    assert d.dm.state == 'session'


# ------------------------------------------------------------------ the borrowed screen's side
@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(tmp_path))
    r = runner.Runner.__new__(runner.Runner)
    r.dir, r.dark, r.front, r.idle, r.idle_after = borrow.runtime(), False, True, None, 0
    r.want, r.sway = {'lock': True}, types.SimpleNamespace(outputs=list)
    r.is_front, r.hides, r.works = True, 0, True
    monkeypatch.setattr(runner, 'in_front', lambda: r.is_front)
    monkeypatch.setattr(runner, 'lights', lambda on: None)

    def hide():
        r.hides += 1
        r.is_front = not r.works
        return r.works

    monkeypatch.setattr(runner, 'hide', hide)
    return r


def test_an_idle_program_gives_the_screen_back_locked(run):
    (run.dir / 'dark').touch()
    run.follow_idle()
    assert run.hides == 1 and borrow.locked().exists() and not run.dark
    run.follow_idle()
    assert run.hides == 1
    run.is_front = True  # somebody changed consoles by hand
    run.follow_idle()
    assert run.hides == 2
    borrow.locked().unlink()  # the password was given
    run.is_front = True
    run.follow_idle()
    assert run.hides == 2 and not run.dark and not (run.dir / 'dark').exists()


def test_without_a_password_the_program_keeps_the_screen(run):
    run.want = {'lock': False}
    (run.dir / 'dark').touch()
    run.follow_idle()
    assert run.dark and not run.hides and not borrow.locked().exists()


def test_a_screen_that_cannot_be_given_back_goes_dark(run):
    run.works = False
    (run.dir / 'dark').touch()
    run.follow_idle()
    assert run.dark and not borrow.locked().exists()


def test_lend_ends_locked(d, monkeypatch, tmp_path):
    dm = d.dm
    front = tmp_path / 'front'
    front.write_text('tty1\n')
    monkeypatch.setattr(screen, 'FRONT', str(front))

    # the program's side: idle at once, so "show" is followed by "hide"
    def fake_run(argv, **kw):
        borrow.locked().touch()
        return types.SimpleNamespace(returncode=0, stderr='')

    monkeypatch.setattr(screen.subprocess, 'run', fake_run)
    size = pygame.display.get_surface().get_size()

    def take():
        return types.SimpleNamespace(
            surface=pygame.display.set_mode(size),
            name='DSI-1',
            output=None,
            rotation=90,
            panel=True,
            dense=False,
        )

    dm.reopen, dm.shown = take, take()
    borrow.write_json(borrow.request(), {'argv': ['/bin/firefox']})
    borrow.socket_path().touch()
    screen.lend(dm)
    assert dm.state == 'locked' and dm.timeout.dark and dm.back_to_program


def test_no_copied_text_gets_past_the_password(d):
    """PASTE, on every key that has it, and what other programs copy meanwhile."""
    dm = d.dm
    borrow.write_private(borrow.clip_from_program(), b'before')
    dm.clipboard = clipboard.Borrowed()
    dm.buffers[''] = 'apollo'
    d.leave()
    touch(d)
    borrow.write_private(borrow.clip_from_program(), b'ls\nls\n')
    dm.handle(pygame.event.Event(pygame.CLIPBOARDUPDATE))
    for k, mod in ((F[3], 0), (F[7], pygame.KMOD_SHIFT), (pygame.K_INSERT, pygame.KMOD_SHIFT)):
        d.key(k, mod)
    d.ctrl('o')
    d.ctrl('v')
    assert dm.dm_input == '' and dm.cur.in_pad.lines == ['']
    d.type('apo')
    for k in (F[2], F[6]):  # COPY; LINE DEL, which fills the paste buffer elsewhere
        d.key(k)
    assert dm.dm_input == '' and dm.buffers[''] == 'apollo'
    assert not borrow.clip_for_program().exists()
    d.type('apollo\n')
    d.key(F[3])
    assert dm.state == 'session' and dm.cur.hold and 'ls' in dm.cur.in_pad.lines


def test_redo_still_has_what_undo_took_back_before(d):
    dm = d.dm
    d.type('one')
    dm.execute('undo')
    left = dm.cur.in_pad.line(0)
    d.leave()
    touch(d)
    d.type('sesame\napollo\n')
    dm.execute('redo')
    assert dm.cur.in_pad.line(0) == 'one' != left
