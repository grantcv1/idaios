"""Zip and tar files as directories that can only be read.

Root may read anything, so for root an archive is unpacked at once.  The tests turn that
off, and look at the permissions instead."""

import io
import os
import stat
import tarfile
import threading
import time
import zipfile

import driver
import pygame
import pytest
from test_tree import at_prompt, click, drag, names, place

from idaios.aegis import archives
from idaios.aegis import names as aegis_names
from idaios.ask import gate
from idaios.net import mount

FILES = {'readme': 'hello\n', 'lib/gate.v': 'module gate;\n', 'lib/deep/a b.txt': 'blank\n'}
WHEN = (1988, 7, 1, 12, 0, 0)


def zip_of(path, files=FILES, **links):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            info = zipfile.ZipInfo(name, WHEN)
            info.external_attr = 0o100644 << 16
            z.writestr(info, text)
        for name, to in links.items():
            info = zipfile.ZipInfo(name, WHEN)
            info.external_attr = 0o120777 << 16
            z.writestr(info, to)


def tar_of(path, files=FILES, extra=()):
    how = 'w:gz' if str(path).endswith('gz') else 'w'
    with tarfile.open(path, how) as t:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(text), 583_761_600, 0o640
            t.addfile(info, io.BytesIO(text.encode()))
        for info in extra:
            t.addfile(info)


@pytest.fixture
def box(sh, tmp_path, monkeypatch):
    monkeypatch.setattr(archives, 'at_once', False)
    zip_of(tmp_path / 'parts.zip')
    tar_of(tmp_path / 'parts.tar.gz')
    return sh


@pytest.fixture(params=['parts.zip', 'parts.tar.gz'])
def name(request):
    return request.param


def unpacked(sh, name):
    """Which files have their contents."""
    top = aegis_names.to_linux(f'{name}/', sh.shell.cwd, '/')
    return sorted(
        os.path.relpath(os.path.join(folder, f), top)
        for folder, _, files in os.walk(top)
        for f in files
        if os.stat(os.path.join(folder, f)).st_mode & 0o400
    )


# ------------------------------------------------------------------ looking
def test_ld_lists_an_archive_as_a_directory(box, name):
    out = box(f'ld {name}')
    assert f'/{name}":' in out and 'readme' in out and 'lib' in out and 'gate.v' not in out
    assert 'gate.v' in box(f'ld {name}/lib')
    assert box(f'ld {name}/lib/%.v -c') == f'{name}/lib/gate.v\n'
    assert unpacked(box, name) == []


def test_ld_shows_the_sizes_and_dates_that_the_archive_has(box, name):
    line = next(x for x in box(f'ld {name} -len -dtm').splitlines() if 'readme' in x)
    assert line.split()[0] == '6' and '1988/07/01' in line


def test_ld_ent_is_about_the_archive_itself(box, name, tmp_path):
    size = str((tmp_path / name).stat().st_size)
    assert size in box(f'ld {name} -ent -len')


def test_wd_goes_into_an_archive_and_out_again(box, name):
    box(f'wd {name}/lib')
    assert box('wd').rstrip().endswith(f'/{name}/lib')
    assert 'gate.v' in box('ld') and 'readme' in box('ld \\')
    box('wd ..')
    assert box('wd').rstrip().endswith(f'/{name}')
    assert box('catf lib/gate.v') == FILES['lib/gate.v']
    box('wd \\')
    assert name in box('ld') and not box.errors


def test_a_link_without_the_ending_opens_the_archive_too(box, tmp_path):
    (tmp_path / 'parts').symlink_to(tmp_path / 'parts.zip')
    box('wd parts')
    assert 'readme' in box('ld')


def test_an_archive_in_an_archive(box, tmp_path):
    zip_of(tmp_path / 'outer.zip', {'x': ''})
    with zipfile.ZipFile(tmp_path / 'outer.zip', 'a') as z:
        z.write(tmp_path / 'parts.tar.gz', 'in/parts.tar.gz')
    assert box('catf outer.zip/in/parts.tar.gz/readme') == 'hello\n'
    box('wd outer.zip/in/parts.tar.gz/lib')
    assert box('wd').rstrip().endswith('outer.zip/in/parts.tar.gz/lib')
    box('wd \\\\\\')
    assert box('wd').rstrip().endswith('outer.zip')


