"""Web pages in windows: CV, READ, the right mouse button, and links."""

import gc
import gzip
import io
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pygame
import pytest
from driver import SHIFT, UCONSOLE, F, Mouse
from test_formatted import RED, find

from idaios import wsl
from idaios.dm import browser, cpscr, markup, web, webpage, webwin
from idaios.dm.document import DocumentError
from idaios.dm.picturewin import PictureWindow
from idaios.dm.webwin import WebWindow

HOME = """<!doctype html><html><head><title>Home</title><style>p {}</style></head><body>
<nav><ul><li><a href="/menu">Menu</a></ul></nav>
<main><p>Welcome. See <a href="two.html#end">the second page</a>, <a href="#here">below</a>,
<a href="file:///etc/passwd">a file</a>, <a href="javascript:alert(1)">a program</a>,
<a href="mailto:a@example.com">a mailbox</a> or <a href="/red.png">the picture</a>.</p>
<p>{words}</p><h2 id="here">Here</h2><p>It ends.</p></main>
<footer>Small print</footer></body></html>""".replace('{words}', 'some words ' * 60)
TWO = '<h1>Two</h1>' + '<p>text</p>' * 80 + '<h2 id="end">The end</h2><p><a href="/">Home</a></p>'


class Site:
    def __init__(self):
        self.pages = {}
        self.asked = []
        self.hold = None

    def add(self, path, body, kind='text/html', code=200, **headers):
        self.pages[path] = code, body if isinstance(body, bytes) else body.encode(), kind, headers


