"""SYHDIR.  (Between simulated nodes, over sshfs: tests/two_nodes/nodes.sh.)"""

import io
import os
import shutil
from types import SimpleNamespace

import pytest
from records import record

from idaios.homes import carry, letters
from idaios.net import mount, peers

OLD = 1_700_000_000


def write(top, name, text, when=OLD):
    path = top / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (when, when))
    return path


def tree(top):
    """What a home has, without SYHDIR's own files and what it deleted."""
    return {
        str(p.relative_to(top)): os.readlink(p) if p.is_symlink() else p.read_text()
        for p in top.rglob('*')
        if (p.is_symlink() or p.is_file()) and not {'syhdir', 'deleted'} & {*p.parts}
    }


@pytest.fixture
def two(net, tmp_path, monkeypatch):
    """Homes on this node, 7ffa, and on 9e00."""
    here = tmp_path / 'home'
    there = tmp_path / 'net/node-9e00/home' / record('9e00')['user']
    here.mkdir()
    there.mkdir(parents=True)
    monkeypatch.setenv('HOME', str(here))

    def run(line='syhdir', answer='y'):
        net.shell.tty_in = io.StringIO(f'{answer}\n')
        out = net(line)
        return out + net.errors

    return SimpleNamespace(run=run, here=here, there=there, sh=net)


def test_the_first_time_everything_ends_up_on_both_and_nothing_is_lost(two):
    write(two.here, 'notes/new', 'written on the plane')
    write(two.there, 'notes/old', 'from before')
    write(two.here, 'same', 'x', OLD)
    write(two.there, 'same', 'x', OLD + 500)
    write(two.here, 'todo.md', 'later', OLD + 9)
    write(two.there, 'todo.md', 'earlier', OLD)
    (two.here / 'empty').mkdir()
    out = two.run()
    assert 'first time' in out and 'nothing is deleted' in out
    assert 'todo.md  (the older one becomes todo.node_9e00.md)' in out
    assert 'The two homes are the same' in out
    assert (two.there / 'empty').is_dir()
    assert tree(two.here) == tree(two.there)
    assert tree(two.here) == {
        'notes/new': 'written on the plane',
        'notes/old': 'from before',
        'same': 'x',
        'todo.md': 'later',
        'todo.node_9e00.md': 'earlier',
    }
    assert (two.here / 'notes/old').stat().st_mtime == OLD
    assert 'The two homes are the same.' in two.run(answer='n')  # nothing to ask


def test_an_answer_of_no_changes_nothing(two):
    write(two.here, 'a', '1')
    assert 'Nothing was changed' in two.run(answer='n')
    assert tree(two.there) == {}


def test_changes_and_deletions_go_both_ways_the_next_time(two):
    for name in ('edited here', 'edited there', 'gone/here', 'gone/there', 'left'):
        write(two.here, name, 'one')
    two.run()
    write(two.here, 'edited here', 'two', OLD + 60)
    write(two.there, 'edited there', 'three', OLD + 60)
    (two.here / 'gone/here').unlink()
    (two.there / 'gone/there').unlink()
    out = two.run()
    assert 'Delete on //node_9e00  1 name' in out and 'Delete on //node_7ffa  1 name' in out
    assert tree(two.here) == tree(two.there)
    assert tree(two.here) == {'edited here': 'two', 'edited there': 'three', 'left': 'one'}


def test_a_deleted_directory_goes_too_but_not_with_something_new_in_it(two):
    for name in ('a/b/one', 'c/d/one'):
        write(two.here, name, '1')
    two.run()
    shutil.rmtree(two.here / 'a')
    shutil.rmtree(two.here / 'c')
    write(two.there, 'c/d/two', '2')
    two.run()
    assert not (two.there / 'a').exists()
    assert tree(two.here) == tree(two.there) == {'c/d/two': '2'}


def test_changed_on_one_node_and_deleted_on_the_other_is_kept(two):
    write(two.here, 'plan', 'one')
    two.run()
    (two.here / 'plan').unlink()
    write(two.there, 'plan', 'two', OLD + 5)
    two.run()
    assert tree(two.here) == tree(two.there) == {'plan': 'two'}


