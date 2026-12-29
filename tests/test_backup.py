"""WBAK, RBAK and the nightly backup.  (Between simulated nodes: tests/two_nodes/nodes.sh.)"""

import json
import os
import re
import shutil
import subprocess
import time

import pytest

from test_network import net, record  # noqa: F401

from idaios.aegis.commands.backup import _date
from idaios.bak import BackupError, archive, nightly, tape
from idaios.mail import post
from idaios.net import mount, peers, remote


@pytest.fixture
def me(sh, tmp_path, monkeypatch):
    """The account grant, with a home of its own and a disk to back up to."""
    home = tmp_path / 'home/grant'
    home.mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('LOGNAME', 'grant')
    monkeypatch.setattr(nightly, 'TIMER', tmp_path / 'timer')
    (tmp_path / 'timer').touch()
    sh.shell.nd = str(home)
    return home


def write(top, **files):
    for name, text in files.items():
        p = top / name.replace('__', '/')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def tree(top):
    """Everything in a directory: contents, links and permissions."""
    return {
        str(p.relative_to(top)): (
            os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None,
            p.lstat().st_mode,
        )
        for p in top.rglob('*')
    }


# ------------------------------------------------------------------ there and back
def test_a_tree_there_and_back(sh, me, tmp_path):
    write(tmp_path, src__a='alpha', src__sub__b='beta' * 1000, src__empty='')
    (tmp_path / 'src/nothing').mkdir()
    (tmp_path / 'src/link').symlink_to('sub/b')
    (tmp_path / 'src/a').chmod(0o600)
    (tmp_path / 'src/big').write_bytes(os.urandom(3 << 20))
    (tmp_path / 'src' / os.fsdecode(b'odd\xff\nname')).write_text('x')
    os.utime(tmp_path / 'src/a', (1e9, 1e9))
    was = tree(tmp_path / 'src')
    out = sh('wbak src -dev tape -fid mine -l')
    assert sh.status == 0, sh.errors
    assert 'Number:   1' in out and 'File ID:  mine' in out and '(file) "src/a" written.' in out
    assert out.endswith('Write complete.  5 files saved, 3.1 MB.\n')
    shutil.rmtree(tmp_path / 'src')
    out = sh('rbak src -dev tape -pdt')
    assert sh.status == 0, sh.errors
    assert tree(tmp_path / 'src') == was
    assert os.stat(tmp_path / 'src/a').st_mtime == 1e9


def test_tar_can_read_it(sh, me, tmp_path):
    write(tmp_path, src__a='alpha', src__sub__b='beta')
    (tmp_path / 'src/big').write_bytes(os.urandom(3 << 20))
    sh('wbak src -dev tape')
    (tmp_path / 'out').mkdir()
    r = subprocess.run(
        ['tar', 'xzf', str(tmp_path / 'tape/0001.tar.gz'), '-C', str(tmp_path / 'out')],
        capture_output=True,
        text=True,
    )
    assert (r.returncode, r.stderr) == (0, '')
    assert tree(tmp_path / 'out/src') == tree(tmp_path / 'src')
    assert os.stat(tmp_path / 'tape').st_mode & 0o777 == 0o700
    assert os.stat(tmp_path / 'tape/0001.tar.gz').st_mode & 0o777 == 0o600


def test_to_a_file_and_through_a_pipe(sh, me, tmp_path):
    write(tmp_path, src__a='alpha', src__sub__b='beta')
    sh('wbak src -to one')
    assert (
        'src/backup_history' not in sh('rbak -index -from one')
        and (tmp_path / 'src/backup_history').exists()
    )
    sh('wbak src -to one')
    assert 'already exists' in sh.errors
    sh('wbak src -to one -r')
    assert (
        'Number' not in sh('rbak src/a -from one -as a2')
        and (tmp_path / 'a2').read_text() == 'alpha'
    )
    sh('wbak src -stdout | rbak src -as copy -stdin')
    assert sh.status == 0, sh.errors
    assert (tmp_path / 'copy/sub/b').read_text() == 'beta'
    sh('wbak src -stdout > two; rbak src/sub -as sub2 -stdin < two')
    assert (tmp_path / 'sub2/b').read_text() == 'beta'
    sh('wbak src -stdout')
    assert 'not text' in sh.errors
    write(tmp_path, notes='hello')
    sh('rbak -all -from notes')
    assert 'not a backup that WBAK wrote' in sh.errors


