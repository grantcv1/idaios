"""Copy and paste with other programs: which copy PASTE takes, what is safe to
paste at a prompt, and the two ways to the other programs."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pygame
import pytest
from driver import CTRL, SHIFT, F

from idaios import borrow
from idaios.borrow import runner
from idaios.dm import clipboard


class Desktop(clipboard.Shared):
    """The windows' clipboard, without the windows."""

    def __init__(self):
        self.there, self.ours, self.known, self.news = '', '', '', False
        self._set = lambda data: setattr(self, 'there', data.decode())
        self.picture = None

    def put_picture(self, png, trouble):
        self.there, self.shown = '', png  # a picture has no text

    def _read(self):
        if len(self.there) > clipboard.LIMIT:
            raise clipboard.TooLong
        return clipboard.clean(self.there)


class Files(clipboard.Borrowed):
    """The borrowed screen's, with a program that copies."""

    @property
    def there(self):
        return borrow.clip_for_program().read_text()

    @property
    def shown(self):
        return borrow.clip_for_program().read_bytes()


@pytest.fixture(params=['window', 'console'])
def x(request, d, tmp_path, monkeypatch):
    """A Display Manager, and copy(): another program copies something."""
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(tmp_path))
    if request.param == 'window':
        d.board = d.dm.clipboard = Desktop()

        def copy(text):
            d.board.there = text
            d.dm.handle(pygame.event.Event(pygame.CLIPBOARDUPDATE))

    else:
        d.board = d.dm.clipboard = Files()

        def copy(text):
            borrow.write_private(borrow.clip_from_program(), text.encode())

    d.copy = copy
    assert d.prompt()
    return d


def edit(d, tmp_path, text=''):
    (tmp_path / 'f').write_text(text)
    d.cmd(f'ce {tmp_path}/f')


COPY, PASTE, LINE_DEL = F[2], F[3], F[6]


def test_paste_what_another_program_copied(x, tmp_path):
    edit(x, tmp_path)
    x.copy('één\r\ntwo')
    x.key(PASTE)
    assert x.lines == ['één', 'two']
    x.key(PASTE)
    assert x.lines == ['één', 'twoéén', 'two']


def test_another_program_can_paste_what_was_copied_here(x, tmp_path):
    edit(x, tmp_path, 'hello\nthere\n')
    x.key(COPY)
    assert x.board.there == 'hello\n'
    x.key(COPY, SHIFT)  # CUT
    assert x.board.there == 'hello\n' and x.lines[0] == 'there'


def test_the_last_copy_wins_wherever_it_was_made(x, tmp_path):
    edit(x, tmp_path, 'mine\n')
    x.copy('theirs')
    x.key(COPY)
    x.key(pygame.K_END)
    x.key(PASTE)
    assert x.lines[0] == 'minemine'
    x.copy('theirs')
    x.key(PASTE)
    assert x.lines[0] == 'mineminetheirs'


def test_deleting_keeps_the_other_programs_clipboard(x, tmp_path):
    edit(x, tmp_path, 'keep\ngo away\n')
    x.key(COPY)
    x.key(pygame.K_DOWN)
    x.key(LINE_DEL)
    x.type('word ')
    x.key(pygame.K_HOME)
    x.ctrl('w')
    assert x.board.there == 'keep\n'
    x.key(PASTE)  # here it is what was deleted last, as on the Apollo
    assert x.lines[1].startswith('word')


def test_a_line_deleted_after_a_copy_elsewhere_is_newer(x, tmp_path):
    edit(x, tmp_path, 'move me\n')
    x.copy('theirs')
    x.key(LINE_DEL)
    x.key(PASTE)
    assert x.lines[0] == 'move me'
    x.key(LINE_DEL)
    x.copy('theirs')  # the same text, but copied again
    x.key(PASTE)
    assert x.lines[0] == 'theirs'


def test_named_buffers_stay_here(x, tmp_path):
    edit(x, tmp_path, 'mine\n')
    x.copy('theirs')
    x.cmd('xc a')
    x.cmd('tr; xp a')
    assert x.lines[0] == 'minemine'
    x.key(PASTE)
    assert x.lines[0] == 'mineminetheirs'


