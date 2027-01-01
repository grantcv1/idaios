"""Phase 2: pads, the DM command language and the standard keys, driven the way
a person does: key presses and typed text."""

import io
import os
import stat
import subprocess
import time
from pathlib import Path

import pygame
import pygame.freetype
import pytest
from driver import CTRL, SHIFT, F, make

from idaios.dm import editpad, keys, script, session
from idaios.dm.session import _ended


@pytest.fixture
def edit(d, tmp_path):
    """Open a file with these contents in an edit pad."""

    def open_(text, name='f.txt'):
        p = tmp_path / name
        p.write_text(text)
        d.cmd(f'ce {p}')
        assert d.dm.cur.pad.path == str(p), d.dm.dm_output
        return p

    return open_


# ------------------------------------------------------------------ the command language
def parse(text, prompts=False):
    out, i = [], 0
    while True:
        c, i = script.next_command(text, i, prompts)
        if c is None:
            return out
        out.append(c)


def test_parse_points_and_commands():
    a, b, c = parse("dr; /[~A-Z0-9$_]/XD; [12,4] xc -f 'my file'")
    assert (a.name, a.point) == ('DR', None)
    assert b.name == 'XD' and b.point.kind == 'fwd' and b.point.pattern == '[~A-Z0-9$_]'
    assert (c.point.a, c.point.b, c.options, c.args) == (12, 4, ['-F'], ['my file'])
    assert [p.point.kind for p in parse('12;+3;-3;$;(5,6);\\x\\')] == [
        'line',
        'rel',
        'rel',
        'last',
        'screen',
        'back',
    ]
    assert parse('pp -.5')[0].args == ['-.5']


def test_parse_substitute_forms():
    forms = {
        's/a/b/': ('a', 'b'),
        'S//b/': ('', 'b'),
        'so/b/': (None, 'b'),
        's': (None, None),
        's/a/b': ('a', 'b'),
        's/a@/b/@;/': ('a/b', '@;'),
        's/x//': ('x', ''),
    }
    for text, want in forms.items():
        (c,) = parse(text)
        assert (c.old, c.new) == want, text


def test_parse_key_definitions():
    (c,) = parse("kd ^X es 'April' ; pv 1 ke")
    assert c.args == ['^X', "es 'April' ; pv 1"]
    (outer,) = parse("kd F3 kd ^X es 'hi' ke@; pv ke")
    inner, pv = parse(outer.args[1])
    assert inner.args == ['^X', "es 'hi'"] and pv.name == 'PV'
    assert parse("kd ''' es 'q' ke")[0].args[0] == "'"
    with pytest.raises(script.ScriptError):
        parse('kd F3 au;tr')


def test_definitions_survive_being_saved():
    for body in ('s/a@@b/c/', "es '#1'", 'kd F3 au ke; pv', "ce &'Edit file: '"):
        text = f'kd F1 {script.escape_definition(body)} ke'
        assert parse(script.strip_comments(text))[0].args[1] == body


def test_standard_keys_all_parse(d):
    t = keys.KeyTable()
    assert t.load() == ''
    for name, body in t.defs.items():
        for c in parse(body, prompts=True):
            assert not c.name or hasattr(d.dm, 'cmd_' + c.name.lower()), (name, c)


# ------------------------------------------------------------------ files
def test_edit_save_and_backup(d, edit):
    p = edit('one\ntwo\n')
    os.chmod(p, 0o640)
    d.type('zero ')
    assert '(modified)' in d.dm.cur.title()
    d.key(F[10], SHIFT)  # SAVE
    assert p.read_text() == 'zero one\ntwo\n'
    assert (p.parent / 'f.txt.bak').read_text() == 'one\ntwo\n'
    assert stat.S_IMODE(p.stat().st_mode) == 0o640
    d.type('X')
    d.key(F[11])  # EXIT: save and close
    assert p.read_text() == 'zero Xone\ntwo\n'
    assert (p.parent / 'f.txt.bak').read_text() == 'one\ntwo\n'  # as it was when opened
    assert len(d.dm.windows) == 1
    assert not [n for n in os.listdir(p.parent) if n.startswith('.idaios')]


def test_new_file_and_edit_key(d, tmp_path):
    d.key(F[10])  # EDIT asks for a name
    assert d.dm.dm_prompt == 'Edit file: '
    d.type(f'{tmp_path}/new file.txt\n')
    assert d.dm.dm_output == 'New file.'
    d.type('a\nb')
    assert not (tmp_path / 'new file.txt').exists()
    d.key(F[11])
    assert (tmp_path / 'new file.txt').read_text() == 'a\nb\n'


def test_abort_asks_when_modified(d, edit):
    p = edit('one\n')
    d.type('junk')
    d.key(F[11], SHIFT)
    assert 'OK to quit' in d.dm.dm_prompt
    d.type('n\n')
    assert len(d.dm.windows) == 2 and d.dm.focus == 'pad'
    d.key(F[11], SHIFT)
    d.key(pygame.K_ESCAPE)  # Esc is no
    assert len(d.dm.windows) == 2 and d.dm.dm_prompt == 'Command: '
    d.key(F[11], SHIFT)
    d.type('y\n')
    assert len(d.dm.windows) == 1 and p.read_text() == 'one\n'


def test_file_changed_by_someone_else(d, edit):
    p = edit('one\n')
    d.type('mine ')
    p.write_text('theirs, and longer\n')
    d.key(F[11])  # EXIT = pw; wc -q
    assert 'changed since' in d.dm.dm_prompt
    d.type('n\n')
    assert p.read_text() == 'theirs, and longer\n' and len(d.dm.windows) == 2
    d.key(F[11])
    d.type('y\n')  # the rest of EXIT goes on
    assert p.read_text() == 'mine one\n' and len(d.dm.windows) == 1


