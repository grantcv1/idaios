"""IdaiOS on a Windows PC: Windows programs by name, with a stand-in for Windows."""

import base64
import json
import os
import queue
import threading
import time

import pytest

from idaios import wsl
from idaios.dm import clipboard

APPS = {
    'Slack': 'com.slack!Slack',
    'Google Chrome': 'Chrome',
    'GitKraken Desktop': 'com.gitkraken',
    'Visual Studio Code': 'Microsoft.VisualStudioCode',
    'Uninstall Slack': 'x',
    'Word': 'Word.15',
}


@pytest.fixture
def windows(tmp_path, monkeypatch):
    """A Windows that writes down what it is asked, and gives APPS as its Start menu."""
    release = tmp_path / 'osrelease'
    release.write_text('6.6.87.2-microsoft-standard-WSL2\n')
    (tmp_path / 'apps.json').write_text(
        json.dumps([{'Name': n, 'AppID': i} for n, i in APPS.items()])
    )
    for name, does in (
        ('powershell.exe', f'cat "{tmp_path}/apps.json"'),
        ('explorer.exe', 'exit 1'),
        ('wslpath', r"""printf '%s\n' '\\wsl.localhost\Ubuntu'"$2" """),
    ):
        f = tmp_path / 'bin' / name
        f.parent.mkdir(exist_ok=True)
        # Two of them run at once.  The lock keeps one's line out of the middle of the other's.
        f.write_text(
            '#!/bin/sh\n'
            f"""flock "{tmp_path}/lock" printf '%s\\n' "{name} $*" >> "{tmp_path}/asked"\n"""
            f'{does}\n'
        )
        f.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}/bin:{os.environ["PATH"]}')
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr(wsl, 'OSRELEASE', release)

    def asked(wait=''):
        end = time.monotonic() + 5
        while True:
            text = (tmp_path / 'asked').read_text() if (tmp_path / 'asked').exists() else ''
            if wait in text or time.monotonic() > end:
                return text
            time.sleep(0.02)

    return asked


def script(asked: str) -> str:
    """The last thing PowerShell was asked, apart from keeping a window in front."""
    said = [
        base64.b64decode(line.split()[-1]).decode('utf-16-le')
        for line in asked.splitlines()
        if line.startswith('powershell.exe')
    ]
    return [s for s in said if 'IdaiOSFront' not in s][-1]


def test_here(tmp_path, monkeypatch, windows):
    assert wsl.here()
    (tmp_path / 'osrelease').write_text('6.17.0-8-generic\n')
    assert not wsl.here()


@pytest.mark.parametrize(
    'typed, name',
    [
        ('slack', 'Slack'),
        ('SLACK', 'Slack'),
        ('chrome', 'Google Chrome'),
        ('code', 'Visual Studio Code'),
        ('gitkraken', 'GitKraken Desktop'),
        ('word', 'Word'),
        ('uninstall', None),
        ('google', None),
        ('--', None),
    ],
)
def test_only_whole_names(typed, name):
    assert wsl.match(typed, APPS) == name


def test_the_list_is_kept(windows):
    assert wsl.find('slack') == ('Slack', APPS['Slack'])
    assert wsl.find('chrome') and wsl.find('nosuch') is None
    assert windows().count('powershell') == 1
    os.utime(wsl._list_file(), (1, 1))
    assert wsl.find('nosuch') is None and windows().count('powershell') == 2


def test_wrapped_list(windows, tmp_path):
    rows = json.loads((tmp_path / 'apps.json').read_text())
    (tmp_path / 'apps.json').write_text(json.dumps({'value': rows, 'Count': len(rows)}))
    assert wsl.ask_programs() == APPS


def test_start(windows):
    wsl.start('Slack', APPS['Slack'], [], '/')
    assert r'explorer.exe shell:AppsFolder\com.slack!Slack' in windows('explorer')


