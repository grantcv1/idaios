"""Directory types: a kind of directory with an icon, and a script that shows it."""

import gc
import json
import os
import re
import shutil
import signal
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

import pygame
import pytest
from far import far  # noqa: F401  (a fixture)
from test_formatted import find, needs_cmark, reading
from test_icons import picture
from test_savewin import login, saved  # noqa: F401  (a fixture)
from test_tree import click, names

from idaios import SYS_DIR
from idaios.aegis import dirtypes, wild
from idaios.dm import linkmenu, typed
from idaios.dm.formatted import FormattedWindow
from idaios.dm.treewin import TreePane
from idaios.dm.typed import TypeWindow

ICON = '#' * 24 + '\n' + ('#' + '.' * 22 + '#\n') * 16 + '#' * 24 + '\n'
PAGE = '#!/bin/sh\necho "<h1>Kit $(cat "$1/name")</h1><p><a href=more.txt>more</a>" >index.html\n'


@pytest.fixture
def kits(tmp_path):
    """A type "kit", and a directory that says it is one."""

    def make_type(name, show=PAGE, text='A kit\n', icon=ICON):
        folder = tmp_path / 'user_data' / 'types' / name
        folder.mkdir(parents=True, exist_ok=True)
        for file, said in (('show', show), ('type', text), ('icon', icon)):
            (folder / file).write_text(said)

    make_type('kit')
    kit = tmp_path / 'my kit'
    kit.mkdir()
    (kit / 'name').write_text('one')
    (kit / 'index.type').write_text('kit\n')
    make_type.dir = kit
    return make_type


def files_shown(d):
    """The window has the files in a tree, not a page."""
    win = d.dm.cur
    return d.wait(lambda: getattr(win, 'tree', None)) and not isinstance(win, FormattedWindow)


# ------------------------------------------------------------------ which type it is
def test_a_mark_comes_before_the_files_and_only_names_a_type(kits, tmp_path):
    kits('a', text='A\n?*.a_pro\n')
    kits('both', text='Both\n\n?*.a_pro\nparts\n')
    types = dirtypes.types_in(str(tmp_path))
    folder = tmp_path / 'x'
    folder.mkdir()

    def of(*found, mark=None):
        if mark is not None:
            (folder / 'index.type').write_text(mark)
            found = (*found, 'index.type')
        return [t.name for t in dirtypes.fitting(str(folder), list(found), types)[0]]

    assert of('one.a_pro') == ['a'] and of('one.a_pro', 'parts') == ['a', 'both']
    assert of('parts') == of('one.a_prox') == of() == []
    assert of('one.a_pro', mark=' kit \n') == ['kit']
    assert of('one.a_pro', mark='') == ['a']
    for stranger in ('none', '../types/kit', str(tmp_path / 'user_data/types/kit')):
        assert of('one.a_pro', mark=stranger) == []
    assert of('one.a_pro', mark='kit a\n') == ['a']  # which is about a file in it, named a


def test_a_type_of_your_own_comes_before_the_one_of_that_name(kits, tmp_path):
    assert dirtypes.types_in(str(tmp_path))['notes'].path == str(SYS_DIR / 'TYPES' / 'notes')
    kits('notes')
    assert dirtypes.types_in(str(tmp_path))['notes'].path.startswith(str(tmp_path))


def test_half_a_wildcard_and_a_pipe_do_no_harm(kits, tmp_path):
    kits('odd', text='Odd\n{half\n', icon='no dots\n')
    os.mkfifo(tmp_path / 'user_data/types/kit/index.type')
    kind = dirtypes.types_in(str(tmp_path))['odd']
    assert not kind.fits(['{half', 'half']) and kind.icon == ()
    assert dirtypes.mark_in(str(tmp_path / 'user_data/types/kit')) == ''


