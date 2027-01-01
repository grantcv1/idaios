"""What was deleted or replaced, and RBAK bringing it back."""

import errno
import io
import json
import os
import shutil
import time
from datetime import date, timedelta

import pytest

from idaios.bak import deleted, nightly


@pytest.fixture
def me(sh, tmp_path, monkeypatch):
    home = tmp_path / 'home/grant'
    home.mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('LOGNAME', 'grant')
    monkeypatch.setattr(deleted, 'free', lambda path: 10**12)
    sh.shell.cwd = sh.shell.nd = str(home)
    return home


@pytest.fixture
def other_disk(monkeypatch):
    """Nothing can be renamed into the store: it all has to be copied."""
    rename = os.rename

    def refuse(a, b, **how):
        if '/user_data/deleted/' in str(b) and '/user_data/deleted/' not in str(a):
            raise OSError(errno.EXDEV, 'Invalid cross-device link')
        rename(a, b, **how)

    monkeypatch.setattr(os, 'rename', refuse)


def write(top, /, **files):
    for name, text in files.items():
        p = top / name.replace('__', '/')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def today(home):
    return home / 'user_data/deleted' / str(date.today())


def kept(home):
    """What can be seen in the store, without the notes."""
    top = home / 'user_data/deleted'
    return sorted(
        str(p.relative_to(top)).partition('/')[2]
        for p in top.rglob('*')
        if p.is_file() and not p.name.startswith('.') and p.parent != top
    )


def answer(sh, *lines):
    sh.shell.tty_in = io.StringIO(''.join(f'{line}\n' for line in lines))


# ------------------------------------------------------------------ there and back
def test_a_deleted_file_comes_back_as_it_was(sh, me):
    write(me, notes__plan='the plan')
    os.utime(me / 'notes/plan', (1e9, 1e9))
    (me / 'notes/plan').chmod(0o640)
    sh('dlf notes/plan')
    assert sh.status == 0, sh.errors
    assert not (me / 'notes/plan').exists()
    assert kept(me) == ['plan']
    out = sh('rbak notes/plan')
    assert sh.status == 0, sh.errors
    assert out.startswith('Deleted 20') and 'by DLF.' in out and '1 object restored' in out
    st = (me / 'notes/plan').stat()
    assert ((me / 'notes/plan').read_text(), st.st_mtime, st.st_mode & 0o777) == (
        'the plan',
        1e9,
        0o640,
    )


def test_a_deleted_tree_comes_back_whole_or_in_part(sh, me):
    write(me, work__a='1', work__sub__b='2')
    (me / 'work/link').symlink_to('sub/b')
    (me / 'work/empty').mkdir()
    sh('dlt work')
    assert not (me / 'work').exists()
    sh('rbak work/sub/b')
    assert sh.status == 0, sh.errors
    assert (me / 'work/sub/b').read_text() == '2' and not (me / 'work/a').exists()
    sh('rbak work -md')
    assert sh.status == 0, sh.errors
    assert (me / 'work/a').read_text() == '1' and (me / 'work/empty').is_dir()
    assert os.readlink(me / 'work/link') == 'sub/b'


@pytest.mark.parametrize('command', ['cpf new plan -r', 'mvf new plan -r'])
def test_a_replaced_file_comes_back_and_so_does_the_one_that_replaced_it(sh, me, command):
    write(me, plan='old', new='new')
    sh(command)
    assert (me / 'plan').read_text() == 'new'
    sh('rbak plan')
    assert 'already exists' in sh.errors and (me / 'plan').read_text() == 'new'
    assert sh('rbak plan -r').startswith('Replaced ')
    assert (me / 'plan').read_text() == 'old'
    sh('rbak plan -r')
    assert (me / 'plan').read_text() == 'new'


def test_the_shared_folder_that_everybody_had_copied_their_work_into(sh, me, tmp_path):
    share = tmp_path / 'share/review'
    write(share, adder='Lael', counter='Ann', readme='same')
    write(me, review__adder='Grant', review__readme='same', review__extra='more')
    sh(f'cpt review {share.parent} -r')
    assert (share / 'adder').read_text() == 'Grant'
    assert kept(me) == ['review/adder']  # not what stayed the same
    out = sh(f'rbak -index {share}')
    assert '(1 replaced file)' in out
    sh(f'rbak {share} -r')  # puts back what was replaced, and deletes nobody's file
    assert sh.status == 0, sh.errors
    assert {p.name: p.read_text() for p in share.iterdir()} == {
        'adder': 'Lael',
        'counter': 'Ann',
        'readme': 'same',
        'extra': 'more',
    }
    sh(f'rbak {share}/adder -r')
    assert (share / 'adder').read_text() == 'Grant'