def test_answers_go_where_the_ampersand_stands(d, monkeypatch):
    done = []
    monkeypatch.setattr(d.dm, 'cmd_cp', lambda cmd: done.append((cmd.words, cmd.options)))
    d.cmd("kd F2 cp crp -on &'Node: ' -me; msg done ke")
    d.key(F[2], CTRL)
    assert d.dm.dm_prompt == 'Node: '
    d.type('32d8\n')
    assert done == [(['crp', '-on', '32d8', '-me'], ['-ON', '-ME'])] and d.dm.dm_output == 'done'
    d.cmd("kd F3 cp &'Program: ' -n &'Name: ' ke")
    d.key(F[3], CTRL)
    d.type('crp -on 32d8\n')  # a program and its options
    assert d.dm.dm_prompt == 'Name: '
    d.type('Two\n')
    assert done[1][0] == ['crp', '-on', '32d8', '-n', 'Two']
    d.key(F[3], CTRL)
    d.type('\n')
    assert len(done) == 2 and 'Nothing done' in d.dm.dm_output


def test_ctrl_mark_on_the_keypad_marks_a_rectangle(d, edit):
    edit('abc\ndef\n')
    d.key(pygame.K_KP0, CTRL)
    assert d.dm.echo is d.dm.marks[-1] and d.dm.echo_rect


def test_read_only_and_ro(d, edit, tmp_path):
    p = edit('one\n')
    d.key(F[11])
    d.key(F[9])
    assert d.dm.dm_prompt == 'Read file: '
    d.type(f'{p}\n')
    d.type('x')
    assert d.lines == ['one'] and 'Read-only' in d.dm.dm_output
    d.key(pygame.K_DELETE)
    d.key(F[6])
    assert d.lines == ['one']
    d.ctrl('m')
    d.type('x')
    assert d.lines == ['xone']
    d.ctrl('m')  # refused: not saved yet
    assert not d.dm.cur.pad.readonly
    d.cmd('cv /no/such/file')
    assert 'name not found' in d.dm.dm_output and len(d.dm.windows) == 2


def test_odd_files_round_trip(d, tmp_path):
    for i, data in enumerate(
        (
            b'caf\xe9\nx\n',
            b'a\r\nb\r\n',
            b'no newline',
            b'',
            b'\xff\xfe\n',
            b'a\tb\x0c\n',
            b'a\r\nb\n',
        )
    ):
        p = tmp_path / f'o{i}'
        p.write_bytes(data)
        pad = editpad.Pad.open(str(p), False)
        assert pad.contents().encode('utf-8', 'surrogateescape') == data
        d.cmd(f'cv {p}')
        d.dm.draw()  # draws without falling over
    (tmp_path / 'bin').write_bytes(b'\0\1')
    d.cmd(f'ce {tmp_path}/bin')
    assert 'not a text file' in d.dm.dm_output
    d.cmd(f'ce {tmp_path}')
    assert 'is a directory' in d.dm.dm_output


def test_save_keeps_links(d, tmp_path):
    real = tmp_path / 'real'
    real.write_text('one\n')
    (tmp_path / 'sym').symlink_to(real)
    os.link(real, tmp_path / 'hard')
    d.cmd(f'ce {tmp_path}/sym')
    d.type('x')
    d.key(F[10], SHIFT)
    assert (tmp_path / 'sym').is_symlink()
    assert real.read_text() == (tmp_path / 'hard').read_text() == 'xone\n'


def test_same_file_is_one_pad_and_cc(d, edit):
    p = edit('one\ntwo\n')
    d.cmd(f'cv {p}')
    assert len(d.dm.windows) == 2 and 'already open' in d.dm.dm_output
    d.cmd('cc')
    a, b = d.dm.windows[1], d.dm.windows[2]
    assert a.pad is b.pad
    d.type('x')
    a.active.go(1, 1)
    d.key(pygame.K_RETURN)
    assert a.active.line == 2  # the other view follows its text
    d.key(F[11], SHIFT)  # not the last window: no question
    assert len(d.dm.windows) == 2 and d.dm.cur is a


def test_rescue_keeps_unsaved_pads(d, edit):
    edit('one\n')
    d.type('precious ')
    (kept,) = d.dm.rescue()
    assert Path(kept).read_text() == 'precious one\n'


def test_a_pad_that_cannot_be_rescued_is_not_lost_in_silence(d, edit, tmp_path, capsys):
    edit('one\n')
    d.type('precious ')
    recover = Path('~/user_data/dm/recover').expanduser()
    recover.parent.mkdir(parents=True, exist_ok=True)
    recover.write_text('a file where the folder should be')
    assert d.dm.rescue() == []
    assert 'are lost' in capsys.readouterr().err


def test_leaving_with_unsaved_pads(d, edit):
    edit('one\n')
    d.type('x')
    d.cmd('shut')
    assert d.dm.exit_action is None and 'f.txt not saved' in d.dm.dm_output
    d.cmd('lo')
    assert d.dm.state == 'session'
    d.cmd('shut -f')
    assert d.dm.exit_action == 'shut'


@pytest.mark.parametrize(
    'line, answer, action',
    [('shut', None, 'shut'), ('shut -f', None, 'shut'), ('shut -poweroff', 'y', 'poweroff')],
)
def test_the_cursor_stays_on_the_dm_line_when_leaving(d, line, answer, action):
    d.cmd(line)
    if answer:
        d.type(answer)
        d.key(pygame.K_RETURN)
    assert d.dm.exit_action == action and d.dm.focus == 'dm'


def test_the_cursor_goes_back_when_not_leaving(d, edit):
    d.cmd('shut -poweroff')
    d.type('n')
    d.key(pygame.K_RETURN)
    assert d.dm.exit_action is None and d.dm.focus == 'pad'
    edit('one\n')
    d.type('x')
    d.cmd('shut')  # refused: a pad is not saved
    assert d.dm.exit_action is None and d.dm.focus == 'pad'
    d.cmd('rs')
    assert d.dm.focus == 'pad'


def test_pn_renames(d, edit, tmp_path):
    p = edit('one\n')
    d.cmd(f'pn {tmp_path}/other')
    d.key(F[11])
    assert (tmp_path / 'other').read_text() == 'one\n' and p.read_text() == 'one\n'