# ------------------------------------------------------------------ its page
def test_cv_shows_the_page_that_the_script_writes(start, kits):
    d = start()
    d.type("xdmc cv 'my kit'\n")
    assert d.wait(lambda: d.dm.formatted_window)
    win = reading(d)
    assert isinstance(win, TypeWindow) and d.lines[0] == 'Kit one'
    assert win.title() == f'{kits.dir}  (kit)' and 'OPD shows' in d.dm.dm_output
    assert sorted(os.listdir(kits.dir)) == ['index.type', 'name']  # nothing is written there
    (kits.dir / 'name').write_text('two')
    d.cmd(f'cv {kits.dir}')
    assert d.wait(lambda: d.lines[0] == 'Kit two') and d.dm.cur is win
    d.type('x')
    assert 'made from the files' in d.dm.dm_output


def test_a_page_leads_to_further_pages_of_the_directory(start, kits):
    links = '<a href="?part%20a%23b">part</a> <a href="?bad">bad</a>'
    kits('kit', show=f"#!/bin/sh\n[ \"$2\" = bad ] && {{ echo no such part; exit 1; }}\n"
         f"echo \"<p>$# $2 $(cat \"$1/name\")</p>\" '{links}' >index.html\n")  # fmt: skip
    d = start()
    d.cmd(f'cv {kits.dir}')
    main = reading(d)
    assert d.lines[0] == '1 one'
    find(d, 'part')
    d.key(pygame.K_RETURN)
    page = reading(d)
    assert page is not main and d.lines[0] == '2 part a#b one'
    assert page.title() == f'{kits.dir}  (kit: part a#b)'
    d.cmd('link more')
    assert 'goes with the one' in d.dm.dm_output
    d.cmd('wsave')
    assert '1 not' in d.dm.dm_output
    d.cmd('(0,0)dr;(400,300)cc')
    copy = reading(d)
    assert copy is not page and d.lines[0] == '2 part a#b one'
    d.dm.remove_window(copy)
    d.dm.go_view(main.active)
    find(d, 'bad')
    d.key(pygame.K_RETURN)
    assert d.dm.dm_output == 'Type kit failed: no such part.' and d.dm.cur is main
    (kits.dir / 'name').write_text('two')
    d.cmd(f'cv {kits.dir}')
    assert d.wait(lambda: main.pad.lines[0] == '1 two') and page.pad.lines[0].endswith('one')


def test_a_page_writes_a_command_and_keeps_up_with_it(start, kits):
    links = '<a href="sh:args%20%23two%20%3Ename">go</a> <a href="sh:args%0Adlf%20name">bad</a>'
    links += ' <a href="help:types">about</a> <a href="help:nothing">none</a>'
    kits('kit', show=f'#!/bin/sh\necho "<p>$(cat "$1/name")</p>" \'{links}\' >index.html\n')
    d = start()
    d.cmd(f'cv {kits.dir}')
    main = reading(d)
    find(d, 'bad')
    d.key(pygame.K_RETURN)
    assert 'cannot be typed' in d.dm.dm_output and d.dm.cur is main
    find(d, 'none')
    d.key(pygame.K_RETURN)
    assert 'No help for "nothing"' in d.dm.dm_output
    find(d, 'about')
    d.key(pygame.K_RETURN)
    assert d.dm.cur.title() == '/sys/help/types.hlp' and d.lines[0].startswith('TYPES')
    d.cmd('wc')
    d.dm.go_view(main.active)
    find(d, 'go')
    d.key(pygame.K_RETURN)
    shell = d.dm.cur
    assert d.prompt() and shell.in_pad.lines == ['args #two >name']
    assert (kits.dir / 'name').read_text() == 'one'
    d.cmd('ce name')  # SAVE counts as well
    d.type('x')
    d.cmd('pw')
    assert d.wait(lambda: main.pad.lines[0] == 'xone')
    d.dm.go_view(main.active)
    main.doc.made = old = b'not as it was'
    main.hidden = True
    main.stale = True
    d.wait(lambda: False, 0.5)
    assert main.doc.made == old  # one that is out of sight can wait
    main.hidden = False
    assert d.wait(lambda: main.doc.made != old)


