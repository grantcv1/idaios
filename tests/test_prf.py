"""PRF: the options, the pages, the queue as CUPS tells it, and other nodes.
(With real CUPS and stand-in printers it was tried by hand.)"""

import base64
import json
import re
import zlib

import pytest

from test_network import net  # noqa: F401

from idaios.aegis import main
from idaios.prt import PrintError, page, queue
from idaios.net import remote


class Cups:
    """What this node's printing system says, and what it was given."""

    def __init__(self):
        self.printers, self.default, self.jobs, self.sent, self.says = (
            ['HP_LaserJet_M110w'],
            '',
            [],
            [],
            '',
        )
        self.fail = []

    def __call__(self, *argv, data=None, timeout=20):
        if argv[0] == 'lp':
            if self.fail:
                return 1, '', self.fail.pop(0)
            self.sent.append((list(argv), data))
            self.jobs.append((len(self.sent), argv[2], argv[4]))
            return 0, f'request id is {argv[2]}-{len(self.sent)} (0 file(s))\n', ''
        if argv[0] == 'cancel':
            self.jobs = [j for j in self.jobs if j[0] != int(argv[1])]
            return 0, '', ''
        if argv[0] == 'lpq':
            return (
                0,
                'Rank    Owner   Job     File(s)                         Total Size\n'
                + ''.join(
                    f'{"active" if i == 0 else "1st":<7} grant   {n:<7} {t:<31} 1024 bytes\n'
                    for i, (n, _, t) in enumerate(self.jobs)
                ),
                '',
            )
        return (
            0,
            {
                '-e': ''.join(p + '\n' for p in self.printers),
                '-d': f'system default destination: {self.default}\n'
                if self.default
                else 'no system default destination\n',
                '-r': 'scheduler is running\n',
                '-o': ''.join(
                    f'{p}-{n:<20} grant  1024   Sun Dec 27 15:51:50 2026\n' for n, p, _ in self.jobs
                ),
                '-p': f'printer X now printing X-1.  enabled since Sun Dec 27 15:48:37 2026\n\t{self.says or "Printing."}\n',
            }[argv[1]],
            '',
        )