# ------------------------------------------------------------------ editing
def test_typing_modes_and_newlines(d, edit):
    edit('hello world\nnext\n')
    d.key(pygame.K_RIGHT, times=5)
    d.key(pygame.K_RETURN)
    assert d.lines == ['hello', ' world', 'next'] and d.at == (1, 0)
    d.key(pygame.K_BACKSPACE)
    assert d.lines == ['hello world', 'next'] and d.at == (0, 5)
    d.key(pygame.K_INSERT)
    d.type('XY')
    assert d.lines[0] == 'helloXYorld'
    d.key(pygame.K_BACKSPACE)
    assert d.lines[0] == 'helloX orld' and d.at == (0, 6)
    d.key(pygame.K_RETURN)  # overstrike: just the next line
    assert d.at == (1, 0) and len(d.lines) == 2
    d.key(pygame.K_INSERT)
    d.key(pygame.K_END)
    d.key(pygame.K_DELETE)  # nothing after the last line
    assert d.lines[1] == 'next'


def test_cursor_floats_past_the_end(d, edit):
    edit('a\nlonger\n')
    d.key(pygame.K_RIGHT, times=4)
    d.type('x')
    assert d.lines[0] == 'a   x'
    d.ctrl('z')
    d.key(F[3], SHIFT)
    assert d.lines[0] == 'a' and d.at == (0, 4)
    d.key(F[7])  # CHAR DEL joins from there
    assert d.lines == ['a   longer']


def test_undo_sets(d, edit):
    edit('one\ntwo\n')
    d.type('abc')
    d.key(F[6])  # LINE DEL
    assert d.lines == ['two']
    d.key(F[3], SHIFT)
    assert d.lines == ['abcone', 'two']
    d.key(F[3], SHIFT)  # the run of typing in one go
    assert d.lines == ['one', 'two'] and not d.dm.cur.pad.modified
    d.key(F[3], SHIFT)
    assert 'Nothing to undo' in d.dm.dm_output


def test_redo_goes_forward_again_a_set_at_a_time(d, edit):
    edit('one\ntwo\nto\n')
    d.type('abc')
    d.cmd('1 dr; $; tr; s/t/T/')  # changes on two lines are one set
    assert d.lines == ['abcone', 'Two', 'To']
    d.key(F[3], SHIFT, times=2)
    assert d.lines == ['one', 'two', 'to'] and not d.dm.cur.pad.modified
    d.key(F[7], SHIFT)
    assert d.lines == ['abcone', 'two', 'to'] and d.at == (0, 3)
    assert d.dm.cur.pad.modified
    d.key(F[7], SHIFT)
    assert d.lines == ['abcone', 'Two', 'To']
    d.key(F[7], SHIFT)
    assert 'Nothing to redo' in d.dm.dm_output and d.lines == ['abcone', 'Two', 'To']
    d.key(F[3], SHIFT, times=2)
    assert d.lines == ['one', 'two', 'to']


def test_a_new_change_leaves_nothing_to_redo(d, edit):
    edit('one\n')
    d.type('a')
    d.key(F[3], SHIFT)
    d.type('b')
    d.key(F[7], SHIFT)
    assert d.lines == ['bone'] and 'Nothing to redo' in d.dm.dm_output


def test_redo_back_to_what_was_saved_is_not_modified(d, edit):
    edit('one\n')
    d.type('a')
    d.key(F[10], SHIFT)
    d.key(F[3], SHIFT)
    assert d.dm.cur.pad.modified
    d.key(F[7], SHIFT)
    assert d.lines == ['aone'] and not d.dm.cur.pad.modified


def test_redo_does_not_bring_back_a_line_the_shell_has_read(d):
    assert d.prompt()
    d.type('args x')
    d.key(F[3], SHIFT)
    d.key(F[7], SHIFT)
    assert d.lines == ['args x']
    d.key(F[3], SHIFT)
    d.cmd('en')  # an empty line goes to the shell
    assert d.prompt()
    d.key(F[7], SHIFT)
    assert 'Nothing to redo' in d.dm.dm_output and d.lines == ['']


def test_undo_past_a_save_counts_as_modified(d, edit):
    edit('one\n')
    d.type('a')
    d.key(F[10], SHIFT)
    d.type('b')
    d.key(F[3], SHIFT)
    assert d.lines == ['one'] and d.dm.cur.pad.modified


def test_mark_cut_paste(d, edit):
    edit('one two three\nsecond\nthird\n')
    d.key(pygame.K_RIGHT, times=4)
    d.key(F[5])  # MARK
    d.key(pygame.K_RIGHT, times=4)
    d.key(F[2], SHIFT)  # CUT: not the character under the cursor
    assert d.lines[0] == 'one three' and d.dm.buffers[''] == 'two ' and not d.dm.marks
    d.key(pygame.K_DOWN)
    d.key(pygame.K_HOME)
    d.key(F[3])
    assert d.lines[1] == 'two second' and d.at == (1, 4)
    d.key(F[6])
    d.key(F[3], times=2)  # LINE DEL then PASTE copies a line
    assert d.lines == ['one three', 'two second', 'two second', 'third']


def test_backwards_mark_across_lines_and_abort(d, edit):
    edit('abc\ndef\nghi\n')
    d.cmd('[3,2]')
    d.key(F[5])
    d.key(pygame.K_UP, times=2)
    d.key(F[2])
    assert d.dm.buffers[''] == 'bc\ndef\ng' and d.lines == ['abc', 'def', 'ghi']
    d.key(F[5])
    d.ctrl('x')
    assert not d.dm.marks and d.dm.echo is None


def test_named_buffers_and_files(d, edit, tmp_path):
    edit('one\ntwo\n')
    d.cmd('xc A')
    d.cmd(f'2 xc -f {tmp_path}/out')
    assert (tmp_path / 'out').read_text() == 'two\n' and d.at == (0, 0)
    d.cmd(f'xp -f {tmp_path}/out; xp a')
    assert d.lines == ['two', 'one', 'one', 'two']
    d.cmd('xp nosuch')
    assert 'empty' in d.dm.dm_output


def test_rectangles(d, edit):
    edit('a1b\na2b\na3\n')
    d.key(pygame.K_RIGHT)
    d.key(F[5], CTRL)
    assert 'F5' not in d.dm.keys.defs  # Ctrl+F5 is a soft key, left free
    d.cmd('dr; echo -r')
    d.key(pygame.K_DOWN, times=2)
    d.key(pygame.K_RIGHT)
    d.dm.draw()
    d.cmd('xd -r')
    assert d.lines == ['ab', 'ab', 'a'] and d.dm.buffers[''] == '1\n2\n3'
    d.cmd('[2,5] xp -r')
    assert d.lines == ['ab', 'ab  1', 'a   2', '    3']
    d.key(F[3], SHIFT)
    assert d.lines == ['ab', 'ab', 'a']


