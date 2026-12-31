"""Tab finishes the name that is being typed: files, commands, users, nodes, help topics."""

import json
import threading

import pygame
import pytest
from driver import CTRL, F

from idaios.aegis import complete as names_that_fit
from idaios.aegis import names
from idaios.aegis.complete import ANSWER, DM_LINE, SHELL, Place, complete, spell, word_at
from idaios.net import info

TAB = pygame.K_TAB


def tab(place, line, col=None):
    """The line after Tab, and the names it shows."""
    col = len(line) if col is None else col
    found = complete(line, col, place)
    if found is None:
        return None
    return line[: found.start] + found.text + line[col:], found.choices


@pytest.fixture
def here(sh, files, tmp_path):
    files(
        notes='',
        november='',
        Readme='',
        work__plan='',
        **{'My Documents__a b.txt': '', "it's": '', 'n[1]': ''},
    )
    (tmp_path / '.secret').write_text('')
    return Place(str(tmp_path), str(tmp_path), search=('.', '~/com'))


# ------------------------------------------------------------------ the line
@pytest.mark.parametrize(
    ('line', 'text', 'command'),
    [
        ('ld no', 'no', 'LD'),
        ('no', 'no', ''),
        ('ld a; no', 'no', ''),
        ('ld a | no', 'no', ''),
        ('if no', 'no', ''),
        ('if existf a then no', 'no', ''),
        ('catf <no', 'no', '>'),
        ('catf a >>?no', 'no', '>'),
        ('>log catf no', 'no', 'CATF'),
        ("ld 'a no", 'a no', 'LD'),
        ("ld 'a b'/no", 'a b/no', 'LD'),
        ('ld a@ no', 'a no', 'LD'),
        ('ld "a@"no', 'a"no', 'LD'),
        ('ld a#no', 'a#no', 'LD'),
    ],
)
def test_the_word_that_is_being_typed(line, text, command):
    word = word_at(line)
    assert (word.text, word.command) == (text, command)


@pytest.mark.parametrize('line', ['', 'ld ', 'ld # no', "ld 'a' "])
def test_no_word_is_being_typed(line):
    assert word_at(line) is None


@pytest.mark.parametrize('syntax', [SHELL, DM_LINE])
@pytest.mark.parametrize(
    'name',
    ['plain', 'a b', "it's", 'say "x"', 'it\'s "x"', 'n[1].txt', '~/a b/c d', '#1', 'a;b', 'a@b'],
)
def test_a_name_reads_back_as_it_was_spelled(name, syntax):
    assert word_at('ld ' + spell(name, syntax), syntax).text == name


def test_the_shell_reads_a_spelled_name(sh, here):
    line, _ = tab(here, 'ld -c My')
    assert sh(line) == 'a b.txt\n'
    line, _ = tab(here, 'args it')
    assert sh(line) == "it's\n"


# ------------------------------------------------------------------ files
def test_one_name_is_finished_with_a_blank(here):
    assert tab(here, 'catf not') == ('catf notes ', [])
    assert tab(here, 'catf work/p') == ('catf work/plan ', [])
    assert tab(here, 'catf >not') == ('catf >notes ', [])


def test_a_directory_is_finished_with_a_slash(here):
    assert tab(here, 'ld wo') == ('ld work/', [])
    assert tab(here, 'ld wo/plan', col=5) == ('ld work/plan', [])


def test_more_than_one_name_goes_as_far_as_they_agree(here):
    assert tab(here, 'catf n') == ('catf n', ['n[1]', 'notes', 'november'])
    assert tab(here, 'catf no') == ('catf no', ['notes', 'november'])


def test_a_name_with_blanks_gets_quotes(here, files):
    assert tab(here, 'ld My') == ("ld 'My Documents'/", [])
    assert tab(here, "ld 'My Documents'/a") == ("ld 'My Documents'/'a b.txt' ", [])
    files(**{'My Music': ''})
    line, choices = tab(here, 'ld My')
    assert line == "ld 'My " and choices == ['My Documents/', 'My Music']
    assert tab(here, line + 'D') == ("ld 'My Documents'/", [])


def test_capitals_count_only_if_a_name_has_them(here, files):
    assert tab(here, 'catf read') == ('catf Readme ', [])
    files(reader='')
    assert tab(here, 'catf read') == ('catf reader ', [])


def test_names_with_dashes(here, files):
    files(**{'plan-a': '', 'plan-b': '', 'to_do': '', 'x\u2013y': '', 'Net-Plan': ''})
    assert tab(here, 'catf pl') == ('catf plan-', ['plan-a', 'plan-b'])
    assert tab(here, 'catf plan-b') == ('catf plan-b ', [])
    assert tab(here, 'catf to-') == ('catf to_do ', [])
    assert tab(here, 'catf x-') == ('catf x\u2013y ', [])
    assert tab(here, 'catf net_') == ('catf Net-Plan ', [])


def test_a_dash_as_typed_comes_first(here, files):
    files(**{'a-1': '', 'a_2': ''})
    assert tab(here, 'catf a-') == ('catf a-1 ', [])


