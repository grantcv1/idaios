"""Style sheets in web pages: what holds for an element, and how that looks in a pad."""

import random

import pytest

from idaios.dm import boxes, css, markup, styling, webpage
from idaios.dm.cssvalue import Screen, color, contrast, length, matches, readable
from idaios.dm.markup import BOLD, ITALIC, STRIKE, UNDERLINE, ink_of, paper_of


def dressed(html, sheet='', width=60, **screen):
    tree, sources = markup.page_of(html)
    sheets = [css.sheet_of(s) for s in [*(s.text for s in sources), sheet] if s]
    assert styling.dress(tree, sheets, Screen(width, **screen))
    return tree


def rows(html, sheet='', width=60, size_of=lambda src: None, **screen):
    tree = dressed(html, sheet, width, **screen)
    paper = color(tree.attrs['paper'])[:3]
    page = webpage.tidy(tree, 'https://x.org/a/b')
    return boxes.StyledLayout(size_of, (7, 13), paper).rows(page, width)


def texts(html, sheet='', width=60, **kw):
    return [r.text.rstrip() for r in rows(html, sheet, width, **kw)]


def value(html, sheet, name='color', tag='p'):
    return dressed(html, sheet).first(tag).css.get(name)


def style_of(row, word):
    at = row.text.index(word)
    return next((s.style for s in row.spans if s.start <= at < s.end), 0)


# ------------------------------------------------------------------ values
@pytest.mark.parametrize(
    ('said', 'dots'),
    [
        ('12px', 12), ('2em', 40), ('1.5rem', 24), ('50%', 100), ('10vw', 64), ('10svh', 64), ('0', 0),
        ('calc(100% - 2em)', 160), ('calc((1px + 3px) * 2)', 8), ('min(10px, 5%)', 10),
        ('clamp(1px, 50%, 30px)', 30), ('auto', None), ('calc(1px', None), ('1px 2px', None),
        ('calc(1px / 0)', None), ('3parsec', None),
    ],
)  # fmt: skip
def test_lengths(said, dots):
    assert length(said, 20.0, 200.0, 640) == dots


@pytest.mark.parametrize(
    ('said', 'is_'),
    [
        ('#f00', (255, 0, 0, 1)), ('#00ff0080', (0, 255, 0, 128 / 255)), ('Green', (0, 128, 0, 1)),
        ('rgb(1, 2, 3)', (1, 2, 3, 1)), ('rgb(100% 0% 0% / 50%)', (255, 0, 0, 0.5)),
        ('hsl(120, 100%, 25%)', (0, 128, 0, 1)), ('oklch(1 0 0)', (255, 255, 255, 1)),
        ('transparent', (0, 0, 0, 0)), ('nonsense', None), ('rgb(1)', None), ('#12', None),
    ],
)  # fmt: skip
def test_colors(said, is_):
    assert color(said) == (None if is_ is None else pytest.approx(is_))


@pytest.mark.parametrize(
    ('query', 'fits'),
    [
        ('screen', True), ('print', False), ('not print', True), ('all and (min-width: 600px)', True),
        ('(max-width: 599px)', False), ('print, (width >= 40em)', True), ('(400px < width < 500px)', False),
        ('(min-width: 1px) and (max-width: 2px)', False), ('not (hover: hover)', True), ('(grid)', True),
        ('(monochrome)', False), ('(prefers-color-scheme: dark)', False), ('(new-thing: 1)', False),
        ('(max-width: 2px) or (color)', True), ('screen and (scripting: none)', True), ('(((', False),
    ],
)  # fmt: skip
def test_what_media_asks(query, fits):
    assert matches(query, Screen(80)) is fits


def test_black_and_white_has_rules_of_its_own():
    assert matches('(monochrome)', Screen(80, mono=True))
    assert not matches('(color)', Screen(80, mono=True))


def test_letters_can_always_be_read():
    paper = (0xDB, 0xE8, 0xC9)
    for ink in ((255, 255, 255), (0, 255, 0), (255, 200, 0), (0, 0, 0)):
        assert contrast(readable(ink, paper), paper) >= 4
    assert readable((0, 0, 128), paper) == (0, 0, 128)


# ------------------------------------------------------------------ which rules hold
@pytest.mark.parametrize(
    'selector',
    [
        'p', '*', '.a', '#i', 'p.a.b', 'div p', 'div > p', 'h1 + p', 'h1 ~ p', '[data-x]',
        '[data-x="one two"]', '[data-x~=two]', '[data-x^=one]', '[data-x$=TWO i]', '[data-x*="e t"]',
        'p:nth-child(2)', 'p:nth-child(even)', 'p:last-child', 'p:first-of-type', 'p:not(.c)',
        ':is(h1, p)', ':where(.a):not(h1)', 'div:has(> h1) p', 'html p', 'body p', ':root p',
        '.w\\:1', 'h1, p',
    ],
)  # fmt: skip
def test_selectors_that_fit(selector):
    html = '<div><h1>H</h1><p id="i" class="a b w:1" data-x="one two">Text</p></div>'
    assert value(html, selector + '{color: red}') == 'red'