def test_delete_word(d, edit):
    edit('alpha beta\nlast\nword (x)\n')
    d.ctrl('w')
    assert d.lines[0] == ' beta'
    d.cmd('[2,1]')
    d.ctrl('w')  # stops at the end of the line
    assert d.lines == [' beta', '', 'word (x)']
    d.cmd('3')
    d.cmd('dr;/[~A-Z0-9$_]/XD')  # the manual's own definition
    assert d.lines[2] == ' (x)'


def test_case_and_tabs(d, edit):
    edit('Mixed Case\n\tx\n')
    d.cmd('case')
    assert d.lines[0] == 'mIXED cASE'
    d.cmd('case -u')
    assert d.lines[0] == 'MIXED CASE' and d.lines[1] == '\tx'
    d.key(pygame.K_TAB)
    assert d.at == (0, 5)
    d.key(pygame.K_TAB, SHIFT)
    assert d.at == (0, 0)
    d.cmd('ts 7 12 -r')
    seen = []
    for _ in range(4):
        d.key(pygame.K_TAB)
        seen.append(d.at[1] + 1)
    assert seen == [7, 12, 17, 22]
    d.cmd('2')
    d.ctrl('j')
    assert d.lines[1] == '\t\tx'
    assert editpad.expand('\t\tx') == ' ' * 16 + 'x' and editpad.char_col('\t\tx', 9) == 1


def test_balance(d, edit):
    edit('f(a, g(b)\n')
    d.cmd('bl -c')
    assert 'Not balanced: 1' in d.dm.dm_output
    d.key(pygame.K_END)
    d.cmd('bl')
    assert d.lines == ['f(a, g(b))'] and 'column 2' in d.dm.dm_output
    d.cmd('[1,7]')
    d.cmd('bl')
    assert d.at == (0, 7) and 'column 9' in d.dm.dm_output


# ------------------------------------------------------------------ search and substitute
def test_search_both_ways(d, edit):
    edit('Mary had\na little lamb\nmary again\n')
    d.cmd('/mary/')
    assert d.at == (2, 0)  # after the cursor, any case
    d.ctrl('r')
    assert 'No match' in d.dm.dm_output and d.at == (2, 0)
    d.ctrl('u')
    assert d.at == (0, 0)
    d.cmd('sc -on')
    d.cmd('/MARY/')
    assert 'No match' in d.dm.dm_output
    d.cmd('sc -off;/lamb$')
    assert d.at == (1, 9)
    d.cmd('/lamb@nm/')
    d.cmd('1;/lamb@nmary/')
    assert d.at == (1, 9)
    d.cmd('$;\\%a\\')
    assert d.at == (1, 0)
    d.cmd('/[abc/')
    assert 'no closing ]' in d.dm.dm_output


def test_substitute(d, edit):
    edit('Tom met tom\nTom, Tom\nend\n')
    d.cmd('s/Tom/& Jones/')  # to the end of the line; case matters
    assert d.lines[:2] == ['Tom Jones met tom', 'Tom, Tom'] and d.at == (0, 0)
    d.cmd('1dr;$;tr')
    d.cmd('so/Tom/T/')
    assert d.lines == ['T Jones met tom', 'T, Tom', 'end']
    d.key(F[3], SHIFT)
    assert d.lines[1] == 'Tom, Tom'
    d.cmd('[2,1]')
    d.cmd('s/{?*}, {?*}/@2 @1/')
    assert d.lines[1] == 'Tom Tom'
    d.cmd('[2,1]')
    d.cmd('/om/')
    d.cmd('s//im/')  # the last search's pattern
    assert d.lines[1] == 'Tim Tim'
    d.cmd('[2,1];s/im/om/;[2,1];s/IM/')
    assert 'No match' in d.dm.dm_output  # last substitution's pattern: im, all gone
    d.cmd('s/a/@3/')
    assert '@3' in d.dm.dm_output


def test_substitute_ranges_and_anchors(d, edit):
    edit('aaaa\naaaa\naaaa\n')
    d.cmd('[1,3]dr;[2,3]')
    d.cmd('s/a/b/')
    assert d.lines == ['aabb', 'bbaa', 'aaaa']
    d.cmd('[1,1]dr;[2,3]')
    d.cmd('s/b$/X/')  # $ is the line's end, not the range's
    assert d.lines == ['aabX', 'bbaa', 'aaaa']
    d.cmd('1dr;$;tr')
    d.cmd('s/%/> /')
    assert d.lines == ['> aabX', '> bbaa', '> aaaa']
    d.cmd('1dr;$;tr')
    d.cmd('s/@n/ /')
    assert d.lines == ['> aabX > bbaa > aaaa']


def test_marks_move_with_the_text_and_gm(d, edit):
    edit('one\ntwo\nthree\n')
    d.cmd('[3,2]')
    d.key(F[5])
    d.cmd('1')
    d.type('new\n')
    d.cmd('gm')
    assert d.at == (3, 1)
    d.cmd('gm')
    assert d.at == (1, 0)


# ------------------------------------------------------------------ keys and scripts
def test_kd_is_kept(d, tmp_path, monkeypatch):
    d.cmd("kd F1 es 'I''m F1 @@#' ke")
    d.key(F[1], CTRL)
    d.cmd('kd MARK')
    assert 'dr; echo' in d.dm.dm_output
    saved = (tmp_path / 'user_data' / 'key_defs').read_text()
    t = keys.KeyTable()
    t.load()
    assert t.defs['F1'] == d.dm.keys.defs['F1'], saved
    d.cmd('kd F1 ke')
    d.cmd('kd F1')
    assert 'no definition' in d.dm.dm_output


def test_kd_keeps_definitions_that_syhdir_brought_since_login(d, tmp_path):
    (tmp_path / 'user_data').mkdir(exist_ok=True)
    (tmp_path / 'user_data/key_defs').write_text("kd 'F2' msg 'two' ke\n")
    d.cmd("kd F1 msg 'one' ke")
    t = keys.KeyTable()
    assert t.load() == ''
    assert (t.user['F1'], t.user['F2']) == ("msg 'one'", "msg 'two'")


