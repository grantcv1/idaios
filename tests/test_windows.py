"""Phase 3: windows, icons and the help window, driven with keys and the mouse."""

import os
import shlex
import subprocess
import time
from pathlib import Path

import pygame
import pytest
from driver import CTRL, SHIFT, F, Mouse, make

from idaios.aegis.shell import PAD_ENV


def files(d, tmp_path, n):
    out = []
    for i in range(n):
        p = tmp_path / f'f{i}.txt'
        p.write_text(f'file {i}\n' * 80)
        d.cmd(f'ce {p}')
        out.append(d.dm.cur)
    return out


# ------------------------------------------------------------------ where windows go
def test_big_screen_puts_80_columns_side_by_side(d, tmp_path):
    a, b = files(d, tmp_path, 2)
    shell = d.dm.windows[0]
    assert not shell.rect.colliderect(a.rect) and not shell.rect.colliderect(b.rect)
    assert all(w.active.cols >= 80 for w in (shell, a, b))
    # room for icons
    assert not any(w.rect.right > d.dm.win.right - d.dm.icon_w for w in (shell, a, b))
    assert len({d.dm.colors_of(w) for w in d.dm.windows}) == 3


def test_uconsole_steps_windows_down_with_every_legend_in_view(uc, tmp_path):
    files(uc, tmp_path, 4)
    dm = uc.dm
    shell = dm.windows[0]
    assert shell.rect.bottomleft == dm.win.bottomleft and shell.out.cols >= 80
    assert shell.rect.right < dm.win.right and shell.rect.y > dm.win.y  # bare desktop shows
    for w in dm.windows:
        assert w.active.cols >= 80
        legend = dm.parts(w)[0]
        assert not dm.covered(w, pygame.Rect(legend.x, legend.y, 30 * dm.font.w, legend.h))
    assert min(w.main.rows for w in dm.windows) >= 15


def test_a_closed_windows_place_is_used_again_and_there_is_no_limit(d, tmp_path):
    ws = files(d, tmp_path, 12)
    assert len({tuple(w.rect) for w in d.dm.windows}) == 13
    assert all(d.dm.win.contains(w.rect) for w in d.dm.windows)
    gone = ws[1].rect.copy()
    d.dm.show(ws[1])
    d.key(F[11])
    (new,) = files(d, tmp_path, 1)[:1]
    assert new is ws[0]  # already open: no new window
    d.cmd('cc')
    assert d.dm.cur.rect == gone


def test_region_points_and_wdf(d, tmp_path):
    p = tmp_path / 'x'
    p.write_text('x\n')
    d.cmd(f'(100,200)dr;(700,500) cv {p}')
    assert d.dm.cur.rect == pygame.Rect(100, 200, 600, 300) and not d.dm.marks
    d.cmd('(300,50)dr;(600,50) cc')  # level points: full height
    assert d.dm.cur.rect == pygame.Rect(300, d.dm.win.y, 300, d.dm.win.h)
    d.cmd('(300,400)dr;(300,700) cc')  # upright points: full width
    assert d.dm.cur.rect == pygame.Rect(d.dm.win.x, 400, d.dm.win.w, 300)
    d.cmd('(9000,9000)dr;(9001,9001) cc')  # never off the screen, never too small
    assert d.dm.win.contains(d.dm.cur.rect) and d.dm.cur.active.cols >= 20
    d.cmd('(50,60)dr;(650,460) wdf2')
    d.cmd('cp')
    assert d.dm.cur.rect == pygame.Rect(50, 60, 600, 400)
    d.cmd('wdf 9')
    assert '1 to 5' in d.dm.dm_output


def test_startup_dm_places_the_first_shell_and_opens_more(tmp_path, monkeypatch):
    (tmp_path / 'user_data').mkdir()
    (tmp_path / 'user_data' / 'startup_dm').write_text(
        '(8,8)dr;(800,400) wdf 1\n(200,500)dr;(900,900) cp /com/sh -N Second\n'
    )
    d = make(tmp_path, monkeypatch)
    try:
        first, second = d.dm.windows
        assert first.rect == pygame.Rect(8, 8, 792, 392)
        assert second.rect == pygame.Rect(200, 500, 700, 400) and second.name() == 'Second'
        assert d.prompt()
    finally:
        d.dm.end_session()
        pygame.quit()


