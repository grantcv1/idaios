"""Each command where Aegis had it: the DM's on the DM line, the shell's at the $ prompt."""

import re
import stat

import pygame
import pytest
from driver import F, make

from idaios import SYS_DIR
from idaios.aegis.dmnames import MOVED, for_xdmc
from idaios.aegis.question import is_question
from idaios.dm import script
from idaios.dm.keys import std_keys_path


@pytest.fixture
def d(tmp_path, monkeypatch):
    drv = make(tmp_path, monkeypatch)
    assert drv.prompt()
    yield drv
    drv.dm.end_session()
    pygame.quit()


@pytest.fixture
def pad(sh):
    sh.shell.under_dm, sh.shell.dm_token = True, 'k3y'
    return sh


def last_note(out):
    return out.rpartition(';dm;')[2].rstrip('\x07')


@pytest.mark.parametrize('name', sorted(MOVED))
def test_the_shell_says_where_a_dm_command_is(pad, name):
    assert pad(name.lower()) == ''
    assert f'"{name.lower()}" - is a DM command' in pad.errors and 'CMD (F1)' in pad.errors
    assert pad.status != 0


@pytest.mark.parametrize(
    'line, instead',
    [
        ('cv notes.txt', 'xdmc cv notes.txt'),
        ("cv 'my notes'", "xdmc cv 'my notes'"),
        ('cv', 'xdmc cv name'),
        ('ce a b', 'xdmc ce name'),
        ('cv ?*.c', 'xdmc cv name'),
        ('scale +', 'xdmc scale +'),
        ('WSAVE', 'xdmc WSAVE'),  # never worked here, and says so too
    ],
)
def test_what_to_type_instead(pad, files, line, instead):
    files(**{'a.c': '', 'b.c': ''})
    pad(line)
    assert pad.errors.rstrip().endswith('or type: ' + instead)


def test_a_script_of_your_own_comes_first(pad, tmp_path, monkeypatch):
    monkeypatch.setenv('IDAIOS_DM', 'k3y')  # for the shell that the script runs in
    com = tmp_path / 'com'
    com.mkdir()
    (com / 'cv').write_text('xdmc cv ^1\n')
    pad(f'csr {com}')
    assert last_note(pad('cv notes')) == 'cv notes'


def test_a_linux_program_of_that_name_is_not_run(pad, tmp_path, monkeypatch):
    from idaios.aegis import dmnames

    program = tmp_path / 'browse'
    program.write_text('#!/bin/sh\necho ran\n')
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    pad(f'csr {tmp_path}')
    assert pad('browse x') == 'ran\n'
    monkeypatch.setattr(dmnames, '_LINUX', (str(tmp_path),))
    assert pad('browse x') == '' and 'is a DM command' in pad.errors


def test_link_is_also_linuxs(pad, files, tmp_path):
    files(a='text')
    for line in ('link', 'link news/bbc'):
        pad(line)
        assert 'With the cursor in the window that the link is for' in pad.errors, line
    pad('link a b')
    assert (tmp_path / 'b').read_text() == 'text'
    pad.shell.under_dm = False
    pad('link')
    assert 'DM' not in pad.errors


def test_ex_is_also_a_linux_editor(pad, tmp_path, monkeypatch):
    from idaios.aegis import dmnames

    program = tmp_path / 'ex'
    program.write_text('#!/bin/sh\necho editor\n')
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    pad(f'csr {tmp_path}')
    monkeypatch.setattr(dmnames, '_LINUX', (str(tmp_path),))
    for line in ('ex', 'ex -f'):
        assert pad(line) == '' and 'is a DM command' in pad.errors
    assert pad('ex notes') == 'editor\n'


