"""Older versions of a file by name: ``notes/-1``, ``notes/yesterday``."""

import os
import subprocess
import time
from datetime import date, timedelta

import driver
import pytest
from test_formatted import needs_cmark

from idaios.aegis import archives, versions
from idaios.aegis import names as aegis_names
from idaios.ask import gate
from idaios.homes import look

DAY = 86400


@pytest.fixture(autouse=True)
def not_as_root(monkeypatch):
    monkeypatch.setattr(archives, 'at_once', False)


def noon(days):
    """A moment so many days ago, clear of midnight."""
    day = date.today() - timedelta(days=days)
    return time.mktime((day.year, day.month, day.day, 12, 0, 0, 0, 0, -1))


def keep(path, *ages):
    """SAVE, so many days ago each time.  The file holds the names of its versions."""
    for n, age in enumerate(ages, 1):
        path.write_text(''.join(f'line {i}\n' for i in range(1, n + 1)))
        versions.keep(str(path), path.read_bytes(), noon(age))


@pytest.fixture
def notes(sh, tmp_path):
    keep(tmp_path / 'notes.txt', 9, 3, 1, 0)
    return sh


def git(folder, *args, when=None):
    env = os.environ | {
        f'GIT_{w}_{x}': 'a@b' for w in ('AUTHOR', 'COMMITTER') for x in ('NAME', 'EMAIL')
    }
    if when:
        env |= {
            'GIT_AUTHOR_DATE': f'@{int(when)} +0000',
            'GIT_COMMITTER_DATE': f'@{int(when)} +0000',
        }
    subprocess.run(['git', *args], cwd=folder, env=env, check=True, capture_output=True)


def last(text):
    return text.splitlines()[-1]


# ------------------------------------------------------------------ names
@pytest.mark.parametrize(
    ('which', 'line'),
    [('-1', 3), ('-3', 1), ('original', 1), ('yesterday', 3), ('2', 2), ('4', 4)],
)
def test_a_name_goes_on_to_an_older_version(notes, which, line):
    assert last(notes(f'catf notes.txt/{which}')) == f'line {line}'
    assert not notes.errors


def test_a_date_is_the_end_of_that_day(notes):
    day = date.today() - timedelta(days=2)
    assert last(notes(f'catf notes.txt/{day}')) == 'line 2'
    notes(f'catf notes.txt/{day - timedelta(days=30)}')
    assert 'has no version from' in notes.errors
    notes('catf notes.txt/2026-13-45')
    assert 'is not a date' in notes.errors


def test_minus_one_is_the_last_that_differs_from_the_file(notes, tmp_path):
    (tmp_path / 'notes.txt').write_text('another program\n')
    assert last(notes('catf notes.txt/-1')) == 'line 4'


def test_what_is_not_there_is_said_with_the_name_as_typed(notes):
    notes('catf notes.txt/-4')
    assert 'notes.txt" - goes back only to -3' in notes.errors
    notes('catf notes.txt/7')
    assert 'has no version 7' in notes.errors
    notes('args hi >plain; catf plain/-1')
    assert 'plain" - has no older versions yet' in notes.errors


def test_a_file_as_old_as_that_is_its_own_version(sh, tmp_path):
    (tmp_path / 'old').write_text('as ever\n')
    os.utime(tmp_path / 'old', (noon(5), noon(5)))
    assert sh('catf old/yesterday') == 'as ever\n'
    sh('args no >old/yesterday')
    assert 'older version' in sh.errors
    assert (tmp_path / 'old').read_text() == 'as ever\n'


def test_a_directory_may_have_such_names(sh, files):
    files(logs__1='one\n', logs__yesterday='two\n')
    assert sh('catf logs/1 logs/yesterday') == 'one\ntwo\n'


def test_ld_lists_the_versions_with_their_dates(notes):
    out = notes('ld notes.txt/ -len -dtm')
    day = date.fromtimestamp(noon(9)).strftime('%Y/%m/%d')
    first = next(line for line in out.splitlines() if line.split()[-1:] == ['1'])
    assert first.split()[0] == '7' and day in first
    assert '/notes.txt":' in out and '4 entries' in out
    assert notes('ld notes.txt/?* -c').split() == [f'notes.txt/{n}' for n in (1, 2, 3, 4)]
    assert notes('catf notes.txt/[12]') == 'line 1\nline 1\nline 2\n'