def test_a_file_opened_after_wdf_1_goes_beside_the_first_shell(tmp_path, monkeypatch):
    # the example in HELP DM_WINDOWS
    (tmp_path / 'user_data').mkdir()
    todo = tmp_path / 'todo.txt'
    todo.write_text('one\n')
    (tmp_path / 'user_data' / 'startup_dm').write_text(
        f'(0,0)dr; (639,500) wdf 1\n(640,0)dr; (1200,900) wdf 2\nce {todo}\n'
    )
    d = make(tmp_path, monkeypatch)
    try:
        shell, file = d.dm.windows
        assert shell.rect == pygame.Rect(0, 0, 639, 500)
        assert file.rect == pygame.Rect(640, 0, 560, 900)
        was = shell.rect.copy()  # by hand, WDF is for new windows only
        d.cmd('(10,10)dr; (700,600) wdf 1')
        assert shell.rect == was
    finally:
        d.dm.end_session()
        pygame.quit()


def test_the_login_file_runs_once_and_after_startup(tmp_path, monkeypatch):
    sh = tmp_path / 'user_data' / 'sh'
    sh.mkdir(parents=True)
    (sh / 'startup').write_text(
        'eon\nwhen := first\nargs start >>^HOME/ran\n'.replace('^HOME', str(tmp_path))
    )
    (sh / 'login').write_text(f'args login-^when >>{tmp_path}/ran\n')
    d = make(tmp_path, monkeypatch)
    ran = tmp_path / 'ran'
    try:
        assert d.prompt()
        assert ran.read_text().split() == ['start', 'login-first']
        d.cmd('cp')  # another shell: startup only
        assert d.prompt()
        assert ran.read_text().split() == ['start', 'login-first', 'start']
        d.dm.end_session()
        d.dm.begin_session()  # logged out and in again
        assert d.prompt()
        assert ran.read_text().split()[3:] == ['start', 'login-first']
    finally:
        d.dm.end_session()
        pygame.quit()


# ------------------------------------------------------------------ GROW and MOVE by keyboard
def test_grow_with_the_arrows(d):
    assert d.prompt()
    win = d.dm.cur
    old, cols, rows = win.rect.copy(), win.out.cols, win.out.rows
    d.key(F[4])
    d.key(pygame.K_RIGHT, times=3)
    d.key(pygame.K_DOWN)
    d.type('x')  # letters do nothing to an outline
    assert win.rect == old and f'{cols + 3}x{rows + 1}' in d.dm.dm_output
    d.key(pygame.K_RETURN)
    assert (win.out.cols, win.out.rows) == (cols + 3, rows + 1) and win.in_pad.lines == ['']
    d.type('/bin/stty size\n')  # the program hears about it
    assert d.wait(lambda: f'{rows + 1} {cols + 3}' in win.transcript.lines), win.transcript.lines
    d.key(F[4])
    d.key(pygame.K_LEFT, SHIFT, times=2)
    d.key(pygame.K_ESCAPE)
    assert win.out.cols == cols + 3 and d.dm.band is None
    d.key(F[4])  # fill the screen
    for k in (pygame.K_END, pygame.K_PAGEDOWN, pygame.K_TAB, pygame.K_TAB, pygame.K_PAGEUP, F[5]):
        d.key(k)
    assert win.rect == d.dm.win and not d.dm.marks


def test_grow_other_corners_and_the_smallest_window(d):
    win = d.dm.cur
    d.cmd('(400,300)dr;(1000,800) cp')
    win = d.dm.cur
    d.key(F[4])
    d.key(pygame.K_TAB, times=2)  # top left
    d.key(pygame.K_LEFT)
    d.key(pygame.K_UP)
    d.key(F[4])  # GROW again finishes too
    assert win.rect == pygame.Rect(393, 287, 607, 513)
    d.key(F[4])
    d.key(pygame.K_HOME)
    d.key(pygame.K_PAGEUP)
    d.key(pygame.K_RETURN)
    assert win.rect.topleft == (393, 287) and win.rect.size == d.dm.smallest(win)
    d.dm.draw()


def test_move_and_a_command_in_the_middle(d):
    d.cmd('(100,100)dr;(700,500) cp')
    win = d.dm.cur
    d.key(F[4], SHIFT)
    d.key(pygame.K_RIGHT)
    d.key(pygame.K_DOWN, SHIFT)
    d.key(pygame.K_RETURN)
    assert win.rect == pygame.Rect(107, 165, 600, 400)
    d.key(F[4], SHIFT)
    d.key(pygame.K_END)
    d.key(pygame.K_PAGEUP)
    d.key(pygame.K_RETURN)
    assert win.rect.topright == d.dm.win.topright and win.rect.size == (600, 400)
    d.key(F[4], SHIFT)
    d.key(pygame.K_HOME)
    d.key(F[1])  # CMD drops the outline and goes there
    assert d.dm.band is None and d.dm.focus == 'dm' and win.rect.topright == d.dm.win.topright