def test_one_shell_does_for_all_the_commands_of_a_page(start, kits):
    links = ' '.join(
        f'<a href="sh:{quote(line)}">{name}</a>'
        for name, line in (
            ('slow', '/bin/sh -c "sleep 1"'),
            ('say', 'args ""'),
            ('ask', '/bin/sh -c "read x"'),
        )
    )
    kits('kit', show=f"#!/bin/sh\necho '<p>{links}</p>' >index.html\n")
    d = start()
    d.cmd(f'cv {kits.dir}')
    page = reading(d)

    def press(name):
        d.dm.go_view(page.active)
        find(d, name)
        d.key(pygame.K_RETURN)
        return d.dm.cur

    shell = press('slow')
    assert not shell.at_prompt and press('say') is shell  # before it has even started
    assert shell.in_pad.lines[-1] == 'args ""' and d.prompt()
    assert press('slow') is shell and shell.in_pad.lines == ['/bin/sh -c "sleep 1"']
    d.type('\n')
    assert d.wait(lambda: shell.programs) and press('say') is shell  # while it runs
    d.type('one')
    assert press('slow') is shell and shell.in_pad.lines == ['args "one"']  # not lost
    assert 'this one first' in d.dm.dm_output
    d.type('\n')
    assert d.wait(lambda: 'one' in shell.transcript.lines) and d.prompt()
    assert press('ask') is shell
    d.type('\n')
    assert d.wait(lambda: shell.programs and shell.wants_line())
    assert (other := press('say')) is not shell  # it would be the answer
    assert d.prompt() and press('slow') is other


@pytest.mark.parametrize('here', [False, True])
def test_the_page_goes_with_the_last_window_that_needs_it(start, kits, here):
    kits('kit', show=PAGE + 'echo "all about it" >more.txt\n')
    d = start()
    d.cmd(f'cv {kits.dir}')
    win = reading(d)
    folder = win.folder.name
    find(d, 'more')
    if here:
        d.cmd('cv -here')
    else:
        d.key(pygame.K_RETURN)
    text = d.dm.cur
    assert d.lines == ['all about it'] and text is not win
    d.cmd('link more')
    assert 'goes with the page' in d.dm.dm_output
    d.cmd('wsave')
    assert '1 not' in d.dm.dm_output
    d.dm.remove_window(win)
    win.doc.thread.join()
    del win
    assert os.path.exists(folder)
    d.dm.remove_window(text)
    del text
    d.dm.draw()
    # a window and its panes know each other, so Python takes them away in its own time
    assert d.wait(lambda: gc.collect() is not None and not os.path.exists(folder))


def test_an_aegis_script_gets_the_name_and_an_empty_directory(start, kits):
    kits('kit', show='args "<p>^1" >index.html\nld >>index.html\nargs ^"wd" >>index.html\n')
    d = start()
    d.cmd(f'cv {kits.dir}')
    win = reading(d)
    said = ' '.join(d.lines)
    assert str(kits.dir) in said and win.folder.name in said and 'more' not in said


def test_the_directorys_own_page_comes_first_and_the_right_button_shows_files(start, kits):
    d = start()
    (kits.dir / 'index.html').write_text('<p>By hand')
    d.cmd(f'cv {kits.dir}')
    assert reading(d).pad.path == str(kits.dir / 'index.html')
    (kits.dir / 'index.html').unlink()
    d.dm.remove_window(d.dm.cur)
    d.type("'my kit'")
    d.dm.cur.active.go(0, 4)
    d.cmd('cv -here')
    assert files_shown(d)


def test_a_second_window_on_the_page(start, kits):
    d = start()
    d.cmd(f'cv {kits.dir}')
    first = reading(d)
    d.cmd('cc')
    second = reading(d)
    assert second is not first and type(second) is TypeWindow and d.lines[0] == 'Kit one'


# ------------------------------------------------------------------ when it goes wrong
@pytest.mark.parametrize(
    'show, why',
    [
        ('#!/bin/sh\necho first >&2; echo the disk is full >&2; exit 3\n', 'the disk is full'),
        ('#!/bin/sh\ntrue\n', 'wrote no index.md'),
        ('#!/no/such/program\n', 'needs /no/such/program'),
        ('catf /no/such/file\n', 'no/such/file'),
    ],
)
def test_a_script_that_fails_leaves_the_files_and_says_why(start, kits, show, why):
    kits('kit', show=show)
    d = start()
    d.cmd(f'cv {kits.dir}')
    assert d.wait(lambda: 'Type kit' in d.dm.dm_output and why in d.dm.dm_output), d.dm.dm_output
    assert files_shown(d) and d.wait(lambda: 'name' in names(d))
    assert not [w for w in d.dm.windows if isinstance(w, TypeWindow)]