def test_a_backup_written_into_the_tree_leaves_itself_out(sh, me, tmp_path):
    write(tmp_path, src__a='alpha')
    sh('wbak src -to src/one -nhi; wbak src -stdout -nhi > src/two; wbak src -dev src/tape')
    assert sh.status == 0, sh.errors
    assert 'one' not in sh('rbak -index -nsla -from src/one')
    assert 'two' not in sh('rbak -index -nsla -from src/two')
    assert 'tape' not in sh('rbak -index -all -nsla -dev src/tape')


def test_incremental_by_backup_history(sh, me, tmp_path):
    write(tmp_path, src__a='alpha', src__b='beta')
    time.sleep(1.1)  # the history goes by whole seconds
    assert 'so this one is full' in sh('wbak src -to one -incr')
    old = time.time() - 60
    line = (tmp_path / 'src/backup_history').read_text()
    assert re.fullmatch(r'\d{4}/\d\d/\d\d \d\d:\d\d:\d\d UTC  full  \S+/one\n', line)
    time.sleep(1.1)
    write(tmp_path, src__b='changed', src__c='new')
    os.utime(tmp_path / 'src/c', (old, old))  # an old file that has just come here
    sh('wbak src -to two -incr -nhi')
    out = sh('rbak -index -lf -nsla -from two')
    assert {ln.split()[-1] for ln in out.splitlines()} == {'src/b', 'src/c', 'src/backup_history'}


def test_after_and_before(sh, me, tmp_path):
    write(tmp_path, src__a='alpha', src__b='beta')
    t = time.mktime((1987, 11, 19, 12, 0, 0, 0, 0, -1))
    os.utime(tmp_path / 'src/a', (t, t))
    sh('wbak src -dev tape -af 87/11/19.12:01; wbak src -dev tape -bef 87/11/19.12:01')
    assert [ln.split()[-1] for ln in sh('rbak -index -f 1 -lf -nsla -dev tape').splitlines()] == [
        'src/b'
    ]
    assert [ln.split()[-1] for ln in sh('rbak -index -f 2 -lf -nsla -dev tape').splitlines()] == [
        'src/a'
    ]
    assert _date('87/11/19.12.00') == t and _date('1987/11/19') == t - 43200
    assert _date('12:30') == time.mktime((*time.localtime()[:3], 12, 30, 0, 0, 0, -1))
    for bad in ('', '87/13/01', 'noon', '87/11/19.', '.12:00'):
        with pytest.raises(Exception, match='not a date'):
            _date(bad)


# ------------------------------------------------------------------ the tape
def test_incremental_on_a_tape(sh, me, tmp_path):
    write(tmp_path, src__a='alpha', src__b='beta', src__c='gone soon')
    assert 'so this one is full' in sh('wbak src -dev tape -incr')
    write(tmp_path, src__b='beta 2')
    (tmp_path / 'src/c').unlink()
    write(tmp_path, old='moved here')
    os.utime(tmp_path / 'old', (1e9, 1e9))
    os.rename(tmp_path / 'old', tmp_path / 'src/old')
    out = sh('wbak src -dev tape -incr -lf')
    assert '"src/b"' in out and '"src/old"' in out and '"src/a"' not in out
    assert 'after number 1' in out and out.endswith('2 files saved, 16 bytes; 1 not changed.\n')
    assert not (tmp_path / 'src/backup_history').exists()
    now = tree(tmp_path / 'src')
    shutil.rmtree(tmp_path / 'src')
    sh('rbak src -dev tape')  # as it was: with a, and without c
    assert tree(tmp_path / 'src') == now
    sh('rbak src/c -dev tape')  # the last backup that had it
    assert (tmp_path / 'src/c').read_text() == 'gone soon'
    sh('rbak src/b -as b1 -f 1 -dev tape')
    assert (tmp_path / 'b1').read_text() == 'beta'


def test_another_id_or_a_lost_backup_starts_afresh(sh, me, tmp_path):
    write(tmp_path, src__a='alpha')
    sh('wbak src -dev tape')
    assert 'so this one is full' in sh('wbak src -dev tape -incr -fid other')
    assert 'after number 1' in sh('wbak src -dev tape -incr')
    os.unlink(tmp_path / 'tape/0001.tar.gz')
    assert 'so this one is full' in sh('wbak src -dev tape -incr')
    sh('rbak src/a -as a1 -f 3 -dev tape')
    assert 'backup 1, which holds part of this, is gone' in sh.errors