def test_cmdf_and_startup_dm(tmp_path, monkeypatch):
    (tmp_path / 'user_data').mkdir()
    (tmp_path / 'user_data' / 'startup_dm').write_text(
        "# mine\nkd F2 msg 'two' ke   # a key\nkd 'q' es 'Q' ke\ncmdf user_data/more\n"
    )
    (tmp_path / 'user_data' / 'more').write_text("msg 'hello #1'")
    d = make(tmp_path, monkeypatch)
    try:
        assert d.dm.dm_output == 'hello #1'
        d.key(F[2], CTRL)
        assert d.dm.dm_output == 'two'
        d.type('q')
        assert d.lines == ['Q']
        assert not (tmp_path / 'user_data' / 'key_defs').exists()
    finally:
        d.dm.end_session()
        pygame.quit()


def test_damaged_std_keys_still_leaves_a_way_out(d, monkeypatch, tmp_path):
    bad = tmp_path / 'bad'
    bad.write_text('kd L5 tdm\n')
    monkeypatch.setattr(keys, 'std_keys_path', lambda: bad)
    assert 'STD_KEYS' in d.dm.keys.load().upper() or d.dm.keys.load()
    assert d.dm.keys.get('L5') == 'tdm' and d.dm.keys.get('CR') == 'en'


def test_dm_line_is_a_pad_too(d):
    d.key(F[1])
    d.type("msg 'abc")
    d.key(pygame.K_HOME)
    d.key(pygame.K_DELETE)
    d.type('m')
    d.key(pygame.K_END)
    d.type("'\n")
    assert d.dm.dm_output == 'abc' and d.dm.focus == 'pad'
    d.key(F[1])
    d.key(pygame.K_UP, CTRL)
    assert d.dm.dm_input == "msg 'abc'"
    d.key(pygame.K_ESCAPE)
    assert d.dm.focus == 'pad' and d.dm.dm_input == ''


# ------------------------------------------------------------------ shells
def test_cursor_goes_up_into_the_transcript(d):
    assert d.prompt()
    d.type('args one two\n')
    assert d.wait(lambda: 'two' in d.dm.transcript.lines) and d.prompt()
    win = d.dm.cur
    d.key(pygame.K_UP)
    assert win.active is win.out and win.out.line == len(d.dm.transcript.lines) - 1
    d.type('x')
    assert "can't be changed" in d.dm.dm_output
    d.key(pygame.K_ESCAPE)
    assert win.active is win.inp
    d.key(pygame.K_UP)
    d.key(pygame.K_HOME)
    d.key(F[8])  # AGAIN
    assert win.active is win.inp and win.in_pad.lines == ['two']
    d.key(F[6])
    d.key(pygame.K_UP)
    d.key(pygame.K_DOWN)
    assert win.active is win.inp


def test_recall_with_context(d):
    assert d.prompt()
    for n in ('one', 'two'):
        d.type(f'args {n}\n')
        assert d.wait(lambda: n in d.dm.transcript.lines) and d.prompt()
    d.type('half typed')
    d.key(F[8], SHIFT)
    assert d.lines == ['args two'], d.dm.dm_output
    d.key(F[8], SHIFT)
    assert d.lines == ['args one']
    d.key(pygame.K_DOWN, CTRL)
    d.key(pygame.K_UP, CTRL)
    assert d.lines == ['args two'] or d.lines == ['args one']


def in_view(win):
    top = win.out.first_line()
    return win.transcript.lines[top : top + win.out.rows]


def run(d, *lines):
    for s in lines:
        d.type(s + '\n')
        assert d.prompt(), s


def test_recall_shows_the_line_with_its_output(d):
    assert d.prompt()
    run(d, 'args start', '/usr/bin/seq 100 120', '/usr/bin/seq 200 280', '/usr/bin/seq 300 380')
    win = d.dm.cur
    d.type('half typed')
    d.key(pygame.K_UP, CTRL, times=3)
    assert d.lines == ['/usr/bin/seq 100 120'] and win.active is win.inp
    assert '$ /usr/bin/seq 100 120' in in_view(win) and '120' in in_view(win)
    d.type('0')  # changing it leaves the output in view
    assert d.lines == ['/usr/bin/seq 100 1200'] and '120' in in_view(win)
    d.key(F[8], SHIFT)  # the same key by its other name
    assert d.lines == ['args start'] and in_view(win)[0] == '$ args start'
    d.key(pygame.K_UP, CTRL)
    assert d.lines == ['args start'] and 'first line' in d.dm.dm_output
    d.key(pygame.K_DOWN, CTRL, times=3)
    assert in_view(win)[0] == '$ /usr/bin/seq 300 380'  # too long to fit: from its start
    d.key(pygame.K_DOWN, CTRL)
    assert d.lines == ['half typed'] and in_view(win)[-1] == '380'
    d.cmd('ti;cms;tl;xd')
    d.key(pygame.K_UP, CTRL, times=4)
    d.key(pygame.K_RETURN)  # runs it, and back to the end
    assert d.prompt() and in_view(win)[-2:] == ['$ args start', 'start']


def test_recall_output(d):
    assert d.prompt()
    win = d.dm.cur
    d.ctrl('g')
    assert 'No command' in d.dm.dm_output and not win.hold
    run(d, '/usr/bin/seq 3', '')  # a Return alone is not a command
    d.type('args half')
    d.ctrl('g')
    assert win.hold and win.in_pad.lines == ['1', '2', '3', 'args half'] and d.at == (0, 0)
    d.cmd('undo')
    assert win.in_pad.lines == ['args half']
    d.key(F[12])
    d.type('\n')
    assert d.prompt()
    run(d, 'wd /tmp')
    d.ctrl('g')
    assert 'wrote nothing' in d.dm.dm_output and not win.hold and win.active is win.inp