def test_wg_and_wm_with_points(d):
    d.cmd('(100,100)dr;(700,500) cp')
    win = d.dm.cur
    d.cmd('(699,499)dr;(800,600) wg')
    assert win.rect == pygame.Rect(100, 100, 700, 500)
    d.cmd('(799,300)dr;(900,300) wg')  # level: just that side
    assert win.rect == pygame.Rect(100, 100, 800, 500)
    d.cmd('(101,101)dr;(200,150) wm')
    assert win.rect == pygame.Rect(200, 150, 800, 500)
    d.cmd('wg')
    assert 'mark' in d.dm.dm_output


# ------------------------------------------------------------------ the pile
def test_pop_brings_up_then_sends_down(uc, tmp_path):
    dm = uc.dm
    a, b = files(uc, tmp_path, 2)
    shell = dm.windows[0]
    assert dm.stack == [shell, a, b]
    uc.ctrl('p')  # b was on top: to the bottom
    assert dm.stack[0] is b and dm.cur is a
    seen = {dm.cur}
    for _ in range(2):  # POP goes through the pile
        dm.handle(
            pygame.event.Event(pygame.KEYUP, key=pygame.K_p, mod=CTRL, unicode='', scancode=0)
        )
        uc.ctrl('p')
        seen.add(dm.cur)
    assert seen == {shell, a, b}
    uc.cmd('wp f1.txt -t')
    assert dm.cur is b and dm.stack[-1] is b
    uc.cmd('wp -b')
    assert dm.stack[0] is b
    uc.cmd('wp nosuch')
    assert 'no window' in dm.dm_output


def test_pop_never_undoes_what_ctrl_tab_brought_up(uc, tmp_path):
    a, _b = files(uc, tmp_path, 2)
    dm = uc.dm

    def ctrl(key, times=1):
        for _ in range(times):
            dm.handle(
                pygame.event.Event(
                    pygame.KEYDOWN, key=pygame.K_LCTRL, mod=CTRL, unicode='', scancode=0
                )
            )
            uc.key(key, CTRL)
            dm.handle(pygame.event.Event(pygame.KEYUP, key=key, mod=CTRL, unicode='', scancode=0))

    a.active.go(12, 40)  # its cursor is behind b
    ctrl(pygame.K_TAB)  # the shell, and then a
    ctrl(pygame.K_TAB)
    assert dm.cur is a and dm.stack[-1] is a
    ctrl(pygame.K_p)
    assert dm.stack[-1] is a  # it stays; the next one is a POP like any other
    ctrl(pygame.K_p)
    assert dm.stack[0] is a


def test_holding_pop_is_one_pop(d, tmp_path):
    a, b = files(d, tmp_path, 2)
    d.cmd('wp -b f0.txt')
    d.dm.show(a)
    a.rect.topleft = b.rect.topleft
    a.rect.x += 20
    d.dm.draw()
    a.active.go(0, 0)
    for _ in range(4):
        d.key(pygame.K_p, CTRL)  # no KEYUP between them: the keyboard repeats
    assert d.dm.stack[-1] is a


def test_a_click_on_the_legend_brings_the_window_up(uc, tmp_path):
    a, b = files(uc, tmp_path, 2)
    dm = uc.dm
    dm.out_size, dm.rotation, dm.own_pointer = (1280, 720), 0, False
    m = Mouse(uc)
    x, y = a.rect.x + 40, a.rect.y + 6
    assert dm.window_at(x, y) is a and dm.stack[-1] is b
    at = a.rect.copy()
    m.click((x * dm.scale, y * dm.scale))
    assert dm.stack[-1] is a and dm.cur is a and a.rect == at
    uc.ctrl('p')
    assert dm.stack[-1] is a  # it is up already


def test_typing_in_a_partly_covered_window_leaves_it_there(d, tmp_path):
    (a,) = files(d, tmp_path, 1)
    d.cmd(f'({a.rect.x + 40},{a.rect.y + 200})dr;({a.rect.right - 50},{a.rect.y + 500}) cp')
    top = d.dm.cur
    d.ctrl('l')  # the window before
    assert d.dm.cur is a and d.dm.stack[-1] is top
    d.type('seen ')
    assert a.pad.line(0).startswith('seen') and d.dm.stack[-1] is top
    d.key(pygame.K_DOWN, times=20)  # the cursor goes behind it
    assert d.dm.stack[-1] is a


def test_ctrl_tab_goes_round_windows_only(d, tmp_path):
    a, b = files(d, tmp_path, 2)
    shell = d.dm.windows[0]
    d.ctrl('i')  # b becomes an icon
    assert b.icon and d.dm.cur is a
    d.key(pygame.K_TAB, CTRL)
    assert d.dm.cur is shell
    d.key(pygame.K_TAB, CTRL)
    assert d.dm.cur is a


