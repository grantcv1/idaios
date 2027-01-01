"""COMPRESS and UNCOMPRESS."""

import bz2
import gzip
import os
import subprocess
import tarfile
import zipfile

import pytest
from test_archives import zip_of


@pytest.fixture
def box(sh, files, tmp_path):
    files(notes__one='1\n', notes__sub__two='2\n', memo='memo\n')
    (tmp_path / 'notes' / '.hidden').write_text('h')
    (tmp_path / 'notes' / 'link').symlink_to('one')
    (tmp_path / 'notes' / 'one').chmod(0o755)
    return sh


def test_a_directory_becomes_a_zip_file_and_stays(box, tmp_path):
    out = box('compress notes')
    assert 'notes.zip" made' in out and (tmp_path / 'notes/one').exists()
    with zipfile.ZipFile(tmp_path / 'notes.zip') as z:
        assert {'notes/one', 'notes/sub/two', 'notes/.hidden', 'notes/link'} <= set(z.namelist())
        assert z.testzip() is None


@pytest.mark.parametrize('name', ['n.zip', 'n.tar', 'n.tar.gz', 'n.tgz', 'n.tar.bz2', 'n.txz'])
def test_there_and_back(box, name, tmp_path):
    box(f'compress notes {name}; crd out; uncompress {name} out')
    assert not box.errors
    made = tmp_path / 'out' / 'notes'
    assert (made / 'sub/two').read_text() == '2\n' and (made / '.hidden').exists()
    assert os.readlink(made / 'link') == 'one' and os.access(made / 'one', os.X_OK)
    box('cmt notes out/notes')
    assert box.status == 0


def test_the_kind_goes_by_the_second_name(box, tmp_path):
    box('compress notes n.tar.gz')
    assert (tmp_path / 'n.tar.gz').read_bytes()[:2] == b'\x1f\x8b'
    assert tarfile.is_tarfile(tmp_path / 'n.tar.gz')


def test_several_in_one_or_each_in_its_own(box, tmp_path):
    box('compress notes memo all.zip')
    assert 'memo' in zipfile.ZipFile(tmp_path / 'all.zip').namelist()
    box('compress notes memo')
    assert (tmp_path / 'notes.zip').exists() and (tmp_path / 'memo.zip').exists()


def test_the_working_directory_and_an_archive_in_what_it_is_made_of(box, tmp_path):
    box('wd notes; compress . n.zip')
    assert 'notes/n.zip' not in zipfile.ZipFile(tmp_path / 'notes/n.zip').namelist()
    assert not [f for f in os.listdir(tmp_path / 'notes') if f.startswith('.idaios')]


def test_it_replaces_nothing_unless_told_to_and_rbak_brings_that_back(box, tmp_path):
    (tmp_path / 'memo.zip').write_text('old')
    box('compress memo')
    assert 'already exists' in box.errors and (tmp_path / 'memo.zip').read_text() == 'old'
    box('compress memo -r')
    assert zipfile.is_zipfile(tmp_path / 'memo.zip')
    box('rbak memo.zip -r')
    assert (tmp_path / 'memo.zip').read_text() == 'old'


def test_a_name_that_is_not_there(box, tmp_path):
    box('compress nothing')
    assert 'name not found' in box.errors and not (tmp_path / 'nothing.zip').exists()


def test_an_archive_without_a_directory_of_its_own_gets_one(box, tmp_path):
    zip_of(tmp_path / 'loose.zip')
    box('uncompress loose.zip')
    assert (tmp_path / 'loose/readme').read_text() == 'hello\n'
    (tmp_path / 'loose/readme').write_text('changed')
    box('uncompress loose.zip')
    assert 'already exists' in box.errors
    box('uncompress loose.zip -r')
    assert (tmp_path / 'loose/readme').read_text() == 'hello\n'


def test_single_files_from_other_programs(box, tmp_path):
    (tmp_path / 'a.txt.gz').write_bytes(gzip.compress(b'a\n'))
    (tmp_path / 'b.bz2').write_bytes(bz2.compress(b'b\n'))
    # "ab" and a newline, as compress of 4.2BSD packs them
    (tmp_path / 'c.Z').write_bytes(bytes([0x1F, 0x9D, 0x90, 0x61, 0xC4, 0x28, 0x00]))
    box('uncompress a.txt.gz b.bz2')
    assert (tmp_path / 'a.txt').read_text() == 'a\n' and (tmp_path / 'b').read_text() == 'b\n'
    assert (tmp_path / 'a.txt.gz').exists()
    known = subprocess.run(['gzip', '-dc', str(tmp_path / 'c.Z')], capture_output=True)
    box('uncompress c.Z')
    assert not known.returncode and (tmp_path / 'c').read_bytes() == known.stdout


def test_a_damaged_file_leaves_nothing_behind(box, tmp_path):
    (tmp_path / 'x.gz').write_bytes(gzip.compress(os.urandom(5000))[:2000])
    box('uncompress x.gz')
    assert 'damaged' in box.errors
    assert not (tmp_path / 'x').exists()
    assert not [f for f in os.listdir(tmp_path) if f.startswith('.idaios')]


def test_what_is_in_an_archive_can_go_into_another(box, tmp_path):
    zip_of(tmp_path / 'parts.zip')
    box('compress parts.zip/lib lib.tar.gz')
    with tarfile.open(tmp_path / 'lib.tar.gz') as t:
        assert 'lib/gate.v' in t.getnames()
    box('compress parts.zip/lib')
    assert 'can only be read' in box.errors


def test_an_option_of_linux_s_compress_is_refused(box, tmp_path):
    box('compress -f memo')
    assert 'unknown option' in box.errors and (tmp_path / 'memo').exists()