def test_recall_output_with_other_prompts(d):
    """A prompt of one's own, output that looks like a prompt, a question from
    a command, and a Linux shell."""
    assert d.prompt()
    win, t = d.dm.cur, d.dm.transcript
    d.type("set -prompt1 'Hi> '\n")
    assert d.wait(lambda: t.partial_text == 'Hi> ')
    d.type("/bin/echo '$ money'\n")
    assert d.wait(lambda: t.partial_text == 'Hi> ' and t.lines[-1] == '$ money')
    d.ctrl('g')
    assert win.in_pad.lines == ['$ money', '']
    d.cmd('undo')
    d.key(F[12])
    d.type("read -prompt 'Name? ' x\n")
    assert d.wait(lambda: t.partial_text.startswith('Name?')), t.partial_text
    asked = win.last_command
    d.type('grant\n')
    assert d.wait(lambda: t.partial_text == 'Hi> ')
    assert win.last_command == asked  # an answer is not a command
    d.type('/bin/sh\n')
    assert d.wait(lambda: t.partial_text in ('$ ', '# '))
    d.type('seq 2\n')
    assert d.wait(lambda: t.lines[-1] == '2' and t.partial_text in ('$ ', '# '))
    d.ctrl('g')
    assert win.in_pad.lines == ['1', '2', '']


def test_recall_after_the_transcript_was_cut(d):
    assert d.prompt()
    win = d.dm.cur
    win.transcript.max_lines = 50
    run(d, 'args first', '/usr/bin/seq 80')
    d.key(pygame.K_UP, CTRL, times=2)
    assert d.lines == ['args first'] and 'gone' in d.dm.dm_output
    d.ctrl('g')
    assert win.in_pad.count == 51 and win.in_pad.lines[49] == '80'


def test_recall_keeps_no_password(d):
    d.dm.mask_dm, d.dm.focus = True, 'dm'
    d.type('secret')
    d.dm.dm_view.history[:], d.dm.dm_view.hist_pos = ["msg 'a'"], 1
    d.dm.execute('recall')
    assert d.dm.dm_view.half_typed == ''


def test_rename_from_a_listing(d, tmp_path):
    """The design doc's first acceptance test for the pad editor."""
    work = tmp_path / 'work'
    work.mkdir()
    for n in 'abc':
        (work / f'{n}.old').write_text(n)
    assert d.prompt()
    d.type('wd work\n')
    assert d.prompt()
    d.type('/bin/ls -1\n')
    assert d.wait(lambda: 'c.old' in d.dm.transcript.lines) and d.prompt()
    d.ctrl('g')
    win = d.dm.cur
    assert win.hold and win.in_pad.lines == ['a.old', 'b.old', 'c.old', ''], d.dm.dm_output
    d.dm.draw()
    d.cmd('1dr;$')
    d.cmd('s/{?*}.old/mvf & @1.new/')
    assert win.in_pad.lines[0] == 'mvf a.old a.new', d.dm.dm_output
    assert (work / 'a.old').exists()  # nothing runs while held
    d.key(F[12])
    assert d.wait(lambda: not win.waiting) and d.prompt()
    assert sorted(os.listdir(work)) == ['a.new', 'b.new', 'c.new']
    assert [s for s in d.dm.transcript.lines if s.startswith('$ mvf')] == [
        f'$ mvf {n}.old {n}.new' for n in 'abc'
    ]  # each line after its own prompt


def test_typed_ahead_lines_wait_in_the_input_pad(d):
    assert d.prompt()
    d.type('/bin/sleep 1\n')
    assert d.wait(d.dm.session.busy)
    d.type('args later\n')
    d.dm.pump()
    if d.dm.cur.waiting:  # (needs /proc/N/syscall)
        assert d.dm.cur.in_pad.lines == ['args later', '']
    assert d.wait(lambda: 'later' in d.dm.transcript.lines)
    assert d.dm.cur.in_pad.lines == ['']


def test_a_program_the_shell_has_not_waited_for_yet_has_ended():
    p = subprocess.Popen(['true'])
    os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOWAIT)
    assert _ended(p.pid)  # its process ID is still taken
    p.wait()
    assert _ended(p.pid) and not _ended(os.getpid())


@pytest.mark.parametrize(('flags', 'ending'), [(0x400004, True), (0x400000, False)])
def test_a_program_that_is_just_ending_has_ended(monkeypatch, flags, ending):
    stat = f'7 (a (b) S) S 1 7 1 0 7 {flags} 0'
    monkeypatch.setattr(session, 'open', lambda path: io.StringIO(stat), raising=False)
    assert _ended(7) is ending


def test_program_reading_the_pad(d):
    assert d.prompt()
    d.type('/bin/cat\n')
    assert d.wait(d.dm.session.busy)
    d.type('to cat\n')
    assert d.wait(lambda: d.dm.transcript.lines[-2:] == ['to cat', 'to cat'])
    d.ctrl('z')
    assert d.prompt()


def test_a_program_reads_the_pad_while_its_output_goes_to_a_file(d, tmp_path):
    (tmp_path / 'keep').write_text('/bin/cat\n')
    assert d.prompt()
    d.type('keep >kept\n')
    assert d.wait(lambda: d.dm.cur.programs)
    d.type('to cat\n')
    assert d.wait(lambda: (tmp_path / 'kept').read_text() == 'to cat\n')
    d.ctrl('z')
    assert d.prompt() and not d.dm.cur.programs


def test_a_command_of_the_shell_reads_the_pad_beside_a_program(d):
    assert d.prompt()
    d.type('catf | /usr/bin/tr a-z A-Z\n')
    assert d.wait(lambda: d.dm.cur.programs)
    d.type('to catf\n')
    assert d.wait(lambda: 'to catf' in d.dm.transcript.lines)
    assert d.dm.cur.in_pad.lines == ['']


def test_the_shell_reads_the_pad_itself_between_two_programs(d):
    assert d.prompt()
    d.type('/bin/sleep 0.2; eon; readln x; /bin/echo got ^x\none\nargs two\n')
    assert d.wait(lambda: 'two' in d.dm.transcript.lines)
    assert 'got one' in d.dm.transcript.lines


def test_paste_lines_into_the_shell(d, edit):
    edit('args p1\nargs p2\n')
    d.cmd('1dr;$;tr')
    d.key(F[2])
    d.key(F[11], SHIFT)
    assert d.prompt()
    d.key(F[3])
    assert d.wait(lambda: 'p1' in d.dm.transcript.lines) and d.prompt()
    assert d.lines == ['args p2']  # the unfinished line stays