# ------------------------------------------------------------------ icons
def test_icons_keep_running_and_come_back(d):
    assert d.prompt()
    first = d.dm.cur
    d.key(F[1], SHIFT)
    second = d.dm.cur
    assert d.prompt()
    rect = second.rect.copy()
    d.type('/bin/sleep 0.2; args parked\n')
    d.ctrl('i')
    assert second.icon and d.dm.cur is first and d.dm.win.contains(d.dm.box(second))
    assert d.wait(lambda: 'parked' in second.transcript.lines)
    d.dm.draw()
    d.key(pygame.K_TAB, CTRL | SHIFT)
    assert d.dm.cur is second and 'pad0001' in d.dm.dm_output
    d.type('x')
    assert 'on an icon' in d.dm.dm_output and second.in_pad.lines == ['']
    d.key(pygame.K_PAGEUP)
    d.key(F[4])  # an icon doesn't grow
    assert d.dm.band is None
    d.key(pygame.K_RETURN)
    assert (
        second.on_screen and second.rect == rect and d.dm.cur is second and d.dm.stack[-1] is second
    )


def test_the_only_window_as_an_icon(d):
    assert d.prompt()
    win = d.dm.cur
    d.ctrl('i')
    assert win.icon and d.dm.cur is win
    for k in (pygame.K_ESCAPE, pygame.K_UP, F[5], F[2]):
        d.key(k)
    d.key(pygame.K_TAB, CTRL)
    d.ctrl('i')
    assert win.on_screen
    d.type('args back\n')
    assert d.wait(lambda: 'back' in win.transcript.lines)


def test_invisible_windows(d, tmp_path):
    (a,) = files(d, tmp_path, 1)
    d.cmd('wi')
    assert a.hidden and d.dm.cur is d.dm.windows[0] and 'WI' in d.dm.dm_output
    d.cmd('wi')
    assert d.dm.cur is None and d.dm.focus == 'dm'
    d.dm.draw()
    d.type('wi f0.txt\n')
    assert d.dm.cur is a and a.on_screen
    d.key(F[11])
    assert d.dm.cur is None and 'WI pad0000' in d.dm.dm_output
    d.cmd('wi process_1')  # its name before 0.9
    assert d.dm.cur is d.dm.windows[0]
    d.cmd('wi')
    d.cmd('wi pad01')  # in 0.9
    assert d.dm.cur is d.dm.windows[0]
    d.cmd('wi')
    d.cmd('wi pad0000')
    assert d.dm.cur is d.dm.windows[0]


def test_closing_goes_back_to_the_window_before(d, tmp_path):
    a, b = files(d, tmp_path, 2)
    d.dm.show(d.dm.windows[0])
    d.dm.show(b)
    d.key(F[11])
    assert d.dm.cur is d.dm.windows[0]
    d.cmd('wc f0.txt')  # by name, from elsewhere
    assert a not in d.dm.windows and a not in d.dm.stack and d.dm.cur is d.dm.windows[0]


# ------------------------------------------------------------------ the mouse
def test_mouse_grows_moves_and_pops(d, tmp_path):
    m = Mouse(d)
    d.cmd('(100,100)dr;(700,500) cp')
    win = d.dm.cur
    m.drag((698, 498), (798, 598))  # a corner
    assert win.rect == pygame.Rect(100, 100, 700, 500)
    m.drag((101, 300), (151, 340))  # a side goes one way only
    assert win.rect == pygame.Rect(150, 100, 650, 500)
    m.drag((400, 110), (420, 210))  # the legend
    assert win.rect == pygame.Rect(170, 200, 650, 500)
    (_a,) = files(d, tmp_path, 1)
    d.cmd('(300,300)dr;(1000,800) cc')
    top = d.dm.cur
    m.click((200, 600), 2)  # POP
    assert d.dm.cur is win and d.dm.stack[-1] is win
    m.click((250, 210))  # a click on the legend is just a click
    assert win.rect == pygame.Rect(170, 200, 650, 500) and d.dm.band is None
    m.click((950, 700))
    assert d.dm.cur is top


def test_mouse_opens_and_moves_icons(d, tmp_path):
    m = Mouse(d)
    (a,) = files(d, tmp_path, 1)
    d.ctrl('i')
    x, y = d.dm.box(a).center
    m.drag((x, y), (x - 300, y + 400))
    assert a.icon and d.dm.box(a).center == (x - 300, y + 400)
    d.dm.show(d.dm.windows[0])
    m.click((x - 300, y + 400))
    assert a.on_screen and d.dm.cur is a
    d.ctrl('i')
    assert d.dm.box(a).center == (x - 300, y + 400)  # it remembers its place


