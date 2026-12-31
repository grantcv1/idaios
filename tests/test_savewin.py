"""WSAVE: the windows you have now, open again after the next log-in."""

import os

import pygame
import pytest
from driver import F, make

from idaios.dm.formatted import FormattedWindow
from idaios.dm.pictures import ClockWindow
from idaios.dm.savewin import quoted
from idaios.dm.script import next_command, strip_comments
from idaios.dm.window import ShellWindow


@pytest.fixture
def login(tmp_path, monkeypatch):
    """Logs in, as often as it is called; the last session has ended by then."""
    drivers = []

    def go(**kw):
        if drivers:
            drivers[-1].dm.end_session()
        d = make(tmp_path, monkeypatch, **kw)
        drivers.append(d)
        return d

    yield go
    drivers[-1].dm.end_session()
    pygame.quit()


def write(path, text):
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    return path


def saved(tmp_path):
    return (tmp_path / 'user_data' / 'windows_dm').read_text()


def rects(d):
    return [tuple(w.rect) for w in d.dm.stack]


def test_windows_come_back_with_their_places_files_and_folders(login, tmp_path):
    todo = write(tmp_path / 'todo.txt', 'line\n' * 90)
    work = tmp_path / 'my work'
    work.mkdir()
    d = login()
    assert d.prompt()
    d.cmd(f'(620,10)dr;(1200,480) ce {todo}')
    d.cmd('[70,3]')
    d.cmd('(300,300)dr;(1000,700) cv ' + str(write(tmp_path / 'notes', 'x\n')))
    d.cmd('(30,40)dr;(700,400) cp')
    assert d.prompt()
    d.type(f"wd '{work}'\n")
    assert d.wait(lambda: d.dm.session.cwd() == str(work))
    before = rects(d)
    d.cmd('wsave')
    assert d.dm.dm_output == '4 windows kept.'

    d = login()
    assert rects(d) == before
    assert [w.name().rsplit('/')[-1] for w in d.dm.stack] == [
        'pad0000',
        'todo.txt',
        'notes',
        'pad0001',
    ]
    shell, file, notes, second = d.dm.stack
    assert file.active.line == 69 and not file.pad.readonly and notes.pad.readonly
    assert d.dm.cur is second and d.prompt()
    assert second.session.cwd() == str(work) and shell.session.cwd() == str(tmp_path)


def test_the_first_shell_starts_in_its_folder_and_there_is_no_other(login, tmp_path):
    (tmp_path / 'src').mkdir()
    d = login()
    assert d.prompt()
    d.type('wd src\n')
    assert d.wait(lambda: d.dm.session.cwd() == str(tmp_path / 'src'))
    d.cmd('(100,100)dr;(900,600) wdf 1')
    d.cmd('wsave')
    d = login()
    assert len(d.dm.windows) == 1 and d.prompt()
    assert d.dm.session.cwd() == str(tmp_path / 'src')


def test_startup_dm_sets_keys_but_its_windows_are_not_opened_twice(login, tmp_path):
    f = write(tmp_path / 'f.txt', 'text\n')
    write(
        tmp_path / 'user_data' / 'startup_dm',
        f"(8,8)dr;(800,400) wdf 1\ncp -N Second; es 'ld'; en\nce {f}\nclock\nkd ^F5 pt ke\n",
    )
    d = login()
    names = sorted(w.name() for w in d.dm.windows)
    assert len(names) == 4
    d.dm.show(d.dm.windows[0])
    d.cmd('(50,60)dr;(700,500) wdf 2')
    for _ in range(3):  # every log-in and WSAVE leaves them as they were
        d.cmd('wsave')
        before = rects(d)
        d = login()
        assert sorted(w.name() for w in d.dm.windows) == names and rects(d) == before
        assert all(w.session for w in d.dm.windows if isinstance(w, ShellWindow))
    assert d.dm.own_slots[1] == pygame.Rect(8, 8, 792, 392)
    d.cmd('wc clock')
    d.cmd('wsave')
    d = login()
    assert not any(isinstance(w, ClockWindow) for w in d.dm.windows)  # closed stays closed
    assert (tmp_path / 'user_data' / 'startup_dm').read_text().startswith('(8,8)dr')