def test_a_file_saved_just_now_can_be_deleted_or_changed_within_the_same_second(two):
    for name in ('deleted', 'changed'):
        (two.here / name).write_text('aaa')
    two.run()
    st = (two.here / 'changed').stat()
    (two.here / 'changed').write_text('bbb')
    os.utime(two.here / 'changed', ns=(st.st_mtime_ns, st.st_mtime_ns))
    (two.here / 'deleted').unlink()
    two.run()
    assert tree(two.here) == tree(two.there) == {'changed': 'bbb'}


def test_each_node_keeps_its_own_settings_programs_and_installation(two):
    for top, text in ((two.here, 'here'), (two.there, 'there')):
        for name in (
            '.ssh/id',
            '.bashrc',
            'user_data/dm/settings',
            'user_data/windows_dm',
            'user_data/ask/key',
            'user_data/backup/settings',
            'snap/x',
            'backup/node_7ffa/1.tar.gz',
            'web/node_modules/x',
            'py/.venv/pyvenv.cfg',
            'py/.venv/bin/python',
            'sub/IdaiOS/idaios/x',
            'sub/IdaiOS/install/x',
            'sub/IdaiOS/SYS/x',
        ):
            write(top, name, text)
    write(two.here, 'web/index.html', 'hello')
    write(two.here, 'web/.hidden', 'yes')
    two.run()
    here, there = tree(two.here), tree(two.there)
    assert there['web/index.html'] == 'hello' and there['web/.hidden'] == 'yes'
    both = {'web/index.html', 'web/.hidden'}
    assert {v for k, v in here.items() if k not in both} == {'here'}
    assert {v for k, v in there.items() if k not in both} == {'there'}
    assert len(here) == len(there) == 16


def test_your_setup_goes_with_you(two):
    setup = {
        f'user_data/{name}': name
        for name in (
            'key_defs',
            'startup_dm',
            'sh/startup',
            'types/photos/show',
            'fonts/icons',
            'help/GREET.HLP',
            'ask/chats/monday.pad',
        )
    }
    for name, text in setup.items():
        write(two.here, name, text)
    (two.here / 'user_data/links').mkdir()
    (two.here / 'user_data/links/idaios').symlink_to('https://idaios.org')
    setup['user_data/links/idaios'] = 'https://idaios.org'
    two.run()
    assert tree(two.there) == tree(two.here) == setup
    (two.there / 'user_data/links/idaios').unlink()
    write(two.there, 'user_data/startup_dm', 'mono -on', OLD + 60)
    two.run()
    assert tree(two.there) == tree(two.here)
    assert 'user_data/links/idaios' not in tree(two.here)
    assert tree(two.here)['user_data/startup_dm'] == 'mono -on'


def test_a_home_that_was_emptied_or_replaced_deletes_nothing(two):
    write(two.here, 'a', '1')
    two.run()
    shutil.rmtree(two.there)
    two.there.mkdir()
    assert 'first time' in two.run()
    assert tree(two.here) == tree(two.there) == {'a': '1'}


def test_a_home_put_back_from_an_older_backup_deletes_nothing_newer(two, tmp_path):
    write(two.here, 'a', '1')
    two.run()
    shutil.copytree(two.there, tmp_path / 'saved')
    for n in range(3):
        write(two.here, f'later{n}', '2')
        two.run()
    shutil.rmtree(two.there)
    shutil.copytree(tmp_path / 'saved', two.there)
    two.run()
    assert set(tree(two.here)) == set(tree(two.there)) == {'a', 'later0', 'later1', 'later2'}


def test_most_of_the_home_gone_needs_a_yes(two):
    for n in range(30):
        write(two.here, f'f{n}', '1')
    two.run()
    for n in range(25):
        (two.there / f'f{n}').unlink()
    assert 'leave -NQ out' in two.run('syhdir -nq')
    assert len(tree(two.here)) == 30
    assert 'CAUTION: more than half' in two.run(answer='n')
    two.run()
    assert len(tree(two.here)) == 5