def test_a_new_window_marked_out_on_the_desktop(d):
    m = Mouse(d)
    x, y = 820, 100  # nothing there yet
    assert d.dm.window_at(x, y) is None
    m.drag((x, y), (x + 450, y + 200))
    assert d.dm.focus == 'desk'
    d.type('z')
    assert 'on the desktop' in d.dm.dm_output
    d.key(F[1], SHIFT)
    assert d.dm.cur.rect == pygame.Rect(x, y, 450, 200) and d.dm.focus == 'pad' and not d.dm.marks
    m.click((x - 20, y))
    d.key(pygame.K_ESCAPE)
    assert d.dm.focus == 'pad' and not d.dm.desk


def test_wheel_scrolls_what_is_under_the_pointer(d, tmp_path):
    m = Mouse(d)
    (a,) = files(d, tmp_path, 1)
    d.dm.show(d.dm.windows[0])
    m.move(a.rect.center)
    d.dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-2, x=0))
    assert a.active.top == 6 and d.dm.cur is d.dm.windows[0]


def test_right_button_in_another_window(d, tmp_path):
    (tmp_path / 'note').write_text('hello\n')
    (tmp_path / 'list').write_text('note\n')
    d.cmd('ce list')
    v = d.dm.cur.active
    r = d.dm.pane_rects(d.dm.cur)[0][1]
    d.dm.show(d.dm.windows[0])
    Mouse(d).click((r.x + d.dm.pad_x + 5, r.y + 8), 3)
    assert d.lines == ['hello'] and v.win in d.dm.windows, d.dm.dm_output


# ------------------------------------------------------------------ help and programs
def test_help_opens_one_window_and_goes_back(d):
    assert d.prompt()
    shell = d.dm.cur
    d.type('help ld\n')
    assert d.wait(lambda: d.dm.cur is not shell), d.dm.dm_output
    win = d.dm.cur
    assert win.title() == '/sys/help/ld.hlp' and d.lines[0].startswith('LD ')
    assert not any('LIST_DIRECTORY' in s for s in shell.transcript.lines)
    assert not [
        n
        for n in os.listdir('/tmp')
        if n.startswith('idaios-help-') and os.stat(f'/tmp/{n}').st_mtime > time.time() - 5
    ]
    d.type('x')
    assert 'Read-only' in d.dm.dm_output
    d.key(pygame.K_ESCAPE)
    d.type('cpf -help\n')
    assert d.wait(lambda: win.title() == '/sys/help/cpf.hlp') and len(d.dm.windows) == 2
    d.key(F[11])
    assert d.dm.cur is shell and d.prompt()
    d.type('help ld | fpat LIST_DIR\n')  # piped: ordinary text
    assert d.wait(lambda: any(s.startswith('LD (LIST_D') for s in shell.transcript.lines))
    assert len(d.dm.windows) == 1
    d.key(F[12], SHIFT)
    assert d.dm.cur.pad.path.endswith('/DM_KEYS.HLP') and d.dm.cur.pad.readonly
    d.key(F[11])
    for topic, title in (
        ('xc', '/sys/help/dm_commands.hlp'),
        ('topics', 'Help: TOPICS'),
    ):
        d.key(pygame.K_ESCAPE)
        d.type(f'help {topic}\n')
        assert d.wait(lambda t=title: d.dm.cur.title() == t) and len(d.dm.windows) == 2
        d.dm.go_view(shell.inp)
    d.cmd('help xc')
    assert 'is a shell command' in d.dm.dm_output
    d.cmd('help -file /etc/passwd x')
    assert os.path.exists('/etc/passwd') and "shell's HELP" in d.dm.dm_output


def test_man_opens_in_the_help_window(d, tmp_path, monkeypatch):
    man = tmp_path / 'bin' / 'man'
    man.parent.mkdir()
    # as the real one does it: a pager only if it would write to the terminal
    man.write_text(
        '#!/bin/sh\npage() { printf "G\\bGIT(1)\\n  _\\bto switch\\n"; }\n'
        'if [ -t 1 ]; then export MAN_PN="git-switch(1)"; page | $MANPAGER; else page; fi\n'
    )
    man.chmod(0o755)
    monkeypatch.setenv('PATH', f'{man.parent}:{os.environ["PATH"]}')
    d.cmd('cp /bin/sh')
    shell = d.dm.cur
    for line in ('man git-switch', 'exec man git-switch'):
        d.dm.go_view(shell.inp)
        d.type(line + '\n')
        assert d.wait(lambda: d.dm.cur.title() == 'Help: man git-switch')
        assert d.lines == ['GIT(1)', '  to switch'] and 'switch' not in shell.transcript.lines
        d.cmd('wc')


def test_man_in_a_pipe_or_to_a_file_is_plain_output():
    pager = shlex.split(PAD_ENV['MANPAGER'])
    done = subprocess.run(pager, input=b'x\bx\n', capture_output=True, check=True)
    assert done.stdout == b'x\bx\n'  # nor is it touched where there is no window