def test_start_with_arguments(windows, tmp_path):
    (tmp_path / "it's.html").write_text('')
    wsl.start('Google Chrome', 'Chrome', ["it's.html", 'https://x.org/?a=1&b=2'], str(tmp_path))
    said = script(windows())
    assert "-FilePath 'chrome'" in said
    assert (
        f"""'"\\\\wsl.localhost\\Ubuntu{tmp_path}/it''s.html" "https://x.org/?a=1&b=2"'""" in said
    )
    with pytest.raises(wsl.WindowsError, match='without arguments'):
        wsl.start('Slack', 'x', ['a'], '/')


def test_a_name_at_the_prompt(windows, sh, monkeypatch):
    monkeypatch.setattr(sh.shell, 'under_dm', True)
    sh('slack')
    assert not sh.errors and 'AppsFolder' in windows('explorer')
    sh('slakc')
    assert 'name not found' in sh.errors


def test_win(windows, sh):
    assert sh('win -l slack').split('\n')[:2] == ['Slack', 'Uninstall Slack']
    sh('win kraken')
    assert not sh.errors and 'com.gitkraken' in windows('explorer')
    sh('win nosuch')
    assert 'Windows has no such program' in sh.errors


def test_win_elsewhere(sh, tmp_path, monkeypatch):
    monkeypatch.setattr(wsl, 'OSRELEASE', tmp_path / 'none')
    sh('win slack')
    assert "doesn't run inside Windows" in sh.errors


def test_aside_waits_for_the_key_to_come_up(windows, monkeypatch):
    """Or it would seem to be down when IdaiOS comes back, and repeat."""
    import pygame

    from idaios.dm.screen import DisplayManager

    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    pygame.display.init()
    pygame.freetype.init()
    dm = DisplayManager(pygame.display.set_mode((900, 700)), require_login=False)
    try:
        aside = []
        monkeypatch.setattr(pygame.display, 'iconify', lambda: aside.append(True))
        dm.execute('aside')  # from a script: no key is down
        assert aside == [True]
        lines = dm.shell_window.in_pad.count

        def key(kind):
            dm.handle(pygame.event.Event(kind, key=pygame.K_RETURN, mod=0, unicode='', scancode=0))

        dm.focus = 'dm'
        dm.on_text('aside')
        for _ in range(3):
            key(pygame.KEYDOWN)  # and the keyboard repeats it
            dm.pump()
        assert aside == [True] and dm.shell_window.in_pad.count == lines
        assert dm.focus == 'dm'  # the cursor doesn't jump before the screen goes
        key(pygame.KEYUP)
        dm.pump()
        assert aside == [True, True] and not dm.going_aside
        assert dm.focus == 'pad'  # and is in the window on the way back
    finally:
        dm.end_session()
        pygame.quit()


def test_full_screen_is_a_bare_window(windows, monkeypatch):
    """Without the title bar, and the size of the whole monitor."""
    from argparse import Namespace

    import pygame

    from idaios.dm.main import open_screen

    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEO_CENTERED', '')
    pygame.display.init()
    try:
        whole = pygame.display.get_desktop_sizes()[0]
        shown = open_screen(Namespace(display=None, mode=None, rotate=None), False)
        assert shown.surface.get_size() == whole and shown.surface.get_flags() & pygame.NOFRAME
        assert not shown.surface.get_flags() & pygame.FULLSCREEN
    finally:
        pygame.display.quit()


@pytest.mark.parametrize('scale', [1, 2])
def test_one_pointer_and_it_is_where_windows_shows_it(windows, monkeypatch, scale):
    """Windows keeps showing its pointer, so IdaiOS doesn't draw a second one."""
    from argparse import Namespace

    import pygame
    import pygame.freetype

    from idaios.dm.main import open_screen
    from idaios.dm.screen import DisplayManager

    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEO_CENTERED', '')
    pygame.display.init()
    pygame.freetype.init()
    shapes = []
    monkeypatch.setattr(pygame.mouse, 'set_cursor', shapes.append)
    try:
        shown = open_screen(Namespace(display=None, mode=None, rotate=None), False)
        assert pygame.mouse.get_visible()
        d = DisplayManager(shown.surface, require_login=False, scale=scale, screen_name=shown.name)
        d.draw()
        before = d.screen.copy()
        # The movement says one thing and the position another: the position counts.
        d.handle(
            pygame.event.Event(pygame.MOUSEMOTION, pos=(300, 200), rel=(5, 5), buttons=(0, 0, 0))
        )
        assert d.pointer == [300 / scale, 200 / scale]
        d.draw_pointer()
        assert pygame.image.tobytes(d.screen, 'RGB') == pygame.image.tobytes(before, 'RGB')
        cursor = shapes[-1]
        assert cursor.data[0] == (11 * scale - 1, 0)  # its tip is the top right dot
        assert cursor.data[1].get_size() == (11 * scale, 17 * scale)
    finally:
        pygame.quit()


