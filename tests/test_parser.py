import pytest

from idaios.aegis.parser import For, If, Incomplete, ParseError, Pipeline, While, parse


def words(src):
    [p] = parse(src)
    return [repr(w) for w in p.cmds[0].words]


def test_simple_words_and_quotes():
    assert words('ld -a \'two words\' "x"') == ['ld', '-a', 'two words', 'x']


def test_semicolons_and_pipes():
    stmts = parse('a; b | c')
    assert len(stmts) == 2 and len(stmts[1].cmds) == 2


def test_redirections():
    [p] = parse('catf <in >out >?err >>log')
    ops = [op for op, _ in p.cmds[0].redirs]
    assert ops == ['<', '>', '>?', '>>']


def test_at_escapes_shell_characters_but_keeps_pattern_escapes():
    assert words('args a@;b') == ['args', 'a;b']
    assert words('fpat @t') == ['fpat', '@t']
    assert words('args "x@"y"') == ['args', 'x"y']


def test_continuation_and_incomplete():
    assert len(parse('args a @\n b')) == 1
    for src in (
        "args 'open",
        'args a @',
        'if eqs a b then',
        'while ((1 = 1)) do',
        'for i := 1 to 2',
    ):
        with pytest.raises(Incomplete):
            parse(src)


def test_comments():
    assert words('args a # not this') == ['args', 'a']


def test_variables_and_active_functions():
    [p] = parse('args ^x "a^yb" ^"wd" ((1 + 2))')
    kinds = [[s.kind for s in w.segs] for w in p.cmds[0].words[1:]]
    assert kinds == [['var'], ['lit', 'var', 'lit'], ['cmd'], ['expr']]


def test_name_groups():
    [p] = parse('cpf (a b c) =.bak')
    g = p.cmds[0].words[1]
    assert g.group is not None and len(g.group) == 3


def test_if_else_on_one_line_and_many():
    [s] = parse('if eqs a b then args y else args n endif')
    assert isinstance(s, If) and len(s.then) == 1 and len(s.else_) == 1
    [s] = parse('if eqs a b then\n args y\nelse\n args n\nendif')
    assert isinstance(s, If) and len(s.then) == 1 and len(s.else_) == 1


def test_nested_loops():
    [s] = parse('while ((1 = 1)) do\nfor i := 1 to 2\nargs ^i\nendfor\nenddo')
    assert isinstance(s, While) and isinstance(s.body[0], For)


def test_stray_keywords_are_errors():
    with pytest.raises(ParseError):
        parse('endif')


def test_background():
    [p] = parse('sleep 1 &')
    assert isinstance(p, Pipeline) and p.background


def test_in_line_data_needs_its_delimiter():
    with pytest.raises(Incomplete):
        parse('catf <<!\nsome data\n')
    [p] = parse('catf <<! # comment\ndata\n!')
    op, w = p.cmds[0].redirs[0]
    assert op == '<<' and w.segs[0].text == 'data\n'