# ------------------------------------------------------------------ commands and programs
def test_commands_and_linux_programs_take_it(notes):
    assert 'line 4' in notes('cmf notes.txt/-1 notes.txt')
    assert notes('/usr/bin/diff notes.txt/-1 notes.txt') == '3a4\n> line 4\n'
    where = notes('/usr/bin/ls notes.txt/-1').strip()
    assert where.endswith('/notes.txt')  # programs go by the end of a name


def test_cpf_puts_an_older_one_back_and_loses_nothing(notes, tmp_path):
    notes('cpf notes.txt/-2 notes.txt -r')
    assert (tmp_path / 'notes.txt').read_text() == 'line 1\nline 2\n'
    assert last(notes('catf notes.txt/-1')) == 'line 4'
    notes('crd old; cpf notes.txt/original old/=; args more >>old/notes.txt')
    assert (tmp_path / 'old/notes.txt').read_text() == 'line 1\nmore\n'
    assert not notes.errors


@pytest.mark.parametrize(
    'line',
    [
        'args x >notes.txt/-1',
        'cpf plain notes.txt/2 -r',
        'dlf notes.txt/2 -nq',
        'mvf notes.txt/2 x',
    ],
)
def test_an_older_version_can_only_be_read(notes, line):
    notes(f'args p >plain; {line}')
    assert 'is an older version, which can only be read' in notes.errors
    assert last(notes('catf notes.txt/2')) == 'line 2'


def test_a_link_has_the_versions_of_its_file(notes):
    notes('crl now notes.txt')
    assert last(notes('catf now/-1')) == 'line 3'


# ------------------------------------------------------------------ names that change
def test_versions_go_along_with_mvf_and_chn(notes, tmp_path):
    notes('crd d; mvf notes.txt d/plan')
    assert last(notes('catf d/plan/-1')) == 'line 3'
    notes('chn d e; chn e/plan p')
    assert last(notes('catf e/p/-1')) == 'line 3'
    assert not notes.errors
    notes('args x >notes.txt; catf notes.txt/-1')
    assert 'no older versions' in notes.errors
    keep(tmp_path / 'e/p', 0)
    assert notes('ld e/p/ -c').split()[-1].endswith('5')


def test_a_name_with_versions_keeps_its_own(notes, tmp_path):
    keep(tmp_path / 'other', 2, 1)
    notes('mvf other notes.txt -r')
    assert (tmp_path / 'notes.txt').read_text() == 'line 1\nline 2\n'
    assert last(notes('catf notes.txt/-1')) == 'line 4'


# ------------------------------------------------------------------ how long they stay
def test_old_days_keep_their_last_version_and_numbers_stay(sh, tmp_path):
    keep(tmp_path / 'f', 50, 50, 50, 40, 40, 2, 2, 0)
    assert sh('ld f/ -c').split() == ['1', '3', '5', '6', '7', '8']
    assert last(sh('catf f/5')) == 'line 5'
    assert sh('catf f/original') == 'line 1\n'


def test_the_store_is_small_and_yours_alone(sh, tmp_path):
    f = tmp_path / 'f'
    for n in range(3):
        f.write_text('same\n')
        versions.keep(str(f), b'same\n', noon(0) + n)
    store = os.path.expanduser('~/user_data/versions')
    assert os.stat(store).st_mode & 0o777 == 0o700
    assert sh('ld f/ -c') == '1\n'
    assert {'versions'} <= look._NODE  # each node's SAVEs are its own


# ------------------------------------------------------------------ Git
@pytest.fixture
def repo(sh, tmp_path):
    git(tmp_path, 'init', '-q')
    for n, age in enumerate((5, 1, 0), 1):
        (tmp_path / 'a b.c').write_text(''.join(f'int v{i};\n' for i in range(1, n + 1)))
        git(tmp_path, 'add', 'a b.c')
        git(tmp_path, 'commit', '-q', '-m', f'{n}', when=noon(age))
    return sh


def test_in_a_repository_the_commits_are_the_versions(repo, tmp_path):
    assert last(repo("catf 'a b.c/-1'")) == 'int v2;'
    assert last(repo("catf 'a b.c/original'")) == 'int v1;'
    assert last(repo("catf 'a b.c/yesterday'")) == 'int v2;'
    (tmp_path / 'a b.c').write_text('changed\n')
    versions.keep(str(tmp_path / 'a b.c'), b'changed\n')
    assert last(repo("catf 'a b.c/-1'")) == 'int v3;'
    assert not os.path.exists(os.path.expanduser('~/user_data/versions'))