def test_a_script_that_takes_too_long_is_stopped_with_all_that_it_started(
    start, kits, tmp_path, monkeypatch
):
    monkeypatch.setattr(typed, 'PATIENCE', 1)
    kits('kit', show=f'#!/bin/sh\nsleep 60 & echo $! >{tmp_path}/pid\nwait\n')
    d = start()
    shell = d.dm.cur
    before = time.monotonic()
    d.cmd(f'(100,100)dr;(900,700) cv {kits.dir}')
    assert time.monotonic() - before < 0.9  # the DM goes on meanwhile
    where = d.dm.cur.rect.copy()
    assert isinstance(d.dm.cur, TypeWindow)
    d.dm.pop(shell)
    d.dm.go_view(shell.inp)
    assert d.wait(lambda: 'more than 1 seconds' in d.dm.dm_output)
    assert d.dm.cur is shell  # where you went on
    new = next(w for w in d.dm.windows if w is not shell)
    assert new.rect == where and d.wait(lambda: new.tree)
    pid = int((tmp_path / 'pid').read_text())

    def gone():
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rpartition(')')[2].split()[0] == 'Z'

    assert d.wait(gone)


def test_closing_the_window_stops_the_script(start, kits, tmp_path):
    kits('kit', show='#!/bin/sh\nexec sleep 60\n')
    d = start()
    d.cmd(f'cv {kits.dir}')
    win = d.dm.cur
    (script,) = win.doc._running
    d.dm.remove_window(win)
    assert script.process.wait(5) == -signal.SIGKILL
    win.doc.thread.join(5)
    assert not win.doc.thread.is_alive()


def test_two_types_that_fit_and_one_that_is_not_there(start, kits):
    kits('a', text='A\nname\n')
    kits('b', text='B\nname\n')
    (kits.dir / 'index.type').unlink()
    d = start()
    d.cmd(f'cv {kits.dir}')
    assert 'any of a and b' in d.dm.dm_output and files_shown(d)
    (kits.dir / 'index.type').write_text('nets')
    d.cmd(f'cv {kits.dir}')
    assert '"nets" in index.type - no such type' in d.dm.dm_output and files_shown(d)


def test_with_the_homes_node_off_the_line_names_it(start, kits, far, tmp_path):  # noqa: F811
    far.off = True
    far.answers.set()
    (kits.dir / 'index.type').write_text('mine')
    d = start()
    d.cmd(f'cv {kits.dir}')
    assert d.wait(lambda: 'no such type' in d.dm.dm_output) and '//node_32d8' in d.dm.dm_output


def test_the_types_in_a_home_on_another_node_are_waited_for_in_the_background(
    start,
    kits,
    far,  # noqa: F811
    tmp_path,
):
    (far.home / 'user_data').mkdir()
    (tmp_path / 'user_data' / 'types').rename(far.home / 'user_data' / 'types')
    d = start()
    before = time.monotonic()
    d.cmd(f'cv {kits.dir}')
    assert time.monotonic() - before < 2 and not d.dm.formatted_window
    far.answers.set()
    assert d.wait(lambda: d.dm.formatted_window)
    reading(d)
    assert d.lines[0] == 'Kit one'


# ------------------------------------------------------------------ the icon and the tree
@pytest.mark.parametrize('size', [(1280, 1024), (640, 360)])
def test_the_icon_is_the_types_own_under_the_directorys_name(start, kits, size):
    d = start(size=size)
    d.cmd(f'cv {kits.dir}')
    win = reading(d)
    d.cmd('icon')
    assert win.icon and win.icon_label() == 'my kit'
    dots = picture(d.dm, win)
    k = 2 if size[0] == 1280 else 1
    assert sum(map(sum, dots)) == ICON.count('#') * k * k
    assert max(map(sum, dots)) == 24 * k


