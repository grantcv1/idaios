"""Markdown and AsciiDoc in windows, as they are meant to be read: CV and READ."""

import os
import shutil

import pygame
import pytest
from driver import SHIFT, UCONSOLE, F, Mouse

from idaios.dm import cpscr, formatted, markup, webpage
from idaios.dm.formatted import FormattedWindow
from idaios.dm.look import HOLE

RED = (220, 0, 0)

needs_cmark = pytest.mark.skipif(not shutil.which('cmark-gfm'), reason='cmark-gfm is missing')
needs_asciidoctor = pytest.mark.skipif(
    not shutil.which('asciidoctor'), reason='asciidoctor is missing'
)

NOTES = """\
# Notes on *nodes*

The **first** paragraph is long enough that it has to go on in the next line of the window, twice.

See [the end](#the-end), [the other file](other.md#two) or [a mailbox](mailto:a@example.com).

| Node | Where |
|------|------:|
| 7ffa | here |

```
$ ld    //node_7ffa
```

- [x] done
- [ ] not done

## The end
"""


def rows(html, width=60, size_of=lambda src: None):
    return markup.Layout(size_of, (7, 13)).rows(markup.tree_of(html), width)


def texts(html, width=60, **kw):
    return [r.text.rstrip() for r in rows(html, width, **kw)]


def style_of(row, word):
    at = row.text.index(word)
    return next((s.style for s in row.spans if s.start <= at < s.end), 0)


def reading(d):
    """The formatted window the cursor is in, once all of it is there."""
    win = d.dm.cur
    assert isinstance(win, FormattedWindow)

    def settled():
        d.dm.draw()
        pics = [p for p in win.pictures.values() if p]
        laid_out = win.laid_for and win.laid_for[2] == win.ready()
        return laid_out and all(p.opened.is_set() and not p._jobs for p in pics)

    assert d.wait(settled)
    d.dm.draw()
    return win


def find(d, word):
    """Put the cursor on a word."""
    n = next(i for i, line in enumerate(d.lines) if word in line)
    d.dm.cur.active.go(n, d.lines[n].index(word))


# ------------------------------------------------------------------ the layout
def test_text_is_wrapped_and_keeps_its_styles():
    out = rows('<p>one <b>two three</b>\nfour <a href="x.md">five</a></p>', 12)
    assert [r.text for r in out] == ['one two', 'three four', 'five']
    assert style_of(out[0], 'two') == style_of(out[1], 'three') == markup.BOLD
    assert style_of(out[1], 'four') == 0 and out[2].link_at(1) == 'x.md'


def test_a_word_wider_than_the_window_is_cut():
    assert texts('<p>a ' + 'w' * 25 + '</p>', 10) == ['a', 'w' * 10, 'w' * 10, 'w' * 5]


def test_headings_have_a_line_below_them():
    assert texts('<h1>A</h1><h2>B</h2><h3>C</h3>', 10) == [
        'A',
        '═' * 10,
        '',
        'B',
        '─' * 10,
        '',
        'C',
    ]


def test_lists_in_lists():
    html = '<ul><li>a<ol start="9"><li>b</li><li>c</li></ol></li><li>d</li></ul>'
    assert texts(html) == ['• a', '   9. b', '  10. c', '• d']


def test_a_listing_keeps_its_blanks_and_is_not_wrapped():
    line = 'x  =  1' + ' ' * 20 + '# far'
    assert texts(f'<pre><code>{line}\n\ty\n</code></pre>', 20) == [f'  {line}', '          y']


def test_a_table_fits_the_window_and_its_cells_wrap():
    html = (
        '<table><tr><th>A</th><th>B</th></tr>'
        '<tr><td>one</td><td align="right">two</td></tr>'
        '<tr><td>three</td><td>some words that are too many for one line</td></tr></table>'
    )
    out = texts(html, 30)
    assert out[:4] == [
        '┌───────┬────────────────────┐',
        '│ A     │ B                  │',
        '├───────┼────────────────────┤',
        '│ one   │                two │',
    ]
    assert len(out) == 9 and all(len(line) == 30 for line in out)


def test_cells_over_several_columns_and_rows():
    html = (
        '<table><tr><td colspan="2">wide</td></tr><tr><td rowspan="2">tall</td><td>a</td></tr>'
        '<tr><td>b</td></tr></table>'
    )
    assert texts(html)[1:4] == ['│ wide     │', '│ tall │ a │', '│      │ b │']


