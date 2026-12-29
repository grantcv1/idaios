"""LLKOB, LKOB and ULKOB on real locks, and SALVOL on images of disks."""

import fcntl
import io
import os
import signal
import subprocess
import sys

import pytest

from idaios.aegis.commands import locks, salvol
from idaios.aegis.shell import ERROR, FALSE, OK

HOLDER = """
import fcntl, signal, sys
f = open(sys.argv[1])
fcntl.flock(f, fcntl.LOCK_EX if sys.argv[2] == 'w' else fcntl.LOCK_SH)
print('locked', flush=True)
signal.pause()
"""


@pytest.fixture
def hold():
    """Lock a file from another process."""
    running = []

    def start(path, use='w'):
        p = subprocess.Popen(
            [sys.executable, '-c', HOLDER, str(path), use], stdout=subprocess.PIPE, text=True
        )
        running.append(p)
        assert p.stdout.readline() == 'locked\n'
        return p

    yield start
    for p in running:
        p.kill()
        p.wait()
        p.stdout.close()


@pytest.fixture(autouse=True)
def nothing_locked():
    yield
    for fd, _ in locks._ours.values():
        os.close(fd)
    locks._ours.clear()


def answer(sh, text):
    sh.shell.tty_in = sh.shell.stdin = io.StringIO(text)


def rows(text, name):
    return [line.split() for line in text.splitlines() if line.endswith(f'/{name}')]


def test_llkob_shows_who_locks_what(sh, files, hold):
    top = files(susan='x', mary='y')
    w, r = hold(top / 'susan'), hold(top / 'mary', 'r')
    text = sh('llkob')
    assert text.splitlines()[1].split() == ['USE', 'CONSTRAINT', 'NODE', 'NODE', 'PROCESS', 'FILE']
    (susan,), (mary,) = rows(text, 'susan'), rows(text, 'mary')
    assert susan[:5] == ['W', 'nR_xor_1W', '7ffa', '7ffa', str(w.pid)]
    assert mary[0] == 'R' and mary[4] == str(r.pid)
    assert not rows(sh('llkob -r'), 'susan')
    count = sh('llkob -c').split()
    assert count[0] == 'locked:' and int(count[1]) >= 2 and count[1] == count[3]


def test_a_file_on_another_node_is_a_remote_lock(sh, monkeypatch):
    monkeypatch.setattr(locks, 'NET_MOUNTS', '/net')
    monkeypatch.setattr(locks, 'find_node', lambda host: type('Node', (), {'id': host[5:]}))
    monkeypatch.setattr(
        locks,
        'all_locks',
        lambda: [locks.Lock('R', 1, '/net/node-32d8/tmp/far'), locks.Lock('W', 1, '/tmp/near')],
    )
    assert sh('llkob -count') == 'locked: 2 -- 1 local, 1 remote; 2 locally locked, 0 remotely\n'
    text = sh('llkob -remote')
    assert '32d8' in text and '/tmp/near' not in text


def test_lkob_and_ulkob(sh, files):
    susan = files(susan='x') / 'susan'

    def free():
        with open(susan) as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
            return True

    sh('lkob susan -w')
    assert sh.status == OK and not free()
    assert rows(sh('llkob'), 'susan')[0][0] == 'W'
    sh('lkob susan')
    assert 'already locked' in sh.errors
    sh('lkob susan -w2r')
    assert rows(sh('llkob'), 'susan')[0][0] == 'R'
    sh('ulkob susan -w')
    assert 'not for writing' in sh.errors and not free()
    assert sh('ulkob susan -l') == '"susan" unlocked.\n' and free()
    sh('ulkob susan')
    assert sh.status == ERROR and 'not locked by this shell' in sh.errors


def test_a_lock_held_elsewhere_is_in_the_way(sh, files, hold):
    p = hold(files(susan='x') / 'susan', 'r')
    sh('lkob susan -w')
    assert f'locked by process {p.pid}' in sh.errors
    sh('lkob susan; lkob susan -r2w')
    assert f'locked by process {p.pid}' in sh.errors
    assert [row[0] for row in rows(sh('llkob'), 'susan') if row[4] == str(os.getpid())] == ['R']


def test_ulkob_never_ends_a_process_without_a_yes(sh, files, hold):
    p = hold(files(susan='x') / 'susan')
    sh('ulkob susan')
    assert str(p.pid) in sh.errors and p.poll() is None
    for said in ('n\n', '', 'q\n'):
        answer(sh, said)
        sh('ulkob susan -f')
        assert sh.status == ERROR and 'End it ?' in sh.errors and p.poll() is None
    answer(sh, 'y\n')
    sh('ulkob susan -f')
    assert sh.status == OK and p.wait(5) == -signal.SIGTERM