def test_the_tree_names_the_type_and_sees_a_new_mark(start, kits, tmp_path):
    (tmp_path / 'plain').mkdir()
    d = start()
    d.type('opd\n')
    assert d.wait(lambda: d.dm.cur.tree)

    def types():
        return {r.name: r.type for r in d.dm.cur.tree.rows}

    assert types()['my kit'] == 'kit' and types()['plain'] == 'dir'
    d.dm.draw()
    kits('drawings of kits')
    (kits.dir / 'index.type').write_text('drawings of kits')
    assert d.wait(lambda: types()['my kit'] == 'drawings of kits')
    d.dm.draw()
    d.prompt()
    click(d, 'my kit', dx=-16)  # its box still opens it
    assert d.wait(lambda: 'name' in names(d))


def test_wsave_brings_the_page_back(login, kits, tmp_path):  # noqa: F811
    d = login()
    assert d.prompt()
    d.cmd(f'(100,100)dr;(900,700) cv {kits.dir}')
    reading(d)
    d.cmd('wsave')
    assert re.search(r"\(100,100\)dr; \(900,700\) cv '.*/my kit'", saved(tmp_path))
    d = login()
    assert d.wait(lambda: any(isinstance(w, TypeWindow) for w in d.dm.windows))
    win = next(w for w in d.dm.windows if isinstance(w, TypeWindow))
    assert d.wait(lambda: win.pad.lines[0] == 'Kit one') and win.rect.topleft == (100, 100)


# ------------------------------------------------------------------ notes
@needs_cmark
def test_a_directory_of_notes_lists_them_by_their_first_lines(start, tmp_path):
    notes = tmp_path / 'my notes'
    (notes / 'old').mkdir(parents=True)
    texts = {
        'pay him.md': '\n# Pay *the* [man]\nsoon',
        'b.txt': 'Buy <wood> & 1_000 nails\n',
        'empty': '',
        'b.txt.bak': 'Buy nothing\n',
        'photo.jpg': '\xff\xd8\0',
        'index.type': 'notes\n',
        '.hidden': 'x',
    }
    for n, (name, text) in enumerate(texts.items()):
        (notes / name).write_text(text)
        os.utime(notes / name, (1.7e9 - n * 86400,) * 2)
    d = start()
    d.type("xdmc cv 'my notes'\n")
    assert d.wait(lambda: d.dm.formatted_window)
    reading(d)
    said = '\n'.join(d.lines)
    assert 'my notes' not in said and 'my notes' in d.dm.cur.title()  # once is enough
    order = ['Pay *the* [man]', 'Buy <wood> & 1_000 nails', 'empty', 'Also here']
    assert [said.index(s) for s in order] == sorted(said.index(s) for s in order)
    assert 'old/' in said and 'photo.jpg' in said
    assert not any(s in said for s in ('nothing', 'index.type', 'hidden'))
    find(d, 'Pay')
    d.key(pygame.K_RETURN)
    assert reading(d).pad.path == str(notes / 'pay him.md')


def test_the_types_that_come_with_idaios_are_whole():
    for kind in dirtypes.types_in('/no/home').values():
        folder = Path(kind.path)
        lines = (folder / 'icon').read_text().splitlines()
        assert len(lines) == dirtypes.ICON[1] and {len(s) for s in lines} == {dirtypes.ICON[0]}
        assert set(''.join(lines)) == {'.', '#'} and os.path.isfile(kind.script)
        assert (folder / 'type').read_text().splitlines()[0].strip()
        assert all(wild._component_regex(s) for s in kind.signs)