@pytest.mark.parametrize(
    'selector',
    ['b', '.c', 'p > div', 'p + p', 'p:hover', 'p:first-child', 'p:nth-child(2n+1)', 'p::first-line',
     'p, :no-such-thing', 'p:not(.a)', '[data-y]', 'p >', '{', 'a:link p'],
)  # fmt: skip
def test_selectors_that_do_not(selector):
    html = '<div><h1>H</h1><p class="a b">Text</p></div>'
    assert value(html, selector + '{color: red}') is None


@pytest.mark.parametrize(
    'sheet',
    [
        'p {color: blue} p {color: red}',
        '#i {color: red} p.a {color: blue}',
        'p {color: red !important} #i {color: blue}',
        'p {color: red; color: no-such(1)}',
        'body {color: red}',
        ':root {--c: red} p {color: var(--c)}',
        'p {color: var(--none, red)}',
        '@media (max-width: 500px) {p {color: red}}  @media (max-width: 9px) {p {color: blue}}',
        '@supports (display: grid) {p {color: red}} @supports (float: up) and (x: y) {p {color: blue}}',
        'div {color: blue; p {color: red} &.none p {color: blue}}',
        '@layer a, b; @layer b {p {color: red}} @layer a {#i {color: blue}}',
        'p {color: red} @layer a {#i {color: blue}}',
        '@font-face {font-family: "}"} @keyframes k {from {color: blue}} p {color: red}',
        '/* p {color: blue} */ p {color: red} /* } ',
        'p {background: url(data:x;y,{}) ; color: red',
        '} p {color: red}',
        'p {color: blue; all: unset; COLOR : RED }',
    ],
)
def test_the_rule_that_wins(sheet):
    html = '<div><p id="i" class="a">Text</p></div>'
    assert value(html, sheet).lower() == 'red'


def test_an_element_says_most_about_itself():
    assert value('<p style="color: red">T</p>', '#x, p {color: blue}') == 'red'


def test_variables_that_grow_without_end_are_dropped():
    many = ''.join(f'--v{n}: var(--v{n + 1}) var(--v{n + 1});' for n in range(40)) + '--v40: red;'
    assert value('<p>T</p>', f'p {{{many} color: var(--v0); }}') is None
    assert value('<p>T</p>', 'p {--a: var(--b); --b: var(--a); color: var(--a)}') is None


# ------------------------------------------------------------------ in a pad
def test_letters_look_as_the_sheet_says():
    sheet = """.t {font-weight: 700} .i {font-style: italic} .u {text-decoration: underline}
        .s {text-decoration-line: line-through} b {font-weight: normal} .r {color: #c00}
        .m {background: #ff0}"""
    words = 'bold slanted under gone plain red marked'.split()
    tags = (
        'p class=t',
        'i class=i',
        'span class=u',
        'span class=s',
        'b',
        'span class=r',
        'span class=m',
    )
    html = ''.join(f'<span><{t}>{w}</{t.split()[0]}></span> ' for t, w in zip(tags, words))
    out = rows(html.replace('p class', 'span class', 1).replace('</p>', '</span>'), sheet)[0]
    bold, slanted, under, gone, plain, red, marked = (style_of(out, w) for w in words)
    assert (bold, slanted, under, gone, plain) == (BOLD, ITALIC, UNDERLINE, STRIKE, 0)
    assert ink_of(red) == (0xCC, 0, 0) and paper_of(marked) == (255, 255, 0)


def test_what_is_hidden_is_gone():
    sheet = """.a {display: none} .b {visibility: hidden}
        .c {position: absolute; width: 1px; height: 1px} .d {text-indent: -9999px}"""
    html = ''.join(f'<p class={c}>Text {c}</p>' for c in 'abcde')
    assert texts(html, sheet) == ['Text e']


def test_a_hidden_menu_stays_if_it_leads_somewhere_new():
    links = ''.join(f'<li><a href="/{n}">Page {n}</a></li>' for n in range(4))
    html = f'<div class=m><ul>{links}</ul></div><p>{"words " * 50}</p>'
    assert 'Page 3' in ' '.join(texts(html, '.m {display: none}'))
    assert ' '.join(texts(html + links, '.m {display: none}')).count('Page 3') == 1


def test_a_page_that_a_program_would_uncover_is_shown():
    html = f'<div class=all><p>{"words " * 50}</p></div>'
    assert 'words' in texts(html, '.all {visibility: hidden}')[0]


def test_text_that_a_sheet_adds_and_changes():
    sheet = """.a {text-transform: uppercase} .b::before {content: "\\2192  "}
        .b:after {content: attr(data-n) "\\e900"} .c {white-space: pre-wrap}"""
    html = '<p class=a>loud</p><p class=b data-n=7>x</p><p class=c>a   b\nc</p>'
    assert texts(html, sheet) == ['LOUD', '', '→ x7', '', 'a   b', 'c']