def test_a_directory_with_such_a_name_is_still_a_directory(box, tmp_path):
    (tmp_path / 'real.zip').mkdir()
    (tmp_path / 'real.zip' / 'x').write_text('x\n')
    assert box('catf real.zip/x') == 'x\n'
    box('args new >real.zip/y')
    assert (tmp_path / 'real.zip' / 'y').read_text() == 'new\n'


# ------------------------------------------------------------------ reading and copying
def test_only_what_is_read_is_unpacked(box, name):
    assert box(f'catf {name}/lib/gate.v') == 'module gate;\n'
    assert unpacked(box, name) == ['lib/gate.v']
    assert 'module' in box(f"fpat {name}/lib/?*.v -p 'module'")


def test_cpf_copies_a_file_out_as_one_that_can_be_changed(box, name, tmp_path):
    box(f'cpf {name}/readme .; cpf {name}/lib/%.v mine.v')
    assert (tmp_path / 'readme').read_text() == 'hello\n'
    assert (tmp_path / 'readme').stat().st_mode & 0o200
    assert (tmp_path / 'mine.v').read_text() == 'module gate;\n'


def test_cpt_unpacks_a_directory_or_all_of_it(box, name, tmp_path):
    box(f'cpt {name}/lib lib; cpt {name} all')
    assert not box.errors
    assert (tmp_path / 'lib/deep/a b.txt').read_text() == 'blank\n'
    assert (tmp_path / 'all/lib/gate.v').read_text() == 'module gate;\n'
    for made in (tmp_path / 'all', *(tmp_path / 'all').rglob('*')):
        assert made.stat().st_mode & 0o200, made
    box(f'cmt {name} all')
    assert box.status == 0


def test_cpt_over_a_tree_leaves_the_rights_of_its_other_files(box, tmp_path):
    (tmp_path / 'all').mkdir()
    (tmp_path / 'all' / 'mine').write_text('x')
    (tmp_path / 'all' / 'mine').chmod(0o400)
    box('cpt parts.zip all -r')
    assert stat.S_IMODE((tmp_path / 'all' / 'mine').stat().st_mode) == 0o400


def test_the_archive_itself_is_copied_moved_and_deleted_as_a_file(box, name, tmp_path):
    data = (tmp_path / name).read_bytes()
    box(f'cpf {name} copy; chn {name} old; dlf old')
    assert not box.errors and (tmp_path / 'copy').read_bytes() == data
    assert not (tmp_path / name).exists()


def test_linux_programs_read_files_in_it(box, name):
    assert box(f'cat {name}/readme') == 'hello\n'
    assert box(f'grep -rh module {name}/lib') == 'module gate;\n'
    assert box(f'cat {name}/read%') == 'hello\n'


def test_a_program_started_in_an_archive_finds_its_files(box, name, tmp_path):
    box(f'wd {name}/lib; cat gate.v >{tmp_path}/out')
    assert (tmp_path / 'out').read_text() == 'module gate;\n'


@pytest.mark.parametrize(
    'line',
    [
        'crf parts.zip/new',
        'crd parts.zip/new',
        'args x >parts.zip/new',
        'cpf copy parts.zip/new',
        'mvf parts.zip/readme out',
        'chn parts.zip/readme new',
        'dlf parts.zip/readme',
        'dlt parts.zip/lib',
        'crl parts.zip/new /etc',
        'wd parts.zip; crf new',
    ],
)
def test_nothing_in_an_archive_can_be_changed(box, line, tmp_path):
    (tmp_path / 'copy').write_text('x')
    data = (tmp_path / 'parts.zip').read_bytes()
    box(line)
    assert 'in an archive, which can only be read' in box.errors
    assert (tmp_path / 'parts.zip').read_bytes() == data and not (tmp_path / 'out').exists()


def test_an_archive_that_has_changed_is_read_again(box, tmp_path):
    assert 'readme' in box('ld parts.zip')
    zip_of(tmp_path / 'parts.zip', {'other': 'x' * 50})
    assert 'other' in box('ld parts.zip') and 'readme' not in box('ld parts.zip')


