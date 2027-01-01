"""XI: a window, or a marked part of one, as a picture for other programs or in a file."""

import io

import pygame
import pytest
from driver import UCONSOLE, F, make
from test_formatted import drawing, needs_cmark, reading
from test_picture_windows import drag_on, lines, needs_poppler, pdf, ready, words

from idaios.dm import clipboard


class Board(clipboard.Nothing):
    png = None

    def put_picture(self, png, trouble):
        self.png = png


@pytest.fixture
def start(tmp_path, monkeypatch):
    made = []

    def go(**kw):
        d = make(tmp_path, monkeypatch, **kw)
        made.append(d)
        assert d.prompt()
        d.dm.clipboard = Board()
        return d

    yield go
    for d in made:
        d.dm.end_session()
    pygame.quit()


def xi(d, line='xi'):
    """The picture that other programs can paste."""
    d.dm.clipboard.png = None
    d.cmd(line)
    assert d.dm.clipboard.png, d.dm.dm_output
    return pygame.image.load(io.BytesIO(d.dm.clipboard.png), 'x.png')


def dots(surface):
    return pygame.image.tobytes(surface, 'RGB')


def edit(d, tmp_path, text):
    (tmp_path / 'f').write_text(text)
    d.cmd(f'ce {tmp_path}/f')
    return d.dm.cur


def text_at(d, line, col, rows, cols):
    """That part of the pad as it is on the screen."""
    v, r = d.dm.pane_rects(d.dm.cur)[0]
    f = d.dm.font
    x = r.x + d.dm.pad_x + col * f.w
    y = r.y + d.dm.pane_pad(v) + (line - v.first_line()) * f.h
    d.dm.focus = 'dm'  # so that the cursor isn't in it
    d.dm.draw()
    d.dm.focus = 'pad'
    return dots(d.dm.screen.subsurface((x, y, cols * f.w, rows * f.h)))


def test_without_a_mark_it_is_the_window_without_the_cursor(start, tmp_path):
    d = start()
    win = edit(d, tmp_path, 'hello\n')
    pic = xi(d)
    assert pic.get_size() == win.rect.size
    assert d.dm.dm_output == 'Window copied to the paste buffer'
    d.dm.focus = 'dm'
    d.dm.draw()
    assert dots(pic) == dots(d.dm.screen.subsurface(win.rect))


def test_a_window_in_front_is_not_in_the_picture(start, tmp_path):
    d = start()
    win = edit(d, tmp_path, 'hello\n')
    before = dots(xi(d))
    d.cmd('calc')
    calc = d.dm.cur
    calc.rect.center = win.rect.center
    d.dm.cur = win
    assert d.dm.stack[-1] is calc
    assert dots(xi(d)) == before


def test_a_marked_range_is_what_is_around_it(start, tmp_path):
    d = start()
    edit(d, tmp_path, 'one two\nthree\nfour\n')
    d.cmd('[1,5]')
    d.cmd('dr; echo')
    d.cmd('[1,8]')
    pic = xi(d)
    assert d.dm.dm_output == 'Marked part copied to the paste buffer'
    assert dots(pic) == text_at(d, 0, 4, 1, 3)
    assert not d.dm.marks and not d.dm.echo

    d.cmd('[1,5]')
    d.cmd('dr; echo')
    d.cmd('[2,4]')  # from the middle of one line into the next
    assert dots(xi(d)) == text_at(d, 0, 0, 2, 8)

    d.cmd('[1,2]')
    d.cmd('dr; echo -r')
    d.cmd('[3,4]')
    assert dots(xi(d)) == text_at(d, 0, 1, 3, 2)


def test_only_what_is_in_view(start, tmp_path):
    d = start()
    win = edit(d, tmp_path, 'line\n' * 500)
    d.cmd('dr; echo')
    d.cmd('$')
    assert xi(d).get_height() <= win.rect.h