def test_hold_freezes_output_and_autohold(d):
    assert d.prompt()
    win = d.dm.cur
    d.type('args x')
    d.key(F[12])
    d.key(pygame.K_RETURN)
    time.sleep(0.1)
    d.dm.pump()
    assert win.in_pad.lines == ['args x', ''] and 'x' not in d.dm.transcript.lines
    d.key(F[12])
    assert d.wait(lambda: 'x' in d.dm.transcript.lines) and d.prompt()
    d.cmd('wa -on')
    d.type('/usr/bin/seq 300\n')
    assert d.wait(lambda: win.hold)
    assert d.dm.transcript.lines[-1] != '300'
    for _ in range(12):
        if not win.hold:
            break
        d.key(F[12])
        d.wait(lambda: win.hold, 0.3)
    assert '300' in d.dm.transcript.lines


def test_several_windows(d, tmp_path):
    assert d.prompt()
    first = d.dm.cur
    d.key(F[1], SHIFT)  # SHELL
    second = d.dm.cur
    assert second is not first and d.prompt()
    d.type('args second\n')
    assert d.wait(lambda: 'second' in second.transcript.lines)
    assert 'second' not in first.transcript.lines
    d.key(pygame.K_TAB, CTRL)
    assert d.dm.cur is first
    d.ctrl('l')
    assert d.dm.cur is second
    d.key(F[11])  # EXIT refuses while the shell runs
    assert 'still running' in d.dm.dm_output and len(d.dm.windows) == 2
    d.ctrl('z')
    assert d.wait(lambda: d.dm.windows == [first])  # its window closes by itself
    assert d.dm.cur is first
    d.cmd('wc -f')
    assert d.dm.cur is None and d.dm.focus == 'dm'
    d.dm.draw()
    d.key(F[1])
    d.key(pygame.K_UP)
    d.type('pp;wc;/x/\n')
    assert 'no window' in d.dm.dm_output.lower()
    d.key(F[1], SHIFT)
    assert d.prompt()


def test_edit_from_the_shell_uses_its_directory(d, tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'sub' / 'a b;c').write_text('hi\n')
    assert d.prompt()
    d.type('wd sub\n')
    assert d.prompt()
    d.type('xdmc ce "\'a b;c\'"\n')
    assert d.wait(lambda: len(d.dm.windows) == 2), d.dm.dm_output
    assert d.lines == ['hi'] and d.dm.cur.pad.path == str(tmp_path / 'sub' / 'a b;c')


def test_mouse_marks_and_reads(d, tmp_path):
    (tmp_path / 'notes.txt').write_text('the notes\n')
    assert d.prompt()
    d.type('args notes.txt\n')
    assert d.wait(lambda: 'notes.txt' in d.dm.transcript.lines) and d.prompt()
    win = d.dm.cur
    row = d.dm.transcript.lines.index('notes.txt')
    rect = d.dm.pane_rects(win)[0][1]
    at = lambda c: (rect.x + d.dm.pad_x + c * 7 + 2, rect.y + 6 + row * 13)
    ev = lambda t, c, **k: d.dm.handle(pygame.event.Event(t, pos=at(c), **k))
    ev(pygame.MOUSEBUTTONDOWN, 0, button=1)
    ev(pygame.MOUSEMOTION, 5, rel=(35, 0), buttons=(1, 0, 0))
    ev(pygame.MOUSEBUTTONUP, 5, button=1)
    d.dm.draw()
    d.key(F[2])
    assert d.dm.buffers[''] == 'notes'
    d.key(pygame.K_ESCAPE)
    ev(pygame.MOUSEBUTTONDOWN, 3, button=3)
    assert len(d.dm.windows) == 2 and d.lines == ['the notes'], d.dm.dm_output
    d.key(F[11])
    assert d.dm.cur is win and win.active is win.inp


def right_click(d, text, inside=0):
    """The right button on the last place in the transcript that has this text."""
    lines = d.dm.transcript.lines
    row = max(i for i, line in enumerate(lines) if text in line)
    rect = d.dm.pane_rects(d.dm.cur)[0][1]
    top = d.dm.cur.out.top
    x = rect.x + d.dm.pad_x + (lines[row].index(text) + inside) * d.dm.font.w + 2
    y = rect.y + d.dm.pane_pad(d.dm.cur.out) + (row - top) * d.dm.font.h + 2
    d.dm.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(x, y), button=3))


@pytest.mark.parametrize('inside', [0, 3, 8, 13])
def test_right_button_takes_a_name_with_blanks(d, tmp_path, inside):
    (tmp_path / 'my notes (2).txt').write_text('all of it\n')
    (tmp_path / 'notes').write_text('a part of it\n')
    assert d.prompt()
    d.type('ld\n')
    assert d.wait(lambda: 'my notes (2).txt' in '\n'.join(d.dm.transcript.lines)) and d.prompt()
    right_click(d, 'my notes (2).txt', inside)
    assert d.lines == ['all of it'], d.dm.dm_output


def test_right_button_looks_in_the_directory_that_was_listed(d, tmp_path):
    for name, text in (('', 'the top one'), ('docs/', 'the one in docs')):
        (tmp_path / name).mkdir(exist_ok=True)
        (tmp_path / f'{name}README.md').write_text(text + '\n')
    assert d.prompt()
    shell = d.dm.cur
    for command, text in (('ld docs', 'the one in docs'), ('args README.md', 'the top one')):
        d.type(command + '\n')
        assert d.wait(lambda: d.dm.transcript.lines[-1:] != []) and d.prompt()
        right_click(d, 'README.md', 2)
        assert d.lines == [text], d.dm.dm_output
        d.key(F[11])
        assert d.dm.cur is shell


def test_right_button_leaves_out_the_full_stop_of_a_sentence(d, tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'sub' / 'a.txt').write_text('found\n')
    assert d.prompt()
    d.type("args 'It is in sub/a.txt.'\n")
    assert d.wait(lambda: 'It is in sub/a.txt.' in d.dm.transcript.lines) and d.prompt()
    right_click(d, 'It is', 12)
    assert d.lines == ['found'], d.dm.dm_output


