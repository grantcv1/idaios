"""Words beside names in the tree, from the script "marks" of a directory's type."""

import json
import os
import time

import driver
import pytest
from test_tree import click, names

from idaios.aegis import dirtypes, marks
from idaios.aegis.names import to_aegis
from idaios.aegis.tree import Tree
from idaios.dm.treewin import TreePane

SAY = '#!/bin/sh\ncat "$1/said"\n'


@pytest.fixture
def make_type(tmp_path):
    def make(name, signs, script=SAY):
        folder = tmp_path / 'user_data' / 'types' / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'type').write_text(f'{name}\n{signs}\n')
        (folder / 'show').write_text('#!/bin/sh\necho "# Kit" >index.md\n')
        if script:
            (folder / 'marks').write_text(script)
        return folder

    return make


@pytest.fixture
def kit(tmp_path, make_type):
    make_type('kit', '.kit')
    kit = tmp_path / 'kit'
    for name in ('.kit', 'a.txt', 'b c.txt', 'in/deep/x', 'all/y'):
        (kit / name).parent.mkdir(parents=True, exist_ok=True)
        (kit / name).write_text('')
    (kit / 'said').write_text('old b c.txt\nnew in/deep/x\nlost all/\nmuch-too-long .\n')
    return kit


@pytest.fixture
def d(kit, tmp_path, monkeypatch):
    d = driver.make(tmp_path, monkeypatch)
    d.prompt()
    return d


def words(d):
    tree = d.dm.cur.tree
    return {r.name: r.mark for r in tree.rows if r.mark} if tree else {}


def test_the_types_words_are_beside_the_names(d, kit):
    d.type('opd kit kit/in/deep kit/all\n')
    want = {'b c.txt': 'old', 'x': 'new', 'all': 'lost', 'y': 'lost'}
    assert d.wait(lambda: want.items() <= words(d).items()), words(d)
    top = next(r for r in d.dm.cur.tree.rows if r.depth == 0)
    assert 'a.txt' not in words(d) and top.mark in ('', 'much-too')
    d.dm.draw()
    d.prompt()
    click(d, 'b c.txt')  # the column takes nothing from the names
    assert d.wait(lambda: [r.name for r in d.dm.cur.tree.selected] == ['b c.txt'])


def test_the_directory_itself_has_a_word_while_it_is_open(d, kit):
    d.type('opd\n')
    assert d.wait(lambda: d.dm.cur.tree and 'kit' in names(d))
    assert not words(d)
    d.type('opd kit\n')
    assert d.wait(lambda: words(d).get('kit') == 'much-too')
    d.type('opd kit -off\n')
    assert d.wait(lambda: not words(d))


def test_the_words_follow_a_command_and_the_disk(d, kit):
    d.type('opd kit\n')
    assert d.wait(lambda: 'b c.txt' in words(d))
    d.type("args 'hot a.txt' >kit/said\n")
    assert d.wait(lambda: words(d) == {'a.txt': 'hot'}, 1.9), (words(d), d.dm.transcript.lines[-4:])
    d.prompt()
    (kit / 'said').write_text('cold a.txt\n')
    assert d.wait(lambda: words(d) == {'a.txt': 'cold'})
    (kit / 'said').write_text('')
    assert d.wait(lambda: not words(d))


def test_a_slow_script_holds_nobody_up_and_is_stopped(d, make_type, tmp_path):
    make_type('kit', '.kit', f'#!/bin/sh\necho $$ >{tmp_path}/pid\nexec sleep 60\n')
    before = time.monotonic()
    d.type('opd kit\n')
    assert d.wait(lambda: d.dm.cur.tree and 'a.txt' in names(d)) and d.prompt()
    assert time.monotonic() - before < 5 and not words(d)
    assert d.wait(lambda: (tmp_path / 'pid').exists() and (tmp_path / 'pid').read_text().strip())
    pid = int((tmp_path / 'pid').read_text())
    d.type('quit\n')
    assert d.wait(lambda: not os.path.exists(f'/proc/{pid}'))


def test_a_script_past_its_time_or_that_fails_leaves_no_words(kit, make_type, monkeypatch):
    monkeypatch.setattr(marks, 'PATIENCE', 0.2)
    for script in ('echo old a.txt; sleep 60', 'echo old a.txt; exit 1'):
        run = marks.Run(str(make_type('kit', '.kit', f'#!/bin/sh\n{script}\n') / 'marks'), '/', '/')
        run.found = {'a.txt': 'before'}
        run.start()
        end = time.monotonic() + 5
        while not run.ended() and time.monotonic() < end:
            time.sleep(0.01)
        assert run.found == {} and run.process is None


def test_a_mark_in_the_directory_leaves_the_words(kit, make_type, tmp_path, monkeypatch):
    """Its page is that of the type it names, and the names still have their words."""
    monkeypatch.setenv('HOME', str(tmp_path))
    (kit / 'index.type').write_text('notes\n')
    tree = Tree(str(kit))

    def rows():
        tree._marks.news()
        rows = tree.rows(to_aegis)
        tree._marks.start(False)
        return {r[2]: r for r in rows}

    tree._kinds.refresh()
    rows()
    end = time.monotonic() + 5
    while not rows()['b c.txt'][10] and time.monotonic() < end:
        time.sleep(0.01)
    found = rows()
    tree.close()
    assert found['b c.txt'][10] == 'old' and next(iter(found.values()))[4] == 'notes'


def test_a_type_that_goes_by_hidden_names_gives_way(make_type, tmp_path):
    make_type('kept', '.kept')
    make_type('kit', '.kit')
    make_type('plan', '?*.plan')
    types = dirtypes.types_in(str(tmp_path))

    def of(*found):
        return [t.name for t in dirtypes.fitting('/no', list(found), types)[0]]

    assert of('.kit') == ['kit'] and of('.kit', 'a.plan') == ['plan']
    assert of('.kit', '.kept') == ['kept', 'kit']


def test_rows_from_an_older_shell_have_no_words():
    row = [0, 'open', 'x', '/x', 'dir', '', '', '', False, '']
    pane = TreePane()
    for more, mark in ([], ''), (['new'], 'new'), (['new', 'later'], 'new'):
        pane.take(
            json.dumps(
                {'rows': [row + more], 'at': '/x', 'wd': '/', 'nd': '', 'case': 1, 'more': 0}
            )
        )
        assert pane.rows[0].mark == mark and pane.marked == bool(mark)
