"""Pictures and PDFs in windows: CV, READ, ZOOM and TURN."""

import struct
import time

import pygame
import pytest
from driver import CTRL, SHIFT, UCONSOLE, F, Mouse

from idaios.dm import cpscr, document
from idaios.dm.picturewin import _turned, dither, picture_area
from idaios.dm.viewer import HOLE

RED, BLUE = (220, 0, 0), (0, 0, 220)

needs_poppler = pytest.mark.skipif(not document.PDF.can(), reason='poppler-utils is missing')
needs_rsvg = pytest.mark.skipif(not document.SVG.can(), reason='librsvg2-bin is missing')


def picture(path, size=(300, 200)):
    """The left half red, the right half blue."""
    pic = pygame.Surface(size)
    pic.fill(RED)
    pic.fill(BLUE, (size[0] // 2, 0, size[0], size[1]))
    pygame.image.save(pic, str(path))
    return path


def pdf(path, *pages, size=(612, 792), rotate=0):
    """A PDF with a line of text on each page."""
    kids = ' '.join(f'{4 + 2 * n} 0 R' for n in range(len(pages)))
    parts = [
        '<</Type/Catalog/Pages 2 0 R>>',
        f'<</Type/Pages/Kids[{kids}]/Count {len(pages)}>>',
        '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>',
    ]
    for n, text in enumerate(pages):
        draw = f'BT /F1 24 Tf 72 {size[1] - 100} Td ({text}) Tj ET' if text else ''
        parts += [
            f'<</Type/Page/Parent 2 0 R/MediaBox[0 0 {size[0]} {size[1]}]/Rotate {rotate}'
            f'/Resources<</Font<</F1 3 0 R>>>>/Contents {5 + 2 * n} 0 R>>',
            f'<</Length {len(draw)}>>stream\n{draw}\nendstream',
        ]
    out, places = '%PDF-1.4\n', []
    for n, part in enumerate(parts, 1):
        places.append(len(out))
        out += f'{n} 0 obj\n{part}\nendobj\n'
    table = ''.join(f'{at:010d} 00000 n \n' for at in places)
    start, n = len(out), len(parts) + 1
    out += f'xref\n0 {n}\n0000000000 65535 f \n{table}trailer<</Size {n}/Root 1 0 R>>\n'
    path.write_text(f'{out}startxref\n{start}\n%%EOF\n')
    return path


def ready(d):
    """The window has its page at the size it is wanted in."""

    def drawn():
        d.dm.draw()
        win = d.dm.cur
        return win.doc.problem or (win.doc.pages and win.job(win.page) in win.doc.drawn)

    assert d.wait(drawn)
    d.dm.draw()
    return d.dm.cur


def middle(d, fx, fy=0.5):
    """The colour at a place in the window's picture, RED or BLUE if it is close to that."""
    r = d.dm.cur.rect
    pic = cpscr.picture(d.dm)
    k = d.dm.scale
    seen = pic.get_at((int((r.x + r.w * fx) * k), int((r.y + 20 + (r.h - 20) * fy) * k)))[:3]
    return next((c for c in (RED, BLUE) if seen == pytest.approx(c, abs=6)), seen)


# ------------------------------------------------------------------ pictures
def test_cv_at_the_prompt_shows_a_picture(start, tmp_path):
    d = start()
    picture(tmp_path / 'flag.png')
    d.type('xdmc cv flag.png\n')
    assert d.wait(lambda: d.dm.picture_window)
    win = ready(d)
    assert win.icon_label() == 'PICTURE' and win.place() == '100%'
    assert win.room == (300, 200)  # the window has the size of the picture
    assert (middle(d, 0.25), middle(d, 0.75)) == (RED, BLUE)


def test_shift_f9_shows_the_picture_named_under_the_cursor(start, tmp_path):
    d = start()
    picture(tmp_path / 'flag.png')
    d.type('flag.png')
    d.key(F[9], SHIFT)
    assert ready(d).name().endswith('flag.png')


def test_the_kind_goes_by_the_contents_and_not_the_name(start, tmp_path):
    d = start()
    picture(tmp_path / 'x.png').rename(tmp_path / 'holiday')
    (tmp_path / 'notes.png').write_text('BMW is only a word\n')
    d.cmd('cv ~/notes.png')
    assert d.dm.picture_window is None and d.lines == ['BMW is only a word']
    d.cmd('cv ~/holiday')
    assert ready(d) is d.dm.picture_window


def test_edit_refuses_a_picture(start, tmp_path):
    d = start()
    before = picture(tmp_path / 'flag.png').read_bytes()
    d.cmd('ce ~/flag.png')
    assert 'is a picture' in d.dm.dm_output and len(d.dm.windows) == 1
    d.cmd('cv ~/flag.png')
    for key, mod in ((F[10], SHIFT), (F[3], 0), (F[6], 0), (F[5], 0), (pygame.K_BACKSPACE, 0)):
        d.key(key, mod)
    for line in ('ro', 'pn ~/other', 's/a/b/', 'es hello', 'undo'):
        d.cmd(line)
        assert 'is for text' in d.dm.dm_output
    d.key(F[11])  # EXIT writes a changed pad
    assert len(d.dm.windows) == 1
    assert (tmp_path / 'flag.png').read_bytes() == before
    assert not (tmp_path / 'flag.png.bak').exists()


def test_a_large_picture_is_made_to_fit_and_zooms(start, tmp_path):
    d = start()
    picture(tmp_path / 'big.png', (4000, 3000))
    d.cmd('cv ~/big.png')
    win = ready(d)
    assert win.percent() < 50 and win.most() == (0, 0)
    d.type('+')
    assert win.zoom in document_zooms() and ready(d)
    d.cmd('zoom 400')  # only a part of it is drawn
    assert ready(d).size() == (16000, 12000)
    assert win.job(0).part
    d.key(pygame.K_HOME)
    ready(d)
    assert middle(d, 0.1) == RED
    d.key(pygame.K_END)
    ready(d)
    assert middle(d, 0.9) == BLUE
    d.type('f')
    assert ready(d).most() == (0, 0)
    d.cmd('zoom 7000')
    assert 'say ZOOM' in d.dm.dm_output


def document_zooms():
    from idaios.dm.picturewin import ZOOMS

    return ZOOMS


@pytest.mark.parametrize('zoom', ['fit', '400'])
def test_turn_goes_clockwise(start, tmp_path, zoom):
    d = start()
    picture(tmp_path / 'flag.png', (1600, 1200))
    d.cmd('cv ~/flag.png')
    d.cmd(f'zoom {zoom}')
    seen = []
    for _ in range(4):
        d.type('t')
        win = ready(d)
        top = middle(d, 0.5, 0.1), middle(d, 0.1, 0.5)
        win.scroll(1 << 20, 0)
        win.top = win.most()[1]
        ready(d)
        seen.append((*top, middle(d, 0.5, 0.9), middle(d, 0.9, 0.5)))
    # red was on the left: then it is at the top, on the right, at the bottom, on the left
    assert seen[0][0] == RED and seen[0][2] == BLUE
    assert seen[1][1] == BLUE and seen[1][3] == RED
    assert seen[2][0] == BLUE and seen[2][2] == RED
    assert seen[3][1] == RED and seen[3][3] == BLUE


def test_a_photo_held_sideways_comes_upright(start, tmp_path):
    d = start()
    raw = picture(tmp_path / 'p.jpg').read_bytes()
    exif = b'Exif\0\0MM\0*' + struct.pack('>IHHHIHHI', 8, 1, 0x0112, 3, 1, 6, 0, 0)
    part = b'\xff\xe1' + struct.pack('>H', len(exif) + 2) + exif
    (tmp_path / 'p.jpg').write_bytes(raw[:2] + part + raw[2:])
    d.cmd('cv ~/p.jpg')
    assert ready(d).doc.pages == [(200, 300)]
    assert middle(d, 0.5, 0.1)[0] > 200 and middle(d, 0.5, 0.9)[2] > 200


def test_a_damaged_or_huge_picture_opens_no_window(start, tmp_path):
    d = start()
    raw = picture(tmp_path / 'a.png').read_bytes()
    (tmp_path / 'cut.png').write_bytes(raw[:40])
    d.cmd('cv ~/cut.png')
    assert 'is damaged' in d.dm.dm_output
    (tmp_path / 'huge.png').write_bytes(raw[:16] + struct.pack('>II', 90000, 90000) + raw[24:])
    d.cmd('cv ~/huge.png')
    assert 'is too large to show' in d.dm.dm_output
    assert len(d.dm.windows) == 1


def test_a_changed_file_is_read_again_by_cv(start, tmp_path):
    d = start()
    picture(tmp_path / 'flag.png')
    d.cmd('cv ~/flag.png')
    ready(d)
    d.cmd('cv ~/flag.png')
    assert 'already open' in d.dm.dm_output
    picture(tmp_path / 'flag.png', (500, 100))
    d.cmd('cv ~/flag.png')
    assert ready(d).doc.pages == [(500, 100)] and len(d.dm.windows) == 2


def test_many_pictures_do_not_fill_the_memory(start, tmp_path, monkeypatch):
    monkeypatch.setattr(document, 'KEEP_DOTS', 150_000)
    d = start()
    for n in range(5):
        picture(tmp_path / f'{n}.png')
        d.cmd(f'cv ~/{n}.png')
        ready(d)
    docs = [w.doc for w in d.dm.windows[1:]]
    assert sum(p.pages_dots() for p in docs) <= 150_000
    d.dm.show(d.dm.windows[1])
    d.type('+')
    ready(d)  # read again


def test_mouse_drags_the_picture_and_the_wheel_scrolls(start, tmp_path):
    d = start()
    picture(tmp_path / 'big.png', (1000, 800))
    d.cmd('cv ~/big.png')
    d.cmd('zoom 300')
    win, m = d.dm.cur, Mouse(d)
    win.left = win.top = 100
    x, y = win.rect.center
    m.drag((x, y), (x - 40, y - 30))
    assert (win.left, win.top) == (140, 130)
    d.dm.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-1, x=0))
    assert win.top > 130


