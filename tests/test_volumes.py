"""MTVOL and DMTVOL: on images of disks, and on made-up disks and drives."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from idaios import volumes, wsl
from idaios.aegis import names
from idaios.aegis.commands import mtvol
from idaios.aegis.shell import ERROR, FALSE, OK, Arg
from idaios.ask import gate


def _can_mount():
    """Only as root, or on GitHub: nobody's tests should ask for a password."""
    if not shutil.which('mkfs.ext4') or not (os.geteuid() == 0 or os.environ.get('CI')):
        return False
    sudo = ['sudo', '-n'] if os.geteuid() else []
    return not subprocess.run([*sudo, 'losetup', '-f'], capture_output=True).returncode


needs_mount = pytest.mark.skipif(not _can_mount(), reason='mounting takes root')


@pytest.fixture(autouse=True)
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(volumes, 'CATALOG', tmp_path / 'etc' / 'volumes')
    return volumes.CATALOG


@pytest.fixture
def disk(sh, tmp_path):
    """An image that is dismounted at the end, whatever happens."""
    path = tmp_path / 'disk.img'
    with open(path, 'wb') as f:
        f.truncate(4 << 20)
    # without a checksum a test can write into the first block
    subprocess.run(['mkfs.ext4', '-q', '-O', '^metadata_csum', str(path)], check=True)
    yield path
    for where in volumes.mounts():
        if where.startswith(f'{tmp_path}/'):
            subprocess.run([*(['sudo'] if os.geteuid() else []), 'umount', '-l', where])


# ------------------------------------------------------------------ on real images
@needs_mount
def test_a_volume_keeps_its_name_until_dmtvol_takes_it(sh, disk, tmp_path):
    entry = tmp_path / 'floppy'
    assert sh('mtvol disk.img floppy') == '' and sh.status == OK, sh.errors
    assert (entry / 'lost+found').is_dir()
    assert '"' + str(entry) + '" - /dev/loop' in sh('mtvol')
    sh('mtvol disk.img floppy')
    assert 'already mounted, entry directory is' in sh.errors
    sh('dmtvol disk.img')
    assert sh.status == OK and entry.is_dir() and not os.path.ismount(entry)
    assert sh('mtvol disk.img') == f'Volume mounted, entry directory is "{entry}"\n'
    sh('dmtvol disk.img other')
    assert 'not an entry directory' in sh.errors and os.path.ismount(entry)
    sh('dmtvol disk.img floppy')
    assert sh.status == OK and not entry.exists() and volumes.read() == {}
    sh('mtvol disk.img')
    assert 'no entry directory is cataloged' in sh.errors


@needs_mount
def test_a_volume_in_use_stays(sh, disk, tmp_path):
    sh('mtvol disk.img floppy')
    with subprocess.Popen(['sleep', '60'], cwd=tmp_path / 'floppy') as p:
        try:
            sh('dmtvol disk.img')
            assert f'in use by process {p.pid} (sleep)' in sh.errors
            sh.shell.tty_in.write('n\ny\n')
            sh.shell.tty_in.seek(0)
            sh('dmtvol disk.img -fu')
            assert 'still in use' in sh.errors and p.poll() is None
            sh('dmtvol disk.img floppy -fu')
            assert sh.status == OK, sh.errors
            assert p.wait(5)
        finally:
            p.kill()
    sh('mtvol disk.img floppy; wd floppy; dmtvol ../disk.img')
    assert 'in use by this shell' in sh.errors
    sh(f'wd {tmp_path}; dlt floppy; dmtvol disk.img floppy -nw')
    assert 'DMTVOL dismounts it' in sh.errors and 'the disk is still there' in sh.errors
    assert (tmp_path / 'floppy' / 'lost+found').is_dir()


@needs_mount
def test_protect_writes_nothing(sh, disk, tmp_path):
    before = disk.read_bytes()
    sh('mtvol disk.img floppy -pr')
    assert sh.status == OK, sh.errors
    sh('crf floppy/x')
    assert 'read-only' in sh.errors
    sh('dmtvol disk.img floppy')
    assert disk.read_bytes() == before


@needs_mount
def test_a_damaged_volume_is_asked_about(sh, disk, tmp_path):
    with open(disk, 'r+b') as f:
        f.seek(1024 + 58)
        f.write(b'\2\0')
    sh('mtvol disk.img floppy -nq')
    assert 'SALVOL' in sh.errors and 'Not mounted' in sh.errors
    sh.shell.tty_in.write('n\n')
    sh.shell.tty_in.seek(0)
    assert sh('mtvol disk.img floppy') == 'Not mounted.\n' and sh.status == FALSE
    assert not (tmp_path / 'floppy').exists()
    sh('mtvol disk.img floppy -f')
    assert sh.status == OK and os.path.ismount(tmp_path / 'floppy'), sh.errors