def test_more_columns_than_there_is_room_for():
    html = '<table><tr>' + '<td>word</td>' * 30 + '</tr></table>'
    assert all(len(line) >= 90 for line in texts(html, 40))


@pytest.mark.parametrize(
    'html',
    [
        '',
        '</p></div>',
        '<table></table><ul></ul><ol><li></ol><dl></dl><pre></pre><blockquote></blockquote>',
        '<td>x<li>y<tr>z',
        '<table><tr><td colspan="999999999" rowspan="-3">x</td></tr></table>',
        '<ol start="-4" type="i"><li>x</ol><ol start="x" type="a"><li>y</ol>',
        '<img><img width="0" src="a"><img width="1e9%">',
        '<blockquote>' * 3000 + 'deep' + '</blockquote>' * 3000,
        '<ul><li>' * 2000 + 'deep',
        '<h1></h1><h2><img></h2><a href="#">',
    ],
)
def test_html_of_any_kind_is_laid_out(html):
    for width in (1, 8, 100):
        rows(html, width)
        rows(html, width, size_of=lambda src: (500, 300))


def test_scripts_and_comments_are_not_shown():
    assert texts('<p>a<!-- b --></p><script>c</script><style>d</style><p>e</p>') == ['a', '', 'e']


def test_a_picture_gets_rows_of_its_own_and_no_more_than_the_width():
    out = rows('<p>a <img src="p.png"> b</p>', 20, size_of=lambda src: (280, 130))
    assert out[0].text.rstrip() == 'a' and out[-1].text == 'b'
    assert out[1].pictures == [markup.Picture(0, 'p.png', (140, 65))]
    assert len(out) == 2 + 5  # 65 dots are 5 rows


def test_a_picture_that_cannot_be_shown_leaves_its_description():
    assert texts('<img src="https://x/y.svg" alt="build passing">') == ['[build passing]']


def test_the_same_place_after_wrapping_anew():
    html = '<p>' + 'some words ' * 60 + '</p><h2>Here</h2><p>' + 'and more ' * 50 + '</p>'
    wide, narrow = rows(html, 90), rows(html, 30)
    old, new = markup.Places(wide), markup.Places(narrow)
    at = next(i for i, r in enumerate(wide) if r.text == 'Here')
    assert narrow[new.row(old.of(at))].text == 'Here'
    assert old.row(new.of(new.row(old.of(at)))) == at