def test_listing_the_tape_and_the_versions_of_a_file(sh, me, tmp_path):
    write(tmp_path, src__a='1', src__b='b')
    sh('wbak src -dev tape')
    sh('wbak src -dev tape -incr')
    write(tmp_path, src__a='222')
    sh('wbak src -dev tape -incr')
    out = sh('rbak -index -dev tape')
    assert [ln.split()[0] for ln in out.splitlines()[3:]] == [
        '1',
        '2',
        '3',
    ] and 'incremental' in out
    out = sh('rbak -index src/a -dev tape')
    rows = [ln.split() for ln in out.splitlines() if re.match(r' +\d', ln)]
    assert [(r[0], r[-1]) for r in rows] == [('3', '3'), ('1', '1')]
    assert 'RBAK src/a -F 3 -AS' in out
    assert '(dir)' in sh('rbak -index src -dev tape')


def test_nothing_on_a_tape_is_written_over(sh, me, tmp_path):
    write(tmp_path, src__a='1')
    sh('wbak src -dev tape')
    sh('wbak src -dev tape -f 1')
    assert 'nothing on it is written over' in sh.errors
    sh('wbak src -dev tape -f 5; wbak src -dev tape -f end')
    assert tape.Tape(str(tmp_path / 'tape'), 'tape').numbers() == [1, 5, 6]
    sh('wbak src -dev src')
    assert 'other things in that folder' in sh.errors
    sh('rbak src -dev src')
    assert 'not a backup tape' in sh.errors


def test_an_unfinished_backup_does_not_count(sh, me, tmp_path, monkeypatch):
    write(tmp_path, src__a='1')
    sh('wbak src -dev tape')
    monkeypatch.setattr(
        tape, '_settle', lambda raw: (_ for _ in ()).throw(OSError(28, 'No space left on device'))
    )
    sh('wbak src -dev tape')
    assert 'No space left on device' in sh.errors and sh.status
    assert sorted(os.listdir(tmp_path / 'tape')) == ['0001.index.gz', '0001.tar.gz', 'tape_label']
    (tmp_path / 'tape/0002.tar.gz').touch()  # the power went between the two
    t = tape.Tape(str(tmp_path / 'tape'), 'tape')
    assert t.numbers() == [1] and t.next() == 3