def test_nothing_runs_before_it_was_seen(x, tmp_path):
    win = x.dm.cur
    x.copy('date > one\n')  # a whole line, as a page may have you copy
    x.key(PASTE)
    assert win.in_pad.lines == ['date > one'] and not win.hold
    x.key(LINE_DEL)
    x.copy(f'cd {tmp_path}\ndate > two\n')
    x.key(PASTE)
    assert win.hold and 'HOLD' in x.dm.dm_output
    time.sleep(0.2)
    x.dm.pump()
    assert not (tmp_path / 'two').exists() and win.in_pad.count == 3
    x.key(F[12])  # HOLD
    assert x.wait((tmp_path / 'two').exists)


def test_lines_copied_here_run_as_they_always_did(x, tmp_path):
    x.copy('theirs')
    edit(x, tmp_path, f'cd {tmp_path}\ndate > two\n\n')
    x.cmd('1 dr; $')
    x.key(COPY)
    x.cmd('wc -q')
    x.key(PASTE)
    assert not x.dm.cur.hold
    assert x.wait((tmp_path / 'two').exists)


def test_on_the_dm_line_it_is_one_line(x):
    x.copy('= \r\n')
    x.key(F[1])
    x.key(PASTE)
    assert x.dm.dm_input.strip() == '='


def test_a_password_stays_out_of_it(x):
    x.copy('theirs')
    x.dm.cur.secret = True
    x.type('hush')
    x.key(LINE_DEL)
    x.key(pygame.K_c, CTRL)
    assert 'hush' not in str(x.dm.buffers)
    x.key(PASTE)
    assert x.dm.cur.in_pad.lines == ['theirs']


def test_too_much_to_paste(x, tmp_path, monkeypatch):
    monkeypatch.setattr(clipboard, 'LIMIT', 1 << 20)
    edit(x, tmp_path)
    x.copy('x' * ((1 << 20) + 1))
    x.key(PASTE)
    assert x.lines == [''] and 'over 1 MB' in x.dm.dm_output
    x.key(LINE_DEL)  # which looks there too


def test_empty(x, tmp_path):
    edit(x, tmp_path)
    x.key(PASTE)
    assert 'empty' in x.dm.dm_output


def picture(d):
    d.dm.dm_output = ''
    d.cmd('cpo cpscr ~/shot -r')
    assert d.wait(lambda: d.dm.dm_output and not d.dm.jobs)
    return (Path.home() / 'shot.png').read_bytes()


def test_other_programs_can_paste_the_picture_of_the_screen(x, tmp_path):
    made = picture(x)
    assert made.startswith(runner.PNG) and x.board.shown == made
    edit(x, tmp_path, 'mine\n')
    x.key(COPY)
    assert x.board.there.strip() == 'mine'


def test_paste_in_a_pad_gives_the_last_text_after_a_picture(x, tmp_path):
    edit(x, tmp_path)
    x.copy('theirs')
    picture(x)
    x.key(PASTE)
    assert x.lines == ['theirs']


def test_a_picture_that_is_refused_is_not_offered(x, tmp_path):
    (tmp_path / 'shot.png').write_text('mine')
    x.board.put('text')
    x.dm.dm_output = ''
    x.cmd('cpo cpscr ~/shot')
    assert x.wait(lambda: 'already exists' in x.dm.dm_output)
    assert x.board.there == 'text'


def test_logging_off_leaves_nothing_behind(x, tmp_path):
    x.copy('theirs')
    x.dm.end_session()
    assert not list(borrow.runtime().glob('clip*'))


def test_clean():
    nbsp, zero_width, line_sep = '\xa0', '\u200b', '\u2028'
    assert clipboard.clean(f'ls{nbsp}-l{zero_width}{line_sep}a\tb\x1b[1m\r\nc\rd\x00') == (
        'ls -l\na\tb[1m\nc\nd'
    )


def test_no_display_no_clipboard():
    pygame.display.quit()
    assert type(clipboard.find()) is clipboard.Nothing


