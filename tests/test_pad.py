from idaios.dm.pad import Transcript


def test_lines_and_partial():
    t = Transcript()
    t.feed('one\r\ntwo\n$ ')
    assert t.lines == ['one', 'two'] and t.partial_text == '$ '


def test_carriage_return_and_backspace():
    t = Transcript()
    t.feed('50%\r75%\n')
    t.feed('ab\bc\n')
    assert t.lines == ['75%', 'ac']


def test_tabs():
    t = Transcript()
    t.feed('a\tb\n')
    assert t.lines == ['a       b']


def test_escape_sequences_dropped_across_chunks():
    t = Transcript()
    t.feed('\x1b[1;3')
    t.feed('1mred\x1b[0m\n')
    assert t.lines == ['red']


def test_dm_command_sequence():
    t = Transcript(token='k3y')
    t.feed('x\x1b]idaios;k3y;dm;SHUT -F\x07y\n')
    assert t.lines == ['xy'] and t.dm_commands == ['SHUT -F']


def test_a_file_cannot_give_dm_commands():
    t = Transcript(token='k3y')
    t.feed('x\x1b]idaios;dm;SHUT -F\x07\x1b]idaios;1;dm;SHUT -F\x07\x1b]idaios;;dm;SHUT -F\x07y\n')
    assert t.lines == ['xy'] and t.dm_commands == []


def test_a_long_note_in_pieces():
    t = Transcript(token='k3y')
    note = '\x1b]idaios;k3y;help;LD;' + 'QUJD' * 500 + '\x07'
    for i in range(0, len(note), 700):
        t.feed(note[i : i + 700])
    t.feed('$ ')
    assert t.partial_text == '$ ' and t.notes == [('help', 'LD;' + 'QUJD' * 500)]


def test_max_lines():
    t = Transcript(max_lines=3)
    t.feed('1\n2\n3\n4\n5\n')
    assert t.lines == ['3', '4', '5']


def test_man_overstrikes_come_out_plain():
    t = Transcript()
    t.feed('N\bNA\bAM\bME\bE  _\bl_\bs\n')
    assert t.lines == ['NAME  ls']