@pytest.mark.parametrize('stop', range(1, 19))
def test_a_node_that_goes_away_in_the_middle_costs_nothing(two, monkeypatch, stop):
    """Whatever the step at which it goes, the next run finishes the work."""
    for name in ('deleted', 'edited', 'both'):
        write(two.here, name, 'one')
    two.run()
    (two.here / 'deleted').unlink()
    write(two.there, 'edited', 'two', OLD + 5)
    write(two.here, 'both', 'mine', OLD + 9)
    write(two.there, 'both', 'theirs', OLD + 5)
    write(two.here, 'new', 'new')
    steps, real = [0], {}

    def cut(name):
        real[name] = getattr(os, name)

        def go(*args, **kw):
            if steps[0] >= 0 and any('node-9e00' in str(a) for a in args):
                steps[0] += 1
                if steps[0] >= stop:
                    raise OSError(5, 'Input/output error')
            return real[name](*args, **kw)

        monkeypatch.setattr(carry.os, name, go)

    for name in ('rename', 'replace', 'link', 'unlink', 'utime', 'chmod'):
        cut(name)
    monkeypatch.setattr(
        mount, 'problem_with', lambda node: 'it does not answer' if steps[0] >= stop else ''
    )
    out = two.run()
    assert 'No file is lost' in out and 'does not answer' in out
    texts = [*tree(two.here).values(), *tree(two.there).values()]
    assert {'two', 'mine', 'theirs', 'new'} <= set(texts)
    steps[0] = -1
    two.run()
    assert tree(two.here) == tree(two.there)
    kept = tree(two.here)
    assert kept == {'edited': 'two', 'both': 'mine', 'both.node_9e00': 'theirs', 'new': 'new'}


def test_a_node_that_goes_away_during_the_look_deletes_nothing(two, monkeypatch):
    write(two.here, 'sub/a', '1')
    two.run()
    real, gone = os.scandir, []

    def scandir(path):
        if 'node-9e00' in str(path) and str(path).endswith('sub'):
            gone.append(path)
            raise OSError(107, 'Transport endpoint is not connected')
        return real(path)

    monkeypatch.setattr(os, 'scandir', scandir)
    monkeypatch.setattr(mount, 'problem_with', lambda node: 'it does not answer' if gone else '')
    assert 'it does not answer' in two.run()
    assert tree(two.here) == {'sub/a': '1'}


def test_a_directory_that_cannot_be_read_is_left_alone(two, monkeypatch):
    write(two.here, 'sub/a', '1')
    two.run()
    real = os.scandir

    def scandir(path):
        if 'node-9e00' in str(path) and str(path).endswith('sub'):
            raise PermissionError(13, 'Permission denied')
        return real(path)

    with monkeypatch.context() as m:
        m.setattr(os, 'scandir', scandir)
        out = two.run()
    assert "sub  (can't be read on //node_9e00: permission denied)" in out
    assert tree(two.here) == {'sub/a': '1'}
    (two.here / 'sub/a').unlink()  # and it is still known from before
    two.run()
    assert tree(two.there) == {}


def test_a_file_saved_while_the_question_stands_is_not_overwritten(two, monkeypatch):
    write(two.here, 'a', 'one')
    two.run()
    write(two.here, 'a', 'two', OLD + 5)
    write(two.here, 'b', 'mine')

    def query(prompt):
        write(two.there, 'a', 'just now', OLD + 50)
        write(two.there, 'b', 'just now', OLD + 50)
        return 'y'

    with monkeypatch.context() as m:
        m.setattr(two.sh.shell, 'query', query)
        out = two.run()
    assert 'changed in the meantime' in out
    assert tree(two.there) == {'a': 'just now', 'b': 'just now'}
    two.run()
    assert tree(two.here) == tree(two.there)
    assert set(tree(two.here).values()) == {'just now', 'two', 'mine'}


def test_a_directory_and_a_file_of_one_name_are_left_alone(two):
    write(two.here, 'work', 'a file')
    write(two.there, 'work/a', 'in a directory')
    assert 'work  (a directory on one node' in two.run()
    assert tree(two.here) == {'work': 'a file'} and tree(two.there) == {'work/a': 'in a directory'}