def test_a_wildcard_brings_back_what_one_deleted(sh, me):
    write(me, src__a='1', src__b='2')
    write(me, **{'src__x.c': 'x', 'src__y.c': 'y', 'src__z.h': 'z'})
    sh('dlf src/?*.c src/z.h -nq')
    sh('rbak src/?*.c')
    assert sh.status == 0, sh.errors
    assert sorted(p.name for p in (me / 'src').iterdir()) == ['a', 'b', 'x.c', 'y.c']
    sh('rbak src/?*.f')
    assert sh.status and 'nothing of that name was deleted' in sh.errors


def test_any_name_for_the_same_file_will_do(sh, me):
    write(me, notes__plan='x')
    (me / 'n').symlink_to('notes')
    sh('dlf n/plan')
    for name in ('~/notes/plan', f'{me}/notes/plan', 'n/plan'):
        sh(f'rbak {name}')
        assert sh.status == 0, sh.errors
        (me / 'notes/plan').unlink()


def test_writing_through_a_link_keeps_the_file_behind_it(sh, me):
    write(me, real='old', new='new')
    (me / 'link').symlink_to('real')
    os.link(me / 'real', me / 'twin')
    sh('cpf new link -r')
    assert (me / 'link').is_symlink() and (me / 'twin').read_text() == 'new'
    sh('rbak link -as was')
    assert (me / 'was').read_text() == 'old'


def test_links_come_back_too(sh, me):
    (me / 'a').symlink_to('there')
    sh('dll a')
    sh('rbak a')
    assert os.readlink(me / 'a') == 'there'
    sh('crl a elsewhere -r')
    assert os.readlink(me / 'a') == 'elsewhere'
    sh('rbak a -r')
    assert os.readlink(me / 'a') == 'there'


# ------------------------------------------------------------------ looking
def test_the_list(sh, me):
    assert 'Nothing was deleted or replaced' in sh('rbak -index')
    write(me, **{'notes__plan.md': '1', 'notes__other': 'x', 'top': 't'})
    sh('dlf notes/plan.md')
    write(me, **{'notes__plan.md': '22'})
    sh('dlf notes/plan.md notes/other top')
    assert kept(me) == ['other', 'plan.2.md', 'plan.md', 'top']
    lines = sh('rbak -index').splitlines()
    assert len(lines) == 5 and all(' D  DLF ' in line for line in lines[1:])
    assert [line.split()[-1] for line in sh('rbak -index notes/plan.md').splitlines()[1:]] == [
        '~/notes/plan.md'
    ] * 2
    assert len(sh('rbak -index notes').splitlines()) == 4
    sh('rbak notes')
    assert 'RBAK -INDEX notes lists what was in it' in sh.errors
    sh('rbak never')
    assert 'there is no nightly backup' in sh.errors


def test_an_earlier_one_by_its_date(sh, me):
    write(me, plan='first')
    sh('dlf plan')
    note = today(me) / '.plan.kept'
    about = json.loads(note.read_text())
    note.write_text(json.dumps(about | {'when': about['when'] - 7200}))
    write(me, plan='second')
    sh('dlf plan')
    at = time.strftime('%y/%m/%d.%H:%M', time.localtime(about['when'] - 3600))
    sh(f'rbak plan -bef {at}')
    assert (me / 'plan').read_text() == 'first'


def test_the_newer_of_what_was_deleted_and_the_backup(sh, me, tmp_path, monkeypatch):
    monkeypatch.setattr(nightly, 'TIMER', tmp_path / 'timer')
    write(me, plan='first')
    sh('dlf plan')
    write(me, plan='second')
    sh(f'backup -on -to {tmp_path}/tape')
    sh('backup -now')
    assert sh.status == 0, sh.errors
    (me / 'plan').unlink()  # as rm does
    sh('rbak plan')
    assert (me / 'plan').read_text() == 'second'
    write(me, plan='third')
    sh('dlf plan')
    sh('rbak plan')
    assert (me / 'plan').read_text() == 'third'
    out = sh('rbak -index plan')
    assert 'Deleted or replaced' in out and 'Backup made' in out
    assert 'user_data/deleted' not in sh('rbak -index ~ -f 1')
    shutil.rmtree(tmp_path / 'tape')
    sh('dlf plan')
    sh('rbak plan')  # the tape isn't needed
    assert sh.status == 0, sh.errors
    assert 'The nightly backup: ' in sh('rbak -index')


# ------------------------------------------------------------------ for good
@pytest.mark.parametrize('command', ['dlf a -nkeep', 'cpf b a -r -nkeep', 'mvf b a -r -nkeep'])
def test_nkeep_keeps_nothing(sh, me, command):
    write(me, a='secret', b='x')
    sh(command)
    assert sh.status == 0, sh.errors
    assert kept(me) == []