def test_space_between_and_beside():
    sheet = 'p {margin: 0} .in {margin-left: 32px} .far {margin-top: 1em}'
    html = '<p>One</p><p class=in>Two</p><p class=far>Three</p>'
    assert texts(html, sheet) == ['One', '    Two', '', 'Three']


def test_text_at_the_right_and_in_the_middle():
    html = '<p class=r>right</p><p class=c>middle</p>'
    sheet = 'p {margin: 0} .r {text-align: right} .c {text-align: center}'
    assert texts(html, sheet, 20) == ['               right', '       middle']


def test_a_box_in_the_middle_with_lines_around_it():
    sheet = '.b {border: 1px solid #ccc; width: 160px; margin: 0 auto} p {margin: 0}'
    out = texts('<div class=b><p>One</p><p>Two</p></div>', sheet, 40)
    assert out[0] == ' ' * 10 + '┌' + '─' * 18 + '┐' and out[1].strip() == '│ One              │'
    assert len(out) == 4


def test_columns_go_below_each_other_where_it_is_narrow():
    sheet = '.f {display: flex; gap: 16px} .f > * {flex: 1}'
    html = f'<div class=f><div>{"left " * 12}</div><div>{"right " * 12}</div></div>'
    wide, narrow = texts(html, sheet, 60), texts(html, sheet, 24)
    assert wide[0].startswith('left') and 'right' in wide[0]
    assert not any('left' in s and 'right' in s for s in narrow)


def test_a_grid_has_as_many_columns_as_fit():
    sheet = (
        '.g {display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 1em}'
    )
    html = f'<div class=g>{"".join(f"<div>Card {n}</div>" for n in range(4))}</div>'
    assert texts(html, sheet, 60)[0].split() == ['Card', '0', 'Card', '1', 'Card', '2']
    assert texts(html, sheet, 20)[0] == 'Card 0'


def test_text_goes_around_what_floats():
    sheet = '.s {float: right; width: 160px}'
    html = f'<div class=s>Beside</div><p>{"word " * 60}</p>'
    out = texts(html, sheet, 70)
    assert out[0].endswith('Beside') and out[0].startswith('word')
    assert len(out[0]) < 71


def test_a_menu_is_a_line():
    links = ''.join(f'<li><a href="/{n}">P{n}</a></li>' for n in range(3))
    for sheet in ('ul {display: flex; list-style: none}', 'li {display: inline; margin: 0 8px}',
                  'li {float: left; list-style: none}'):  # fmt: skip
        assert texts(f'<ul>{links}</ul>', sheet)[0].split() == ['P0', 'P1', 'P2'], sheet


def test_lists_have_the_marks_that_the_sheet_wants():
    html = '<ul><li>One</li><li>Two</li></ul>'
    assert texts(html, 'ul {list-style: none; padding: 0}') == ['One', 'Two']
    assert texts(html, 'ul {list-style-type: square}') == ['▪ One', '▪ Two']
    assert texts(html.replace('ul', 'ol'), 'ol {list-style: upper-roman}') == [' I. One', 'II. Two']


def test_the_paper_of_the_page_is_the_pads():
    html = f'<p>{"words " * 40}</p><div class=b>Box</div><div class=w>White</div>'
    out = rows(
        html, 'body {background: #222; color: #eee} .b {background: #c00} .w {background: #222}'
    )
    box = next(r for r in out if 'Box' in r.text)
    assert box.shades == [(0, 60, (0xCC, 0, 0))]
    assert all(not r.shades for r in out if r is not box)


def test_a_picture_has_the_size_that_the_sheet_says():
    out = rows('<img src=/a.png>', 'img {width: 50px}', size_of=lambda s: (100, 100))
    assert out[0].pictures[0].size == (50, 50)
    assert not rows('<p>T</p><img src=/a.png>', 'img {width: 16px}', size_of=lambda s: (99, 99))[
        0
    ].pictures


def test_nothing_in_a_page_or_a_sheet_makes_it_fail():
    rnd = random.Random(5)
    parts = """<div> </div> <p> <ul> <li> <table> <tr> <td> <a href=/x> </a> <img src=a> <pre> text
        <span class=a> </span> <h2> style="float:left;width:200%"> <style> </style>""".split()
    says = """display:flex display:grid display:table-cell float:left float:right width:300% width:1px
        margin:auto padding:9em border:1px grid-template-columns:repeat(9,1fr) grid-column:9/-1
        white-space:pre content:"x" background:red } { ( " ; font-size:9em position:absolute""".split()
    for _ in range(150):
        html = ' '.join(rnd.choice(parts) for _ in range(40))
        sheet = ' '.join(
            f'{rnd.choice(["div", "*", "li", ".a", "td::before", "p"])}{{{";".join(rnd.choices(says, k=3))}}}'
            for _ in range(5)
        )
        rows(html, sheet, rnd.choice([8, 30, 100]), size_of=lambda s: (300, 200))