def test_a_line_that_fails_does_not_stop_the_others(login, tmp_path):
    a, b = write(tmp_path / 'a', 'a\n'), write(tmp_path / 'b', 'b\n')
    folder = tmp_path / 'gone'
    folder.mkdir()
    d = login()
    d.cmd(f'ce {a}')
    d.cmd(f'ce {b}')
    d.cmd(f"cp -wd '{folder}'")
    assert d.prompt()
    d.cmd('wsave')
    a.unlink()
    d.dm.end_session()
    folder.rmdir()
    d = login()
    assert [w.name().rsplit('/')[-1] for w in d.dm.stack] == ['pad0000', 'b', 'pad0001']
    assert 'name not found' in d.dm.dm_output and '1 more' in d.dm.dm_output
    assert not a.exists()


def test_a_mistake_in_the_file_is_said_and_the_shell_is_there(login, tmp_path):
    write(tmp_path / 'user_data' / 'windows_dm', "wsave -for 5 0\ncp -wd 'oops\nnonsense\n(1,1)\n")
    d = login()
    assert len(d.dm.windows) == 1 and d.prompt()
    assert 'quote' in d.dm.dm_output and '1 more' in d.dm.dm_output


def test_icons_hidden_windows_the_clock_and_markdown(login, tmp_path):
    md = write(tmp_path / 'r.md', '# Title\n\ntext\n')
    f = write(tmp_path / 'f', 'f\n')
    d = login()
    d.cmd('clock -s')
    d.cmd(f'ce {md}')
    d.cmd('ro -on')
    d.cmd(f'(9,9)dr;(600,400) cv {md}')
    d.cmd(f'ce {f}')
    d.cmd('cc')
    d.cmd('icon')
    d.cmd('cp')
    d.cmd('wi')
    d.cmd('wsave')

    def state(d):
        return sorted(
            (type(w).__name__, w.icon, w.hidden, w.icon_xy, tuple(w.rect)) for w in d.dm.windows
        )

    before = state(d)
    assert d.dm.dm_output == '7 windows kept.'
    d = login()
    assert state(d) == before
    assert next(w for w in d.dm.windows if isinstance(w, ClockWindow)).seconds
    md_windows = [w for w in d.dm.windows if getattr(w, 'pad', None) and w.pad.path == str(md)]
    assert {isinstance(w, FormattedWindow) for w in md_windows} == {True, False}
    assert all(w.pad.readonly for w in md_windows)


def test_programs_are_written_with_a_hash_and_help_is_left_out(login, tmp_path):
    d = login()
    d.cmd("cp /bin/cat -N 'a; b' -u")
    d.cmd('help wsave')
    d.cmd('wsave')
    assert d.dm.dm_output == '1 window kept, 2 not (HELP WSAVE).'
    (line,) = [s for s in saved(tmp_path).split('\n') if s.startswith('# (')]
    assert line.endswith("cp -n 'a; b' /bin/cat -u")
    d = login()
    assert len(d.dm.windows) == 1
    path = tmp_path / 'user_data' / 'windows_dm'
    path.write_text(path.read_text().replace(line, line[2:]))
    d = login()
    assert [w.name() for w in d.dm.stack] == ['pad0000', 'a; b']


