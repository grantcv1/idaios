"""The DM commands MONO and ENV."""

import pygame
import pytest
from driver import make

from idaios.dm import look


@pytest.fixture
def start(tmp_path, monkeypatch):
    made = []

    def go(startup='', **kw):
        (tmp_path / 'user_data').mkdir(exist_ok=True)
        (tmp_path / 'user_data' / 'startup_dm').write_text(startup)
        made.append(make(tmp_path, monkeypatch, **kw))
        return made[-1]

    yield go
    for d in made:
        d.dm.end_session()
    pygame.quit()


def coloured(dm):
    """Is there a dot on the screen that isn't a shade of grey?"""
    dm.draw()
    data = pygame.image.tobytes(dm.screen, 'RGB')
    return data[0::3] != data[1::3] or data[1::3] != data[2::3]


def test_mono(start):
    d = start()
    d.cmd('cp')  # the first window is only copied from its picture now
    assert coloured(d.dm)
    d.cmd('mono')
    assert d.dm.pal is look.MONO and not coloured(d.dm)
    d.cmd('mono -on')
    assert not coloured(d.dm)
    d.cmd('mono')
    assert coloured(d.dm)
    d.cmd('mono -on; mono -off')
    assert coloured(d.dm)
    d.cmd('mono maybe')
    assert 'MONO -OFF' in d.dm.dm_output
    d.cmd('mono -on')
    d.dm.end_session()
    d.dm.begin_session()
    assert coloured(d.dm)


def test_mono_from_the_start(start):
    assert not coloured(start('mono -on\n').dm)


def test_env_in_startup_dm_reaches_the_first_shell(start):
    d = start("env EDITOR vi   # mine\nenv Greeting 'good day'\n")
    assert d.prompt()
    d.type('/bin/sh -c \'echo "$EDITOR, $Greeting"\'\n')
    assert d.wait(lambda: 'vi, good day' in d.dm.transcript.lines)


def test_env_shows_and_sets(start):
    d = start('env COLOUR red\n')
    assert d.prompt()
    d.cmd('env COLOUR')
    assert d.dm.dm_output == 'COLOUR=red'
    d.cmd('env nothing_here')
    assert d.dm.dm_output == 'nothing_here is not set.'
    d.cmd('env COLOUR blue')
    d.cmd('env COLOUR')  # this shell keeps what it has
    assert d.dm.dm_output == 'COLOUR=red'
    d.cmd('cp; env COLOUR')
    assert d.dm.dm_output == 'COLOUR=blue'
    d.cmd('env IDAIOS_DM x')
    assert 'IdaiOS itself' in d.dm.dm_output
    d.cmd('env 2x y')
    assert 'not a name' in d.dm.dm_output
    d.cmd('env')
    assert 'ENV name' in d.dm.dm_output
    d.dm.end_session()
    assert not d.dm.env