def test_grey_dots_in_part_of_the_screen_stay_upright():
    pic = pygame.Surface((101, 60), 0, 32)
    pic.fill((255, 255, 255))
    pic.fill((0, 0, 0), (40, 0, 3, 60))
    part = pygame.Rect(7, 5, 83, 50)
    before = pic.copy()
    dither(pic, part)
    assert pygame.image.tobytes(pic, 'RGB') == pygame.image.tobytes(before, 'RGB')


def test_mono_leaves_only_black_and_white(start, tmp_path):
    d = start()
    picture(tmp_path / 'flag.png')
    d.cmd('cv ~/flag.png')
    d.cmd('mono -on')
    win = ready(d)
    r = win.rect.inflate(-20, -60)
    seen = {
        tuple(d.dm.screen.get_at((x, y))[:3]) for x in range(r.x, r.right) for y in (r.y, r.y + 1)
    }
    assert seen == {(0, 0, 0), (255, 255, 255)}


def test_the_uconsole_shows_every_dot_and_the_card_over_it(start, tmp_path):
    d = start(**UCONSOLE)
    pic = pygame.Surface((400, 300))
    for x in range(400):  # lines one dot wide: gone if the screen were only enlarged
        pygame.draw.line(pic, (255, 255, 255) if x % 2 else (0, 0, 0), (x, 0), (x, 299))
    pygame.image.save(pic, str(tmp_path / 'lines.png'))
    d.cmd('cv ~/lines.png')
    win = ready(d)
    assert win.room == (400, 300)
    shot = cpscr.picture(d.dm)
    x, y = (win.rect.x + 40) * 2, win.rect.centery * 2
    row = [shot.get_at((x + n, y))[0] for n in range(6)]
    assert row in ([0, 255] * 3, [255, 0] * 3)
    d.cmd('keycard')
    shot = cpscr.picture(d.dm)
    assert not any(
        shot.get_at((x, y))[:3] == HOLE for x in range(0, 1280, 3) for y in range(0, 720, 3)
    )