def test_what_is_deleted_from_the_store_is_gone(sh, me):
    write(me, a='1', b='2')
    sh('dlf a b')
    sh(f'dlf ~/user_data/deleted/{date.today()}/a')
    assert sh.status == 0 and kept(me) == ['b']
    sh('dlt ~/user_data/deleted')
    assert sh.status == 0 and not (me / 'user_data/deleted').exists()


def test_after_thirty_days_it_goes(sh, me):
    top = me / 'user_data/deleted'
    for days in (0, 30, 31):
        write(top / str(date.today() - timedelta(days=days)), sub__x='x')
    (top / str(date.today() - timedelta(days=31)) / 'sub').chmod(0o500)
    nightly.tick()
    assert sorted(p.name for p in top.glob('20*')) == [
        str(date.today() - timedelta(days=30)),
        str(date.today()),
    ]


def test_a_full_disk_loses_the_oldest_first_and_never_the_last_two_days(sh, me, monkeypatch):
    top = me / 'user_data/deleted'
    for days in (0, 1, 2, 3):
        write(top / str(date.today() - timedelta(days=days)), x='x')
    monkeypatch.setattr(deleted, 'free', lambda path: 10**12 if len(os.listdir(path)) < 4 else 0)
    deleted.Store(str(me)).sweep()
    assert len(list(top.iterdir())) == 3
    monkeypatch.setattr(deleted, 'free', lambda path: 0)
    write(me, a='1')
    sh('dlf a')
    assert len(list(top.glob('20*'))) == 2
    assert 'DLT ~/user_data/deleted frees it' in sh.errors


# ------------------------------------------------------------------ another disk
def test_from_another_disk_it_is_copied(sh, me, other_disk):
    write(me, work__a='1', work__sub__b='2', plan='old', new='new')
    os.mkfifo(me / 'work/pipe')
    sh('dlt work')
    sh('cpf new plan -r')
    assert sh.status == 0, sh.errors
    assert not (me / 'work').exists()
    sh('rbak work')
    sh('rbak plan -r')
    assert (me / 'work/sub/b').read_text() == '2' and (me / 'plan').read_text() == 'old'
    assert not list(today(me).glob('.*.part'))


def test_it_asks_before_something_goes_that_cannot_be_kept(sh, me, other_disk, monkeypatch):
    monkeypatch.setattr(deleted, 'COPY_MOST', 3)
    write(me, a='large', b='large', c='large', d='large', new='new')
    answer(sh, 'n')
    sh('dlf a')
    assert 'too large to copy to your home.  Delete it for good ?' in sh.errors
    assert (me / 'a').exists()
    answer(sh, 'n')
    sh('cpf new a -r')
    assert (me / 'a').read_text() == 'large'
    answer(sh)  # a script, with nobody to answer
    sh('dlf a')
    assert (me / 'a').exists()
    answer(sh, 'y', 'g')
    sh('dlf a b c')
    assert not any((me / x).exists() for x in 'abc')
    sh('dlf d -nq')
    assert not (me / 'd').exists() and 'not kept for RBAK' in sh.errors
    assert sh('rbak -index').startswith('Nothing was deleted')


# ------------------------------------------------------------------ when it goes wrong
def test_a_copy_that_fails_leaves_the_old_file(sh, me, monkeypatch):
    write(me, plan='old', new='new')

    def fail(a, b, **how):
        with open(b, 'w') as f:
            f.write('ne')
        raise OSError(errno.ENOSPC, 'No space left on device')

    monkeypatch.setattr(shutil, 'copyfile', fail)
    sh('cpf new plan -r')
    assert sh.status and (me / 'plan').read_text() == 'old'
    assert kept(me) == []


def test_nothing_is_lost_when_the_store_cannot_be_written(sh, me, monkeypatch):
    write(me, a='1', user_data__deleted='in the way')
    answer(sh, 'n')
    sh('dlf a')
    assert "can't be kept" in sh.errors and (me / 'a').read_text() == '1'


def test_a_device_is_written_to_and_not_replaced(me):
    with deleted.Store(str(me)).replacing('/dev/null', 'CPF', over=True):
        assert not os.path.isfile('/dev/null') and os.path.exists('/dev/null')
    assert kept(me) == []


def test_a_directory_from_before_there_was_a_type_gets_it(tmp_path):
    store = deleted.Store(str(tmp_path))
    os.makedirs(store.path)
    store.sweep()
    with open(os.path.join(store.path, 'index.type')) as f:
        assert f.read() == 'deleted\n'