def test_a_ctrl_key_types_no_letter(d):
    """On the Linux console the letter came as text, when the key repeated."""
    assert d.prompt()
    d.type('cat\n')
    assert d.wait(d.dm.cur.session.busy)
    for _ in range(3):  # held down
        d.key(pygame.K_z, CTRL)
        d.dm.handle(pygame.event.Event(pygame.TEXTINPUT, text='z'))
    assert d.prompt() and d.dm.cur.in_pad.lines == [''] and d.dm.cur.session
    d.type('zoo')
    assert d.dm.cur.in_pad.lines == ['zoo']


def test_keypad_is_the_apollo_block(d, edit):
    edit('abc\ndef\n')
    d.key(pygame.K_KP2, pygame.KMOD_NUM)
    d.dm.handle(pygame.event.Event(pygame.TEXTINPUT, text='2'))
    assert d.at == (1, 0) and d.lines == ['abc', 'def']
    d.key((1 << 30) | 109)  # F18, LINE DEL
    assert d.lines == ['abc', ''] or d.lines == ['abc']
    d.key(pygame.K_KP_MULTIPLY)
    d.dm.handle(pygame.event.Event(pygame.TEXTINPUT, text='*'))
    d.type('2')
    assert d.lines[-1] == '2'


def test_keypad_matches_the_apollo_block_key_for_key():
    """User's Guide figure 3-3, rows three to six of the left-hand keys."""
    table = keys.KeyTable()
    assert table.load() == ''
    rows = [
        ('F17', 'NP/', 'NP*'),
        ('NP7', 'NP8', 'NP9'),
        ('NP4', 'NP5', 'NP6'),
        ('NP1', 'NP2', 'NP3'),
    ]
    apollo = [('L4', 'L5', 'L6'), ('L7', 'L8', 'L9'), ('LA', 'LB', 'LC'), ('LD', 'LE', 'LF')]
    for ours, theirs in zip(rows, apollo):
        for a, b in zip(ours, theirs):
            assert table.get(a) and table.get(a) == table.get(b), a
            assert table.get(a + 'S') == table.get(b + 'S'), a
    # every code HELP KEYPAD gives the programmable keypad does something
    for n in (13, 14, 15, 16, 17, 18, 19, 24):
        code = 104 + n - 13
        assert keys.key_name((1 << 30) | code, 0) == f'F{n}' and table.get(f'F{n}'), n
        assert keys.key_name(1 << 30, SHIFT, code) == f'F{n}S'  # no symbol on X11
    assert table.get(keys.key_name(pygame.K_PAUSE, 0)) == 'icon'
    assert keys.key_name(pygame.K_F13, SHIFT) == 'F13S' and keys.key_name(pygame.K_F15, 0) == 'F15'
    for k in (pygame.K_PRINTSCREEN, (1 << 30) | 154):  # on a desktop, on the console
        assert table.get(keys.key_name(k, 0)) == 'wp'


def test_keypad_keys_can_be_defined_on_their_own(d, edit):
    edit('abc\n')
    d.cmd("kd NP7 es 'x' ke")
    d.key(pygame.K_KP7)
    assert d.lines[0] == 'xabc'
    d.cmd("kd 'NP/' es 'y' ke")
    d.key(pygame.K_KP_DIVIDE)
    assert d.lines[0] == 'xyabc'
    d.cmd('kd NP7 ke')  # nothing now, not L7
    assert d.dm.keys.get('NP7') is None and d.dm.keys.get('L7')
    d.cmd("kd CMD es 'z' ke")
    d.key(F[1])
    assert d.lines[0] == 'xyzabc'
    again = keys.KeyTable()
    assert again.load() == '' and again.get('NP/') == "es 'y'" and again.get('NP7') is None


def test_windows_key_shortcuts_do_not_type(d, edit):
    edit('abc\n')
    d.key(ord('c'), pygame.KMOD_LGUI)
    d.dm.handle(pygame.event.Event(pygame.TEXTINPUT, text='c'))
    assert d.lines[0] == 'abc'
    d.type('c')
    assert d.lines[0] == 'cabc'


def test_transcript_trim_keeps_places(d):
    assert d.prompt()
    win = d.dm.cur
    win.transcript.max_lines = 50
    win.feed(''.join(f'\n{i}' for i in range(60)) + '\n$ ')
    d.dm.go_view(win.out)
    win.out.go(win.out_pad.lines.index('40'), 0)
    win.feed(''.join(f'x{i}\n' for i in range(10)))
    assert win.out_pad.line(win.out.line) == '40'


def test_scrolling_a_long_file(d, edit):
    edit(''.join(f'line {i}\n' for i in range(1, 501)))
    v = d.dm.cur.active
    d.ctrl('b')
    assert d.at == (499, 8) and v.top == 500 - v.rows
    d.ctrl('t')
    assert d.at == (0, 0) and v.top == 0
    d.key(pygame.K_PAGEDOWN)
    assert v.top == int(0.5 * (v.rows - 1)) == v.line
    d.cmd('300')
    assert v.top <= 299 < v.top + v.rows
    d.key(pygame.K_UP, SHIFT)
    d.dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=1, x=0))
    assert v.top <= v.line < v.top + v.rows


def test_uconsole_size(tmp_path, monkeypatch):
    d = make(
        tmp_path,
        monkeypatch,
        size=(720, 1280),
        rotation=90,
        scale='auto',
        fullscreen=True,
        screen_name='DSI-1',
    )
    try:
        (tmp_path / 'long').write_text('x' * 300 + '\n' * 60)
        d.cmd('ce long')
        v = d.dm.cur.active
        assert d.dm.rows >= 25
        d.key(pygame.K_END)
        assert v.left <= 300 < v.left + v.cols
        d.key(pygame.K_HOME)
        assert v.left == 0
        d.type('x')
        (tmp_path / 'long').write_text('changed')
        d.key(F[10], SHIFT)  # a question longer than its cell
        d.dm.draw()
        cells = d.dm.strip_cells()
        assert cells[0].w > d.dm.cmd_rect.w and sum(r.w for r in cells) == d.dm.screen.get_width()
        assert d.dm.dm_room() >= 5
        d.type('n\n')
        for n in range(0, 90, 7):
            d.dm.dm_output = 'm' * n
            assert sum(r.w for r in d.dm.strip_cells()) == d.dm.screen.get_width()
            d.dm.draw()
        d.cmd('scale 1')
        d.dm.draw()
    finally:
        d.dm.end_session()
        pygame.quit()