def test_without_a_dm_and_on_another_node(sh):
    sh('lo')
    assert 'there is no DM here.  Ctrl+D ends this shell' in sh.errors
    sh('cv x')
    assert 'there is no DM here' in sh.errors and 'xdmc' not in sh.errors
    sh('wsave')
    assert 'name not found' in sh.errors
    sh.shell.under_dm, sh.shell.dm_token, sh.shell.remote = True, 'k3y', object()
    sh('lo')
    assert 'Ctrl+Z ends' in sh.errors and 'xdmc lo' not in sh.errors


def test_it_is_not_a_question_for_ask(sh):
    assert not is_question('cv notes?', sh.shell)


@pytest.mark.parametrize(
    'name', ['notes', 'my notes', 'my  notes', "it's", 'a;b', 'me@home', 'a -b']
)
def test_names_get_through_the_shell_and_the_dm(pad, name):
    said = last_note(pad(f'xdmc cv {for_xdmc(name)}'))
    cmd, end = script.next_command(said, 0)
    assert ' '.join(cmd.args) == name and not cmd.options and end == len(said)


def test_xdmc_starts_from_the_directory_the_shell_was_in(d, files):
    files(box__a='in the box\n', a='outside\n')
    d.type('wd box; xdmc cv a; wd ..\n')
    assert d.wait(lambda: d.lines == ['in the box'])


def test_shell_commands_are_not_on_the_dm_line(d):
    for name in ('help', 'cpscr', 'ld', 'mail'):
        d.cmd(name)
        assert 'shell command' in d.dm.dm_output, name
    d.cmd('nosuch')
    assert d.dm.dm_output == '?(dm) "NOSUCH" - not a DM command'


def test_cpo_runs_without_a_window(d, files, tmp_path):
    files(box__a='')
    n = len(d.dm.windows)
    d.cmd('cpo crf ~/made')
    assert d.wait(lambda: not d.dm.jobs) and (tmp_path / 'made').exists()
    d.cmd('cpo -wd ~/box -n Copy /bin/cp a b')
    assert d.wait(lambda: not d.dm.jobs) and (tmp_path / 'box/b').exists()
    assert len(d.dm.windows) == n and d.dm.dm_output == ''
    d.cmd('cpo ld /no/such')
    assert d.wait(lambda: 'not found' in d.dm.dm_output)
    d.cmd('cpo')
    assert 'needs a program' in d.dm.dm_output


def test_logging_off_ends_what_cpo_started(d):
    d.cmd('cpo /bin/sleep 60')
    (job,) = d.dm.jobs
    d.cmd('lo -f')
    assert not d.dm.jobs
    assert job.proc.wait(5) != 0


def test_the_keys_keep_to_it_too():
    defined = std_keys_path().read_text()
    assert 'cpo cpscr' in defined and not re.search(r'^kd \S+ +(cpscr|help)\b', defined, re.M)


def test_read_with_several_names_in_the_tree(d, files):
    files(a='one\n', b='two\n')
    d.type('opd\n')
    assert d.wait(lambda: d.dm.cur.tree) and d.prompt()
    d.type('sel a b\n')
    assert d.prompt()
    shell = d.dm.cur
    d.key(F[9])
    assert d.wait(lambda: len(d.dm.windows) == 3)
    assert 'OPD> xdmc cv a; xdmc cv b' in shell.transcript.lines


def test_return_fills_in_the_name_after_xdmc_cv(d, files):
    files(a='one\n')
    d.type('opd\n')
    assert d.wait(lambda: d.dm.cur.tree) and d.prompt()
    d.type('sel a\n')
    assert d.prompt()
    d.type('xdmc cv\n')
    assert d.wait(lambda: d.lines == ['one'])


def test_several_files_as_the_help_page_says(pad, files):
    files(**{'a.c': '', 'b.c': ''})
    page = (SYS_DIR / 'HELP' / 'XDMC.HLP').read_text()
    lines = page[page.index('  eon\n') : page.index('  endfor\n')] + 'endfor'
    said = pad(lines)
    assert 'cv a.c' in said and 'cv b.c' in said