@pytest.mark.parametrize('args', [[], ['wikipedia.org']])
def test_a_started_program_is_kept_in_front(windows, tmp_path, args):
    """Its window can open behind IdaiOS, which covers the whole screen."""
    wsl.start('Google Chrome', 'Chrome', args, '/')
    end = time.monotonic() + 5
    while 'Name' not in wsl.seen_file().read_text() and time.monotonic() < end:
        time.sleep(0.02)
    said = [
        base64.b64decode(line.split()[-1]).decode('utf-16-le')
        for line in windows().splitlines()
        if line.startswith('powershell.exe')
    ]
    assert "[IdaiOSFront]::Watch('msrdc', 'IdaiOS', " in said[-1]
    assert 'Google Chrome\n' in wsl.seen_file().read_text()  # and then what the watching said
    assert max(map(len, windows().splitlines())) < 32_000  # the most Windows takes on one line


def test_win_copy_puts_pictures_where_windows_programs_look(tmp_path, monkeypatch, windows):
    pictures = tmp_path / 'Pictures'
    (tmp_path / 'bin' / 'powershell.exe').write_text('#!/bin/sh\necho "C:\\Users\\me\\Pictures"\n')
    (tmp_path / 'bin' / 'wslpath').write_text(f'#!/bin/sh\necho "{pictures}"\n')
    a = tmp_path / 'a.png'
    a.write_text('first')
    names = wsl.copy_to_pictures([str(a)])
    assert names == ['C:\\Users\\me\\Pictures\\IdaiOS\\a.png']
    assert (pictures / 'IdaiOS' / 'a.png').read_text() == 'first'
    assert '/select,C:' in windows('/select')
    wsl.copy_to_pictures([str(a)])  # the same again: nothing new
    a.write_text('second')
    wsl.copy_to_pictures([str(a)])  # another picture by that name: the old one stays
    assert {f.name: f.read_text() for f in (pictures / 'IdaiOS').iterdir()} == {
        'a.png': 'first',
        'a_2.png': 'second',
    }


def test_a_picture_goes_to_the_clipboard_of_windows(tmp_path, windows):
    said = []
    board = object.__new__(clipboard.Shared)  # without a window for SDL
    board.picture, board.one_picture = None, threading.Lock()
    board.put_picture(b'png', said.append)
    file = board.picture
    assert file.stat().st_mode & 0o777 == 0o600
    end = time.monotonic() + 5
    while file.exists() and time.monotonic() < end:
        time.sleep(0.02)
    asked = script(windows())
    assert 'ReadAllBytes($file)' in asked and file.name in asked
    assert not file.exists() and not said


def test_windows_does_not_take_the_picture(tmp_path, windows):
    (tmp_path / 'bin' / 'powershell.exe').write_text('#!/bin/sh\necho no luck >&2; exit 1\n')
    said = queue.Queue()
    board = object.__new__(clipboard.Shared)
    board.picture, board.one_picture = None, threading.Lock()
    board.put_picture(b'png', said.put)
    assert said.get(timeout=5) == 'no luck'


def test_a_picture_that_was_followed_by_a_copy_does_not_go_there(tmp_path, windows):
    said = []
    board = object.__new__(clipboard.Shared)
    board.picture, board.one_picture = None, threading.Lock()
    with board.one_picture:  # one before it is still on its way
        board.put_picture(b'png', said.append)
        board.forget()
    time.sleep(0.2)
    assert 'powershell' not in windows() and not said