# ------------------------------------------------------------------ the commands
@pytest.fixture
def types_dir(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    return tmp_path / 'user_data' / 'types'


def test_crd_makes_a_directory_of_a_type(sh, types_dir, tmp_path):
    sh('crd a b -type notes')
    assert sh.status == 0
    for name in 'ab':
        assert (tmp_path / name / 'index.type').read_text() == 'notes\n'
    sh('crd c -type nots')
    assert '"nots" - no such type' in sh.errors and not (tmp_path / 'c').exists()
    sh('crd plain')
    assert os.listdir(tmp_path / 'plain') == []


def test_a_new_type_works_as_it_is_made(start, sh, types_dir, tmp_path):
    assert 'Type "photos" created' in sh('crty photos')
    assert sorted(os.listdir(types_dir / 'photos')) == ['icon', 'show', 'type']
    assert dirtypes.types_in(str(tmp_path))['photos'].icon
    sh('crty photos')
    assert 'already exists' in sh.errors
    sh('crty notes')
    assert 'already exists' in sh.errors and not (types_dir / 'notes').exists()
    for name in ('../x', '.x', 'a/b', "' a'"):
        sh(f'crty {name}')
        assert 'not a name for a type' in sh.errors
    sh('crd crete -type photos')
    (tmp_path / 'crete' / 'a b.txt').write_text('hello')
    d = start()
    d.cmd('cv ~/crete')
    reading(d)
    find(d, 'a b.txt')
    d.key(pygame.K_RETURN)
    assert d.lines == ['hello']


def test_the_photos_in_the_help_page_are_shown(sh, types_dir, tmp_path):
    page = (SYS_DIR / 'HELP' / 'TYPES.HLP').read_text()
    show = re.search(r'\n((?:    .*\n)*    ld .*jpg.*\n)', page)[1]
    (tmp_path / 'p').mkdir()
    (tmp_path / 'p' / 'a b.jpg').write_text('')
    (tmp_path / 'show').write_text(show)
    sh(f'sh show {tmp_path}/p')
    assert (tmp_path / 'index.md').read_text() == f'![](<{tmp_path}/p/a b.jpg>)\n'


def test_a_type_is_installed_from_wherever_it_is(sh, types_dir, tmp_path):
    kit = tmp_path / 'from' / 'user_data' / 'types' / 'kit'
    kit.mkdir(parents=True)
    (kit / 'show').write_text('first')
    (kit / 'type').write_text('A kit\n')
    shutil.make_archive(str(tmp_path / 'kits'), 'zip', kit.parent)
    for source in ('from', 'from/user_data/types', 'from/user_data/types/kit', 'kits.zip'):
        assert 'Type "kit" installed' in sh(f'inty kit {source}'), sh.errors
        assert (types_dir / 'kit' / 'show').read_text() == 'first'
        sh('dlty kit')
        assert os.listdir(types_dir) == []
    sh('inty kit from')
    (kit / 'show').write_text('second')
    sh('inty kit from')
    assert 'already exists' in sh.errors
    assert 'show' in sh('inty kit from -r -l')
    assert (types_dir / 'kit' / 'show').read_text() == 'second'
    sh('inty kit ~/user_data/types -r')
    assert 'where the type is installed' in sh.errors
    sh('inty nets from')
    assert 'no type "nets"' in sh.errors
    sh('inty kit show_me')
    assert 'name not found' in sh.errors
    sh('inty kit from/user_data/types/kit/type')
    assert 'not a directory or a zip file' in sh.errors
    assert os.listdir(types_dir) == ['kit']


def test_a_zip_file_can_not_write_elsewhere(sh, types_dir, tmp_path):
    with zipfile.ZipFile(tmp_path / 'bad.zip', 'w') as z:
        z.writestr('kit/show', 'x')
        z.writestr('../../../../../../../../../../' + str(tmp_path / 'out'), 'x')
    sh('inty kit bad.zip')
    assert not (tmp_path / 'out').exists() and os.listdir(types_dir / 'kit') == ['show']


def test_types_are_listed_with_what_they_are_and_deleted(sh, types_dir, tmp_path):
    sh('inty notes /SYS/TYPES; crty kit')
    listed = sh('lty')
    assert listed.index('kit ') < listed.index('notes  ')
    assert (
        listed.partition('/SYS/TYPES')[2].split()[0] == 'deleted'
        and 'notes' not in listed.partition('/SYS/TYPES')[2]
    )
    assert listed.count('newest first') == 1
    assert sh('dlty notes -l').startswith('"notes" deleted.\n')
    listed = sh('lty')
    assert listed.index('kit ') < listed.index('/SYS/TYPES') < listed.index('notes  ')
    sh('dlty nets')
    assert 'no such type' in sh.errors


def test_a_type_that_comes_along_is_turned_off_and_on(sh, types_dir, tmp_path):
    def there():
        return 'notes' in dirtypes.types_in(str(tmp_path))

    assert 'is off now' in sh('dlty notes') and not there()
    assert (SYS_DIR / 'TYPES/notes/show').exists()  # an update would bring it back
    assert 'Turned off: notes.' in sh('lty')
    sh('dlty notes')
    assert 'off already' in sh.errors
    assert 'on again' in sh('inty notes') and there() and os.listdir(types_dir) == []
    assert 'on already' in sh('inty notes')
    sh('dlty notes; inty notes /SYS/TYPES')  # one of your own is never off
    assert (types_dir / 'notes' / 'show').exists() and there()
    sh('inty notes')
    assert 'you have your own' in sh.errors
    assert 'that comes with IdaiOS is used now' in sh('dlty notes') and there()
    sh('inty nets')
    assert 'say where it is' in sh.errors


# ------------------------------------------------------------------ what was deleted
@needs_cmark
def test_the_page_and_the_icon_of_what_was_deleted(start, tmp_path):
    (tmp_path / 'notes').mkdir()
    for name in ('a_plan_*.md', 'b'):
        (tmp_path / 'notes' / name).write_text('the plan')
    (tmp_path / 'new').write_text('new')
    d = start()
    d.type('cpf new notes/b -r; dlt notes\n')
    d.prompt()
    store = tmp_path / 'user_data/deleted'
    (store / '2026-12-30').mkdir()
    (store / '2026-12-30/.odd.kept').write_text('[]')
    d.cmd('cv ~/user_data/deleted')
    win = reading(d)
    assert isinstance(win, TypeWindow) and d.lines[0] == 'What can come back'
    text = '\n'.join(d.lines)
    assert '~/notes/ deleted by DLT' in text and '~/notes/b replaced by CPF' in text
    assert 'odd' not in text
    find(d, 'notes/b')
    d.key(pygame.K_RETURN)
    assert d.lines == ['the plan']


def test_a_link_to_a_typed_directory_has_its_picture_and_opens_its_page(start, tmp_path):
    (tmp_path / 'user_data/links').mkdir(parents=True)
    (tmp_path / 'user_data/links' / 'deleted').symlink_to(tmp_path / 'user_data/deleted')
    (tmp_path / 'user_data/links' / 'plain').symlink_to(tmp_path)
    (tmp_path / 'plan').write_text('the plan')
    d = start()
    d.type('dlf plan\n')
    d.prompt()
    small = dirtypes.types_in(str(tmp_path))['deleted'].small

    d.cmd('links -menu')
    items = {i.name: i for i in d.dm.link_menu.panels[0].items}
    assert items['deleted'].icon == small and items['plain'].icon is linkmenu.DIRECTORY
    d.dm.draw()
    d.dm.pick_link(items['deleted'])
    win = reading(d)
    assert isinstance(win, TypeWindow) and d.lines[0] == 'What can come back'
    d.cmd('wc')

    d.cmd('links')
    win = d.dm.cur
    assert d.wait(lambda: win.tree and any(r.to for r in win.tree.rows))
    row = next(r for r in win.tree.rows if r.to)
    assert row.type == 'link' and row.to == 'deleted'
    assert tuple(win.tree.small['deleted']) == small
    d.dm.draw()
    win.tree.go(win.tree.rows.index(row))
    d.key(pygame.K_RETURN)
    assert d.wait(lambda: isinstance(d.dm.cur, TypeWindow))


def test_a_shell_of_an_older_version_still_shows_its_tree():
    pane = TreePane()
    row = [0, 'dir', 'notes', '//node_1/notes', 'notes', '', '', '', False]
    said = {'rows': [row], 'at': '/', 'wd': '/', 'nd': '/', 'case': True, 'more': False}
    pane.take(json.dumps(said))
    assert pane.rows[0].to == '' and not pane.small


def test_the_types_that_come_with_it_have_whole_icons():
    for kind in dirtypes.types_in('/nowhere').values():
        assert [len(row) for row in kind.icon] == [24] * 18, kind.name
        if not kind.files:  # lists of names have a picture for directories only
            assert len(kind.small) == 10, kind.name  # fits a line on the uConsole
            assert len({len(row) for row in kind.small}) == 1, kind.name
        assert kind.about and os.access(kind.script, os.R_OK)