# ------------------------------------------------------------------ what comes from strangers
def test_names_and_links_that_lead_out_are_left_out(box, tmp_path):
    (tmp_path / 'secret').write_text('secret')
    zip_of(
        tmp_path / 'evil.zip',
        {'../out': 'x', 'a/b/c/ok': 'fine\n'},
        bad=str(tmp_path / 'secret'),
        up='../../../../../../../../etc/passwd',
        good='a/b/c/ok',
        down='a/b/c',
        sly='down/../../../../x',
    )
    out = box('ld evil.zip')
    assert 'good' in out and not any(n in out.split() for n in ('bad', 'up', 'out', 'sly'))
    assert '4 names are left out' in box.errors
    assert box('catf evil.zip/good') == 'fine\n'
    assert not (tmp_path / 'out').exists()


def test_a_device_in_a_tar_file_is_left_out_and_a_second_name_works(box, tmp_path):
    device, second = tarfile.TarInfo('dev'), tarfile.TarInfo('second')
    device.type, second.type, second.linkname = tarfile.CHRTYPE, tarfile.LNKTYPE, 'readme'
    tar_of(tmp_path / 'x.tar', extra=[device, second])
    assert 'dev' not in box('ld x.tar').split()
    assert box('catf x.tar/second') == 'hello\n'


def test_a_file_behind_a_link_is_not_written_through_it(box, tmp_path):
    link = tarfile.TarInfo('d')
    link.type, link.linkname = tarfile.SYMTYPE, str(tmp_path)
    with tarfile.open(tmp_path / 'x.tar', 'w') as t:
        t.addfile(link)
        info = tarfile.TarInfo('d/planted')
        info.size = 1
        t.addfile(info, io.BytesIO(b'x'))
    assert box('catf x.tar/d/planted') == 'x'
    assert not (tmp_path / 'planted').exists()


def test_a_file_that_is_no_archive_says_so_and_is_still_listed(box, tmp_path):
    (tmp_path / 'junk.zip').write_text('junk')
    assert 'junk.zip' in box('ld junk.zip') and 'not really a zip file' in box.errors
    box('wd junk.zip')
    assert 'not really a zip file' in box.errors


