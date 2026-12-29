import pytest

from idaios.aegis import regex
from idaios.aegis.regex import AegisRegexError


def finds(pat, text, **kw):
    return regex.compile(pat, **kw).search(text) is not None


def sub(pat, repl, text, **kw):
    return regex.compile(pat, **kw).sub(repl, text)[0]


def test_plain_characters_match_themselves():
    assert finds("fred", "says fred")
    assert finds("(a&b)", "x (a&b) y")
    assert not finds("fred", "says Fred")


def test_percent_only_special_at_start():
    assert finds("%Print", "Print this file")
    assert not finds("%Print", "This Print file")
    assert finds("50%", "it is 50% off")


def test_dollar_only_special_at_end():
    assert finds("file$", "Print this file")
    assert not finds("file$", "This file is permanent")
    assert finds("$5", "costs $5 now")


def test_question_mark_is_any_one_character():
    assert finds("?OLD???", "HOLDING")
    assert finds("?OLD???", "FOLDERS")
    assert not finds("?OLD???", "OLD")


def test_closure():
    assert finds("%a*b", "b")
    assert regex.compile("a*b").search("xaaab").group(0) == "aaab"
    assert regex.compile("%a?*b").search("a123b tail").group(0) == "a123b"
    assert finds("[A-Z][A-Z][A-Z]*", "NASA")
    assert not finds("[A-Z][A-Z][A-Z]*", "Mary")


def test_closure_never_crosses_newline():
    assert regex.compile("a?*").search("abc\ndef").group(0) == "abc"


def test_star_with_nothing_before_is_literal():
    assert finds("*x", "a*x")


def test_character_classes():
    assert finds("[sam]", "xax")
    assert not finds("[sam]", "xyz")
    assert finds("[~sam]", "sax")
    assert finds("[~a-z0-9]", "abc!")
    assert not finds("[~a-z0-9]", "abc9")
    assert finds("[ab~]", "~")          # ~ not first is literal
    assert finds("[?*]", "?")           # ? and * plain inside a class


def test_negated_class_excludes_newline():
    assert not finds("a[~b]c", "a\nc")


def test_class_escapes_and_hyphen():
    assert finds("[A-Z@-@]]", "-")
    assert finds("[A-Z@-@]]", "]")
    assert finds("[-a]", "-")


def test_bad_ranges_are_errors():
    with pytest.raises(AegisRegexError):
        regex.compile("[A-9]")
    with pytest.raises(AegisRegexError):
        regex.compile("[z-a]")
    with pytest.raises(AegisRegexError):
        regex.compile("[abc")


def test_escapes():
    assert finds("a@tb", "a\tb")
    assert finds("@?a*", "?aaa")
    assert not finds("@?a*", "xaaa")
    assert finds("@@", "me@home")
    assert finds("x@$", "x$y")


def test_tags_and_replacement():
    assert sub("{?}{?}", "@2@1", "ei") == "ie"
    assert sub("%{??}{?*}", "@2@1", "abcdef") == "cdefab"
    assert sub("{[A-Za-z]*}, {[A-Za-z]*}", "@2 @1", "Smith, Jo") == "Jo Smith"


def test_ampersand_is_whole_match_and_escapable():
    assert sub("cat", "[&]", "a cat") == "a [cat]"
    assert sub("cat", "@&", "a cat") == "a &"


def test_replacement_escapes():
    assert sub(",", "@n", "a,b") == "a\nb"
    assert sub(",", "@t", "a,b") == "a\tb"


def test_bad_tags():
    with pytest.raises(AegisRegexError):
        regex.compile("{abc")
    with pytest.raises(AegisRegexError):
        regex.compile("abc}")
    with pytest.raises(AegisRegexError):
        regex.compile("{a}").sub("@2", "a")
    with pytest.raises(AegisRegexError):
        regex.compile("{a}{b}{c}{d}{e}{f}{g}{h}{i}{j}")


def test_tagged_group_closure():
    assert regex.compile("{ab}*c").search("xababc").group(0) == "ababc"


def test_case_option():
    assert not finds("fred", "FRED")
    assert finds("fred", "FRED", ignore_case=True)


def test_regex_metacharacters_are_literal():
    for ch in ".+()|^\\":
        assert finds("a" + ch + "b", "a" + ch + "b")
        assert not finds("a" + ch + "b", "axb")


def test_empty_pattern_is_an_error():
    with pytest.raises(AegisRegexError):
        regex.compile("")
