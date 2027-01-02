"""Types of files: by their names, or set with OBTY, and the page that a type makes."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pygame
import pytest
from far import far  # noqa: F401  (a fixture)
from test_formatted import needs_cmark, reading
from test_savewin import login, saved  # noqa: F401  (a fixture)

from idaios import SYS_DIR
from idaios.aegis import archives, dirtypes, filetypes, versions
from idaios.dm.formatted import FormattedWindow
from idaios.dm.typed import TypeWindow

PAGE = '#!/bin/sh\necho "<h1>{} $(cat "$1")</h1>" >index.html\n'
TABLE = SYS_DIR / 'TYPES' / 'table' / 'show'


@pytest.fixture
def types_dir(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    return tmp_path / 'user_data' / 'types'


@pytest.fixture
def kind(types_dir):
    """Makes a type for files with these names."""

    def make(name, *files, show=None):
        folder = types_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'type').write_text(f'The {name}\n')
        (folder / 'files').write_text(''.join(f'{f}\n' for f in files))
        (folder / 'show').write_text(show or PAGE.format(name.capitalize()))
        return folder

    return make


def words(sh, *names):
    """What LD calls these."""
    return [sh(f'ld {n} -st -ent -nhd').split()[0] for n in names]


def marks(folder):
    path = Path(folder) / 'index.type'
    return path.read_text() if path.exists() else None


# ------------------------------------------------------------------ which type it is
def test_one_of_the_names_is_enough_and_capitals_do_not_matter(kind, tmp_path):
    kind('bill', '?*.bill', 'bills', '{half')
    types = dirtypes.types_in(str(tmp_path))
    for name, fits in ('a.bill', 1), ('A.BILL', 1), ('bills', 1), ('a.bills', 0):
        assert len(filetypes.by_name(name, types)) == fits, name


def test_your_own_type_goes_before_one_that_comes_with_idaios(kind, sh, tmp_path):
    (tmp_path / 'a.csv').write_text('a,b\n')
    assert words(sh, 'a.csv') == ['table']
    kind('bank', '?*.csv')
    assert words(sh, 'a.csv') == ['bank']
    kind('other', 'a?*')
    assert words(sh, 'a.csv') == ['uasc']  # two of your own: neither


def test_ld_names_what_is_built_in_and_what_was_set(kind, sh, tmp_path):
    kind('bill', '?*.bill')
    for name, data in {
        'a.md': b'# A\n',
        'a.html': b'<p>',
        'a.pdf': b'%PDF-1.4',
        'photo': b'\xff\xd8\xff\xe0',
        'drawing': b'<?xml version="1.0"?>\n<svg>',
        'parts.zip': b'PK\x05\x06' + bytes(18),
        'x.bill': b'x',
        'notes': b'text',
        'data': b'a\0b',
    }.items():
        (tmp_path / name).write_bytes(data)
    found = words(sh, 'a.md', 'a.html', 'a.pdf', 'photo', 'drawing', 'parts.zip', 'x.bill')
    assert found == ['markdown', 'html', 'pdf', 'picture', 'svg', 'zip', 'bill']
    assert words(sh, 'notes', 'data') == ['uasc', 'binary']
    sh('obty notes bill')
    assert words(sh, 'notes', 'data') == ['bill', 'binary']


def test_a_file_on_another_node_is_not_read_for_its_word(kind, sh, tmp_path):
    kind('bill', '?*.bill')
    look = filetypes.Look(dirtypes.types_in(str(tmp_path)))
    st = os.stat(__file__)
    found = [look.word(f'/no/such/{n}', st, away=True) for n in ('a.bill', 'a.md', 'a')]
    assert found == ['bill', 'markdown', 'file']


# ------------------------------------------------------------------ OBTY
def test_obty_sets_shows_and_forgets_a_type(kind, sh, tmp_path):
    kind('bill', '?*.bill')
    for name in 'a b', 'c':
        (tmp_path / name).write_text('x')
    assert sh('obty c') == '"c" object type is uasc.\n'
    sh("obty 'a b' c bill")
    assert sh.status == 0 and marks(tmp_path) == 'bill a b\nbill c\n'
    assert sh("obty 'a b' c").splitlines() == [
        '"a b" object type is bill.',
        '"c" object type is bill.',
    ]
    sh('obty c markdown')
    assert marks(tmp_path) == 'bill a b\nmarkdown c\n'
    sh("obty 'a b' nil")
    assert marks(tmp_path) == 'markdown c\n'
    sh('obty c nil')
    assert marks(tmp_path) is None
    sh('obty ?* nil')
    assert sh.status == 0 and marks(tmp_path) is None


def test_obty_takes_a_wildcard_and_keeps_the_type_of_the_directory(kind, sh, tmp_path):
    kind('bill')
    folder = tmp_path / 'd'
    folder.mkdir()
    for name in 'ab':
        (folder / name).write_text('x')
    sh('obty d notes')
    assert marks(folder) == 'notes\n' and sh('obty d') == '"d" object type is notes.\n'
    sh('obty d/[ab] bill')
    assert marks(folder) == 'notes\nbill a\nbill b\n'
    assert sh('obty d') == '"d" object type is notes.\n'
    sh('obty d nil')
    assert marks(folder) == 'bill a\nbill b\n' and sh('obty d') == '"d" object type is dir.\n'


def test_obty_says_what_it_can_not_do(kind, sh, tmp_path):
    kind('bill', '?*.x')
    kind('other', '?*.x')
    (tmp_path / 'a').write_text('x')
    (tmp_path / 'a.x').write_text('x')
    (tmp_path / 'd').mkdir()
    for line, why in {
        'obty': 'needs a pathname',
        'obty a bil': '"bil" - no such type',
        'obty b bill': 'name not found',
        'obty a picture': "can't be set",
        'obty d markdown': 'is for files',
    }.items():
        sh(line)
        assert sh.status != 0 and why in sh.errors, line
    assert marks(tmp_path) is None and marks(tmp_path / 'd') is None
    assert 'uasc' in sh('obty a.x') and 'could be bill or other' in sh.errors
    (tmp_path / 'index.type').write_text('gone a\n')
    assert 'uasc' in sh('obty a') and 'there is no such type' in sh.errors


def test_what_is_set_goes_before_the_name_and_uasc_is_the_text(kind, sh, tmp_path):
    (tmp_path / 'a.csv').write_text('a,b\n')
    sh('obty a.csv uasc')
    assert words(sh, 'a.csv') == ['uasc']


# ------------------------------------------------------------------ the type goes along
def test_the_type_goes_along_with_a_copy_a_move_and_a_new_name(kind, sh, tmp_path):
    kind('bill')
    (tmp_path / 'd').mkdir()
    (tmp_path / 'a').write_text('x')
    sh('obty a bill')
    sh('cpf a d/b')
    assert marks(tmp_path / 'd') == 'bill b\n' and marks(tmp_path) == 'bill a\n'
    sh('chn a c')
    assert marks(tmp_path) == 'bill c\n'
    sh('mvf c d')
    assert marks(tmp_path) is None and marks(tmp_path / 'd') == 'bill b\nbill c\n'
    (tmp_path / 'plain').write_text('y')
    sh('cpf plain d/b -r')
    assert sh.status == 0 and marks(tmp_path / 'd') == 'bill c\n'
    sh('dlf d/c')
    assert marks(tmp_path / 'd') is None


@pytest.mark.parametrize('how', ['cpf', 'mvf'])
def test_an_index_type_that_goes_along_too_is_no_trouble(kind, sh, tmp_path, how):
    kind('bill')
    for name in 'from', 'to':
        (tmp_path / name).mkdir()
    for name in 'a', 'z':
        (tmp_path / 'from' / name).write_text('x')
    sh('obty from/?* bill')
    sh('obty from notes')
    sh(f'{how} from/?* to/=')
    assert sh.status == 0, sh.errors
    assert sorted(os.listdir(tmp_path / 'to')) == ['a', 'index.type', 'z']
    assert sorted(marks(tmp_path / 'to').splitlines()) == ['bill a', 'bill z', 'notes']
    assert os.listdir(tmp_path / 'from') == ([] if how == 'mvf' else os.listdir(tmp_path / 'from'))


def older(file, *texts):
    """Saves each text, the last one just now."""
    for ago, text in reversed(list(enumerate(reversed(texts)))):
        file.write_text(text)
        versions.keep(str(file), text.encode(), time.time() - 60 * ago)


@pytest.mark.parametrize('line', ['mvf a d/b', 'chn a b; mvf b d', 'mvf a d/b -r'])
def test_the_type_and_the_older_versions_go_along_together(kind, sh, tmp_path, line):
    kind('bill')
    (tmp_path / 'd').mkdir()
    older(tmp_path / 'a', 'one', 'two')
    if line.endswith('-r'):
        (tmp_path / 'd/b').write_text('in the way')
    sh(f'obty a bill; {line}')
    assert marks(tmp_path) is None and marks(tmp_path / 'd') == 'bill b\n'
    assert sh('catf d/b d/b/-1') == 'twoone' and not sh.errors


def test_an_older_version_has_the_type_of_its_file(kind, sh, tmp_path, monkeypatch):
    monkeypatch.setattr(archives, 'at_once', False)
    kind('bill')
    older(tmp_path / 'a', 'one', 'two')
    sh('obty a bill')
    assert words(sh, 'a/-1') == ['bill'] and 'type is bill' in sh('obty a/-1')
    sh('cpf a/-1 a -r; cpf a/original b')  # the first puts it back, and the type stays
    assert marks(tmp_path) == 'bill a\nbill b\n'
    assert sh('catf a b') == 'oneone' and not sh.errors
    sh('obty a/1 nil')
    assert 'read' in sh.errors and marks(tmp_path) == 'bill a\nbill b\n'


def test_rbak_brings_the_type_back(kind, sh, tmp_path):
    kind('bill')
    (tmp_path / 'a').write_text('old')
    sh('obty a bill')
    sh('dlf a')
    assert marks(tmp_path) is None
    sh('rbak a')
    assert (tmp_path / 'a').read_text() == 'old' and marks(tmp_path) == 'bill a\n'
    (tmp_path / 'new').write_text('new')
    sh('cpf new a -r')
    assert marks(tmp_path) is None
    sh('rbak a -r')
    assert (tmp_path / 'a').read_text() == 'old' and marks(tmp_path) == 'bill a\n'


def test_a_directory_where_nothing_can_be_written_still_gives_a_copy(kind, sh, tmp_path):
    kind('bill')
    (tmp_path / 'a').write_text('x')
    sh('obty a bill')
    (tmp_path / 'd').mkdir()
    (tmp_path / 'd' / 'index.type').mkdir()  # in the way, also for root
    sh('cpf a d')
    assert (tmp_path / 'd' / 'a').read_text() == 'x' and 'its type is not kept' in sh.errors


# ------------------------------------------------------------------ CV
def test_cv_shows_the_page_of_a_file_and_edit_its_text(start, kind, tmp_path):
    kind('bill', '?*.bill')
    file = tmp_path / 'my water.bill'
    file.write_text('12')
    d = start()
    d.cmd(f"cv '{file}'")
    win = reading(d)
    assert isinstance(win, TypeWindow) and d.lines[0] == 'Bill 12'
    assert win.title() == f'{file}  (bill)' and 'EDIT (F10)' in d.dm.dm_output
    file.write_text('13')
    d.cmd(f"cv '{file}'")
    assert d.wait(lambda: d.lines[0] == 'Bill 13') and d.dm.cur is win
    d.cmd(f"ce '{file}'")
    assert d.lines == ['13'] and not isinstance(d.dm.cur, FormattedWindow)
    assert os.listdir(tmp_path).count('index.type') == 0


def test_cv_shows_the_page_of_an_older_version(start, kind, sh, tmp_path, monkeypatch):
    monkeypatch.setattr(archives, 'at_once', False)
    kind('bill', '?*.bill')
    for name in 'water.bill', 'set':
        older(tmp_path / name, '12', '13')
    sh('obty set bill')
    d = start()
    for name in 'water.bill', 'set':
        d.cmd(f'cv {tmp_path}/{name}/-1')
        assert d.wait(lambda: not d.dm.held)  # Git may take its time to get it
        assert isinstance(reading(d), TypeWindow) and d.lines[0] == 'Bill 12'
        d.cmd(f'cv {tmp_path}/{name}')
        assert isinstance(reading(d), TypeWindow) and d.lines[0] == 'Bill 13'


def test_a_link_shows_the_page_of_what_it_leads_to(start, kind, tmp_path):
    kind('bill', '?*.bill')
    (tmp_path / 'a.bill').write_text('7')
    (tmp_path / 'latest').symlink_to('a.bill')
    d = start()
    d.cmd(f'cv {tmp_path}/latest')
    reading(d)
    assert d.lines[0] == 'Bill 7'


def test_two_types_give_the_text_and_say_which(start, kind, tmp_path):
    kind('bill', '?*.bill')
    kind('water', 'water?*')
    (tmp_path / 'water.bill').write_text('12')
    d = start()
    d.cmd(f'cv {tmp_path}/water.bill')
    assert d.lines == ['12'] and 'bill and water' in d.dm.dm_output and 'OBTY' in d.dm.dm_output
    (tmp_path / 'index.type').write_text('water water.bill\n')
    d.cmd(f'cv {tmp_path}/water.bill')
    reading(d)
    assert d.lines[0] == 'Water 12'


@pytest.mark.parametrize(
    'show, why',
    [('#!/bin/sh\necho no good >&2\nexit 1\n', 'no good'), ('#!/bin/sh\n', 'wrote no index.md')],
)
def test_a_script_that_fails_leaves_the_text_and_says_why(start, kind, tmp_path, show, why):
    kind('bill', '?*.bill', show=show)
    (tmp_path / 'a.bill').write_text('12')
    d = start()
    d.cmd(f'cv {tmp_path}/a.bill')
    assert d.wait(lambda: why in d.dm.dm_output), d.dm.dm_output
    assert d.lines == ['12'] and not isinstance(d.dm.cur, FormattedWindow)


def test_a_script_that_fails_late_leaves_the_text_too(start, kind, tmp_path):
    kind('bill', '?*.bill', show='#!/bin/sh\nsleep 1\necho no good >&2\nexit 1\n')
    (tmp_path / 'a.bill').write_text('12')
    d = start()
    d.cmd(f'cv {tmp_path}/a.bill')
    assert d.wait(lambda: 'no good' in d.dm.dm_output), d.dm.dm_output
    assert d.lines == ['12']


@needs_cmark
def test_a_set_format_is_shown_and_uasc_shows_the_text(start, tmp_path):
    for name in 'readme', 'b.md', 'c.csv':
        (tmp_path / name).write_text('# Title\n')
    (tmp_path / 'index.type').write_text('markdown readme\nuasc b.md\nuasc c.csv\n')
    d = start()
    d.cmd(f'cv {tmp_path}/readme')
    reading(d)
    assert d.lines[0] == 'Title'
    for name in 'b.md', 'c.csv':
        d.cmd(f'cv {tmp_path}/{name}')
        assert d.lines == ['# Title'], name


def test_a_type_that_is_not_there_is_named_and_the_file_goes_by_itself(start, tmp_path):
    (tmp_path / 'a').write_text('x')
    (tmp_path / 'index.type').write_text('gone a\n')
    d = start()
    d.cmd(f'cv {tmp_path}/a')
    assert d.lines == ['x'] and '"gone"' in d.dm.dm_output and 'no such type' in d.dm.dm_output


def test_the_types_in_a_home_on_another_node_are_waited_for(start, kind, far, tmp_path):  # noqa: F811
    kind('bill', '?*.bill')
    (far.home / 'user_data').mkdir()
    (tmp_path / 'user_data' / 'types').rename(far.home / 'user_data' / 'types')
    (tmp_path / 'a.bill').write_text('12')
    d = start()
    before = time.monotonic()
    d.cmd(f'cv {tmp_path}/a.bill')
    assert time.monotonic() - before < 2 and not d.dm.formatted_window
    far.answers.set()
    assert d.wait(lambda: d.dm.formatted_window)
    reading(d)
    assert d.lines[0] == 'Bill 12'


def test_with_the_homes_node_off_the_text_is_shown_and_the_line_names_it(
    start,
    far,  # noqa: F811
    tmp_path,
):
    far.off = True
    far.answers.set()
    (tmp_path / 'a').write_text('x')
    (tmp_path / 'index.type').write_text('mine a\n')
    d = start()
    d.cmd(f'cv {tmp_path}/a')
    assert d.wait(lambda: 'no such type' in d.dm.dm_output) and '//node_32d8' in d.dm.dm_output
    assert d.lines == ['x']


def test_a_file_of_a_type_can_be_read_in_an_archive(start, kind, tmp_path):
    kind('bill', '?*.bill')
    (tmp_path / 'a.bill').write_text('12')
    subprocess.run(
        [sys.executable, '-m', 'zipfile', '-c', 'all.zip', 'a.bill'], cwd=tmp_path, check=True
    )
    d = start()
    d.cmd(f'cv {tmp_path}/all.zip/a.bill')
    reading(d)
    assert d.lines[0] == 'Bill 12'


def test_wsave_brings_the_page_of_a_file_back(login, kind, tmp_path):  # noqa: F811
    kind('bill', '?*.bill')
    (tmp_path / 'a b.bill').write_text('12')
    d = login()
    d.cmd(f"cv '{tmp_path}/a b.bill'")
    reading(d)
    d.cmd('wsave')
    d = login()
    assert d.wait(lambda: any(isinstance(w, TypeWindow) for w in d.dm.windows))


# ------------------------------------------------------------------ making one
def test_a_new_type_for_files_works_as_it_is_made(start, sh, types_dir, tmp_path):
    sh('crty bill -files')
    assert sh.status == 0
    assert sorted(os.listdir(types_dir / 'bill')) == ['files', 'icon', 'show', 'type']
    assert (types_dir / 'bill' / 'files').read_text() == '?*.bill\n'
    (tmp_path / 'my water.bill').write_text('100% of *it*\n  <b>two\n')
    d = start()
    d.cmd(f"cv '{tmp_path}/my water.bill'")
    reading(d)
    text = '\n'.join(d.lines)
    assert '100% of *it*' in text and '  <b>two' in text, text


def test_a_type_can_not_take_a_word_that_ld_has(sh, types_dir):
    for name in 'pdf', 'dir', 'nil', 'uasc':
        sh(f'crty {name}')
        assert 'is a word that IdaiOS has' in sh.errors and not (types_dir / name).exists()


def test_lty_lists_the_names_and_what_is_built_in(sh, kind):
    kind('bill', '?*.bill', 'bills')
    said = sh('lty')
    assert 'The bill  (?*.bill bills)' in said and '(?*.csv ?*.tsv)' in said
    assert 'Built in, for files' in said and 'PDF files' in said


# ------------------------------------------------------------------ the table that comes along
@pytest.fixture
def table(tmp_path):
    def page(data, name='a.csv'):
        file = tmp_path / name
        file.write_bytes(data if isinstance(data, bytes) else data.encode())
        out = tmp_path / 'out'
        out.mkdir(exist_ok=True)
        run = subprocess.run([sys.executable, TABLE, file], cwd=out, capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        return (out / 'index.html').read_text()

    return page


def test_a_table_finds_what_is_between_the_cells(table):
    for between in ',;\t':
        page = table(f'who{between}sum\nAnn{between}12\n')
        assert '<th>who</th>' in page and '<td align=right>12</td>' in page, between
    page = table('who;sum\nAnn;1,50\nBo;2,25\n')
    assert '<td align=right>1,50</td>' in page and '2 rows, 2 columns' in page


def test_a_table_reads_what_excel_writes(table):
    for data in (
        'who,café\nAnn,1\n'.encode('utf-8-sig'),
        'who\tcafé\nAnn\t1\n'.encode('utf-16'),
        'who,café\nAnn,1\n'.encode('cp1252'),
        'who,café\r\nAnn,1\r\n'.encode(),
    ):
        assert '<th>who</th>\n<th align=right>café</th>' in table(data)


def test_a_table_shows_what_is_in_the_cells_as_text(table):
    page = table('a,b\n"<script>x</script>","two\nlines, ""q"""\n$(rm x),`y`\n', '<i>.csv')
    assert (
        '<script>' not in page
        and '&lt;script&gt;' in page
        and '<title>&lt;i&gt;.csv<' in page
        and '<h1' not in page
    )
    assert 'two\nlines, &quot;q&quot;' in page and '$(rm x)' in page


def test_a_table_of_any_size_has_a_page(table):
    assert 'nothing in it' in table('')
    assert '<th>' not in table('1,2\n3,4\n')
    page = table('a,b\n' + '1,2\n' * 1500)
    assert '1500 rows' in page and 'first 1000' in page and page.count('<tr>') == 1001
    assert '1 row, 3 columns' in table('a,b\n1,2,3\n')


def test_cv_shows_a_table(start, tmp_path):
    (tmp_path / 'a.csv').write_text('who,sum\nAnn,12\n')
    d = start()
    d.cmd(f'cv {tmp_path}/a.csv')
    reading(d)
    text = '\n'.join(d.lines)
    assert 'Ann' in text and '1 row, 2 columns' in text
    d.key(pygame.K_F11)