def test_a_tar_file_that_was_cut_off(box, tmp_path):
    data = (tmp_path / 'parts.tar.gz').read_bytes()
    (tmp_path / 'half.tar.gz').write_bytes(data[: len(data) // 2])
    box('catf half.tar.gz/readme')
    assert 'damaged' in box.errors


def test_a_password_is_said(box, tmp_path):
    data = bytearray((tmp_path / 'parts.zip').read_bytes())
    data[6] |= 1  # the bit for it, in the file's own heading and in the list at the end
    at = data.index(b'PK\x01\x02')
    data[at + 8] |= 1
    (tmp_path / 'locked.zip').write_bytes(data)
    assert 'readme' in box('ld locked.zip')
    box('catf locked.zip/readme')
    assert 'locked with a password' in box.errors


def test_what_has_no_room_on_the_disk_is_not_unpacked(box, monkeypatch):
    monkeypatch.setattr(archives, 'ROOM', 10**18)
    box('catf parts.zip/readme')
    assert 'no room' in box.errors and unpacked(box, 'parts.zip') == []


def test_old_ones_are_cleared_away(box):
    top = aegis_names.to_linux('parts.zip/', box.shell.cwd, '/')
    box('catf parts.zip/readme')
    os.utime(os.path.dirname(top), (0, 0))
    box('ld parts.tar.gz')
    assert not os.path.exists(top)
    assert box('catf parts.zip/readme') == 'hello\n'


def test_keys_in_an_archive_are_private_to_ask(box, tmp_path):
    zip_of(tmp_path / 'home.zip', {'.ssh/id_rsa': 'key'})
    path = aegis_names.to_linux('home.zip/.ssh/id_rsa', box.shell.cwd, '/')
    assert gate.is_private(path)


def test_a_shell_says_what_it_reads_for_long(box, monkeypatch):
    told, go = [], threading.Event()
    monkeypatch.setattr(archives, 'TELL_AFTER', 0.01)
    monkeypatch.setattr(archives, 'telling', lambda path: (told.append(path), go.set()))
    build = archives._build
    monkeypatch.setattr(archives, '_build', lambda *a: (go.wait(5), build(*a)))
    box('ld parts.zip')
    assert told and told[0].endswith('/parts.zip')


def test_an_archive_on_another_node(net, tmp_path):
    zip_of(tmp_path / 'net/node-9e00/etc/far.zip')
    assert 'Directory "//node_9e00/etc/far.zip"' in net('ld //node_9e00/etc/far.zip')
    assert net('catf //node_9e00/etc/far.zip/readme') == 'hello\n'


# ------------------------------------------------------------------ in the DM
@pytest.fixture
def dm(tmp_path, monkeypatch):
    zip_of(tmp_path / 'parts.zip', FILES | {'notes.html': '<h1>Notes</h1><p>Some <i>text</i></p>'})
    (tmp_path / 'box').mkdir()
    d = driver.make(tmp_path, monkeypatch)
    d.home = tmp_path
    d.prompt()
    yield d
    d.dm.end_session()
    pygame.quit()


def test_cv_shows_an_archive_as_a_tree(dm):
    dm.cmd('cv ~/parts.zip')
    assert dm.wait(lambda: dm.dm.cur.tree and 'readme' in names(dm))
    assert names(dm)[0].endswith('parts.zip') and 'lib' in names(dm)
    dm.dm.draw()


def test_cv_and_ce_of_a_file_in_an_archive_only_read_it(dm):
    for line in ('cv ~/parts.zip/lib/gate.v', 'ce ~/parts.zip/readme'):
        dm.cmd(line)
        assert dm.wait(lambda: dm.lines[0] in ('module gate;', 'hello'))
        assert dm.dm.cur.pad.readonly
    assert 'CPF' in dm.dm.dm_output
    dm.cmd('ro -off')
    assert dm.dm.cur.pad.readonly and 'can only be read' in dm.dm.dm_output


def test_a_page_in_an_archive_is_shown_formatted(dm):
    dm.cmd('cv ~/parts.zip/notes.html')
    assert dm.wait(lambda: type(dm.dm.cur).__name__ == 'FormattedWindow'), dm.dm.dm_output


def test_the_tree_opens_an_archive_and_a_drag_copies_out_of_it(dm):
    dm.type('opd\n')
    assert dm.wait(lambda: dm.dm.cur.tree and 'parts.zip' in names(dm))
    dm.prompt()
    row = next(r for r in dm.dm.cur.tree.rows if r.name == 'parts.zip')
    assert row.archive and row.type == 'zip'
    click(dm, 'parts.zip', dx=-14)
    assert dm.wait(lambda: 'readme' in names(dm))
    dm.prompt()
    drag(dm, place(dm, 'readme'), place(dm, 'box'))
    assert dm.wait(lambda: at_prompt(dm).startswith('cpf '))
    dm.key(pygame.K_RETURN)
    assert dm.wait((dm.home / 'box' / 'readme').exists)
    assert (dm.home / 'box' / 'readme').read_text() == 'hello\n'


def test_a_click_reads_a_file_in_the_tree_of_an_archive(dm):
    dm.type('wd parts.zip\nopd\n')
    assert dm.wait(lambda: dm.dm.cur.tree and 'readme' in names(dm))
    dm.prompt()
    click(dm, 'readme', button=3)
    assert dm.wait(lambda: dm.lines[0] == 'hello')


def test_the_dm_goes_on_while_a_large_archive_is_read(dm, monkeypatch):
    go, build = threading.Event(), archives._build
    monkeypatch.setattr(archives, '_build', lambda *a: (go.wait(10), build(*a)))
    begun = time.monotonic()
    dm.cmd('cv ~/parts.zip/readme')
    assert time.monotonic() - begun < 2
    assert 'Waiting for' in dm.dm.dm_output and 'parts.zip' in dm.dm.dm_output
    go.set()
    assert dm.wait(lambda: dm.lines[0] == 'hello')
    assert not dm.dm.dm_output.startswith('Waiting')


def test_tab_goes_on_into_an_archive(dm):
    dm.type('catf parts.zip/re')
    dm.key(pygame.K_TAB)
    assert dm.wait(lambda: at_prompt(dm) == 'catf parts.zip/readme ')


def test_the_dm_is_told_to_wait_and_not_the_shell(box):
    with mount.no_waiting(), pytest.raises(archives.Opening):
        aegis_names.to_linux('parts.zip/readme', box.shell.cwd, '/')