def test_names_with_a_dot_only_when_it_is_typed(here):
    assert '.secret' not in tab(here, 'ld ./')[1]
    assert tab(here, 'ld .s') == ('ld .secret ', [])


def test_wd_takes_directories_only(here, files):
    files(worn='')
    assert tab(here, 'ld wo')[1] == ['work/', 'worn']
    assert tab(here, 'wd wo') == ('wd work/', [])


def test_names_that_begin_at_another_directory(here, tmp_path):
    above = Place(str(tmp_path / 'work'), str(tmp_path))
    assert tab(above, 'catf ~/not') == ('catf ~/notes ', [])
    assert tab(above, 'catf \\not') == ('catf \\notes ', [])
    assert tab(above, 'catf /SYS/HELP/DM_E') == ('catf /SYS/HELP/DM_EDIT.HLP ', [])
    assert tab(above, 'ld /SY') == ('ld /SYS/', [])


def test_nothing_fits(here):
    found = complete('ld xyz', 6, here)
    assert found.text == 'xyz' and found.looked_for == 'xyz'
    with pytest.raises(FileNotFoundError):
        complete('ld nowhere/x', 12, here)


def test_a_name_with_a_newline_is_never_typed(here, tmp_path):
    (tmp_path / 'trap\nargs caught').write_text('')
    assert complete('catf tr', 7, here).looked_for == 'tr'


# ------------------------------------------------------------------ commands and topics
def test_a_command(here, tmp_path):
    assert tab(here, 'lcn')[0] == 'lcnode '
    assert tab(here, 'LCN')[0] == 'LCNODE '
    assert tab(here, 'keyc') == ('keyc', [])  # the DM's
    assert tab(here, 'xdmc keyc')[0] == 'xdmc keycard '
    (tmp_path / 'com').mkdir()
    (tmp_path / 'com' / 'zebra').write_text('args x\n')
    assert tab(here, 'ld; zeb') == ('ld; zebra ', [])


def test_a_text_file_here_is_not_a_command(here, files, tmp_path):
    files(zebra='')
    assert complete('zeb', 3, here).looked_for == 'zeb'
    (tmp_path / 'zebra').chmod(0o755)
    assert tab(here, 'zeb') == ('zebra ', [])


def test_help_takes_topics(here):
    assert tab(here, 'help dm_ed') == ('help dm_edit ', [])
    assert tab(here, 'help DM_ED') == ('help DM_EDIT ', [])
    assert 'keycard' in tab(here, 'help key')[1]


# ------------------------------------------------------------------ the network
def test_nodes_and_their_files(net, tmp_path):
    place = Place(str(tmp_path), str(tmp_path))
    assert tab(place, 'crp -on //node_9') == ('crp -on //node_9e00/', [])
    assert tab(place, 'crp -on //node-9') == ('crp -on //node_9e00/', [])
    assert tab(place, 'ld //')[1] == ['node_7ffa/', 'node_9e00/']
    assert tab(place, 'catf //node_9e00/etc/m') == ('catf //node_9e00/etc/motd ', [])


def test_containers(net, tmp_path, monkeypatch):
    box = {'id': '5dc4' + '0' * 60, 'name': 'web', 'image': 'nginx'}
    monkeypatch.setattr(info, 'survey', lambda: {'9e00': {'containers': [box]}})
    place = Place(str(tmp_path), str(tmp_path))
    assert tab(place, 'crp -me //do') == ('crp -me //docker_5dc4 ', [])


def test_a_shell_on_another_node_means_that_nodes_files(net, tmp_path):
    place = Place('//node_9e00/etc', '//node_9e00/etc', '//node_9e00', ('/etc',))
    assert tab(place, 'catf mo') == ('catf motd ', [])
    assert tab(place, 'catf /etc/mo') == ('catf /etc/motd ', [])
    assert tab(place, 'catf ~/mo') == ('catf ~/motd ', [])
    assert tab(place, 'mot') == ('motd ', [])


def test_homes_are_not_looked_at(net, tmp_path, monkeypatch):
    (tmp_path / 'user').mkdir()
    (tmp_path / 'user' / 'grant').symlink_to('/nowhere/at/all')
    monkeypatch.setattr(names, 'USER_ROOT', tmp_path / 'user')
    assert tab(Place(str(tmp_path)), f'ld {tmp_path}/user/gr') == (f'ld {tmp_path}/user/grant/', [])


# ------------------------------------------------------------------ in the DM
def test_tab_at_the_prompt(d, files):
    files(notes='some text\n', work__plan='')
    assert d.prompt()
    d.type('catf no')
    d.key(TAB)
    assert d.lines == ['catf notes ']
    d.type('\n')
    assert d.wait(lambda: 'some text' in d.dm.transcript.lines)


def test_undo_takes_back_the_whole_step(d, files):
    files(notes='')
    assert d.prompt()
    d.type('catf no')
    d.key(TAB)
    d.dm.execute('undo')
    assert d.lines == ['catf no']