def test_git_follows_a_new_name_and_a_merge_is_no_version(repo, tmp_path):
    git(tmp_path, 'mv', 'a b.c', 'z.c')
    git(tmp_path, 'commit', '-q', '-m', 'name')
    git(tmp_path, 'checkout', '-q', '-b', 'side')
    (tmp_path / 'z.c').write_text('int side;\n' * 3)
    git(tmp_path, 'commit', '-q', '-a', '-m', 'side')
    git(tmp_path, 'checkout', '-q', '-')
    (tmp_path / 'other').write_text('x\n')
    git(tmp_path, 'add', 'other')
    git(tmp_path, 'commit', '-q', '-m', 'other')
    git(tmp_path, 'merge', '-q', '--no-edit', 'side')
    assert len(repo('ld z.c/ -c').split()) >= 2
    assert last(repo('catf z.c/-1')) == 'int v3;'


def test_a_file_that_git_does_not_know_is_kept_by_save(repo, tmp_path):
    keep(tmp_path / 'loose', 1, 0)
    assert repo('catf loose/-1') == 'line 1\n'


def test_a_repository_cannot_have_a_program_run(repo, tmp_path):
    git(tmp_path, 'config', 'core.fsmonitor', f'touch {tmp_path}/ran')
    assert last(repo("catf 'a b.c/-1'")) == 'int v2;'
    assert not (tmp_path / 'ran').exists()


# ------------------------------------------------------------------ the DM
@pytest.fixture
def drv(tmp_path, monkeypatch):
    return driver.make(tmp_path, monkeypatch)


def change(drv, text):
    """Type at the start of the file, and SAVE."""
    drv.cmd('1')
    drv.type(text)
    drv.cmd('pw')
    drv.dm.kept_versions.finish(5)


def show(drv, line):
    """A command that may have to wait for Git."""
    windows = len(drv.dm.windows)
    drv.cmd(line)
    assert drv.wait(lambda: len(drv.dm.windows) > windows or '?(dm)' in drv.dm.dm_output)


def test_save_keeps_each_version_and_what_was_there_before(drv, tmp_path):
    f = tmp_path / 'plan'
    f.write_text('before\n')
    os.utime(f, (noon(2), noon(2)))
    drv.cmd(f'ce {f}')
    change(drv, 'one ')
    change(drv, 'two ')
    show(drv, f'cv {f}/-1')
    assert drv.lines == ['one before']
    assert drv.dm.cur.pad.readonly
    show(drv, f'cv {f}/yesterday')
    assert drv.lines == ['before']
    show(drv, f'cv {f}/9')
    assert 'plan" - has no version 9' in drv.dm.dm_output


def test_what_another_program_wrote_is_kept_by_the_next_save(drv, tmp_path):
    f = tmp_path / 'plan'
    drv.cmd(f'ce {f}')
    change(drv, 'mine\n')
    f.write_text('theirs\n')
    drv.cmd('1')
    drv.type('x')
    drv.cmd('pw')
    drv.type('y\n')  # write over it
    drv.dm.kept_versions.finish(5)
    show(drv, f'cv {f}/-1')
    assert drv.lines[0] == 'theirs'


def test_ce_opens_an_older_version_to_read(drv, tmp_path):
    f = tmp_path / 'plan'
    keep(f, 1, 0)
    show(drv, f'ce {f}/-1')
    assert drv.dm.cur.pad.readonly and 'older version' in drv.dm.dm_output
    assert drv.dm.cur.pad.contents() == 'line 1\n'


@needs_cmark
def test_an_older_page_has_the_pictures_beside_the_file(drv, tmp_path):
    from idaios.dm.formatted import FormattedWindow, file_from

    f = tmp_path / 'page.md'
    keep(f, 1, 0)
    show(drv, f'cv {f}/-1')
    assert isinstance(drv.dm.cur, FormattedWindow), drv.dm.dm_output
    assert file_from(drv.dm.cur.pad.path, 'a.png') == str(tmp_path / 'a.png')


def test_a_save_without_git_is_still_a_save(drv, tmp_path, monkeypatch):
    f = tmp_path / 'plan'
    drv.cmd(f'ce {f}')
    monkeypatch.setenv('PATH', str(tmp_path / 'none'))
    change(drv, 'text\n')
    assert f.read_text().startswith('text')
    drv.dm.pump()
    assert 'no older version is kept' in drv.dm.dm_output


def test_private_files_stay_private_in_their_versions(sh, tmp_path):
    (tmp_path / '.ssh').mkdir(exist_ok=True)
    key = tmp_path / '.ssh/id_rsa'
    keep(key, 1, 0)
    path = aegis_names.to_linux(f'{key}/-1', '/', '/')
    assert gate.is_private(path)