@pytest.fixture
def cups(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    c = Cups()
    monkeypatch.setattr(queue, '_run', c)
    return c


def texts(pdf):
    """The strings on each page."""
    return [
        re.findall(rb'\((.*?)\) Tj', zlib.decompress(s))
        for s in re.findall(rb'/FlateDecode >>\nstream\n(.*?)\nendstream', pdf, re.S)
    ]


# ------------------------------------------------------------------ pages
def test_pages_have_a_heading_and_58_lines():
    made = page.make(''.join(f'line {i}\n' for i in range(59)), page.Layout(), '//n/f', 0, 0)
    first, second = texts(made.pdf)
    assert made.count == 2 and len(first) == 59 and second[1:] == [b'line 58']
    assert (
        first[0].startswith(b'//n/f ')
        and first[0].endswith(b' Page 1')
        and len(first[0]) == made.width == 90
    )


def test_pdf_offsets_are_right():
    pdf = page.make('a\n', page.Layout()).pdf
    start = int(re.search(rb'startxref\n(\d+)', pdf)[1])
    assert pdf[start:].startswith(b'xref')
    for n, at in enumerate(re.findall(rb'(\d{10}) 00000 n', pdf), 1):
        assert pdf[int(at) :].startswith(b'%d 0 obj' % n)


def test_form_feeds_columns_and_paginated_text():
    how = page.Layout(margins=False)
    assert page.make('a\fb\n\f', how).count == 2  # none after the last form feed
    assert page.make('\n' * 65 + 'x\n' + 'y\n', how).count == 2  # 66 lines to a page
    for paper in page.PAPERS:
        assert page.make('x\n' * 66, page.Layout(margins=False, paper=paper)).count == 1
    two = page.Layout(columns=2, headers=False)
    assert page.make('x\n' * 120, two).count == 1
    assert page.make('a\fb\n', two).count == 2


def test_long_lines_are_cut_or_wrapped():
    long = 'x' * 200 + '\n'
    made = page.make(long, page.Layout(headers=False))
    assert made.cut == 1 and texts(made.pdf) == [[b'x' * 90]]
    made = page.make(long, page.Layout(headers=False, wrap=True))
    assert made.cut == 0 and [len(t) for t in texts(made.pdf)[0]] == [90, 90, 20]


def test_struck_twice_is_bold_and_underlined():
    assert page.cells('a\ba_\bb') == [('a', page.BOLD), ('b', page.UNDER)]
    assert ''.join(c for c, _ in page.cells('a\tb')) == 'a       b'
    assert page.lines('\x1b[1mhi\x1b[0m\r\n') == [[('h', 0), ('i', 0)]]


def test_fortran_control():
    out = page.lines(' one\n0two\n+___\n1three\n', fortran=True)
    assert [''.join(c for c, _ in x) if x is not None else None for x in out] == [
        'one',
        '',
        'two',
        None,
        'three',
    ]
    assert out[2][0][1] == page.UNDER


def test_heading_marks():
    assert page.heading('!*x/a@/b/#', 'f', 0, 3, 0) == ['f x', 'a/b', '3']
    row = ''.join(c for c, _ in page._heading_line(['/long' * 30, 'mid', 'end'], 40))
    assert row.startswith('...') and 'mid' in row and row.endswith('end') and len(row) == 40


def test_other_letters():
    made = page.make('café (x) │ 漢\n', page.Layout(headers=False))
    assert made.unknown == {'漢'} and b'caf\xe9 \\(x\\) | ?' in zlib.decompress(
        re.search(rb'stream\n(.*?)\nendstream', made.pdf, re.S)[1]
    )


# ------------------------------------------------------------------ the command
def test_prints_a_file(sh, files, cups):
    files(memo='hello\n')
    assert re.fullmatch(
        r'"/[^/].*memo" queued for printing\.  Job 1 on HP_LaserJet_M110w\.\n',
        sh('prf memo -cop 2 -sides 2 -ban -orient land -paper_size a4'),
    )
    argv, data = cups.sent[0]
    assert argv[:7] == ['lp', '-d', 'HP_LaserJet_M110w', '-t', 'memo', '-n', '2']
    assert {'media=iso_a4_210x297mm', 'sides=two-sided-short-edge', 'job-sheets=standard'} <= set(
        argv
    )
    assert b'/MediaBox [0 0 841.89 595.28]' in data and texts(data)[0][1] == b'hello'


def test_pipe_wildcards_and_errors(sh, files, cups, tmp_path):
    files(a1='1\n', a2='2\n')
    assert sh('args hi | prf').startswith('Standard input queued')
    assert sh('prf a?').count('queued') == 2
    (tmp_path / 'bin').write_bytes(b'\x7fELF\0\0')
    assert sh('prf nosuch bin a1').count('queued') == 1
    assert '"nosuch" - no such file' in sh.errors and "can't be printed" in sh.errors and sh.status
    for bad, why in (
        ('-bogus', 'unknown option'),
        ('-pitch x', 'not a number'),
        ('-col 3', 'takes 1, 2'),
        ('-pr', 'needs a value'),
        ('-read a1', 'no file goes'),
        ('-left 9 a1', 'no room'),
    ):
        sh(f'prf {bad}')
        assert why in sh.errors, bad


def test_pdfs_and_pictures_go_as_they_are(sh, cups, tmp_path):
    (tmp_path / 'x.pdf').write_bytes(b'%PDF-1.7 \0')
    (tmp_path / 'x.png').write_bytes(b'\x89PNG\r\n\x1a\n\0')
    sh('prf x.pdf x.png')
    assert cups.sent[0][1] == b'%PDF-1.7 \0' and 'print-scaling=fit' not in cups.sent[0][0]
    assert 'print-scaling=fit' in cups.sent[1][0]


def test_which_printer(sh, files, cups):
    files(f='x\n')
    cups.printers = ['HP_LaserJet', 'Canon_TS', 'Canon_TS_2']
    sh('prf f')
    assert 'say which printer' in sh.errors
    assert 'Canon_TS.' in sh('prf f -pr canon_ts')
    assert 'HP_LaserJet.' in sh('prf f -pr laser')
    sh('prf f -pr canon')
    assert 'could be Canon_TS or Canon_TS_2' in sh.errors
    cups.default = 'Canon_TS_2'
    assert 'Canon_TS_2.' in sh('prf f')
    cups.printers = []
    sh('prf f')
    assert 'no printer' in sh.errors


def test_startup_file(sh, files, cups):
    files(f='x\n', user_data__startup__prf='')
    import os

    os.makedirs('user_data', exist_ok=True)
    with open('user_data/startup.prf', 'w') as f:
        f.write("cop 3\n\nhead 'a b/#'\n")
    sh('prf f; prf f -ndb; prf f -cop 5')
    assert [a[a.index('-n') + 1] for a, _ in cups.sent] == ['3', '1', '5']
    assert texts(cups.sent[0][1])[0][0].startswith(b'a b')
    with open('user_data/startup.prf', 'a') as f:
        f.write('nonsense\n')
    sh('prf f')
    assert 'line 4' in sh.errors


def test_queue_and_cancel(sh, files, cups):
    files(f='x\n')
    assert sh('prf -read') == 'Nothing is waiting to be printed.\n'
    sh('prf f; prf f')
    cups.says = 'The printer is out of paper.'
    out = sh('prf -read')
    assert '    1  grant       12/27 15:51  f     HP_LaserJet_M110w  (printing)\n' in out
    assert 'HP_LaserJet_M110w says: The printer is out of paper.\n' in out
    assert sh('prf -can 1') == 'Job 1 cancelled.\n'
    sh('prf -can 1')
    assert 'no job 1' in sh.errors


def test_interactive(files, cups, tmp_path):
    from conftest import Run

    files(f='x\n')
    sh = Run(
        tmp_path,
        'get pitch\n-pitch 20\nget pitch\np f -cop 2\nget cop\nprint f\ncan\nr\nbad\nget pr\ninit\nget pitch\nq\n',
    )
    out = sh('prf -inter')
    assert out.startswith('PRF> pitch = 12\nPRF> PRF> pitch = 20\nPRF> ')
    assert 'cop = 1\n' in out and 'Job 2 cancelled' in out and 'pr = HP_LaserJet_M110w' in out
    assert out.endswith('pitch = 12\nPRF> ') and '"bad" - not a command' in sh.errors


def test_a_slow_first_look_up_is_tried_again(sh, files, cups):
    files(f='x\n')
    cups.fail = ['lp: No such file or directory\n']
    assert 'Job 1' in sh('prf f')
    cups.fail = ['lp: Error - The printer or class does not exist.\n']
    sh('prf f')
    assert 'The printer or class does not exist' in sh.errors


# ------------------------------------------------------------------ other nodes
@pytest.fixture
def far(net, cups, monkeypatch):  # noqa: F811
    """9e00 sees a printer of its own."""
    asked = []

    def ask(nid, argv, timeout=10, data=''):
        assert (nid, argv) == ('9e00', ['--net-print'])
        q = json.loads(data)
        asked.append(q)
        if q['do'] == 'print':
            return {'job': 40}
        if q['do'] == 'jobs':
            return {
                'jobs': [
                    {
                        'job': 40,
                        'printer': 'USB_Laser',
                        'user': 'grant',
                        'when': 0,
                        'title': 'f',
                        'now': True,
                    }
                ],
                'says': {},
            }
        return {'printers': ['USB_Laser'], 'default': ''} if q['do'] == 'printers' else {}

    monkeypatch.setattr(remote, 'ask', ask)
    return asked


def test_prints_through_a_node_that_has_the_printer(sh, files, cups, far):
    files(f='x\n')
    # its own come first, and nobody is asked
    assert 'Job 1 on HP_LaserJet_M110w' in sh('prf f') and not far
    assert 'queued for printing at //node_9e00.  Job 40 on USB_Laser.' in sh('prf f -pr usb')
    assert base64.b64decode(far[-1]['data']).startswith(b'%PDF')
    cups.printers = []
    assert 'at //node_9e00' in sh('prf f')
    assert 'at //node_9e00' in sh('prf f -s 9e00')
    assert 'USB_Laser at //node_9e00' in sh('prf -read')
    sh('prf -can 40')
    assert far[-1] == {'do': 'cancel', 'job': 40}
    assert 'USB_Laser  //node_9e00' in sh('prf -list_printers')


def test_an_older_node_says_so(sh, files, cups, far, monkeypatch):
    files(f='x\n')

    def old(*a, **k):
        raise remote.NetError('//node_9e00 needs IdaiOS 0.5 or later')

    monkeypatch.setattr(remote, 'ask', old)
    sh('prf f -s 9e00')
    assert 'needs IdaiOS 0.21 or later' in sh.errors


def test_the_far_end(cups, monkeypatch, capsys):
    import io

    monkeypatch.setattr('sys.stdin', io.StringIO('{"do": "printers"}'))
    assert main.main(['--net-print']) == 0
    assert json.loads(capsys.readouterr().out)['printers'] == ['HP_LaserJet_M110w']

    def broken(ask):
        raise PrintError('it burns')

    monkeypatch.setattr(queue, 'do', broken)
    monkeypatch.setattr('sys.stdin', io.StringIO('{}'))
    assert main.main(['--net-print']) == 3 and 'it burns' in capsys.readouterr().err