def test_a_git_repository_is_carried_as_a_whole_or_not_at_all(two):
    write(two.here, 'proj/.git/HEAD', 'one')
    write(two.here, 'proj/a.c', 'one')
    two.run()
    assert tree(two.here) == tree(two.there)
    write(two.here, 'proj/.git/HEAD', 'two', OLD + 5)
    two.run()
    assert tree(two.there)['proj/.git/HEAD'] == 'two'
    write(two.here, 'proj/a.c', 'here', OLD + 9)
    write(two.there, 'proj/.git/HEAD', 'there', OLD + 9)
    write(two.here, 'other', 'x')
    out = two.run()
    assert 'proj  (a git repository that changed on both nodes' in out
    assert tree(two.there)['proj/a.c'] == 'one' and tree(two.here)['proj/.git/HEAD'] == 'two'
    assert tree(two.there)['other'] == 'x'


def test_links_are_copied_as_links_and_still_lead_there(two):
    write(two.here, 'a', '1')
    (two.here / 'inside').symlink_to(two.here / 'a')
    (two.here / 'outside').symlink_to('/etc/hosts')
    (two.here / 'page').symlink_to('https://idaios.org//x')
    (two.here / 'nowhere').symlink_to('not there')
    two.run()
    links = {k: v for k, v in tree(two.there).items() if k != 'a'}
    assert links == {
        'inside': 'a',
        'outside': '/etc/hosts',
        'page': 'https://idaios.org//x',
        'nowhere': 'not there',
    }
    assert 'The two homes are the same.' in two.run(answer='n')


# ------------------------------------------------------------------ mail
def message(top, number, subject, new=False):
    write(top, f'user_data/mail/{number}', f'From: grant\nSubject: {subject}\n\nhello\n')
    (top / 'user_data/mail/.new').mkdir(exist_ok=True)
    if new:
        (top / f'user_data/mail/.new/{number}').touch()


def mail(top):
    box = letters.Box(top / 'user_data/mail')
    return {box.message(n).subject: n in box.unread() for n in box.numbers()}


def test_mail_with_the_same_numbers_is_brought_together(two):
    message(two.here, 1, 'on the plane', new=True)
    message(two.here, 2, 'known to both', new=True)
    message(two.there, 1, 'from before')
    message(two.there, 7, 'known to both')
    write(two.there, 'user_data/mail/draft', 'To: grant\n')
    assert '1 message of your mail' in two.run()
    everything = {'on the plane': True, 'known to both': False, 'from before': False}
    assert mail(two.here) == mail(two.there) == everything
    assert (two.here / 'user_data/mail/draft').exists()
    (two.here / 'user_data/mail/1').unlink()  # MAIL -DELETE
    two.run()
    assert set(mail(two.here)) == set(mail(two.there)) == {'known to both', 'from before'}


# ------------------------------------------------------------------ which node
def test_the_node_has_to_be_named_once_if_there_are_several(two, tmp_path):
    peers.merge([record('32d8')])
    assert 'say which node' in two.run()
    two.run('syhdir //node_9e00')
    assert '//node_9e00' in two.run()
    assert 'no such node' in two.run('syhdir //node_7ffa')


def test_what_it_deletes_or_replaces_can_be_brought_back(two):
    write(two.here, 'plan', 'old')
    write(two.here, 'gone', 'x')
    write(two.there, 'mine', 'old')
    two.run()
    (two.here / 'gone').unlink()
    write(two.here, 'plan', 'newer', OLD + 50)
    write(two.there, 'mine', 'newer', OLD + 50)
    two.run()
    assert not (two.there / 'gone').exists()
    (day,) = (two.there / 'user_data/deleted').glob('20*')
    assert (day / 'gone').read_text() == 'x' and (day / 'plan').read_text() == 'old'
    two.sh(f'rbak {two.here}/mine -r')
    assert (two.here / 'mine').read_text() == 'old'
    assert 'user_data/deleted' not in two.run('syhdir -l')