def test_ulkob_keeps_what_idaios_runs_under(sh, files, monkeypatch):
    files(susan='x')
    monkeypatch.setattr(locks, '_others', lambda path: [locks.Lock('W', os.getppid(), path)])
    monkeypatch.setattr(os, 'kill', lambda *a: pytest.fail('it must not be ended'))
    sh('ulkob susan -f')
    assert sh.status == ERROR and 'IdaiOS itself' in sh.errors and 'End it' not in sh.errors


needs_ext4 = pytest.mark.skipif(not salvol._tool('mkfs.ext4'), reason='no e2fsprogs')
needs_fat = pytest.mark.skipif(
    not salvol._tool('mkfs.vfat') or not salvol._tool('fsck.fat'), reason='no dosfstools'
)


def image(path, kind='ext4'):
    with open(path, 'wb') as f:
        f.truncate(8 << 20)
    subprocess.run([salvol._tool(f'mkfs.{kind}'), str(path)], check=True, capture_output=True)
    return path


def damage(path):
    """Take a directory away behind the file system's back."""
    subprocess.run(
        [salvol._tool('debugfs'), '-w', '-R', 'clri lost+found', str(path)],
        check=True,
        capture_output=True,
    )


@needs_ext4
def test_salvol_looks_and_asks_before_it_repairs(sh, tmp_path):
    disk = image(tmp_path / 'disk.img')
    assert sh('salvol disk.img').endswith('disk.img is in order.\n') and sh.status == OK
    damage(disk)
    before = disk.read_bytes()
    assert 'Nothing was changed.' in sh('salvol disk.img -v') and sh.status == FALSE
    assert 'Repair it' not in sh.errors
    answer(sh, 'n\n')
    sh('salvol disk.img')
    assert 'Repair it ?' in sh.errors and disk.read_bytes() == before
    answer(sh, 'y\n')
    assert sh('salvol disk.img').endswith('disk.img is repaired.\n') and sh.status == OK
    assert sh('salvol disk.img').endswith('in order.\n')


@needs_fat
def test_salvol_knows_fat(sh, tmp_path):
    disk = image(tmp_path / 'card.img', 'vfat')
    assert sh('salvol card.img').endswith('in order.\n')
    with open(disk, 'r+b') as f:  # the first of the two tables no longer matches the other
        f.seek(14)
        f.seek(int.from_bytes(f.read(2), 'little') * 512 + 100)
        f.write(b'\xff\xff')
    answer(sh, 'y\n')
    assert sh('salvol card.img').endswith('repaired.\n')


@needs_ext4
def test_salvol_leaves_a_volume_in_use_alone(sh, tmp_path, monkeypatch):
    image(tmp_path / 'disk.img')
    monkeypatch.setattr(salvol, 'in_use', lambda path: 'mounted on /mnt')
    monkeypatch.setattr(sh.shell, 'run_linux', lambda *a: pytest.fail('nothing may be run'))
    sh('salvol disk.img')
    assert sh.status == ERROR and 'mounted on /mnt' in sh.errors


def test_salvol_sees_a_mounted_device(monkeypatch, tmp_path):
    with open('/proc/self/mountinfo') as f:
        number, place = f.readline().split()[2:5:2]
    major, minor = map(int, number.split(':'))
    monkeypatch.setattr(
        salvol.os,
        'stat',
        lambda path: os.stat_result(
            (0o060600, 0, 0, 1, 0, 0, 0, 0, 0, 0), {'st_rdev': os.makedev(major, minor)}
        ),
    )
    assert salvol.in_use('/dev/x') == f'mounted on {place}'


def test_salvol_offers_a_list(sh, monkeypatch):
    monkeypatch.setattr(
        salvol,
        '_output',
        lambda *argv: (
            """{"blockdevices": [
        {"path": "/dev/sda", "size": "29G", "fstype": null, "label": null, "mountpoints": [null], "children": [
            {"path": "/dev/sda1", "size": "1G", "fstype": "vfat", "label": "BOOT", "mountpoints": ["/boot"]},
            {"path": "/dev/sda2", "size": "28G", "fstype": "ext4", "label": null, "mountpoints": [null]}]}]}"""
        ),
    )
    answer(sh, '\n')
    text = sh('salvol')
    assert '1  /dev/sda1' in text and 'mounted on /boot' in text and 'not mounted' in text
    assert 'nothing checked' in sh.errors
    answer(sh, '9\n')
    sh('salvol')
    assert 'no such number' in sh.errors


def test_salvol_wants_a_volume(sh, files):
    files(notes='just text')
    sh('salvol notes')
    assert 'no file system' in sh.errors
    sh('salvol /')
    assert 'not a volume' in sh.errors