# ------------------------------------------------------------------ the real things
def wait_for(cond, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def rt(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(tmp_path))
    monkeypatch.setenv('HOME', str(tmp_path))
    return borrow.runtime()


def keep(text):
    subprocess.run(
        ['sh', '-c', runner.KEEP, 'sh', borrow.clip_from_program(), borrow.clip_for_program()],
        input=text.encode(),
        check=True,
    )


def test_what_the_runner_keeps(rt):
    keep('one')
    assert borrow.clip_from_program().read_text() == 'one'
    assert borrow.clip_from_program().stat().st_mode & 0o777 == 0o600
    borrow.write_private(borrow.clip_for_program(), b'two')
    keep('two')  # the DM's own, coming by
    keep('')
    assert borrow.clip_from_program().read_text() == 'one'
    assert len(list(rt.iterdir())) == 2


@pytest.mark.skipif(
    not (shutil.which('sway') and shutil.which('wl-copy')), reason='needs sway and wl-clipboard'
)
def test_with_a_real_borrowed_screen(rt, monkeypatch):
    for name, value in {
        'WLR_BACKENDS': 'headless',
        'WLR_RENDERER': 'pixman',
        'WLR_LIBINPUT_NO_DEVICES': '1',
    }.items():
        monkeypatch.setenv(name, value)
    borrow.write_json(borrow.request(), {'argv': ['sleep', '60'], 'cwd': '/', 'env': {}})
    dm = clipboard.Borrowed()
    dm.put('from a pad é')
    r = runner.Runner()

    def there(kind='text/plain;charset=utf-8'):
        r.follow_clipboard()
        argv = ['wl-paste', '-n', '-t', kind]
        return subprocess.run(argv, env=r.env, capture_output=True, check=False).stdout

    try:
        r.start()
        assert wait_for(lambda: there() == 'from a pad é'.encode())
        time.sleep(0.3)
        assert dm.newer() is None  # our own is no news
        subprocess.run(['wl-copy', 'from the program\n'], env=r.env, check=True)
        assert wait_for(borrow.clip_from_program().exists)
        assert dm.newer() == 'from the program\n'
        png = runner.PNG + bytes(range(256)) * 400
        dm.put_picture(png, pytest.fail)
        assert wait_for(lambda: there('image/png') == png)
        time.sleep(0.3)
        assert dm.newer() is None
        dm.put('again')
        assert wait_for(lambda: there() == b'again')
    finally:
        r.finish()


@pytest.mark.skipif(
    not (shutil.which('Xvfb') and shutil.which('xclip')), reason='needs Xvfb and xclip'
)
def test_with_real_windows(monkeypatch):
    out, into = os.pipe()
    server = subprocess.Popen(
        ['Xvfb', '-displayfd', str(into)], pass_fds=[into], stderr=subprocess.DEVNULL
    )
    os.close(into)
    try:
        with os.fdopen(out) as f:
            monkeypatch.setenv('DISPLAY', ':' + f.readline().strip())
        monkeypatch.setenv('SDL_VIDEODRIVER', 'x11')
        pygame.display.quit()
        pygame.display.init()
        pygame.display.set_mode((200, 200))
        board = clipboard.find()
        assert type(board) is clipboard.Shared
        for _ in range(2):  # the same text twice is two copies
            subprocess.run(['xclip', '-sel', 'c'], input='théirs\r\n'.encode(), check=True)
            assert wait_for(lambda: pygame.CLIPBOARDUPDATE in {e.type for e in pygame.event.get()})
            board.changed()
            assert board.newer() == 'théirs\n'
            assert board.newer() is None
        board.put('öurs')
        assert board.newer() is None
        p = subprocess.Popen(['xclip', '-sel', 'c', '-o'], stdout=subprocess.PIPE)
        assert wait_for(lambda: pygame.event.pump() or p.poll() is not None)
        assert p.stdout.read().decode() == 'öurs'
        png = runner.PNG + bytes(range(256)) * 400
        board.put_picture(png, pytest.fail)
        # not before: our own window answers only when pumped
        assert wait_for(lambda: pygame.event.pump() or board._read() != 'öurs')
        ask = ['xclip', '-sel', 'c', '-o', '-t', 'image/png']
        assert subprocess.run(ask, capture_output=True, timeout=5, check=True).stdout == png
        assert board.newer() is None
    finally:
        pygame.display.quit()
        server.terminate()
        server.wait()