@pytest.fixture
def site(monkeypatch):
    for name in ('http_proxy', 'HTTP_PROXY', 'all_proxy', 'ALL_PROXY'):
        monkeypatch.delenv(name, raising=False)
    s = Site()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            s.asked.append((self.path, dict(self.headers)))
            if s.hold:
                s.hold.wait(10)
            missing = 404, b'gone', 'text/html', {}
            code, body, kind, headers = s.pages.get(self.path, missing)
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            for k, v in headers.items():
                self.send_header(k.replace('_', '-'), v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # they had enough

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s.at = f'http://127.0.0.1:{server.server_port}'
    s.add('/', HOME)
    s.add('/two.html', TWO)
    red = pygame.Surface((200, 100))
    red.fill(RED)
    s.add('/red.png', _png(red), 'image/png')
    yield s
    if s.hold:
        s.hold.set()
    server.shutdown()
    server.server_close()


def _png(pic):
    out = io.BytesIO()
    pygame.image.save(pic, out, 'x.png')
    return out.getvalue()


def reading(d):
    """The web page the cursor is in, once all of it is there."""
    assert d.wait(lambda: isinstance(d.dm.cur, WebWindow))
    win = d.dm.cur

    def settled():
        d.dm.draw()
        pics = [p for p in win.pictures.values() if p]
        there = all(p.opened.is_set() and not p._jobs for p in pics)
        laid_out = win.laid_for and win.laid_for[2] == win.ready()
        return laid_out and not win.gallery.busy and there

    assert d.wait(settled)
    d.dm.draw()
    return win


def texts(html, address='https://x.org/a/b', width=60):
    tree = webpage.tidy(markup.tree_of(html), address)
    return [r.text.rstrip() for r in webpage.WebLayout(lambda s: None, (7, 13)).rows(tree, width)]


# ------------------------------------------------------------------ in windows
def test_cv_at_the_prompt_shows_the_page_with_its_main_part_first(start, site):
    d = start()
    d.type(f'xdmc cv {site.at}\n')
    win = reading(d)
    assert win.title() == f'{site.at}/'
    assert d.lines[0] == 'Home' and d.lines[3].startswith('Welcome.')
    menu, end = (next(i for i, s in enumerate(d.lines) if w in s) for w in ('Menu', 'It ends'))
    assert menu > end and 'Small print' in d.lines[-1]
    sent = site.asked[0][1]
    assert sent['User-Agent'] == web.WHO and not {'Cookie', 'Referer'} & set(sent)


def test_read_f9_takes_an_address_as_it_is(start, site):
    d = start()
    site.add('/@me?a=1;b=2&c=3', '<p>Asked')
    d.key(F[9])
    d.type(f'{site.at}/@me?a=1;b=2&c=3\n')
    reading(d)
    assert d.lines == ['Asked']


def test_a_question_mark_at_the_prompt_is_not_a_wildcard(start, site):
    d = start()
    site.add('/x?a=1&b=2', '<p>Asked')
    d.type(f'xdmc cv {site.at}/x?a=1&b=2\n')
    reading(d)
    assert d.lines == ['Asked']


def test_return_opens_the_page_a_link_leads_to_and_backspace_goes_back(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    home = reading(d)
    find(d, 'the second page')
    d.key(pygame.K_RETURN)
    assert reading(d) is home and d.lines[d.at[0]] == 'The end'
    assert home.title() == f'{site.at}/two.html'
    d.key(pygame.K_BACKSPACE)  # it isn't fetched again, and the cursor is where it was
    d.dm.draw()
    assert home.link() == f'{site.at}/two.html#end' and home.title() == f'{site.at}/'
    assert [p for p, _ in site.asked].count('/') == 1
    d.key(pygame.K_BACKSPACE)
    assert 'no page before this one' in d.dm.dm_output
    d.dm.cur.active.go(1, 0)
    d.key(pygame.K_RETURN)
    assert d.dm.dm_output == 'There is no link under the cursor.' and d.dm.cur is home
    find(d, 'below')
    d.key(pygame.K_RETURN)
    assert d.lines[d.at[0]] == 'Here' and d.dm.cur is home
    d.key(F[11])
    assert home not in d.dm.windows


def test_a_left_click_opens_a_link(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    win = reading(d)
    mouse = Mouse(d)
    find(d, 'the second page')
    x, y = d.dm.cursor_pixel(win.active)
    mouse.drag((x + 2, y + 2), (x + 60, y + 2))  # marks it
    assert win.title() == f'{site.at}/' and d.dm.echo
    d.dm.cmd_cms(None)
    mouse.click((x - 20, y + 2))  # beside it
    assert win.title() == f'{site.at}/'
    mouse.click((x + 2, y + 2), 3)  # the right button opens a window of its own
    assert reading(d) is not win
    d.key(F[11])
    mouse.click((x + 2, y + 2))
    assert reading(d) is win and win.title() == f'{site.at}/two.html'
    d.cmd('back')
    assert win.title() == f'{site.at}/'


def test_the_target_of_a_link_says_which_window(start, site):
    d = start()
    site.add(
        '/t',
        '<base target="side"><p><a href="/two.html">one</a> <a href="/n" target="_BLANK">new</a>'
        ' <a href="/n" target="_top">here</a> <a href="/n">two</a> <a href="/red.png" target="_self">pic</a>',
    )
    site.add('/n', '<p>News')
    d.cmd(f'cv {site.at}/t')
    first = reading(d)
    find(d, 'one')
    d.key(pygame.K_RETURN)
    side = reading(d)
    assert side is not first and side.called == 'side'
    d.dm.show(first)
    find(d, 'two')
    d.key(pygame.K_RETURN)
    assert reading(d) is side and d.lines == ['News'] and len(side.behind) == 1
    d.key(F[11])
    find(d, 'new')
    d.key(pygame.K_RETURN)
    assert reading(d) is not first and not d.dm.cur.called
    d.key(F[11])
    find(d, 'pic')
    d.key(pygame.K_RETURN)  # a picture has a window of its own kind, and the page stays
    assert d.wait(lambda: isinstance(d.dm.cur, PictureWindow))
    d.key(F[11])
    assert reading(d) is first and first.title() == f'{site.at}/t'
    find(d, 'here')
    d.key(pygame.K_RETURN)
    assert reading(d) is first and d.lines == ['News']


@pytest.mark.skipif(not shutil.which('rsvg-convert'), reason='rsvg-convert is missing')
def test_back_is_at_the_same_place_below_pictures_and_drawings(start, site):
    d = start()
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="90" height="60"/>'
    site.add('/d.svg', svg, 'image/svg+xml')
    pics = '<img src="/d.svg" alt="a drawing"><img src="/red.png" alt="red">'
    rows = ''.join(f'<p><a href="/n?{i}">link {i}</a>' for i in range(40))
    site.add('/p', pics + rows)
    site.add('/n?30', '<p>News')
    d.cmd(f'cv {site.at}/p')
    win = reading(d)
    find(d, 'link 30')
    win.active.show_cursor()
    before = d.at, win.active.top
    assert len([p for r in win.shown for p in r.pictures]) == 2
    d.key(pygame.K_RETURN)
    assert reading(d).title() == f'{site.at}/n?30'
    d.key(pygame.K_BACKSPACE)
    assert reading(d).link() == f'{site.at}/n?30' and (d.at, win.active.top) == before


def test_a_window_goes_back_past_the_pages_it_has_kept(start, site):
    d = start()
    for i in range(9):
        site.add(f'/{i}', f'<p>page {i} <a href="/{i + 1}">next</a>')
    d.cmd(f'cv {site.at}/0')
    win = reading(d)
    for _ in range(8):
        find(d, 'next')
        d.key(pygame.K_RETURN)
        reading(d)
    assert d.lines == ['page 8 next'] and sum(v.doc is not None for v in win.behind) == 5
    for i in reversed(range(8)):
        d.key(pygame.K_BACKSPACE)
        reading(d)
        assert d.lines == [f'page {i} next'] and win.link() == f'{site.at}/{i + 1}'


def test_shift_backspace_goes_forward_again_to_the_same_place(start, site):
    d = start()
    for i in range(9):
        site.add(f'/{i}', f'<p>page {i}' + '<p>text' * 80 + f'<p><a href="/{i + 1}">next</a>')
    d.cmd(f'cv {site.at}/0')
    win = reading(d)
    places = []
    for _ in range(8):
        find(d, 'next')
        win.active.show_cursor()
        places.append((d.at, win.active.top))
        d.key(pygame.K_RETURN)
        reading(d)
    d.cmd('forward')
    assert d.dm.dm_output.endswith('There is no page after this one.')
    for _ in range(8):
        d.key(pygame.K_BACKSPACE)
        reading(d)
    assert len(win.ahead) == 8 and sum(v.doc is not None for v in win.ahead) == 5
    for i in range(1, 8):  # the far ones are fetched anew
        d.key(pygame.K_BACKSPACE, SHIFT)
        reading(d)
        assert d.lines[0] == f'page {i}' and (d.at, win.active.top) == places[i]
    d.cmd('forward')
    reading(d)
    assert d.lines[0] == 'page 8' and not win.ahead


def test_a_link_leaves_nothing_to_go_forward_to(start, site):
    d = start()
    site.add('/a', '<p><a href="/b">one</a> <a href="/c">two</a> <a href="#x">below</a><p id="x">x')
    site.add('/b', '<p>B')
    site.add('/c', '<p>C')
    d.cmd(f'cv {site.at}/a')
    win = reading(d)
    find(d, 'one')
    d.key(pygame.K_RETURN)
    reading(d)
    d.key(pygame.K_BACKSPACE)
    find(d, 'below')
    d.key(pygame.K_RETURN)  # the same page still
    assert len(win.ahead) == 1
    find(d, 'two')
    d.key(pygame.K_RETURN)
    assert reading(d) is win and d.lines == ['C'] and not win.ahead
    d.key(pygame.K_BACKSPACE, SHIFT)
    assert 'no page after this one' in d.dm.dm_output and d.lines == ['C']


def test_forward_to_a_page_that_had_not_come_yet(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    win = reading(d)
    find(d, 'the second page')
    site.hold = threading.Event()
    d.key(pygame.K_RETURN)
    assert d.lines == ['Reading ...']
    d.key(pygame.K_BACKSPACE)
    assert win.link() == f'{site.at}/two.html#end'
    site.hold.set()
    d.key(pygame.K_BACKSPACE, SHIFT)
    assert reading(d) is win and d.lines[d.at[0]] == 'The end'


def test_a_picture_that_a_link_led_to_is_not_ahead(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    win = reading(d)
    find(d, 'the picture')
    d.key(pygame.K_RETURN)
    assert d.wait(lambda: isinstance(d.dm.cur, PictureWindow))
    d.key(F[11])
    assert d.dm.cur is win and not win.ahead


def test_shift_backspace_deletes_elsewhere_and_a_key_of_your_own_stays(start, site):
    d = start()
    d.type('abc')
    d.key(pygame.K_BACKSPACE, SHIFT)
    assert d.dm.cur.in_pad.lines == ['ab']
    d.cmd('forward')
    assert 'FORWARD is for a window with a web page.' in d.dm.dm_output
    d.cmd(f'cv {site.at}/')
    win = reading(d)
    d.cmd('kd BSS tb ke')
    d.key(pygame.K_BACKSPACE, SHIFT)
    assert d.dm.cur is win and 'no page' not in d.dm.dm_output


def test_cv_again_fetches_the_page_anew(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    win = reading(d)
    site.add('/', '<p>News')
    d.cmd(f'cv {site.at}/')
    assert d.dm.cur is win and d.wait(lambda: d.lines == ['News'])


def test_a_link_to_a_page_is_opened_like_a_file(start, site, tmp_path):
    d = start()
    d.type(f'crl two {site.at}/two.html; crl again two\n')
    assert d.prompt()
    d.type('xdmc cv again\n')
    win = reading(d)
    assert win.title() == f'{site.at}/two.html'
    d.cmd('wc')
    d.type('ld -a\n')
    assert d.prompt()
    out, lines = d.dm.cur.out, d.dm.transcript.lines
    line = next(i for i, s in enumerate(lines) if ' two -> ' in s)
    d.dm.go_view(out)
    out.go(line, lines[line].index('two -> '))
    d.dm.draw()
    Mouse(d).click(d.dm.cursor_pixel(out), 3)
    assert reading(d).title() == f'{site.at}/two.html'
    d.cmd('wc')
    d.cmd('ce ~/two')
    assert d.dm.dm_output.endswith('- is a link to a web page.  READ (CV) shows it')


def test_browse_takes_a_link_too(start, site, chrome, tmp_path):
    d = start()
    (tmp_path / 'two').symlink_to(f'{site.at}/two.html')
    for how in ('xdmc browse two\n', None):
        if how:
            d.type(how)
        else:
            d.cmd('browse ~/two')
        win = reading(d)
        assert win.run and win.address == f'{site.at}/two.html'
        d.cmd('wc')


def test_the_right_button_follows_an_address_in_any_pad(start, site, tmp_path):
    d = start()
    (tmp_path / 'notes').write_text(f'My page ({site.at}/two.html).\n')
    d.cmd('cv ~/notes')
    d.dm.cur.active.go(0, 15)
    Mouse(d).click(d.dm.cursor_pixel(d.dm.cur.active), 3)
    assert reading(d).title() == f'{site.at}/two.html'


@pytest.mark.skipif(not shutil.which('cmark-gfm'), reason='cmark-gfm is missing')
def test_a_link_in_a_markdown_file_and_a_markdown_page(start, site, tmp_path):
    d = start()
    (tmp_path / 'n.md').write_text(f'[web]({site.at}/x/README.md)\n')
    site.add('/x/README.md', '# Read *me*\n\n[next](../two.html)\n', 'text/plain')
    d.cmd('cv ~/n.md')
    assert d.wait(lambda: d.lines == ['web'])
    d.key(F[9], SHIFT)
    reading(d)
    assert d.lines[0] == 'Read me'
    find(d, 'next')
    assert d.dm.cur.link() == f'{site.at}/two.html'


def test_a_page_leads_to_no_file_here_and_runs_nothing(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    reading(d)
    before = len(d.dm.windows)
    find(d, 'a file')
    d.key(pygame.K_RETURN)
    assert d.dm.dm_output == 'It leads to file:///etc/passwd'
    find(d, 'a mailbox')
    d.key(pygame.K_RETURN)
    assert 'mailto:' in d.dm.dm_output
    find(d, 'a program')
    assert d.dm.cur.link() == ''
    assert len(d.dm.windows) == before


def test_it_can_not_be_changed(start, site):
    d = start()
    d.cmd(f'cv {site.at}/')
    reading(d)
    before = list(d.lines)
    d.type('x')
    for line in ('ro', 's/a/b/', 'xd', 'pn ~/x', 'pw'):
        d.cmd(line)
    d.ctrl('m')
    assert d.lines == before and 'web page' in d.dm.dm_output
    d.cmd(f'ce {site.at}/')
    assert 'READ (CV) shows it' in d.dm.dm_output


def test_text_is_shown_as_it_is(start, site):
    d = start()
    site.add('/a.txt', 'one\n  <b>two</b>\n', 'text/plain')
    d.cmd(f'cv {site.at}/a.txt')
    reading(d)
    assert d.lines == ['  one', '    <b>two</b>']


@pytest.mark.parametrize('kind', [{'size': (1280, 1024)}, UCONSOLE])
def test_pictures_are_in_the_text(start, site, kind):
    d = start(**kind)
    site.add('/p', '<p>a<img src="red.png" alt="red"><img src="gone.png" alt="gone"><img src="x">')
    d.cmd(f'cv {site.at}/p')
    win = reading(d)
    assert [p.size for r in win.shown for p in r.pictures] == [(200, 100)]
    assert d.lines[0] == 'a' and d.lines[-1] == '[gone]'
    shot = cpscr.picture(d.dm)
    seen = [
        shot.get_at((x, y))[:3]
        for x in range(shot.get_width())
        for y in range(0, shot.get_height(), 10)
    ]
    assert sum(c == pytest.approx(RED, abs=6) for c in seen) == pytest.approx(200 * 10, abs=210)


def test_a_picture_that_comes_in_while_the_text_is_laid_out(start, site, monkeypatch):
    laid_out = webpage.WebLayout.rows

    def slowly(self, tree, width):
        rows = laid_out(self, tree, width)
        assert d.wait(lambda: site.asked[-1][0] == '/red.png' and not win().gallery.busy)
        return rows

    def win():
        return next(w for w in d.dm.windows if isinstance(w, WebWindow))

    monkeypatch.setattr(webpage.WebLayout, 'rows', slowly)
    d = start()
    site.add('/p', '<p>a<img src="red.png">')
    d.cmd(f'cv {site.at}/p')
    assert [p.size for r in reading(d).shown for p in r.pictures] == [(200, 100)]


@pytest.mark.parametrize('slow', [False, True])
def test_the_address_of_a_picture_opens_a_picture_window(start, site, slow, monkeypatch):
    d = start()
    if slow:
        site.hold = threading.Event()
    d.cmd(f'cv {site.at}/red.png')
    if slow:
        assert d.lines == ['Reading ...']
        site.hold.set()
    assert d.wait(lambda: isinstance(d.dm.cur, PictureWindow))
    win = d.dm.cur
    assert win.title() == f'{site.at}/red.png' and len(d.dm.windows) == 2
    path = win.pad.path
    d.cmd('cc')
    d.key(F[11])
    d.dm.show(win)
    gc.collect()
    assert os.path.exists(path)
    d.key(F[11])
    d.dm.last = None
    del win
    gc.collect()
    assert not os.path.exists(path)


def test_what_goes_wrong_is_said(start, site):
    d = start()
    site.add('/file', b'PK\0\0', 'application/zip')
    for path, said in (('/none', 'not there'), ('/file', 'file to download')):
        d.cmd(f'cv {site.at}{path}')
        assert d.wait(lambda: said in d.dm.dm_output) and len(d.dm.windows) == 1
    site.hold = threading.Event()
    d.cmd(f'cv {site.at}/none')
    site.hold.set()
    assert d.wait(lambda: 'This page is not there' in d.lines[0])


def test_closing_the_window_while_the_page_is_fetched(start, site):
    d = start()
    site.hold = threading.Event()
    d.cmd(f'cv {site.at}/')
    win = d.dm.cur
    d.key(F[11])
    assert win not in d.dm.windows
    site.hold.set()
    win.doc.thread.join(5)
    assert not win.doc.thread.is_alive() and not win.gallery.asked


# ------------------------------------------------------------------ fetching
def test_a_page_passed_on_has_the_new_address(start, site):
    d = start()
    site.add('/old', '', code=302, Location='/two.html')
    d.cmd(f'cv {site.at}/old')
    win = reading(d)
    assert win.title() == f'{site.at}/two.html'
    d.cmd(f'cv {site.at}/old')
    assert d.dm.cur is win


@pytest.mark.parametrize('to', ['file:///etc/passwd', 'ftp://127.0.0.1/', 'data:text/html,x'])
def test_it_is_not_passed_on_to_a_file(site, to):
    site.add('/old', '', code=302, Location=to)
    with pytest.raises(web.WebError):
        web.fetch(f'{site.at}/old')


def test_the_web_can_not_send_us_to_a_machine_at_home(site, monkeypatch):
    with pytest.raises(web.WebError, match='own network'):
        web.fetch(f'{site.at}/red.png', inside=False)
    assert not site.asked  # it is noticed before anything is asked


def test_a_small_file_that_unpacks_to_a_huge_one(site):
    site.add('/', gzip.compress(bytes(web.MOST_PAGE + 1)), Content_Encoding='gzip')
    with pytest.raises(web.WebError, match='too large'):
        web.fetch(site.at)
    site.add('/', gzip.compress(b'<p>small'), Content_Encoding='gzip')
    assert web.fetch(site.at).data == b'<p>small'


@pytest.mark.parametrize('address', ['http://', 'http://a:b@x.org/', 'http://[::1', 'http://x:y/'])
def test_addresses_without_sense(address):
    with pytest.raises(web.WebError):
        web.fetch(address)


def test_addresses_with_other_letters():
    assert web.as_sent('HTTP://Bücher.example/a b/é?q=ü#x') == (
        'http://xn--bcher-kva.example/a%20b/%C3%A9?q=%C3%BC'
    )


@pytest.mark.parametrize(
    'data, said',
    [
        ('é'.encode(), ''),
        ('é'.encode('cp1252'), ''),
        ('<meta charset="koi8-r">Ж'.encode('koi8-r'), ''),
        ('é'.encode('latin-1'), 'iso-8859-1'),
        ('é'.encode(), 'idna'),
        ('é'.encode('utf-16'), ''),
    ],
)
def test_letters(data, said):
    assert web.Reply('', 'text/html', said, data, False).text()[-1] in 'éЖ'


def test_an_address_in_a_line():
    line = 'See https://x.org/a_(b), or (http://y.org/).'
    assert web.address_at(line, 10) == 'https://x.org/a_(b)'
    assert web.address_at(line, 32) == 'http://y.org/'
    assert web.address_at(line, 0) == web.address_at(line, len(line) - 1) == ''


def test_a_picture_too_large_to_unpack_is_not_kept():
    head = b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR' + (30000).to_bytes(4, 'big') * 2 + bytes(20)
    assert webwin.size_of(head, 'picture') is None


# ------------------------------------------------------------------ what is shown
def test_tables_that_only_put_things_in_place_are_not_drawn():
    html = '<table border=0><tr><td>1.<td><a href=x>One</a></tr><tr><td>2.<td>Two</table>'
    assert texts(html) == ['1. One', '2. Two']
    assert texts('<table><tr><td>a<td>b<tr><td>c<td>d</table>')[1] == '│ a │ b │'


def test_what_is_hidden_and_controls_are_left_out():
    html = (
        '<p>a<span hidden>b</span><i style="display: none">c</i><button>d</button>'
        '<select><option>e</select><svg><text>f</text></svg><p class="noprint">g<p>h'
    )
    assert texts(html) == ['a', '', 'h']


def test_a_link_around_a_box():
    tree = webpage.tidy(markup.tree_of('<a href="c"><h2>Head</h2><p>text</a>'), 'https://x.org/a/b')
    shown = webpage.WebLayout(lambda s: None, (7, 13)).rows(tree, 20)
    assert [r.link_at(0) for r in shown if r.text in ('Head', 'text')] == ['https://x.org/a/c'] * 2


def links(html):
    tree = webpage.tidy(markup.tree_of(html), 'https://x.org/')
    rows = webpage.WebLayout(lambda s: None, (7, 13)).rows(tree, 60)
    return [(r.text[s.start : s.end], s.link[13:]) for r in rows for s in r.spans if s.link]


def test_links_without_text_of_their_own():
    over = '<div><h3>Card</h3><p>text</p><a href="/c" aria-label="Card"></a></div>'
    assert links(over) == [('Card', '/c'), ('text', '/c')]
    icons = '<p><a href="/f" aria-label="Find"><svg></svg></a> <a href="/g" title="Go"></a></p>'
    assert links(icons) == [('Find', '/f'), ('Go', '/g')]
    assert links('<a href="/b"><button>Learn more</button></a>') == [('Learn more', '/b')]
    assert links('<div><h2 id="s">Head</h2><a href="#s" aria-label="Link to Head"></a></div>') == []
    assert links('<a href="#">a program</a> <a href="#x">place</a>') == [('place', '')]
    text = 'word ' * 100
    long = f'<div><p>{text}</p><a href="/m" aria-label="More"></a></div>'
    assert links(long) == [('More', '/m')]


def test_menus_are_last_in_a_page_that_does_not_mark_its_main_part():
    head = '<header>Site' + '<p><a href="/m">menu</a>' * 5 + '</header>'
    page = f'{head}<div><header>An article</header><h1>Head</h1><p>{"word " * 60}</div>'
    shown = texts(page)
    assert shown[0] == 'An article' and shown.index('Site') > shown.index('Head')
    assert texts(f'{head}<p>Little')[0] == 'Site'


def test_a_head_that_does_not_end_and_a_base():
    tree = markup.tree_of('<head><title>T &amp; U</title><base href="/z/"><p><a href="c">text</a>')
    tree = webpage.tidy(tree, 'https://x.org/a/b')
    assert tree.first('h1').text() == 'T & U'
    assert tree.first('a').attrs['href'] == 'https://x.org/z/c'


def test_a_page_that_takes_too_long_is_given_up(monkeypatch):
    monkeypatch.setattr(webpage, 'LONGEST', 0.05)
    assert texts('<blockquote>' * 3000 + 'deep') == ['This page is too complicated to show.']


def test_a_page_that_is_a_program():
    assert 'BROWSE runs them.' in ' '.join(texts('<div id="root"></div><script>x()</script>'))


# ------------------------------------------------------------------ BROWSE
@pytest.fixture
def chrome(tmp_path, monkeypatch):
    """A browser that has run what is in the page."""
    folder = tmp_path / 'bin'
    folder.mkdir()
    (folder / 'google-chrome').write_text(
        '#!/bin/sh\nfor a; do case $a in --user-data-dir=*) test -d "${a#*=}" || exit 1;; esac; done\n'
        f'echo "$@" >> {folder}/asked\n'
        'echo "<title>App</title><noscript>Turn it on</noscript><p>Made <a href=b>next</a>"\n'
    )
    (folder / 'google-chrome').chmod(0o755)
    monkeypatch.setenv('PATH', f'{folder}:{os.environ["PATH"]}')
    return folder / 'asked'


APP = '<title>App</title><div id="root"></div><script>x()</script>'


def test_browse_shows_the_page_after_its_programs_have_run(start, site, chrome):
    d = start()
    site.add('/app', APP)
    site.add('/b', APP)
    d.type(f'xdmc browse {site.at}/app\n')
    win = reading(d)
    assert d.lines == ['App', '═' * len(d.lines[1]), '', 'Made next']
    assert chrome.read_text().split()[-2:] == ['--dump-dom', f'{site.at}/app']
    find(d, 'next')
    d.key(pygame.K_RETURN)  # its links are for the browser too
    assert reading(d) is win and chrome.read_text().split()[-1] == f'{site.at}/b'


def test_browse_alone_is_for_the_page_in_this_window(start, site, chrome):
    d = start()
    site.add('/app', APP)
    d.cmd(f'cv {site.at}/app')
    win = reading(d)
    assert 'BROWSE runs them' in ' '.join(d.lines) and not chrome.exists()
    d.cmd('browse')
    assert d.dm.cur is win and d.wait(lambda: d.lines[-1] == 'Made next')
    d.cmd(f'cv {site.at}/app')  # and back
    assert d.wait(lambda: 'BROWSE runs them' in ' '.join(d.lines))


def test_browse_here_and_what_it_can_not_do(start, site, chrome, monkeypatch):
    d = start()
    d.cmd('browse')
    assert 'needs a web address' in d.dm.dm_output
    d.cmd('browse file:///etc/passwd')
    assert 'not a web page' in d.dm.dm_output
    d.cmd(f'cv {site.at}/')
    reading(d)
    find(d, 'the second page')
    d.cmd('browse -here')
    assert reading(d).title() == f'{site.at}/two.html' and d.lines[-1] == 'Made next'
    monkeypatch.setattr('idaios.dm.browser.found', lambda: '')
    d.cmd(f'browse {site.at}/')
    assert 'install.sh --chromium' in d.dm.dm_output


def test_a_browser_that_is_a_snap(tmp_path, monkeypatch):
    """It can't use our /tmp, nor a home that is on another node."""
    home, snaps = tmp_path / 'home', tmp_path / 'snap/bin'
    snaps.mkdir(parents=True)
    (snaps / 'chromium').write_text('#!/bin/sh\n')
    (snaps / 'chromium').chmod(0o755)
    monkeypatch.setattr(browser, 'SNAPS', str(snaps))
    monkeypatch.setattr(browser, '_home', lambda: str(home))
    monkeypatch.setenv('PATH', str(tmp_path))  # as before the first log-in after it came
    monkeypatch.setenv('HOME', '/net/node-7ffa/home/grant')
    assert browser.found() == f'{snaps}/chromium'
    with browser.profile() as folder:
        assert os.path.dirname(folder) == f'{home}/snap/chromium/common'
        argv = browser.command('https://x.org/', folder)
    assert f'HOME={home}' in argv and f'--user-data-dir={folder}' in argv
    assert not os.path.exists(folder)
    assert browser.file_address(f'{home}/site/a b.html') == f'file://{home}/site/a%20b.html'
    for hidden in (f'{home}/.site/x.html', '/net/node-7ffa/home/grant/x.html', '/tmp/x.html'):
        with pytest.raises(DocumentError, match='only your home on this node'):
            browser.file_address(hidden)


def test_browse_a_page_that_does_not_answer_us(start, site, chrome, monkeypatch):
    d = start()
    site.hold = threading.Event()
    monkeypatch.setattr('idaios.dm.web.SILENCE', 0.1)
    d.cmd(f'browse {site.at}/slow')
    reading(d)
    assert d.lines[-1] == 'Made next'


def test_browse_a_picture_and_a_page_that_refuses_us(start, site, chrome):
    d = start()
    site.add('/no', '', code=403)
    d.cmd(f'browse {site.at}/no')
    reading(d)
    assert d.lines[-1] == 'Made next'
    d.cmd(f'browse {site.at}/red.png')
    assert d.wait(lambda: isinstance(d.dm.cur, PictureWindow))


def test_the_browser_in_windows(monkeypatch):
    import base64

    argv = wsl.browser(('--headless',), "https://x.org/it's?a=$b&c")
    script = base64.b64decode(argv[-1]).decode('utf-16-le')
    assert "'--headless' '--dump-dom' 'https://x.org/it''s?a=$b&c' |" in script
    assert "'Google\\Chrome\\Application\\chrome.exe'" in script and '\\\\' not in script
    assert "& $exe ('--user-data-dir=' + $own) '--headless'" in script