def test_damage_is_noticed(sh, me, tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src/big').write_bytes(os.urandom(2 << 20))
    sh('wbak src -dev tape')
    f = tmp_path / 'tape/0001.tar.gz'
    data = bytearray(f.read_bytes())
    data[len(data) // 2] ^= 255
    f.write_bytes(data)
    sh('rbak src/big -as big2 -dev tape')
    assert 'damaged' in sh.errors and sh.status and not (tmp_path / 'big2').exists()
    sh('rbak src -r -dev tape')
    assert 'nothing was replaced' in sh.errors and (tmp_path / 'src/big').stat().st_size == 2 << 20
    assert sorted(os.listdir(tmp_path)) == ['home', 'src', 'tape', 'timer']
    f.write_bytes(data[: 1 << 20])
    sh('rbak src/big -as big2 -dev tape')
    assert 'damaged' in sh.errors and not (tmp_path / 'big2').exists()


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read everything')
def test_a_file_that_cannot_be_read(sh, me, tmp_path):
    write(tmp_path, src__a='1', src__b='2')
    (tmp_path / 'src/a').chmod(0)
    sh('wbak src -dev tape')
    assert '"src/a" - Permission denied' in sh.errors and sh.status == 2


def test_a_file_that_changes_while_it_is_saved(sh, me, tmp_path, monkeypatch):
    write(tmp_path, src__a='x' * 100, src__b='after')
    real = archive._Source.read

    def shrinking(self, n):
        if self.start is None and self.left == 100:
            os.truncate(tmp_path / 'src/a', 40)
        return real(self, n)

    monkeypatch.setattr(archive._Source, 'read', shrinking)
    sh('wbak src -dev tape')
    assert 'changed while it was being saved' in sh.errors and sh.status == 2
    monkeypatch.undo()
    monkeypatch.setenv('HOME', str(me))
    sh('rbak src -as back -dev tape')
    assert (tmp_path / 'back/b').read_text() == 'after'
    assert '"src/a"' in sh('wbak src -dev tape -incr -lf')  # not trusted: saved again


# ------------------------------------------------------------------ what is on disk already
@pytest.fixture
def both(sh, me, tmp_path):
    """On the tape: a, b and sub/c.  On disk: another a, no b, and new."""
    write(tmp_path, src__a='saved', src__b='saved', src__sub__c='saved')
    sh('wbak src -dev tape')
    write(tmp_path, src__a='mine', src__new='mine')
    (tmp_path / 'src/b').unlink()
    return lambda: {
        str(p.relative_to(tmp_path / 'src')): p.read_text()
        for p in (tmp_path / 'src').rglob('*')
        if p.is_file()
    }


def test_create_mode(sh, both):
    sh('rbak src -dev tape')
    assert '"src" - already exists' in sh.errors.replace(os.getcwd() + '/', '') and sh.status
    assert both() == {'a': 'mine', 'new': 'mine', 'sub/c': 'saved'}


def test_replace_mode(sh, both, tmp_path):
    sh('rbak src -dev tape -r')
    assert sh.status == 0 and both() == {'a': 'saved', 'b': 'saved', 'sub/c': 'saved'}
    assert sorted(os.listdir(tmp_path)) == ['home', 'src', 'tape', 'timer']
    write(tmp_path, src__a='mine')
    out = sh('rbak src/a -dev tape -r -l')
    assert both()['a'] == 'saved' and '/src/a" restored.' in out


def test_merge_modes(sh, both):
    assert 'left as they were' in sh('rbak src -dev tape -md')
    assert sh.status == 0 and both() == {'a': 'mine', 'b': 'saved', 'new': 'mine', 'sub/c': 'saved'}
    sh('rbak src -dev tape -ms')
    assert sh.status == 0 and both() == {
        'a': 'saved',
        'b': 'saved',
        'new': 'mine',
        'sub/c': 'saved',
    }


def test_a_link_on_disk_does_not_lead_a_restore_elsewhere(sh, both, tmp_path):
    write(tmp_path, other__c='not to be touched')
    shutil.rmtree(tmp_path / 'src/sub')
    (tmp_path / 'src/sub').symlink_to(tmp_path / 'other')
    sh('rbak src -dev tape -md')
    assert (tmp_path / 'other/c').read_text() == 'not to be touched'
    sh('rbak src -dev tape -ms')
    assert (tmp_path / 'other/c').read_text() == 'not to be touched'
    assert (
        not (tmp_path / 'src/sub').is_symlink() and (tmp_path / 'src/sub/c').read_text() == 'saved'
    )


def test_rights(sh, me, tmp_path):
    write(tmp_path, src__key='secret')
    (tmp_path / 'src/key').chmod(0o600)
    sh('wbak src -dev tape; rbak src/key -as k1 -dev tape; rbak src/key -as k2 -dacl -dev tape')
    mask = os.umask(0)
    os.umask(mask)
    assert (tmp_path / 'k1').stat().st_mode & 0o777 == 0o600
    assert (tmp_path / 'k2').stat().st_mode & 0o777 == 0o666 & ~mask


def test_usage(sh, me, tmp_path):
    write(tmp_path, src__a='1')
    for line, why in (
        ('wbak src', 'no backup tape is set'),
        ('wbak', 'say what to back up'),
        ('wbak nosuch -dev t', 'not found'),
        ('wbak src -full -incr -dev t', "don't go together"),
        ('wbak src -to a -dev t', "don't go together"),
        ('rbak -dev t', 'name what to restore'),
        ('rbak src -all -dev t', 'name what to restore'),
        ('rbak -as x -dev t', 'goes after a name'),
        ('rbak src/?* -dev t', 'no wildcards'),
        ('rbak src -dev nosuch', 'no backup tape there'),
        ('backup -at 3:00', 'needs -ON'),
        ('backup -now', 'not set up yet'),
    ):
        sh(line)
        assert why in sh.errors and sh.status, line


# ------------------------------------------------------------------ every night
def test_when_a_backup_is_due():
    at = lambda *t: time.mktime((*t, 0, 0, 0, -1))
    s = nightly.DEFAULTS  # 02:00, in full on Sunday.  2026-12-27 is a Sunday
    assert nightly.due(s, {}, at(2026, 12, 28, 12, 0)) == 'full'
    full = {'full': at(2026, 12, 27, 2, 5), 'last': at(2026, 12, 27, 2, 5)}
    assert nightly.due(s, full, at(2026, 12, 28, 1, 59)) == ''
    assert nightly.due(s, full, at(2026, 12, 28, 2, 0)) == 'incr'
    assert nightly.due(s, full | {'last': at(2026, 12, 28, 9, 0)}, at(2026, 12, 28, 23, 0)) == ''
    week = full | {'last': at(2027, 1, 2, 2, 5)}
    assert nightly.due(s, week, at(2027, 1, 3, 1, 0)) == ''
    assert nightly.due(s, week, at(2027, 1, 3, 2, 0)) == 'full'
    assert nightly.due(s, week, at(2027, 1, 20, 12, 0)) == 'full'  # back after a long time away


@pytest.fixture
def every_night(sh, me, tmp_path, monkeypatch):
    """The nightly backup of grant's home to a disk, and a clock to turn."""
    write(me, notes='one', user_data__x='x', **{'.cache__junk': 'junk', '.ssh__key': 'key'})
    clock = {'now': time.time()}
    monkeypatch.setattr(nightly.time, 'time', lambda: clock['now'])
    sh(f'backup -on -to {tmp_path}/disk')
    assert sh.status == 0, sh.errors
    return clock


def test_every_night(every_night, sh, me, tmp_path):
    assert 'same disk' in sh(f'backup -on -to {tmp_path}/disk')
    assert 'none yet' in sh('backup') and 'due now' in sh('backup')
    assert 'backup 1 is made' in nightly.tick()
    assert nightly.tick() == ''
    out = sh('rbak -index -all')
    assert 'notes' in out and '/.ssh/key' in out and 'junk' not in out
    write(me, notes='two')
    every_night['now'] += 86400
    assert 'backup 2 is made' in nightly.tick()
    out = sh('backup')
    assert 'Last:' in out and 'due now' not in out and 'Trouble' not in out
    sh('rbak ~/notes -f 1 -as ~/notes.old; rbak ~/notes -r')
    assert (me / 'notes.old').read_text() == 'one' and (me / 'notes').read_text() == 'two'
    (me / 'notes').unlink()
    sh('rbak ~ -r')
    assert 'a whole home is not replaced' in sh.errors
    sh('rbak ~ -md')
    assert sh.status == 0 and (me / 'notes').read_text() == 'two'


def test_old_ones_go(every_night, sh, tmp_path):
    sh('backup -on -keep 2')
    for _ in range(22):
        nightly.tick()
        every_night['now'] += 86400
    labels = tape.Tape(str(tmp_path / 'disk'), '').labels()
    assert [lb['kind'] for lb in labels].count('full') == 2 and labels[0]['kind'] == 'full'
    assert 8 <= len(labels) <= 14
    sh('rbak ~ -as all')
    assert sh.status == 0, sh.errors


def test_away_and_back(every_night, sh, me, tmp_path):
    nightly.tick()
    (tmp_path / 'disk').rename(tmp_path / 'unplugged')
    every_night['now'] += 86400
    assert 'no backup tape there' in nightly.tick()
    assert not (tmp_path / 'disk').exists()  # it doesn't start another in its place
    assert 'Waiting:' in sh('backup') and 'No new mail' in sh('mail')
    every_night['now'] += 7 * 86400
    nightly.tick()
    nightly.tick()
    assert sh('mail').count('No backup for a week') == 1
    (tmp_path / 'unplugged').rename(tmp_path / 'disk')
    assert 'backup 2 is made' in nightly.tick()
    assert 'Waiting' not in sh('backup')


def test_trouble_is_told_once_and_tried_again(every_night, sh, monkeypatch):
    def full(*a, **k):
        tries.append(1)
        raise BackupError('cannot write the backup: No space left on device')

    tries = []
    with monkeypatch.context() as m:
        m.setattr(tape.Tape, 'write', full)
        nightly.tick()
        nightly.tick()
        assert len(tries) == 1  # not every quarter of an hour
        every_night['now'] += 3601
        nightly.tick()
        assert len(tries) == 2
    assert sh('mail').count('did not work') == 1
    assert 'Trouble: cannot write the backup: No space left' in sh('backup')
    every_night['now'] += 3601
    assert 'is made' in nightly.tick() and 'Trouble' not in sh('backup')


def test_settings_from_another_node_do_not_count(every_night, sh, monkeypatch):
    monkeypatch.setenv('IDAIOS_NODE_ID', '32d8')  # grant's home was restored there
    assert nightly.tick() == '' and 'There is no nightly backup' in sh('backup')


def test_what_was_cut_off_is_swept_up(every_night, sh, tmp_path):
    for name, age in (('0001.tar.gz.part', 3600), ('0002.tar.gz.part', 5)):
        (tmp_path / 'disk' / name).touch()
        os.utime(tmp_path / 'disk' / name, (every_night['now'] - age,) * 2)
    assert 'backup 3 is made' in nightly.tick()
    assert sorted(os.listdir(tmp_path / 'disk')) == [
        '0002.tar.gz.part',
        '0003.index.gz',
        '0003.tar.gz',
        'tape_label',
    ]


def test_only_one_at_a_time(every_night, sh):
    with nightly._alone():
        assert 'a backup is being made' in sh('backup')
        sh('backup -now')
        assert 'being made already' in sh.errors
    assert 'Making backup 1, full' in sh('backup -now')
    assert 'Making backup 2, incremental' in sh('backup -now')
    assert 'Making backup 3, full' in sh('backup -now -full')


def test_skipping_and_turning_off(every_night, sh, me):
    write(me, models__big='big')
    sh('backup -skip ~/models')
    sh('backup -now')
    assert 'models' not in sh('rbak -index -all') and 'Skipped:' in sh('backup')
    sh('backup -nskip ~/models; backup -now')
    assert 'models/big' in sh('rbak -index -all')
    sh('backup -off')
    every_night['now'] += 86400
    assert nightly.tick() == '' and 'which is off' in sh('backup')
    settings = json.loads((me / 'user_data/backup/settings').read_text())
    assert settings['to'] and not settings['on']


def test_settings(sh, me, tmp_path):
    assert 'There is no nightly backup' in sh('backup')
    out = sh(f'backup -on -to {tmp_path}/disk -at 9:30 -day wed -keep 6')
    assert '09:30 each night, a full one on Wednesday' in out and '6 full backups' in out
    out = sh('backup -on -at 22:00')
    assert '22:00 each night, a full one on Wednesday' in out
    for bad in ('-at 25:00', '-at noon', '-day t', '-keep 0', '-to //node_beef'):
        sh(f'backup -on {bad}')
        assert sh.status, bad
    (tmp_path / 'timer').unlink()
    assert 'install.sh again' in sh('backup')


def test_the_other_node_is_the_tape(sh, me, net, tmp_path, monkeypatch):  # noqa: F811
    write(me, notes='one')
    asked = []

    def sha256sum(nid, argv):  # as it is worked out on the other node
        asked.append((nid, argv[0]))
        return [argv[0], f'{tmp_path}/net/node-{nid}{argv[1]}']

    monkeypatch.setattr(remote, 'ssh', sha256sum)
    out = sh('backup -on')
    assert re.search(r'To: +//node_9e00/local_user/grant/backup/node_7ffa\n', out), sh.errors
    assert 'is made' in nightly.tick() and asked == [('9e00', 'sha256sum')]
    assert (tmp_path / 'net/node-9e00/home/grant/backup/node_7ffa/0001.tar.gz').exists()
    monkeypatch.setattr(remote, 'ssh', lambda nid, argv: ['echo', '0' * 64])
    sh('backup -now')
    assert 'did not arrive whole' in sh.errors
    monkeypatch.setattr(
        mount,
        'ensure',
        lambda nid: (_ for _ in ()).throw(peers.NetError(f'//node_{nid} does not answer')),
    )
    sh('backup -now')
    assert 'does not answer' in sh.errors and 'Waiting: ' in sh('backup')
    peers.merge([record('4e0')])
    sh('backup -on -to node_beef')
    assert 'no such node' in sh.errors


def test_mail_stays_out_of_the_way(every_night, monkeypatch):
    monkeypatch.setattr(post, 'send', lambda *a: (_ for _ in ()).throw(OSError('no')))
    monkeypatch.setattr(
        tape.Tape, 'write', lambda *a, **k: (_ for _ in ()).throw(BackupError('no'))
    )
    assert nightly.tick() == 'no'


# what the system was called when it was written
@pytest.mark.parametrize('name', ['DN2026', 'Idaios', 'IdaiOS'])
def test_an_old_tape_is_a_tape(tmp_path, name):
    (tmp_path / tape.LABEL).write_text(f'{name} backup tape\n\nand so on\n')
    assert tape.is_tape(str(tmp_path))