def test_cp_runs_a_program_in_its_own_window(d):
    d.cmd('cp /bin/cat -N Echo -')
    win = d.dm.cur
    assert win.title().startswith('Echo')
    d.type('hello\n')
    assert d.wait(lambda: win.transcript.lines[-2:] == ['hello', 'hello']), win.transcript.lines
    d.ctrl('z')
    assert d.wait(lambda: win.session is None)
    d.key(F[1], SHIFT)  # SHELL makes a new window beside it
    assert d.dm.cur is not win
    n = len(d.dm.windows)
    d.cmd('cp /no/such')
    assert 'not found' in d.dm.dm_output and len(d.dm.windows) == n
    d.cmd('cp /etc/passwd')
    assert 'not a program' in d.dm.dm_output and len(d.dm.windows) == n


def test_a_shells_dm_command_waits_for_the_outline(d):
    assert d.prompt()
    win = d.dm.cur
    d.type('/bin/sleep 0.1; xdmc msg done\n')
    d.key(F[4])
    d.key(pygame.K_LEFT)
    d.wait(lambda: d.dm.waiting_commands, 3)
    assert d.dm.band and d.dm.dm_output != 'done'
    d.key(pygame.K_RETURN)
    d.dm.pump()
    assert d.dm.dm_output == 'done' and win.slot == 1


# ------------------------------------------------------------------ changing the screen
def test_scale_and_font_keep_the_arrangement(uc, tmp_path):
    a, b = files(uc, tmp_path, 2)
    dm = uc.dm
    uc.key(F[4], SHIFT)
    uc.key(pygame.K_END)
    uc.key(pygame.K_RETURN)
    uc.ctrl('i')
    for line in ('scale 1', 'fl 7x13', 'fl 6x10', 'scale 2'):
        uc.cmd(line)
        assert all(dm.win.contains(w.rect) for w in dm.windows) and dm.win.contains(dm.box(b)), line
        assert dm.windows[0].rect == dm.stock_rects()[0]
    assert a.rect == dm.stock_rects()[1]
    uc.cmd('icon f1.txt')
    assert abs(b.rect.right - dm.win.right) <= 2


def test_pictures_of_other_windows_are_not_stale(d):
    assert d.prompt()
    first = d.dm.cur
    d.key(F[1], SHIFT)
    assert d.prompt()

    def look():
        d.dm.draw()
        return pygame.image.tobytes(d.dm.screen.subsurface(first.rect), 'RGB')

    before = look()
    assert look() == before and first.picture
    first.feed('new line\n$ ')
    assert look() != before


def test_a_shells_window_closes_with_it(d):
    assert d.prompt()
    first = d.dm.cur
    d.cmd('wc -s')  # keep this one
    assert 'stays' in d.dm.dm_output
    d.key(F[1], SHIFT)
    assert d.prompt()
    second = d.dm.cur
    second.session.eof()  # ends while a DM command is being typed
    d.key(F[1])
    d.type('msg hel')
    assert d.wait(lambda: d.dm.windows == [first])
    assert d.dm.focus == 'dm' and d.dm.dm_input == 'msg hel'
    d.type('lo\n')
    assert d.dm.dm_output == 'hello' and d.dm.cur is first
    d.ctrl('z')
    assert d.wait(lambda: first.session is None)
    assert d.dm.windows == [first] and 'Shell ended' in d.dm.dm_output
    d.key(F[1], SHIFT)  # a new shell in the window that stayed
    assert d.dm.windows == [first] and d.prompt()
    d.cmd('wc -a')
    d.ctrl('z')
    assert d.wait(lambda: not d.dm.windows) and 'No windows' in d.dm.dm_output
    d.key(F[1], SHIFT)
    assert d.prompt()


def test_holding_ctrl_z_ends_one_shell(d):
    assert d.prompt()
    first = d.dm.cur
    d.key(F[1], SHIFT)
    assert d.prompt()
    d.ctrl('z')
    assert d.wait(lambda: d.dm.windows == [first])
    d.ctrl('z')  # no key-up between: the keyboard repeats it
    assert not d.wait(lambda: not d.dm.windows, 0.4)
    d.dm.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_z, mod=CTRL))
    d.ctrl('z')
    assert d.wait(lambda: not d.dm.windows)


def test_a_shell_that_breaks_keeps_its_window(d):
    assert d.prompt()
    win = d.dm.cur
    os.kill(win.session.proc.pid, 9)
    assert d.wait(lambda: win.session is None)
    assert d.dm.windows == [win]


def test_wc_a_is_for_shells(d, tmp_path):
    files(d, tmp_path, 1)
    d.cmd('wc -a')
    assert 'shell windows' in d.dm.dm_output and len(d.dm.windows) == 2