def test_tab_again_shows_more_names(d, files):
    files(**{f'chapter_{n:03}': '' for n in range(200)})
    assert d.prompt()
    d.type('catf ch')
    d.key(TAB)
    assert d.lines == ['catf chapter_']
    first = d.dm.dm_output
    assert first.startswith('chapter_000  chapter_001') and first.endswith(' more)')
    assert len(first) <= d.dm.message_room()
    seen = first
    for _ in range(100):
        d.key(TAB)
        if d.dm.dm_output == first:
            break
        seen += d.dm.dm_output
    assert all(f'chapter_{n:03}' in seen for n in range(200))
    d.type('19')
    d.key(TAB)
    assert d.dm.dm_output.startswith('chapter_190')


def test_the_shells_own_directories(d, files):
    files(work__plan='', com__zebra='args x\n')
    assert d.prompt()
    d.type('nd work; wd /\n')
    assert d.wait(lambda: d.dm.cur.directories[0].endswith('/work')) and d.prompt()
    d.type('catf ~/p')
    d.key(TAB)
    assert d.lines == ['catf ~/plan ']


def test_tab_stops_are_still_there(d, files):
    files(notes='')
    assert d.prompt()
    d.key(TAB)
    assert d.at == (0, 5) and d.lines == ['     ']
    d.type('ld ')
    d.key(TAB)
    assert d.at == (0, 10)
    d.cmd('ce notes')
    d.type('no')
    d.key(TAB)
    assert d.lines == ['no'] and d.at == (0, 5)


def test_a_password_is_not_completed(d, files):
    files(notes='')
    assert d.prompt()
    d.type("/bin/sh -c 'stty -echo; read x; stty echo'\n")
    assert d.wait(d.dm.cur.hiding)
    d.type('no')
    d.key(TAB)
    assert 'notes' not in d.lines[0] and 'notes' not in d.dm.dm_output


def test_in_a_shell_that_crp_made(d, files):
    files(work__plan='')
    assert d.prompt()
    d.type('crp -on //node_4e0 -me\n')
    assert d.wait(lambda: d.dm.cur.session.where and d.dm.cur.directories[0])
    assert d.dm.cur.directories[0].startswith('//node_4e0/')
    d.type('catf ~/work/p')
    d.key(TAB)
    assert d.lines == ['catf ~/work/plan ']


def test_the_dm_line(d, files):
    files(notes='some text\n', **{'My File': 'x\n'})
    assert d.prompt()
    d.key(F[1])
    d.type('keyc')
    d.key(TAB)
    assert d.dm.dm_input == 'keycard '
    d.key(F[6])
    d.type('cv My')
    d.key(TAB)
    assert d.dm.dm_input == "cv 'My File' "
    d.type('\n')
    assert d.lines == ['x']


def test_the_answer_to_read_file(d, files):
    files(**{'My File': 'x\n'})
    assert d.prompt()
    d.key(F[9])
    d.type('My')
    d.key(TAB)
    assert d.dm.dm_input == 'My File'
    d.type('\n')
    assert d.lines == ['x']


def test_a_slow_directory_does_not_hold_up_the_typing(d, files, monkeypatch):
    files(notes='')
    assert d.prompt()
    go = threading.Event()
    look = names_that_fit._files
    monkeypatch.setattr(names_that_fit, '_files', lambda *a: go.wait(10) and look(*a))
    d.type('catf no')
    d.key(TAB)
    assert d.lines == ['catf no'] and d.dm.dm_output == 'Looking for names ...'
    d.key(TAB)  # impatience starts no second search
    go.set()
    assert d.wait(lambda: d.lines == ['catf notes ']) and d.dm.dm_output == ''


def test_names_that_come_too_late_are_dropped(d, files, monkeypatch):
    files(notes='')
    assert d.prompt()
    go = threading.Event()
    look = names_that_fit._files
    monkeypatch.setattr(names_that_fit, '_files', lambda *a: go.wait(10) and look(*a))
    d.type('catf no')
    d.key(TAB)
    d.type('x')
    go.set()
    assert d.wait(lambda: d.dm.search is None)
    assert d.lines == ['catf nox'] and d.dm.dm_output == ''


def test_tab_still_takes_the_next_corner(d):
    assert d.prompt()
    d.key(F[4])
    before = d.dm.band.h, d.dm.band.v
    d.key(TAB)
    assert d.dm.band is not None and (d.dm.band.h, d.dm.band.v) != before


def test_a_prompt_note_from_an_older_shell(d):
    assert d.prompt()
    d.dm.cur.take_note('prompt', json.dumps({'nd': '/x', 'csr': ['.']}))
    assert d.dm.cur.directories == ('/x', ('.',))
    for old in ('', 'nonsense', '[]', '{"csr": 5}'):
        d.dm.cur.take_note('prompt', old)
        assert d.dm.cur.directories == ('', ())


def test_an_answer_is_one_name():
    assert word_at('My Fi', ANSWER).text == 'My Fi' and word_at('', ANSWER) is None


def test_ctrl_tab_is_the_next_window(d, files):
    assert d.prompt()
    d.type('no')
    d.key(TAB, CTRL)
    assert d.dm.cur.in_pad.lines == ['no']