# ------------------------------------------------------------------ which commands show it
@needs_cmark
def test_cv_at_the_prompt_shows_markdown_formatted(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.type('xdmc cv notes.md\n')
    assert d.wait(lambda: d.dm.formatted_window)
    win = reading(d)
    assert d.lines[0] == 'Notes on nodes' and win.title().endswith('notes.md  (formatted)')
    assert '│ 7ffa │  here │' in d.lines and '  $ ld    //node_7ffa' in d.lines
    assert '  [x] done' in d.lines and '  [ ] not done' in d.lines


@needs_cmark
def test_read_f9_shows_it_formatted(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.key(F[9])
    d.type('notes.md\n')
    assert reading(d)


@needs_cmark
def test_shift_f9_the_right_button_and_edit_show_the_text(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.type('notes.md')
    d.key(F[9], SHIFT)
    assert d.lines[0] == '# Notes on *nodes*' and d.dm.cur.pad.readonly
    d.key(F[11])
    Mouse(d).click(d.dm.cursor_pixel(d.dm.cur.active), 3)
    assert d.lines[0] == '# Notes on *nodes*'
    d.key(F[11])
    d.cmd('ce ~/notes.md')
    assert d.lines[0] == '# Notes on *nodes*' and not d.dm.cur.pad.readonly


@needs_cmark
def test_the_text_and_the_formatted_form_side_by_side(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text('# One\n')
    d.cmd('cv ~/notes.md')
    shown = reading(d)
    d.cmd('ce ~/notes.md')
    text = d.dm.cur
    assert text is not shown
    d.type('# Zero\n')
    d.cmd('pw')
    assert (tmp_path / 'notes.md').read_text() == '# Zero\n# One\n'
    assert d.wait(lambda: 'Zero' in shown.pad.lines[0])  # SAVE brings it up to date
    d.cmd('cv ~/notes.md')
    assert d.dm.cur is shown and 'already open' in d.dm.dm_output


@needs_cmark
def test_a_file_that_is_read_again_before_the_dm_looks(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text('# One\n')
    d.cmd('cv ~/notes.md')
    win = reading(d)
    (tmp_path / 'notes.md').write_text('# Another\n')
    assert win.read_again()
    win.doc.opened.wait(5)
    assert d.wait(lambda: 'Another' in win.pad.lines[0])


@needs_cmark
def test_the_file_can_not_be_changed_from_it(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.cmd('cv ~/notes.md')
    win = reading(d)
    before = list(d.lines)
    d.type('x')
    for line in ('ro', 'pn ~/other', 's/a/b/', 'es hello', 'xd', 'xp', 'undo', 'redo'):
        d.cmd(line)
    d.ctrl('m')
    assert 'EDIT' in d.dm.dm_output
    d.key(pygame.K_BACKSPACE)
    d.key(pygame.K_TAB)
    assert d.lines == before and win.pad.readonly
    d.cmd('pw')
    d.key(F[11])
    assert win not in d.dm.windows
    assert (tmp_path / 'notes.md').read_text() == NOTES
    assert sorted(p.name for p in tmp_path.glob('*.md*')) == ['notes.md']


def test_without_the_program_the_text_is_shown_and_what_to_install(start, tmp_path, monkeypatch):
    monkeypatch.setattr(formatted.shutil, 'which', lambda name: None)
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.cmd('cv ~/notes.md')
    assert d.lines[0] == '# Notes on *nodes*'
    assert 'sudo apt install cmark-gfm' in d.dm.dm_output


@needs_cmark
def test_a_file_that_is_not_text_an_empty_one_and_none(start, tmp_path):
    d = start()
    (tmp_path / 'zero.md').write_bytes(b'\0\1\2')
    (tmp_path / 'empty.md').write_text('')
    for name in ('zero', 'missing'):
        d.cmd(f'cv ~/{name}.md')
        assert len(d.dm.windows) == 1 and d.dm.dm_output
    d.cmd('cv ~/empty.md')
    assert reading(d).pad.lines == ['']


# ------------------------------------------------------------------ in the window
@needs_cmark
def test_return_goes_where_a_link_leads(start, tmp_path):
    d = start(size=(1280, 720))
    (tmp_path / 'notes.md').write_text(NOTES)
    (tmp_path / 'other.md').write_text('# One\n' + 'text\n\n' * 40 + '## Two\n')
    d.cmd('cv ~/notes.md')
    win = reading(d)
    find(d, 'a mailbox')
    d.key(pygame.K_RETURN)
    assert 'mailto:a@example.com' in d.dm.dm_output
    find(d, 'the end')
    d.key(pygame.K_RETURN)
    assert d.lines[d.at[0]] == 'The end'
    find(d, 'the other')
    d.key(pygame.K_RETURN)
    other = reading(d)
    assert other is not win and d.lines[d.at[0]] == 'Two'
    d.cmd('wc')
    d.cmd('cv ~/notes.md')
    find(d, 'the other')
    d.key(F[9], SHIFT)
    assert d.lines[0] == '# One'  # as everywhere, the text


@needs_cmark
def test_return_elsewhere_does_what_it_does_in_a_file_to_read(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.cmd('cv ~/notes.md')
    reading(d)
    d.key(pygame.K_RETURN)
    assert d.lines[0] == 'Notes on nodes' and len(d.dm.windows) == 2


@needs_cmark
def test_searching_and_copying(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.cmd('cv ~/notes.md')
    reading(d)
    d.cmd('/first paragraph/')
    assert 'first paragraph' in d.lines[d.at[0]]
    d.cmd('dr;tr;xc')
    assert d.dm._last_copied().startswith('first paragraph')


@needs_cmark
def test_the_text_is_wrapped_anew_when_the_window_changes(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES + 'word ' * 400)
    d.cmd('cv ~/notes.md')
    win = reading(d)
    find(d, 'The end')
    before = len(d.lines)
    r = win.rect
    d.dm.set_rect(win, pygame.Rect(r.x, r.y, r.w // 2, r.h))
    assert len(d.lines) > before and d.lines[d.at[0]] == 'The end'
    assert max(map(len, d.lines[:3])) <= win.active.cols


@needs_cmark
def test_a_second_window_starts_at_the_same_place(start, tmp_path):
    d = start(size=(1280, 720))
    (tmp_path / 'long.md').write_text('\n\n'.join(f'line {n}' for n in range(200)))
    d.cmd('cv ~/long.md')
    first = reading(d)
    d.cmd('pp 2')
    top = first.active.top
    d.cmd('cc')
    assert reading(d) is not first and d.dm.cur.active.top == top > 0


@needs_cmark
@pytest.mark.parametrize('kind', [{'size': (1280, 1024)}, UCONSOLE])
def test_pictures_are_in_the_text(start, tmp_path, kind):
    d = start(**kind)
    pic = pygame.Surface((200, 100))
    pic.fill(RED)
    pygame.image.save(pic, str(tmp_path / 'a red.png'))
    (tmp_path / 'notes.md').write_text('![red](a%20red.png)\n\ntext\n')
    d.cmd('cv ~/notes.md')
    win = reading(d)
    assert win.shown[0].pictures[0].size == (200, 100)
    shot = cpscr.picture(d.dm)
    seen = [
        shot.get_at((x, y))[:3]
        for x in range(shot.get_width())
        for y in range(0, shot.get_height(), 10)
    ]
    assert sum(c == pytest.approx(RED, abs=6) for c in seen) == pytest.approx(200 * 10, abs=210)
    assert HOLE not in seen
    d.key(pygame.K_RETURN)  # on a picture: it opens in a window of its own
    assert d.dm.picture_window


def drawing(path, size=(200, 100), fill=(255, 255, 255), flags=0):
    """Black lines, all the way across and down, that don't reach the edge."""
    pic = pygame.Surface(size, flags)
    pic.fill(fill)
    pic.fill((0, 0, 0), (10, size[1] // 2, size[0] - 20, 6))
    pygame.image.save(pic, str(path))


def colors_at(d, win, *points):
    """Where the first picture is, as the display shows it."""
    d.dm.dirty = True
    d.dm.draw()
    shot = cpscr.picture(d.dm)
    place = next(win.pictures_in_view(d.dm))[1]
    return [shot.get_at((place.x + x, place.y + y))[:3] for x, y in points]


@needs_cmark
@pytest.mark.parametrize('kind', [{'size': (1280, 1024)}, UCONSOLE])
@pytest.mark.parametrize('clear', [False, True])
def test_a_drawing_for_a_white_page_has_the_color_of_the_pad(start, tmp_path, kind, clear):
    d = start(**kind)
    if clear:
        drawing(tmp_path / 'a.png', fill=(0, 0, 0, 0), flags=pygame.SRCALPHA)
    else:
        drawing(tmp_path / 'a.png')
    (tmp_path / 'a.md').write_text('![a](a.png)\n')
    d.cmd('cv ~/a.md')
    win = reading(d)
    d.dm.cur.active.go(len(d.lines) - 1, 0)
    pad = d.dm.colors_of(win)[1]
    paper, line = colors_at(d, win, (100, 20), (100, 53))
    assert paper == pytest.approx(pad, abs=6) and max(line) < 20
    win.color += 1
    other = d.dm.colors_of(win)[1]
    assert other != pad
    assert colors_at(d, win, (100, 20))[0] == pytest.approx(other, abs=6)


@needs_cmark
def test_a_drawing_that_is_made_smaller_leaves_no_box(start, tmp_path):
    d = start()
    drawing(tmp_path / 'a.png', (3000, 900))
    (tmp_path / 'a.md').write_text('![a](a.png)\n')
    d.cmd('cv ~/a.md')
    win = reading(d)
    seen = colors_at(d, win, *((x, 10) for x in range(100, 300)))
    assert set(seen) == {d.dm.colors_of(win)[1]}


@needs_cmark
def test_a_photo_keeps_its_colors_and_so_does_a_drawing_in_its_own_window(start, tmp_path):
    d = start()
    photo = pygame.Surface((200, 100))
    photo.fill((255, 255, 255))  # a pale sky
    photo.fill((40, 90, 40), (0, 40, 200, 60))
    pygame.image.save(photo, str(tmp_path / 'b.png'))
    (tmp_path / 'b.md').write_text('![b](b.png)\n')
    d.cmd('cv ~/b.md')
    assert colors_at(d, reading(d), (100, 20), (100, 80)) == [(255, 255, 255), (40, 90, 40)]
    drawing(tmp_path / 'a.png')
    d.cmd('cv ~/a.png')
    alone = d.dm.cur
    assert d.wait(lambda: d.dm.draw() or not alone.blank)
    assert alone.view(False, d.dm.colors_of(alone)[1], (0, 0, 0)).get_at((100, 20))[:3] == (
        (255, 255, 255)
    )


@needs_cmark
def test_a_drawing_stays_white_where_its_lines_would_not_be_seen(start, tmp_path):
    d = start()
    drawing(tmp_path / 'a.png')
    (tmp_path / 'a.html').write_text(
        '<style>div {background: #102040}</style><p>text</p><div><img src="a.png"></div>'
    )
    d.cmd('cv ~/a.html')
    assert colors_at(d, reading(d), (100, 20)) == [(255, 255, 255)]
    (tmp_path / 'a.md').write_text('![a](a.png)\n')
    d.cmd('cv ~/a.md')
    win = reading(d)
    for line in ('mono', 'inv -off'):
        d.cmd(line)
        assert colors_at(d, win, (100, 20), (100, 53)) == [(255, 255, 255), (0, 0, 0)]


@needs_cmark
def test_paper_puts_documents_on_white_and_back(start, tmp_path):
    d = start()
    shell = d.dm.cur
    drawing(tmp_path / 'a.png', (3000, 900))
    (tmp_path / 'a.md').write_text('![a](a.png)\n')
    d.cmd('cv ~/a.md')
    win = reading(d)
    points = [(x, 10) for x in range(100, 300)]
    pad = d.dm.colors_of(win)[1]
    for line, paper in (('paper', (255, 255, 255)), ('paper', pad), ('paper -on', (255, 255, 255))):
        d.cmd(line)
        assert set(colors_at(d, win, *points)) == {paper}
        assert d.dm.colors_of(shell)[1] != (255, 255, 255)
    d.cmd('paper -white')
    assert 'PAPER -ON or PAPER -OFF' in d.dm.dm_output
    assert start().dm.white_paper  # it is remembered
    d.cmd('mono; inv -off')
    assert d.dm.colors_of(win)[1] == (0, 0, 0)


@needs_cmark
def test_black_and_white_and_small_letters(start, tmp_path):
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES + '\n`code` ***both*** ~~gone~~ é ☃ \U0001f600\n')
    d.cmd('cv ~/notes.md')
    win = reading(d)
    for line in ('mono', 'font 6x10', 'inv'):
        d.cmd(line)
        d.dm.draw()
    r = win.rect
    colors = {
        d.dm.screen.get_at((x, y))[:3] for x in range(r.x, r.right) for y in range(r.y, r.bottom)
    }
    assert colors == {(0, 0, 0), (255, 255, 255)}
    d.cmd('icon')
    d.dm.draw()


@needs_cmark
def test_what_is_in_front_of_the_text_and_notes(start, tmp_path):
    d = start()
    (tmp_path / 'x.md').write_text(
        '---\ntitle: T\n---\n> [!WARNING]\n> Hot.\n\nWord[^1]\n\n[^1]: More.\n'
    )
    d.cmd('cv ~/x.md')
    reading(d)
    assert d.lines[:4] == ['  title: T', '', '│ WARNING', '│ Hot.']
    assert 'Word[1]' in d.lines and any('More.' in line for line in d.lines)


# ------------------------------------------------------------------ AsciiDoc
@needs_asciidoctor
def test_asciidoc(start, tmp_path):
    d = start()
    (tmp_path / 'part.txt').write_text('From another file.\n')
    (tmp_path.parent / 'secret.txt').write_text('Not for this one.\n')
    (tmp_path / 'guide.adoc').write_text(
        '= Guide\nAnn Lee\n\n== First\nNOTE: Take *care*.\n\n* [x] done\n* [ ] not\n** deeper\n\n'
        '|===\n|A |B\n\n|1 |2\n|===\n\ninclude::part.txt[]\n\ninclude::../secret.txt[]\n\n'
        'See <<First>> and xref:other.adoc#x[another].\n'
    )
    (tmp_path / 'other.adoc').write_text('= Other\n')
    d.cmd('cv ~/guide.adoc')
    reading(d)
    text = '\n'.join(d.lines)
    assert d.lines[0] == 'Guide' and '│ NOTE\n│ Take care.' in text
    assert '  [x] done\n  [ ] not\n  ◦ deeper' in text and '│ A │ B │' in text
    assert 'From another file.' in text and 'Not for this one' not in text
    find(d, 'First and')
    d.key(pygame.K_RETURN)
    assert d.lines[d.at[0]] == 'First'
    find(d, 'another.')
    d.key(pygame.K_RETURN)
    assert reading(d).pad.path == str(tmp_path / 'other.adoc')


PAGE = """<!doctype html><html><head><title>Kits</title><meta charset="iso-8859-1">
<style>p { color: red }</style><script>document.write("no")</script></head><body>
<nav><a href="index.html">Home</a></nav>
<h1>Keypads</h1><p>Größe: <b>small</b>. <a href="more/two.htm#end">More</a>,
<a href="#parts">parts</a>, <a href="https://idaios.org/">the web</a>.</p>
<img src="keys.png" alt="keys"><img src="https://x.y/z.png" alt="far off">
<p>@</p>
<h2 id="parts">Parts</h2><table><tr><th>No</th></tr><tr><td>4</td></tr></table>
</body></html>""".replace('@', 'Every keypad has legends of its own. ' * 8)


def test_html(start, tmp_path):
    d = start()
    (tmp_path / 'test.html').write_text(PAGE, encoding='latin-1')
    pygame.image.save(pygame.Surface((90, 60)), tmp_path / 'keys.png')
    (tmp_path / 'more').mkdir()
    (tmp_path / 'more/two.htm').write_text('<p>one<p id=end>The end')
    d.type('xdmc cv test.html\n')
    assert d.wait(lambda: d.dm.formatted_window)
    win = reading(d)
    assert win.title().endswith('test.html  (formatted)')
    assert d.lines[0] == 'Keypads' and 'Größe: small. More, parts, the web.' in d.lines
    assert '[far off]' in ' '.join(d.lines) and '│ No │' in d.lines
    assert not any('no"' in s or 'color' in s for s in d.lines)
    assert d.lines.index('Home') > d.lines.index('Parts')
    assert d.wait(lambda: any(r.pictures for r in win.shown))
    line = next(i for i, s in enumerate(d.lines) if 'More' in s)
    win.active.go(line, d.lines[line].index('parts'))
    assert win.link() == '#parts'
    win.active.go(line, d.lines[line].index('web'))
    assert win.link() == 'https://idaios.org/'
    win.active.go(line, d.lines[line].index('More'))
    d.type('\n')
    assert d.wait(lambda: d.dm.cur is not win)
    assert reading(d).title().endswith('two.htm  (formatted)') and 'The end' in d.lines


def test_the_tags_of_html(start, tmp_path):
    d = start()
    (tmp_path / 'test.html').write_text('<p>One')
    d.cmd('cv ~/test.html')
    shown = reading(d)
    d.cmd('ce ~/test.html')
    assert d.lines[0] == '<p>One'
    d.type('<p>Zero')
    d.cmd('pw')
    assert d.wait(lambda: shown.pad.lines[0] == 'Zero')


def test_html_that_is_a_program(start, tmp_path):
    d = start()
    (tmp_path / 'app.html').write_text('<div id=root></div><script>go()</script>')
    d.cmd('cv ~/app.html')
    reading(d)
    assert ' '.join(d.lines).strip() == webpage.NOTHING_IN_FILE


@needs_asciidoctor
def test_an_option_as_a_file_name(start, tmp_path):
    d = start()
    (tmp_path / '-o x.adoc').write_text('= Odd\n')
    d.cmd("cv '~/-o x.adoc'")
    assert reading(d).pad.lines[0] == 'Odd'
    assert os.listdir(tmp_path).count('x.adoc') == 0


def test_closing_the_window_while_the_file_is_read(start, tmp_path, monkeypatch):
    slow = tmp_path / 'bin'
    slow.mkdir()
    (slow / 'cmark-gfm').write_text('#!/bin/sh\nexec sleep 60\n')
    (slow / 'cmark-gfm').chmod(0o755)
    monkeypatch.setenv('PATH', f'{slow}:{os.environ["PATH"]}')
    d = start()
    (tmp_path / 'notes.md').write_text(NOTES)
    d.cmd('cv ~/notes.md')
    win = d.dm.cur
    assert d.lines == ['Reading ...']
    d.key(F[11])
    assert win not in d.dm.windows
    win.doc.thread.join(5)
    assert not win.doc.thread.is_alive()