def test_the_shell_key_can_keep_every_shell(d):
    assert d.prompt()  # as HELP DM_WINDOWS suggests
    d.cmd('kd SHELL cp /com/sh; wc -s ke')
    d.key(F[1], SHIFT)
    win = d.dm.cur
    assert d.prompt() and len(d.dm.windows) == 2
    d.ctrl('z')
    assert d.wait(lambda: win.session is None) and len(d.dm.windows) == 2


def test_scale_always_says_what_happened(uc):
    dm = uc.dm

    def scale(what, size, says):
        uc.cmd(f'scale {what}'.strip())
        assert (dm.scale, dm.dm_output) == (size, says)
        room = (dm.strip_cells()[2].w - 6) // dm.font.w
        assert len(says) <= room, 'cut off on the DM line'

    scale('', 2, 'Size 2 of 3 (SCALE + bigger, - smaller).')
    scale('2', 2, 'Size 2 of 3 (SCALE + bigger, - smaller).')
    scale('+', 3, 'Text size 3 of 3 now.')
    scale('+', 3, 'Size 3 is the largest here.')
    scale('4', 3, 'Size 3 is the largest here.')
    scale('', 3, 'Size 3 of 3 (SCALE - is smaller).')
    scale('-', 2, 'Text size 2 of 3 now.')
    scale('1', 1, 'Text size 1 of 3 now.')
    scale('-', 1, 'Size 1 is the smallest.')
    scale('auto', 2, 'Text size 2 of 3 now.')


def test_scale_and_font_from_the_shell(uc):
    assert uc.prompt()
    for line, seen in (
        ('scale 3', lambda dm: dm.scale == 3),
        ('scale -', lambda dm: dm.scale == 2),
        ('scale +', lambda dm: dm.scale == 3),
        ('SCALE auto', lambda dm: dm.scale == 2),
        ('fl 7x13', lambda dm: dm.font_name == '7x13'),
    ):
        uc.type(f'xdmc {line}\n')
        assert uc.wait(lambda: seen(uc.dm)), (line, uc.dm.dm_output)
        assert uc.prompt()


def test_scale_on_a_screen_too_small_for_it(tmp_path, monkeypatch):
    from idaios.dm import settings

    drv = make(tmp_path, monkeypatch, size=(600, 480), screen_name='HDMI-A-1')
    try:
        drv.cmd('scale 3')
        assert drv.dm.scale == 1 and drv.dm.dm_output == 'Only size 1 fits this screen.'
        assert settings.load('HDMI-A-1') == {'scale': '1'}
    finally:
        drv.dm.end_session()
        pygame.quit()


def test_a_small_monitor_mode_can_still_be_doubled(tmp_path, monkeypatch):
    drv = make(tmp_path, monkeypatch, size=(720, 576), screen_name='HDMI-A-1')
    dm = drv.dm
    try:
        assert dm.scale == 1 and (dm.cols, dm.rows) == (118, 50)
        for line, size in (
            ('scale 3', 2),
            ('scale', 2),
            ('scale 2', 2),
            ('scale -', 1),
            ('scale +', 2),
        ):
            drv.cmd(line)
            assert dm.scale == size
            assert len(dm.dm_output) <= (dm.strip_cells()[2].w - 6) // dm.font.w, dm.dm_output
    finally:
        dm.end_session()
        pygame.quit()


def test_bells_ring_for_a_window_out_of_sight(d):
    assert d.prompt()
    dm, first = d.dm, d.dm.cur
    alarm = dm.strip_cells()[1].inflate(-4, -4)
    look = lambda: (dm.draw(), pygame.image.tobytes(dm.screen.subsurface(alarm), 'RGB'))[1]
    quiet = look()
    d.type('args here\n')
    assert d.wait(lambda: 'here' in first.transcript.lines) and not first.alarm and look() == quiet
    d.type('/bin/sleep 0.4; args done\n')
    d.wait(lambda: not first.waiting)
    d.cmd('cp')  # beside it: all of the first can be seen
    second = dm.cur
    assert d.wait(lambda: 'done' in first.transcript.lines) and not first.alarm
    d.cmd('tlw')
    d.type('/bin/sleep 0.4; args again\n')
    d.wait(lambda: not first.waiting)
    d.cmd('icon')
    assert dm.cur is second and d.wait(lambda: 'again' in first.transcript.lines)
    d.dm.pump()
    assert first.alarm and look() != quiet
    d.cmd('icon pad0000')
    d.dm.pump()
    assert not first.alarm and look() == quiet