def test_a_mark_in_another_pad(start, tmp_path):
    d = start()
    shell = d.dm.cur
    edit(d, tmp_path, 'hello\n')
    d.cmd('dr')
    d.dm.cur = shell
    d.cmd('xi')
    assert 'another pad' in d.dm.dm_output and d.dm.clipboard.png is None


def test_two_places_on_the_screen(start):
    d = start()
    d.cmd('(100,50) dr')
    assert xi(d, '(300,250) xi').get_size() == (200, 200)
    assert d.dm.dm_output.startswith('Part of the screen')
    d.cmd('(300,250) xi')
    assert 'mark one corner' in d.dm.dm_output


def test_an_icon_and_the_calculator(start):
    d = start()
    d.cmd('calc')
    assert xi(d).get_size() == d.dm.cur.rect.size
    d.cmd('icon')
    win = next(w for w in d.dm.windows if w.icon)
    d.dm.cur = win
    assert xi(d).get_size() == (d.dm.icon_w, d.dm.icon_h)


def test_to_a_file_and_not_to_the_paste_buffer(start, tmp_path):
    d = start()
    for _ in range(2):  # like XC -F, it writes over what was there
        d.cmd('xi -f ~/win')
        assert d.dm.dm_output == 'Window copied to ~/win.png'
    assert pygame.image.load(tmp_path / 'win.png').get_size() == d.dm.cur.rect.size
    assert d.dm.clipboard.png is None
    for wrong in ('xi win', 'xi -f', 'xi -r'):
        d.cmd(wrong)
        assert 'say XI' in d.dm.dm_output


def test_from_a_shell_by_way_of_xdmc(start, tmp_path):
    d = start()
    d.type('xdmc xi -f win\n')
    assert d.wait((tmp_path / 'win.png').exists)
    d.type('xi\n')
    assert d.wait(lambda: any('DM command' in s for s in d.dm.transcript.lines))


def test_paste_still_gives_the_last_text(start, tmp_path):
    d = start()
    edit(d, tmp_path, 'mine\n')
    d.cmd('xc')
    xi(d)
    d.cmd('xp')
    assert d.lines[0] == 'minemine'


def test_on_a_small_screen_it_is_as_large_as_it_is_seen(start):
    d = start(**UCONSOLE)
    w, h = d.dm.cur.rect.size
    assert d.dm.scale == 2 and xi(d).get_size() == (2 * w, 2 * h)


@needs_poppler
@pytest.mark.parametrize('screen', [{}, UCONSOLE])
def test_marked_words_of_a_pdf(start, tmp_path, screen):
    d = start(**screen)
    pdf(tmp_path / 'a.pdf', lines('one two three', 'four five six'))
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    whole = xi(d)
    at = words(d)
    drag_on(d, at['two'], at['three'])
    marked = win.marked
    pic = xi(d)
    assert pic.get_width() < whole.get_width() / 2 and pic.get_height() < 60
    assert win.marked == marked
    bright = sum(pygame.transform.average_color(pic)[:3]) / 3
    assert bright > 128  # dark on white, and not in reverse


@needs_cmark
def test_a_document_is_copied_with_its_drawing_as_it_looks(start, tmp_path):
    d = start()
    drawing(tmp_path / 'a.png')
    (tmp_path / 'a.md').write_text('![a](a.png)\n\ntext\n')
    d.cmd('cv ~/a.md')
    win = reading(d)
    place = next(win.pictures_in_view(d.dm))[1]
    d.key(F[1])  # so that the cursor isn't on the drawing
    shown = d.dm.screen.subsurface(place).copy()
    assert shown.get_at((100, 20))[:3] == d.dm.colors_of(win)[1]
    d.key(F[1])
    pic = xi(d)
    at = place.move(-win.rect.x, -win.rect.y)
    assert pic.get_size() == win.rect.size
    assert dots(pic.subsurface(at)) == dots(shown)