@needs_mount
def test_nothing_is_hidden_or_left_behind(sh, disk, tmp_path):
    (tmp_path / 'floppy').mkdir()
    sh('mtvol disk.img floppy')
    assert 'name already exists' in sh.errors
    (tmp_path / 'junk.img').write_bytes(bytes(9999))
    sh('mtvol junk.img new')
    assert 'no file system' in sh.errors and not (tmp_path / 'new').exists()
    sh('mtvol disk.img new; dmtvol disk.img')
    (tmp_path / 'new').rmdir()  # root's, so nobody else could put a file in it
    sh('crd new; crf new/mine; mtvol disk.img')
    assert 'there are files in it' in sh.errors and (tmp_path / 'new' / 'mine').exists()


# ------------------------------------------------------------------ made-up disks
def _disk(path, parts=(), **more):
    d = {'path': path, 'type': 'disk', 'rm': False, 'tran': None, 'size': '9G', 'fstype': None}
    d |= {'label': None, 'mountpoints': [None]} | more
    children = [d | {'path': p, 'type': 'part', 'mountpoints': [at]} for p, at in parts]
    return d | ({'children': children} if children else {})


@pytest.fixture
def disks(monkeypatch):
    found = [
        _disk('/dev/nvme0n1', [('/dev/nvme0n1p1', None), ('/dev/nvme0n1p3', None)]),
        _disk('/dev/sda', tran='usb', fstype='ext4'),
        _disk('/dev/sdb', rm=True, tran='usb', size='0B'),
        _disk('/dev/sdc', [('/dev/sdc1', None)], rm=True, tran='usb'),
        _disk('/dev/mmcblk0', [('/dev/mmcblk0p1', '/boot'), ('/dev/mmcblk0p2', '/')]),
        _disk('/dev/zram0'),
    ]
    monkeypatch.setattr(mtvol, '_output', lambda *argv: json.dumps({'blockdevices': found}))


def test_disks_have_apollos_letters(disks):
    assert {(v.device, v.number): v.path for v in mtvol.local_volumes()} == {
        ('W0', 1): '/dev/mmcblk0p1',
        ('W0', 2): '/dev/mmcblk0p2',
        ('W1', 1): '/dev/nvme0n1p1',
        ('W1', 3): '/dev/nvme0n1p3',
        ('S0', 1): '/dev/sda',
        ('F0', 1): '/dev/sdc1',
    }
    assert mtvol._find('f', 1) == '/dev/sdc1' and mtvol._find('W1', 3) == '/dev/nvme0n1p3'


@pytest.mark.parametrize(
    ('line', 'why'),
    [
        ('mtvol w1 2 /x', 'only 1, 3'),
        ('mtvol f1 /x', 'no USB stick or card F1'),
        ('mtvol f 1 /x /y', 'Usage'),
        ('mtvol f /no/such/x', 'no directory to put it in'),
        ('mtvol f -f -nq', 'Usage'),
        ('mtvol c: /x', 'only a PC'),
        ('dmtvol f', 'not mounted with MTVOL'),
        ('dmtvol', 'Usage'),
    ],
)
def test_what_is_refused(sh, disks, monkeypatch, line, why):
    monkeypatch.setattr(mtvol, '_root', lambda *words: pytest.fail('nothing should be done'))
    sh(line)
    assert why in sh.errors and sh.status == ERROR


def test_a_lost_disk_can_still_be_taken_off_the_list(sh, disks, catalog, tmp_path):
    entry = tmp_path / 'stick'
    entry.mkdir()
    volumes._write(catalog, {'ABCD-1234': str(entry)})
    assert f'"{entry}" - its volume is not mounted' in sh('mtvol')
    sh('dmtvol f1 stick')
    assert sh.status == OK and not entry.exists() and volumes.read() == {}, sh.errors


@pytest.mark.parametrize(
    ('kind', 'at', 'clean', 'dirty'),
    [
        ('ext2', 1024 + 58, 1, 0),
        ('ext4', 1024 + 58, 1, 3),
        ('vfat', 0x41, 0, 1),
        ('exfat', 106, 0, 2),
    ],
)
def test_needs_salvaging(kind, at, clean, dirty):
    start = bytearray(2048)
    start[at] = clean
    assert not volumes.needs_salvaging(kind, start)[0]
    start[at] = dirty
    assert volumes.needs_salvaging(kind, start)[0]


def test_a_fat_disk_belongs_to_whoever_mounts_it():
    assert volumes._options('vfat', False, False, (1000, 1001)) == (
        'nosuid,nodev,uid=1000,gid=1001,umask=022'
    )
    assert volumes._options('ext4', True, False, (1000, 1000)) == 'nosuid,nodev,ro,noload'


# ------------------------------------------------------------------ drives of Windows
@pytest.fixture
def pc(sh, tmp_path, monkeypatch):
    """WSL as it is at first: Windows's C: at .../mnt/c."""
    c = tmp_path / 'mnt' / 'c'
    (c / 'Users').mkdir(parents=True)
    (c / 'Users' / 'notes').write_text('from Windows\n')
    info = tmp_path / 'mountinfo'
    info.write_text(
        '1 0 8:1 / / rw - ext4 /dev/sdc rw\n'
        f'2 1 0:50 / {c} rw,noatime - 9p C:\\134 rw,aname=drvfs;path=C:\\\n'
    )
    monkeypatch.setattr(volumes, 'MOUNTINFO', info)
    monkeypatch.setattr(volumes, 'WINDOWS', str(tmp_path / 'windows'))
    monkeypatch.setattr(wsl, 'here', lambda: True)

    def as_root(ctx, *words):
        try:
            return volumes.main([str(volumes.CATALOG), *words])
        except volumes.VolumeError as exc:
            raise mtvol.ShellError(str(exc)) from None

    monkeypatch.setattr(mtvol, '_root', as_root)
    return sh