def test_answering_the_bells(d):
    assert d.prompt()
    dm, first = d.dm, d.dm.cur
    d.cmd('aa')
    assert dm.dm_output == 'There is no alarm.'
    d.cmd('cp')
    second = dm.cur
    d.cmd('cp')
    third = dm.cur
    dm.make_icon(first)
    dm.make_icon(second)
    dm.ring(second)
    dm.ring(first)
    dm.ring(second)  # it rang already
    d.cmd('aa')
    assert dm.dm_output == 'The alarm was for pad0001.  1 more window has something new.'
    assert not second.alarm and first.alarm and dm.cur is third
    d.cmd('ap')
    assert dm.cur is first and first.on_screen and not first.alarm and dm.stack[-1] is first
    assert dm.dm_output == 'The alarm was for pad0000.'


# ------------------------------------------------------------------ as on a 425t running SR10.4
def test_the_first_shell_is_at_the_lower_left(d, tmp_path):
    shell = d.dm.cur
    assert shell.rect == pygame.Rect(0, 500, 800, 455)
    a, b = files(d, tmp_path, 2)
    assert not any(w.rect.colliderect(v.rect) for w, v in ((shell, a), (shell, b), (a, b)))


def test_the_command_box_is_no_wider_on_a_wide_screen(d, uc):
    assert (d.dm.cmd_rect.right, d.dm.alarm_rect.right) == (561, 612)
    assert uc.dm.cmd_rect.w == uc.dm.screen.get_width() * 54 // 100


def test_the_cursor_flashes(d, monkeypatch):
    from idaios.dm import screen

    assert d.prompt()
    dm = d.dm
    now = [1000.0]
    monkeypatch.setattr(screen.time, 'monotonic', lambda: now[0])
    blue = dm.pal.cursor

    def cells(line_dm=False):
        dm.pump()
        if dm.dirty:
            dm.draw()
        v = dm.dm_view if line_dm else dm.cur.active
        return dm.screen.get_at(dm.cursor_pixel(v))[:3] == blue

    d.key(pygame.K_LEFT)
    seen = []
    for _ in range(12):
        seen.append(cells())
        now[0] += 0.25
    assert seen == [True, True, True, True, False, False] * 2
    now[0] += 1.1
    assert not cells()
    d.type('x')  # a key brings it back at once
    assert cells()
    assert 0.99 < dm.until_flash() <= 1.0
    d.key(F[1])
    assert cells(True)
    now[0] += 1.2
    assert not cells(True)


@pytest.mark.parametrize('own', [True, False])  # False: Windows shows its pointer itself
def test_on_the_desktop_the_cursor_is_a_steady_arrow(d, monkeypatch, own):
    from idaios.dm import screen

    assert d.prompt()
    dm = d.dm
    now = [1000.0]
    monkeypatch.setattr(screen.time, 'monotonic', lambda: now[0])
    dm.own_pointer = own
    x, y = dm.pointer = [820, 100]
    assert dm.window_at(x, y) is None
    Mouse(d).click((x, y))
    assert dm.focus == 'desk'

    def around():
        dm.pump()
        dm.draw()
        return pygame.image.tobytes(dm.screen.subsurface((x - 20, y - 5, 60, 40)), 'RGB')

    first = around()
    assert any(first) == own  # nothing but the arrow, where it is ours to draw
    for _ in range(6):
        now[0] += 0.25
        dm.pump()
        assert not dm.dirty
        assert around() == first
    d.type('z')  # nowhere to type it; the arrow stays
    assert around() == first
    d.key(pygame.K_ESCAPE)  # back in the window, where the block flashes again
    v = dm.cur.active
    dm.draw()
    assert dm.screen.get_at(dm.cursor_pixel(v))[:3] == dm.pal.cursor


def test_what_the_first_window_says(d):
    dm = d.dm
    dm.greet()
    at = next(i for i, s in enumerate(dm.transcript.lines) if '# free' in s)
    free, total, percent, node, entry = dm.transcript.lines[at + 1].split()
    assert 0 <= int(free) <= int(total) and int(percent) <= 100 and (node, entry) == ('4e0', '/')
    assert (
        dm.transcript.lines[at].index('node id') + 7 == dm.transcript.lines[at + 1].index('4e0') + 3
    )


def test_ds_suspends_what_runs_in_the_window_and_dc_continues_it(d, tmp_path):
    said = tmp_path / 'pid'

    def state():
        return (
            Path(f'/proc/{said.read_text().strip()}/stat').read_text().rpartition(')')[2].split()[0]
        )

    assert d.prompt()
    d.type(f"/bin/sh -c 'echo $$ >{said}; exec sleep 60'\n")
    assert d.wait(lambda: said.exists() and said.read_text().strip())
    d.cmd('ds')
    assert d.wait(lambda: state() == 'T') and 'DC continues it' in d.dm.dm_output
    d.cmd('dc')
    assert d.wait(lambda: state() == 'S') and d.dm.dm_output == ''
