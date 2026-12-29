import os

from idaios.aegis import wild


def names(tmp_path, pattern):
    tr = lambda n: os.path.normpath(os.path.join(str(tmp_path), n)) if n else str(tmp_path)
    return [m.shown for m in wild.expand(pattern, tr)]


def setup(tmp_path, *names_):
    for n in names_:
        p = tmp_path / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('')


def test_question_star(tmp_path):
    setup(tmp_path, 'a.c', 'b.c', 'c.h', 'DEMO')
    assert names(tmp_path, '?*.c') == ['a.c', 'b.c']
    assert names(tmp_path, 'DE?*') == ['DEMO']


def test_percent_stops_at_period(tmp_path):
    setup(
        tmp_path,
        'SALES.BAK',
        'INV.BAK',
        'SALES.BAK.BAK',
        'DEMO.PAS',
        'DEMO.BAK',
        'DEMO.PAS.BAK',
        'DEMO',
    )
    assert names(tmp_path, '%.BAK') == ['DEMO.BAK', 'INV.BAK', 'SALES.BAK']
    assert names(tmp_path, 'DEMO.%') == ['DEMO.BAK', 'DEMO.PAS']
    assert names(tmp_path, 'DEMO.%.%') == ['DEMO.PAS.BAK']


def test_star_repeats_previous(tmp_path):
    setup(tmp_path, 'FILE', 'FILE9', 'FILE999', 'FILE8')
    assert names(tmp_path, 'FILE9*') == ['FILE', 'FILE9', 'FILE999']


def test_classes(tmp_path):
    setup(tmp_path, 'FILE4', 'FILEA', 'FILEM', 'FILE.9', 'FILE.A')
    assert names(tmp_path, 'FILE[0-9]') == ['FILE4']
    assert names(tmp_path, 'FILE[A-D]') == ['FILEA']
    assert names(tmp_path, 'FILE.[~A-Z]') == ['FILE.9']


def test_any_depth(tmp_path):
    setup(tmp_path, 'JAN1', 'x/JAN2', 'x/y/JANUARY', 'x/y/FEB')
    assert names(tmp_path, '.../JAN?*') == ['JAN1', 'x/JAN2', 'x/y/JANUARY']


def test_wildcard_in_a_directory_part(tmp_path):
    setup(tmp_path, 'src1/a.py', 'src2/b.py', 'doc/c.py')
    assert names(tmp_path, 'src?/?*.py') == ['src1/a.py', 'src2/b.py']


def test_hidden_files_need_a_dot(tmp_path):
    setup(tmp_path, '.secret', 'plain')
    assert names(tmp_path, '?*') == ['plain']
    assert names(tmp_path, '.?*') == ['.secret']


def test_tags_and_derived_names(tmp_path):
    setup(tmp_path, 'FILE_A')
    [m] = wild.expand('{FIL}E_{A}', lambda n: str(tmp_path))
    assert m.tags == ['FIL', 'A']
    assert wild.derive('@1.@2', m.shown, m.tags) == 'FIL.A'


def test_equals_is_the_leaf_name():
    assert wild.derive('=.OLD', 'MY_FILE', []) == 'MY_FILE.OLD'
    assert wild.derive('MY=.BAK', 'dir/MEMO', []) == 'MYMEMO.BAK'
    assert wild.derive('@=x', 'a', []) == '=x'
    assert wild.is_derived('=.bak') and not wild.is_derived('plain') and not wild.is_derived('@=')


def test_has_wildcards():
    assert wild.has_wildcards('?*.c')
    assert wild.has_wildcards('a/.../b')
    assert not wild.has_wildcards('plain/name.c')
    assert not wild.has_wildcards('a@?b')