def test_it_becomes_an_icon_and_closes(start, tmp_path):
    d = start()
    picture(tmp_path / 'flag.png')
    d.cmd('cv ~/flag.png')
    win = ready(d)
    d.ctrl('i')
    d.dm.draw()
    box = d.dm.box(win)
    assert d.dm.screen.get_at((box.centerx - 8, box.y + 22))[:3] == pytest.approx(RED, abs=12)
    d.key(pygame.K_TAB, SHIFT | CTRL)
    d.key(pygame.K_RETURN)
    d.ctrl('n')
    assert win not in d.dm.windows
    assert d.wait(lambda: not win.doc.thread.is_alive())


def test_zoom_and_turn_say_where_they_belong(start):
    d = start()
    for name in ('ZOOM +', 'TURN'):
        d.cmd(name)
        assert 'is for a window with a picture or a PDF' in d.dm.dm_output


# ------------------------------------------------------------------ PDFs
@needs_poppler
def test_pages_of_a_pdf(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', 'one', 'two', 'three', 'four')
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    assert win.place() == '1/4' and win.icon_label() == 'PDF'
    d.key(pygame.K_PAGEDOWN)
    assert win.place() == '2/4'
    d.key(pygame.K_PAGEUP)
    assert win.place() == '1/4'
    d.type(' ')
    assert win.place() == '2/4'
    d.ctrl('b')
    assert win.place() == '4/4'
    d.key(pygame.K_PAGEDOWN)
    assert win.place() == '4/4'
    d.cmd('3')
    assert win.place() == '3/4'
    d.cmd('-2')
    assert win.place() == '1/4'
    d.cmd('9')
    assert win.place() == '1/4' and 'there are 4 pages' in d.dm.dm_output
    d.cmd('$')
    assert win.place() == '4/4'
    d.cmd('=')
    assert d.dm.dm_output.startswith('page 4 of 4, 8.5 x 11.0 in')


@needs_poppler
def test_search_goes_through_the_pages_and_shows_the_word(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', 'a node', 'nothing', 'Nodes and a node', 'end')
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    d.cmd('/node/')
    assert d.wait(lambda: win.hit) and win.hit == (0, 0, 2)
    d.ctrl('r')
    assert win.hit == (2, 0, 0)
    d.ctrl('r')
    assert win.hit == (2, 0, 12)
    ready(d)
    # the word is in reverse: its box is mostly black on a white page
    (x1, y1, x2, y2), (w, h) = win.boxes[0], win.size()
    pic = win.view(False, (255, 255, 255), (0, 0, 0))
    ox = max(0, (win.room[0] - w) // 2)
    oy = max(0, (win.room[1] - h) // 2)
    r = pygame.Rect(ox + x1 * w, oy + y1 * h, (x2 - x1) * w, (y2 - y1) * h)
    assert sum(pygame.transform.average_color(pic, r)[:3]) < 3 * 128
    d.ctrl('r')
    assert d.dm.dm_output.endswith('No match for node.')
    d.ctrl('u')
    assert win.hit == (2, 0, 0)
    d.cmd('\\node\\')
    assert win.hit == (0, 0, 2)


@needs_poppler
def test_copy_takes_the_text_of_the_page(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', 'first page', 'second page', '')
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    d.cmd('2')
    d.key(F[2])
    assert d.wait(lambda: d.dm.buffers.get('') == 'second page\n')
    d.cmd('3')
    d.key(F[2])
    assert 'no text on page 3' in d.dm.dm_output
    assert win.page == 2


def lines(*several, down=30):
    """For pdf(): lines of text one below the other."""
    return f') Tj 0 -{down} Td ('.join(several)


def words(d):
    """Where on the screen each word of the page in view is, as the middle of it."""
    win = d.dm.cur
    assert d.wait(lambda: win.doc.read_text() and win.doc.text is not None)
    area, page = picture_area(d.dm, win), win.doc.text[win.page]
    (w, h), (left, top) = win.size(), win.corner()
    places = {}
    for line, boxes in zip(page.lines, page.words):
        for a, b, box in boxes:
            x1, y1, x2, y2 = _turned(box, win.turn)
            x, y = left + (x1 + x2) / 2 * w, top + (y1 + y2) / 2 * h
            places[line[a:b]] = area.x + x / d.dm.scale, area.y + y / d.dm.scale
    return places


def copied(d):
    d.dm.buffers.pop('', None)
    d.key(F[2])
    return d.dm.buffers.get('')


@needs_poppler
@pytest.mark.parametrize('turn', [0, 90, 180, 270])
@pytest.mark.parametrize('screen', [{}, UCONSOLE])
def test_dragging_over_a_page_marks_words_to_copy(start, tmp_path, turn, screen):
    d = start(**screen)
    pdf(tmp_path / 'a.pdf', lines('one two three', 'four five six', 'seven eight'))
    d.cmd('cv ~/a.pdf')
    if turn:
        d.cmd(f'turn {turn}')
    if turn == 180:
        d.cmd('tb')  # the first lines are at the bottom now
    win = ready(d)
    at = words(d)
    place = drag_on(d, at['two'], at['five'])
    assert copied(d) == 'two three\nfour five' and 'marked text' in d.dm.dm_output
    assert (win.left, win.top) == place  # the page stayed where it was
    assert copied(d) == 'two three\nfour five'  # the mark is still there
    drag_on(d, at['five'], at['two'])  # upward
    assert copied(d) == 'two three\nfour five'
    drag_on(d, at['eight'], at['eight'])  # a click, and the mark is gone
    assert win.marked is None
    assert copied(d) == 'one two three\nfour five six\nseven eight\n'


def drag_on(d, a, b):
    """Drag from a to b, by whatever way the screen tells of the mouse."""
    win, dm = d.dm.cur, d.dm
    before = win.left, win.top
    m = Mouse(d)
    if not dm.own_pointer:
        m.drag([n * dm.scale for n in a], [n * dm.scale for n in b])
        return before
    dm.pointer = list(a)
    m.down((0, 0))
    rel = [(q - p) * dm.scale for p, q in zip(a, b)]
    dm.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0), rel=rel, buttons=(1, 0, 0)))
    m.up((0, 0))
    return before


@needs_poppler
def test_marked_words_are_in_reverse_and_lines_that_overlap_too(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', lines('MMMM MMMM', 'MMMM', 'last', down=14))
    d.cmd('cv ~/a.pdf')
    win = ready(d)

    page = win.doc
    page.read_text().join()
    at = words(d)
    before = win.view(False, (255, 255, 255), (0, 0, 0)).copy()
    a, b = page.text[0].words[0][0][2], page.text[0].words[1][0][2]
    assert a[3] > b[1]  # the boxes of the two lines overlap
    area, (w, h), corner = picture_area(d.dm, win), win.size(), win.corner()
    first = area.x + corner[0] + a[0] * w + 4, area.y + corner[1] + a[1] * h + 4
    drag_on(d, first, at['last'])
    after = win.view(False, (255, 255, 255), (0, 0, 0))
    x = round(corner[0] + a[0] * w)
    for y in range(round(corner[1] + a[1] * h) + 1, round(corner[1] + b[3] * h) - 1):
        for dx in range(3, 40):
            was, now = before.get_at((x + dx, y)), after.get_at((x + dx, y))
            assert all(p + q == 255 for p, q in zip(was[:3], now[:3]))


@needs_poppler
def test_a_drag_beside_the_text_moves_the_page_and_shift_does_it_anywhere(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', lines('one two', 'three'))
    d.cmd('cv ~/a.pdf')
    d.cmd('zoom 300')
    win = ready(d)
    win.left, win.top = 100, 100
    at = words(d)
    x, y = win.rect.center
    y += 200
    Mouse(d).drag((x, y), (x - 40, y - 30))
    assert (win.left, win.top) == (140, 130) and win.marked is None
    pygame.key.set_mods(SHIFT)
    try:
        Mouse(d).drag(at['one'], [at['one'][0] - 20, at['one'][1] - 10])
    finally:
        pygame.key.set_mods(0)
    assert (win.left, win.top) == (160, 140) and win.marked is None


@needs_poppler
def test_a_mark_goes_on_to_the_next_page(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', lines('one two', 'three'), 'four five', 'six')
    d.cmd('cv ~/a.pdf')
    win, m = ready(d), Mouse(d)
    m.down(words(d)['two'])
    d.key(pygame.K_PAGEDOWN)
    assert win.page == 1
    m.move(words(d)['four'])
    m.up(words(d)['four'])
    assert copied(d) == 'two\nthree\nfour'
    d.key(pygame.K_PAGEDOWN)  # nothing is marked on this one
    assert copied(d) == 'six\n'
    d.key(pygame.K_PAGEUP)
    assert copied(d) == 'two\nthree\nfour'


@needs_poppler
def test_marking_keeps_to_its_column_and_to_its_line(start, tmp_path):
    d = start()
    left = lines('alpha beta gamma delta', 'epsilon zeta', 'eta', down=26)
    right = lines('uno dos', 'tres cuatro', 'cinco', down=26)
    pdf(tmp_path / 'a.pdf', f'{left}) Tj 300 52 Td ({right}')
    d.cmd('cv ~/a.pdf')
    ready(d)
    at = words(d)
    drag_on(d, at['beta'], at['eta'])
    assert copied(d) == 'beta gamma delta\nepsilon zeta\neta'
    drag_on(d, at['dos'], (at['dos'][0] + 90, at['dos'][1]))  # past the end of the line
    assert copied(d) == 'dos'
    drag_on(d, at['uno'], (at['uno'][0], at['cinco'][1] + 200))  # below the last line
    assert copied(d) == 'uno dos\ntres cuatro\ncinco'


@needs_poppler
def test_a_search_drops_the_mark_and_a_mark_the_match(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', 'one two three')
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    at = words(d)
    drag_on(d, at['one'], at['two'])
    d.cmd('/three/')
    assert win.marked is None and win.boxes
    drag_on(d, at['one'], at['two'])
    assert win.marked and not win.boxes
    d.ctrl('x')
    assert win.marked is None


def test_letters_that_a_font_joins_are_copied_as_letters():
    said = (
        '<page width="100" height="100"><block xMin="0" yMin="0" xMax="9" yMax="9"><line '
        'xMin="0"><word xMin="0" yMin="0" xMax="9" yMax="9">De\ufb01ning</word></line></block>'
    )
    page = document.words_of(said)[0]
    assert page.lines == ['Defining'] and page.words[0][0][:2] == (0, 8)


@needs_poppler
def test_a_drag_on_a_page_without_text_moves_it(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', '')
    d.cmd('cv ~/a.pdf')
    d.cmd('zoom 300')
    win = ready(d)
    win.left = win.top = 100
    x, y = win.rect.center
    Mouse(d).drag((x, y), (x - 40, y - 30))
    assert (win.left, win.top) == (140, 130)


@needs_poppler
def test_a_page_marked_as_turned_is_upright(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', 'sideways', rotate=90)
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    assert win.doc.pages == [(1056, 816)]
    d.cmd('/sideways/')
    assert d.wait(lambda: win.boxes)
    x1, y1, x2, y2 = win.boxes[0]
    assert x2 - x1 < 0.1 < y2 - y1  # its words run down the page


@needs_poppler
def test_on_a_small_screen_a_page_is_as_wide_as_the_window(start, tmp_path):
    d = start(**UCONSOLE)
    pdf(tmp_path / 'a.pdf', 'one', 'two')
    d.cmd('cv ~/a.pdf')
    win = ready(d)
    assert win.zoom == 'width' and win.top == 0 and win.size()[0] == win.room[0] > 1000
    d.key(pygame.K_PAGEDOWN)
    assert win.page == 0 and win.top > 0
    for _ in range(9):
        d.key(pygame.K_PAGEDOWN)
    assert win.page == 1


@needs_poppler
def test_a_broken_pdf_and_a_missing_poppler(start, tmp_path, monkeypatch):
    d = start()
    (tmp_path / 'bad.pdf').write_bytes(b'%PDF-1.4\nnothing\n')
    d.cmd('cv ~/bad.pdf')
    assert 'is damaged' in d.dm.dm_output
    pdf(tmp_path / 'a.pdf', 'one')
    d.cmd('ce ~/a.pdf')
    assert 'is a PDF' in d.dm.dm_output
    monkeypatch.setattr(document.shutil, 'which', lambda name: None)
    d.cmd('cv ~/a.pdf')
    assert 'sudo apt install poppler-utils' in d.dm.dm_output
    assert len(d.dm.windows) == 1


@needs_poppler
def test_a_slow_file_does_not_hold_up_the_dm(start, tmp_path, monkeypatch):
    slow = document.PDF._open

    def late(self):
        time.sleep(1)
        slow(self)

    monkeypatch.setattr(document.PDF, '_open', late)
    d = start()
    pdf(tmp_path / 'a.pdf', 'one')
    before = time.monotonic()
    d.cmd('cv ~/a.pdf')
    assert time.monotonic() - before < 0.9
    assert d.dm.dm_output == 'Reading ...'
    d.key(pygame.K_PAGEDOWN)
    win = ready(d)
    assert win.place() == '1/1' and win.rect == win.given and d.dm.dm_output == ''


@needs_poppler
def test_cc_shows_another_page_beside_it(start, tmp_path):
    d = start()
    pdf(tmp_path / 'a.pdf', 'one', 'two', 'three')
    d.cmd('cv ~/a.pdf')
    first = ready(d)
    d.cmd('2')
    d.cmd('cc')
    second = ready(d)
    assert second is not first and second.page == 1
    d.key(pygame.K_PAGEDOWN)
    assert (first.page, second.page) == (1, 2)


def test_ctrl_keys_that_are_not_for_pictures_do_no_harm(start, tmp_path):
    d = start()
    picture(tmp_path / 'flag.png')
    d.cmd('cv ~/flag.png')
    ready(d)
    for ch in 'aceghjkmoqrstuwxz':  # Ctrl+D shows the links, here too
        d.key(ord(ch), CTRL)
    assert ready(d) is d.dm.picture_window


# ------------------------------------------------------------------ SVG files
def svg(path, more='', size=(300, 200)):
    """The left half red, the right half blue, as in picture()."""
    w, h = size
    path.write_text(
        '<?xml version="1.0"?>\n<!-- drawn by hand -->\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">\n'
        f'<rect width="{w}" height="{h}" fill="#dc0000"/>\n'
        f'<rect x="{w / 2}" width="{w / 2}" height="{h}" fill="#0000dc"/>\n{more}</svg>\n'
    )
    return path


def test_an_svg_file_is_known_by_its_first_element(tmp_path):
    f = tmp_path / 'f'
    for text, kind in (
        ('<svg>', 'svg'),
        ('\ufeff<?xml version="1.0"?>\n<svg:svg xmlns:svg="x">', 'svg'),
        (
            '<!DOCTYPE svg PUBLIC "a" "b" [\n<!ENTITY n "x">\n]>\n<!-- <p> -->\n<svg\nwidth="1">',
            'svg',
        ),
        ('<!DOCTYPE html><html><svg></svg></html>', None),
        ('an <svg> in a letter', None),
        ('<svgs>', None),
        ('<!-- a -->\n' * 200 + ' ' * 200 + 'x', None),
    ):
        f.write_text(text, encoding='utf-8')
        assert document.kind_of(str(f)) == kind, text


@needs_rsvg
def test_an_svg_drawing_stays_sharp_when_it_is_large(start, tmp_path):
    d = start()
    svg(tmp_path / 'flag.svg')
    d.cmd('cv ~/flag.svg')
    win = ready(d)
    assert win.doc.pages == [(300, 200)] and win.place() == '100%' and win.room == (300, 200)
    assert middle(d, 0.25) == RED and middle(d, 0.75) == BLUE
    d.cmd('zoom 1600')  # drawn in parts
    win.look_at(0.5, 0.5)
    ready(d)
    assert win.job(0).part
    pic, y = win.view(False, (255, 255, 255), (0, 0, 0)), win.room[1] // 2
    edge = win.room[0] // 2
    assert pic.get_at((edge - 3, y))[:3] == RED and pic.get_at((edge + 3, y))[:3] == BLUE
    d.cmd('zoom fit')
    d.type('t')
    ready(d)
    assert middle(d, 0.5, 0.1) == RED and middle(d, 0.5, 0.9) == BLUE


@needs_rsvg
def test_the_words_in_a_drawing_can_be_found_and_copied(start, tmp_path):
    d = start()
    svg(tmp_path / 'a.svg', '<text x="20" y="100" font-size="24">two nodes</text>')
    d.cmd('cv ~/a.svg')
    win = ready(d)
    d.cmd('/node/')
    assert d.wait(lambda: win.boxes)
    d.key(F[2])
    assert d.dm.buffers.get('') == 'two nodes\n'
    svg(tmp_path / 'b.svg')
    d.cmd('cv ~/b.svg')
    ready(d)
    d.key(F[2])
    assert d.wait(lambda: 'no text in the drawing' in d.dm.dm_output)


@needs_rsvg
def test_an_svg_file_can_be_edited_beside_its_drawing(start, tmp_path):
    d = start()
    svg(tmp_path / 'a.svg')
    d.cmd('cv ~/a.svg')
    drawing = ready(d)
    d.cmd('ce ~/a.svg')
    source = d.dm.cur
    assert source is not drawing and source.pad.lines[0].startswith('<?xml')
    assert not source.pad.readonly
    svg(tmp_path / 'a.svg', size=(100, 100))
    d.cmd('cv ~/a.svg')
    assert ready(d) is drawing and drawing.doc.pages == [(100, 100)]


@needs_rsvg
def test_a_faulty_svg_file_and_a_missing_program(start, tmp_path, monkeypatch):
    d = start()
    svg(tmp_path / 'a.svg', '<g a=1/>\n')
    d.cmd('cv ~/a.svg')
    assert 'has a fault in line 6' in d.dm.dm_output
    monkeypatch.setattr(document.shutil, 'which', lambda name: None)
    d.cmd('cv ~/a.svg')
    assert 'librsvg2-bin' in d.dm.dm_output
    assert len(d.dm.windows) == 1