def test_the_c_drive_goes_by_its_name(pc, tmp_path):
    windows, linux = f'{tmp_path}/windows', f'{tmp_path}/mnt/c'
    pc('mtvol c: windows')
    assert pc.status == OK and os.readlink(windows) == linux, pc.errors
    assert pc(f'catf {windows}/Users/notes') == 'from Windows\n'
    assert pc(f'wd {windows}/Users; wd') == f'{windows}/Users\n'
    assert pc.shell.cwd == f'{linux}/Users'
    assert pc('wd \\\\; wd') == f'{tmp_path}\n'
    # the Linux name works too, and is shown as ours
    assert pc(f'wd {linux}; wd') == f'{windows}\n'
    assert names.for_other_nodes(linux) == f'//node_7ffa{windows}'
    assert windows in pc('lvolfs')


def test_the_c_drive_is_never_deleted_or_dismounted(pc, tmp_path, disks):
    pc('mtvol c: windows')
    for name in ('windows', 'mnt/c'):
        pc(f'dlt {name} -nq')
        assert 'DMTVOL dismounts it' in pc.errors
    pc('dmtvol c:')
    assert 'Windows itself has C: mounted' in pc.errors
    pc('mtvol c:')
    assert 'already mounted' in pc.errors
    line = next(line for line in pc('mtvol').splitlines() if line.startswith('C:'))
    assert line.endswith(f'{tmp_path}/windows')
    pc('dmtvol c: windows')
    assert pc.status == OK and not os.path.lexists(tmp_path / 'windows')
    assert (tmp_path / 'mnt' / 'c' / 'Users' / 'notes').exists()
    assert pc('ld mnt/c').count('Users') == 1


def test_windows_is_there_without_the_installer(pc, tmp_path):
    windows = f'{tmp_path}/windows'
    assert not os.path.lexists(windows)
    assert pc(f'wd {windows}; wd') == f'{windows}\n' and pc.status == OK, pc.errors
    assert pc.shell.cwd == f'{tmp_path}/mnt/c'
    assert 'from Windows' in pc(f'catf {windows}/Users/notes')
    assert pc.shell.program_args([Arg(f'{windows}/Users')]) == [f'{tmp_path}/mnt/c/Users']
    pc(f'wd {tmp_path}; dlt windows')
    assert 'DMTVOL dismounts it' in pc.errors
    # whoever takes the name away is rid of it, also after another drive gets one
    pc(f'dmtvol c: {windows}; wd {windows}')
    assert 'windows' in pc.errors and pc.status != OK
    assert volumes.read() == {} and 'C:' in volumes.CATALOG.read_text()


def test_a_wsl_that_does_not_tell_the_letter(pc, tmp_path, monkeypatch):
    assert volumes._drive('virtiofs', 'drvfsa', '/mnt/c') == ''
    (tmp_path / 'osrelease').write_text('6.6-microsoft-standard-WSL2')
    monkeypatch.setattr(volumes, 'OSRELEASE', tmp_path / 'osrelease')
    assert volumes._drive('virtiofs', 'drvfsa', '/mnt/c') == 'C:'
    assert volumes._drive('9p', 'drivers', '/usr/lib/wsl/drivers') == ''


def test_a_drive_that_wsl_has_not_mounted(pc, tmp_path, monkeypatch):
    done = []
    monkeypatch.setattr(volumes, '_run', lambda *argv: done.append(argv))
    pc('mtvol e: stick -pr')
    assert done[0][:3] == ('mount', '-t', 'drvfs') and done[0][-2:] == ('E:', f'{tmp_path}/stick')
    assert ',ro' in done[0][4]
    assert volumes.read()['E:'] == f'{tmp_path}/stick'


def test_windows_is_told_the_real_path(pc, tmp_path, monkeypatch):
    pc('mtvol c: windows')
    asked = []
    monkeypatch.setattr(wsl, '_run', lambda argv: asked.append(argv[-1]) or 'C:\\Users\\notes\n')
    assert wsl._for_windows('windows/Users/notes', str(tmp_path)) == 'C:\\Users\\notes'
    assert asked == [f'{tmp_path}/mnt/c/Users/notes']


def test_ask_needs_a_yes_each_time():
    for line in ('mtvol f /x', 'dmtvol f'):
        verdict = gate.check(line, '/')
        assert verdict.ask and not verdict.may_repeat


def test_the_part_for_root_needs_nothing_else(tmp_path):
    r = subprocess.run(
        ['python3', '-I', Path(volumes.__file__), tmp_path / 'c', 'look', tmp_path / 'none'],
        capture_output=True,
        text=True,
        cwd='/',
    )
    assert 'no such file' in json.loads(r.stdout)['error']
