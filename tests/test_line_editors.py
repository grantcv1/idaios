"""ED and EDSTR."""

import io

import pytest

from idaios.aegis.shell import Shell


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'poem').write_text('one\ntwo\nthree\nfour\nfive\n')

    def go(line, typed=''):
        out, err = io.StringIO(), io.StringIO()
        sh = Shell(io.StringIO(typed), out, err)
        status = sh.run_toplevel(line)
        return out.getvalue(), err.getvalue(), status

    return go


def ed(run, typed, name='poem'):
    return run(f'ed -n {name}', typed)[0].splitlines()


# ------------------------------------------------------------------ ED
@pytest.mark.parametrize(
    'typed, said',
    [
        ('1,$p', ['one', 'two', 'three', 'four', 'five']),
        ('2\n\n+2', ['two', 'three', 'five']),
        ('$-1', ['four']),
        ('/o/', ['one']),  # round from the last line
        ('1\n\\f\\', ['one', 'five']),
        ('1;/f/p', ['one', 'two', 'three', 'four']),
        ('3=', ['3']),
        ('3=p', ['3', 'three']),
        ('2,3dp\n1,$p', ['four', 'one', 'four', 'five']),
        ('1k$p', ['one']),
        ('1m$\n1,$p', ['two', 'three', 'four', 'five', 'one']),
        ('4,5m0p\n1,$p', ['five', 'four', 'five', 'one', 'two', 'three']),
        ('1,$s/o/0/gp', ['f0ur']),
        ('2S,t,T,P', ['Two']),
        ('3s/e/(&)/g\n.', ['thr(e)(e)']),
        ('3s/{thr}ee/@1ow/p', ['throw']),
        ('2s/w/@n/\n1,3p', ['one', 't', 'o']),
        ('2s/@n//\n1,2p', ['one', 'twothree']),
        ('g/o/s/o/0/@\ns/$/!/\n1,$p', ['0ne!', 'tw0!', 'three', 'f0ur!', 'five']),
        ('x/o/d\n1,$p', ['one', 'two', 'four']),
        ('g/%/m0\n1,$p', ['five', 'four', 'three', 'two', 'one']),
        ('g/o/', ['one', 'two', 'four']),
        ('1a\nnew\n.\n1,3p', ['one', 'new', 'two']),
        ('1i\nnew\n.\n1,2p', ['new', 'one']),
        ('2,4c\nnew\n.\n1,$p', ['one', 'new', 'five']),
        ('0a\nnew\n.\n1p', ['new']),
        ('# nothing\n1p', ['one']),
        ('1b2\n4b-', ['one', 'two', 'three', 'four']),
        ('4b.3', ['three', 'four', 'five']),
        ('1,2w $1\n$r $1\n$p', ['two']),
    ],
)
def test_ed(run, typed, said):
    assert ed(run, typed + '\n') == said


@pytest.mark.parametrize(
    'typed', ['9p', '/zebra/', '1s/zebra/x/', '3,1p', '1,3m2', 'z', 'r', 's//x/']
)
def test_ed_answers_with_a_question_mark(run, typed):
    name = '' if typed == 'r' else 'poem'
    assert ed(run, typed + '\n', name)[0].startswith('?')


def test_ed_counts_and_writes(run, tmp_path):
    out, err, _ = run('ed poem', '$d\nw\nr poem\nw new\nq\nq\n')
    assert out.splitlines()[:4] == ['5', '4', '4', '8']
    assert (tmp_path / 'poem').read_text() == 'one\ntwo\nthree\nfour\n'
    assert (tmp_path / 'new').read_text().count('\n') == 8
    assert not err


def test_ed_reminds_once_of_what_is_not_written(run, tmp_path):
    out, err, _ = run('ed -n poem', '1d\nq\nq\n')
    assert out.count('?') == 1 and not err
    _, err, status = run('ed -n poem', '1d\n')
    assert 'not written' in err and status
    assert (tmp_path / 'poem').read_text().startswith('one')


def test_ed_makes_a_new_file(run, tmp_path):
    out = ed(run, 'a\nhello\n.\nw\nf\nq\n', 'fresh')
    assert out[0].startswith('?  "') and out[1:] == ['fresh']
    assert (tmp_path / 'fresh').read_text() == 'hello\n'


def test_ed_keeps_rights_links_and_strange_bytes(run, tmp_path):
    f = tmp_path / 'bin'
    f.write_bytes(b'caf\xe9\nx\n')
    f.chmod(0o750)
    (tmp_path / 'link').symlink_to('bin')
    ed(run, '2d\nw\nq\n', 'link')
    assert f.read_bytes() == b'caf\xe9\n'
    assert f.stat().st_mode & 0o777 == 0o750 and (tmp_path / 'link').is_symlink()


# ------------------------------------------------------------------ EDSTR
@pytest.mark.parametrize(
    'args, said',
    [
        ('s/o/0/', '0ne tw0 three f0ur five'),
        ('-e s/e/E/g -e /t/d', 'onE four fivE'),
        ('2,3d', 'one four five'),
        ("'$d'", 'one two three four'),
        ('/two/,/four/d', 'one five'),
        ('/two/+1d', 'one two four five'),
        ("'/three/,$d'", 'one two'),
        ('-n /o/p', 'one two four'),
        ('-n 2=p', '2 two'),
        ('-n s/f/F/p', 'Four Five'),
        ("-e 's/w/@n/' -e 3d", 'one t o four five'),
        ("'2s/@n/ /'", 'one two three four five'),
        ("-e '1,2w $1' -e '4r $1'", 'one two three four one two five'),
    ],
)
def test_edstr(run, args, said):
    out, err, _ = run(f'edstr {args} poem')
    assert not err and out.split() == said.split()


def test_edstr_with_files(run, tmp_path):
    (tmp_path / 'add').write_text('extra\n')
    (tmp_path / 'cmds').write_text('# a comment\n1i\ntop\n.\n$a\nend\n.\n5c\nlast\n.\n0r add\n')
    out, err, _ = run('edstr -f cmds -e s/o/0/ poem')
    assert not err
    assert out.split() == 'extra top 0ne tw0 three f0ur last end'.split()
    out, err, _ = run('edstr -n -e "/o/w found" -e "/v/w found" poem')
    assert not out and (tmp_path / 'found').read_text() == 'one\ntwo\nfour\nfive\n'


def test_edstr_in_a_pipe_and_over_several_files(run):
    assert run('catf poem | edstr 2,4d')[0] == 'one\nfive\n'
    assert run('edstr -n 6p poem poem')[0] == 'one\n'


@pytest.mark.parametrize('args', ['', '-e', 'a poem', 'z poem', 'r poem', '.p poem', 's/[/x/ poem'])
def test_edstr_refuses(run, args):
    _, err, status = run(f'edstr {args}')
    assert err.startswith('?(edstr)') and status


# ------------------------------------------------------------------ STCODE
@pytest.mark.parametrize(
    'args, said, status',
    [
        ('80001', 'disk not ready (OS/disk manager)', 0),
        ('16#000E0007', 'name not found (OS/naming server)', 0),
        ('0', 'no error', 0),
        ('8ffff', 'error FFFF, which STCODE has no words for (OS/disk manager)', 1),
        ('ffff0001', 'unknown status code FFFF0001', 1),
        ('-linux 2', 'No such file or directory (ENOENT)', 0),
    ],
)
def test_stcode(run, args, said, status):
    out, _, st = run(f'stcode {args}')
    assert out == said + '\n' and st == status


def test_stcode_refuses_what_is_no_number(run):
    assert 'not a hexadecimal' in run('stcode zebra')[1]