def test_places_are_adapted_to_another_screen(login, tmp_path):
    f = write(tmp_path / 'f', 'f\n')
    d = login()
    a = d.dm.win.copy()
    d.cmd(f'({a.w // 2},0)dr;({a.w},{a.h}) ce {f}')
    d.cmd('wsave')
    d = login(size=(1920, 1200))
    file, b = d.dm.cur, d.dm.win
    assert abs(file.rect.left - b.w // 2) <= 2 and file.rect.right >= b.w - 2
    assert file.rect.bottom >= b.h - 2


def test_a_new_window_does_not_cover_one_that_came_back(login, tmp_path):
    d = login()
    d.cmd('cp')
    d.cmd('wsave')
    d = login()
    d.cmd('cp')
    assert len({tuple(w.rect) for w in d.dm.windows}) == 3


def test_the_cursor_goes_back_to_its_window(login, tmp_path):
    f = write(tmp_path / 'f', 'some text\n' * 9)
    d = login()
    d.cmd(f'(620,10)dr;(1200,480) ce {f}')
    d.cmd('[4,6]')
    file = d.dm.cur
    d.cmd('(900,300)dr;(1250,700) cp')
    d.dm.show(file)
    d.cmd('wsave')
    d = login()
    assert d.dm.cur.pad.path == str(f) and d.at == (3, 5)
    assert d.dm.stack[-1] is not d.dm.cur and d.dm.focus == 'pad'


def test_the_cursor_is_right_behind_the_prompt(login, tmp_path):
    d = login()
    assert d.prompt()
    d.cmd('wsave')
    d = login()
    assert d.dm.cur.active is d.dm.cur.inp and d.at == (0, 0)
    d.type('args hello\n')
    assert d.wait(lambda: 'hello' in d.dm.transcript.lines)


def test_the_file_before_is_kept_and_an_unsaved_pad_is_not(login, tmp_path):
    d = login()
    d.cmd('wsave')
    path = tmp_path / 'user_data' / 'windows_dm'
    path.write_text('# mine\n' + path.read_text())
    d.cmd(f'ce {tmp_path}/new')
    d.cmd('wsave')
    assert '1 not' in d.dm.dm_output and 'new' not in saved(tmp_path).split('wsave -for')[1]
    assert (tmp_path / 'user_data' / 'windows_dm.bak').read_text().startswith('# mine')
    d.cmd('wsave now')
    assert d.dm.dm_output.startswith('?(dm)')


def test_a_shell_that_runs_something_comes_back_without_it(login, tmp_path):
    d = login()
    assert d.prompt()
    program = write(tmp_path / 'go', '#!/bin/sh\ncd /\nexec sleep 60\n')
    program.chmod(0o755)
    d.type(f'{program}\n')
    assert d.wait(d.dm.session.busy)
    d.cmd('wsave')
    d = login()
    assert d.prompt() and d.dm.session.cwd() == str(tmp_path) and not d.dm.session.busy()


def test_a_question_in_startup_dm_can_still_be_answered(login, tmp_path):
    f = write(tmp_path / 'f', 'f\n')
    write(tmp_path / 'user_data' / 'startup_dm', "cv &'File: '\n")
    d = login()
    d.type('\n')
    d.cmd('wsave')
    d = login()
    assert d.dm.focus == 'dm' and d.dm.dm_prompt == 'File: '
    d.type(f'{f}\n')
    assert d.dm.cur.pad.path == str(f)


def test_cp_wd_opens_a_shell_in_a_directory(login, tmp_path):
    (tmp_path / 'here').mkdir()
    d = login()
    d.cmd(f'cp -wd {tmp_path}/here')
    assert d.prompt() and d.dm.session.cwd() == f'{tmp_path}/here'
    d.cmd(f'cp -wd {tmp_path}/nowhere')
    assert 'directory not found' in d.dm.dm_output and len(d.dm.windows) == 2
    d.key(F[1])


@pytest.mark.parametrize('name', ['/a/b', "/it's @ home; #1 & more", '/tmp/x y', '/a%b[1]', "/'"])
def test_any_name_is_read_back_as_it_was(name):
    line = strip_comments(f'ce {quoted(name)}; ro -on')
    cmd, i = next_command(line, 0, prompts=True)
    assert cmd.args == [name] and next_command(line, i)[0].options == ['-ON']
    assert os.sep in name
