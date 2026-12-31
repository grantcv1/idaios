"""Phase 5: text tools, comparing, FMT, DCALC and EDACL.  Where the 1987
manual gives an example, that example is here."""

import os
import re
import stat
import time

import pytest

from idaios.aegis.commands import help as pages


def pipe(sh, text, line):
    return sh(f'{line} <<!!\n{text}!!\n')


# ------------------------------------------------------------------ lines
def test_srf(sh, files):
    files(a='b\nA\n10\na\n', b='c\n')
    assert sh('srf a b') == '10\nA\na\nb\nc\n'
    assert sh('srf -r a') == 'b\na\nA\n10\n'
    assert pipe(sh, 'b\nC\na\n', 'srf -f') == 'a\nb\nC\n'
    assert pipe(sh, 'x3\ny1\nz2\n', 'srf -s 2') == 'y1\nz2\nx3\n'
    assert (
        pipe(sh, '  b\na\n', 'srf -b') == 'a\n  b\n' and pipe(sh, 'a\n  b\n', 'srf') == '  b\na\n'
    )
    assert pipe(sh, '(b\na\n', 'srf -d') == 'a\n(b\n'


def test_srf_merges(sh, files):
    files(one='a\nc\n', two='b\nc\nd\n')
    assert sh('srf -m one two') == 'a\nb\nc\nc\nd\n'
    assert sh('srf -m one two | dldupl') == 'a\nb\nc\nd\n'


def test_dldupl(sh):
    assert pipe(sh, 'a\na\nb\na\n', 'dldupl') == 'a\nb\na\n'
    assert pipe(sh, 'a\na\nb\n', 'dldupl -o') == '    2 a\n    1 b\n'
    assert pipe(sh, '', 'dldupl') == ''


@pytest.mark.parametrize(
    'args, text, want',
    [
        ('te zq', 'Now is the time\n', 'Now is zhq zimq\n'),
        ('abc zq', 'abcab bcb\n', 'zqzq q\n'),
        ('A-Z a-z', 'Now IS\n', 'now is\n'),
        ('0-9', 'a1b22\n', 'ab\n'),
        ("' ' @n", 'a  b\n', 'a\n\nb\n'),
        ('@-a xy', 'a-b\n', 'yxb\n'),
    ],
)
def test_tlc(sh, args, text, want):
    assert pipe(sh, text, f'tlc {args}') == want


def test_revl_and_the_rhyming_dictionary(sh, files):
    files(words='sing\ncat\nring\nhat\n')
    assert pipe(sh, 'abc\nd e\n', 'revl') == 'cba\ne d\n'
    assert sh('revl words | srf | revl') == 'ring\nsing\ncat\nhat\n'


def test_exfld(sh, files):
    files(t='abcdefghij\nklm\n')
    assert sh("exfld 3+2,1-3 '$2|$1' t") == 'abc|cd\nklm|m\n'
    assert pipe(sh, 'a:b c:d\n', "exfld -t : '$3 $2 [$0] $9@$1'") == 'd b c [a:b c:d] $1\n'
    assert pipe(sh, 'a\tb\n', "exfld -t '$2@t$1'") == 'b\ta\n'
    sh("exfld 5-2 '$1' t")
    assert 'not a range' in sh.errors


def test_lamf(sh, files):
    files(a='1\n2\n3\n', b='x\n')
    assert sh("lamf a -s ' = ' b") == '1 = x\n2 = \n3 = \n'
    assert pipe(sh, 'q\n', "lamf -s '> '") == '> q\n'
    assert pipe(sh, 'q\n', 'lamf - b') == 'qx\n'
    sh('lamf nothere')
    assert 'nothere' in sh.errors


def test_pagf(sh, files, tmp_path):
    files(mary=''.join(f'line {i}\n' for i in range(15)))
    out = sh('pagf -l 20 mary').split('\n')
    assert (
        len(out) == 41
        and 'Page 1' in out[2]
        and 'mary' in out[2]
        and out[6] == 'line 0'
        and out[16] == 'line 10'
    )
    assert out[17:22] == [''] * 5 and 'Page 2' in out[22]
    sh('pagf -l 5 mary')
    assert 'at least' in sh.errors


def test_fmc(sh):
    text = ''.join(f'{i}\n' for i in range(1, 8))
    assert pipe(sh, text, 'fmc -c 2 -l 3 -w 3 -g 1') == '1   4\n2   5\n3   6\n7\n'
    assert pipe(sh, 'abcdef\n', 'fmc -w 3') == 'abc\n'


def test_fpatb(sh, files, tmp_path):
    files(
        book='Ann\n1 Elm St 01824\n\nBob\n2 Oak St\n\n\nCy\n01824\n',
        prog='x\ndef a\n1\nend\ny\ndef b\n2\nend\n',
    )
    assert sh('fpatb book -p 01824') == 'Ann\n1 Elm St 01824\n\nCy\n01824\n'
    assert sh('fpatb book -p 01824 -out zip') == '' and (tmp_path / 'zip').read_text().startswith(
        'Ann'
    )
    assert sh('fpatb -x book -p 01824') == 'Bob\n2 Oak St\n'
    assert sh('fpatb -a book -p 01824 Elm') == 'Ann\n1 Elm St 01824\n'
    assert sh('fpatb -c book -p St') == '2  book\n'
    assert sh('fpatb -l 3 book -p Bob') == 'Bob\n2 Oak St\n\n'
    assert sh("fpatb -b '%def' prog -p 2") == 'def b\n2\nend\n'
    assert sh("fpatb -b '%def' -e '%end' prog -p 1") == 'def a\n1\nend\n'
    assert sh("fpatb -b '%def' -e '%end' prog -p y") == '' and sh.status


def test_tee(sh, files, tmp_path):
    files(a='1\n2\n')
    assert sh('catf a | tee b c | srf -r') == '2\n1\n'
    assert (tmp_path / 'b').read_text() == (tmp_path / 'c').read_text() == '1\n2\n'


# ------------------------------------------------------------------ comparing
def test_cmf_the_manuals_example(sh, files):
    files(
        file1='Fourscore\nand seven\nyears ago\nour fathers\nforth\n',
        file2='Eighty-seven\nyears ago\nour fathers\n',
    )
    out = sh('cmf file1 file2 -m 1')
    assert out == (
        'A1    Fourscore\nA2    and seven\nchanged to\nB1    Eighty-seven\n\n'
        'A5    forth\ndeleted before end of file B\n\n2 discrepancies found.\n'
    )
    assert sh.status
    assert sh('cmf file1 file2 -br -m 1') == (
        'A1 to A2 changed to B1\nA5 deleted before end of file B\n2 discrepancies found.\n'
    )
    assert sh('cmf file1 file2').endswith('1 discrepancy found.\n')  # two lines don't separate them


def test_cmf_other_ways(sh, files, tmp_path):
    files(a='one\ntwo  \n', b='one\ntwo', c='one\nnew\ntwo\n')
    assert sh('cmf a b') == '0 discrepancies found.\n' and not sh.status
    assert sh('cmf a b -tb').endswith('1 discrepancy found.\n')
    assert 'B2    new\ninserted after A1' in sh('cmf a c')
    out = sh('cmf a b c -l -r report')
    assert 'C: c' in out and (tmp_path / 'report').read_text() == out
    assert sh('catf a | cmf c -').endswith('1 discrepancy found.\n')


def test_cmt(sh, files, tmp_path):
    files(s__x='1', s__d__y='2', t__x='1', t__d__y='3', t__extra='')
    assert sh('cmt s t').count('\n') == 1 and 'd/y' in sh('cmt s t') and sh.status
    (tmp_path / 't/d/y').write_text('2')
    assert sh('cmt s t') == '' and not sh.status
    assert len(sh('cmt -l s t').splitlines()) == 4 and len(sh('cmt -lf s t').splitlines()) == 2
    (tmp_path / 's/new').write_text('')
    (tmp_path / 's/z').symlink_to('nowhere')
    assert sh('cmt s t').count('not in the target') == 2
    assert sh('cmt -ae s t').count('not in the target') == 1


# ------------------------------------------------------------------ DCALC
@pytest.mark.parametrize(
    'text, want',
    [
        ('10 + (-64/2**4)', '6'),
        ('temp = 2#101\ntemp == 5', '1'),
        ('ibase = 16\nobase = 2\n11 + 28\n1a + 0f', '111001 101001'),
        ('ibase = 16\nnuma = 100\nnumb = 100\nnuma + numb', '512'),
        ('16#100', '256'),
        ('7 % 3\n1/4\n2 ** 0.5', '1 0.25 1.41421356237'),
        ('1 << 4 + 1\n-2 ** 2', '17 4'),
        ('!3 > 5\n6 & 3 | 8\n6 ^ 3', '1 10 5'),
        ('16#ffffffff & 16#ffffffff', '-1'),
        ('0 & 1 | 1\n1 ^ 1 & 0', '1 0'),
    ],
)
def test_dcalc(sh, text, want):
    assert pipe(sh, text + '\n', 'dcalc').split() == want.split()


def test_dcalc_in_hex_and_when_it_is_wrong(sh):
    assert pipe(sh, '0ff + 1\n', 'dcalc -h') == '100\n'
    for bad in (
        '1 / 0',
        '2 +',
        '(1',
        'nosuch',
        '9 ** 9 ** 9 ** 9',
        '3 $ 4',
        'ibase = 1',
        '(-8) ** 0.5',
        '(' * 5000,
    ):
        assert pipe(sh, bad + '\n1 + 1\n', 'dcalc') == '2\n', bad  # and it goes on
        assert '?(dcalc)' in sh.errors


# ------------------------------------------------------------------ FMT
PLAIN = '.pl 20\n.m1 1\n.m2 0\n.m3 0\n.m4 1\n.rm 20\n'


def body(out):
    return [s for s in out.split('\n') if s]


def test_fmt_fills_and_justifies(sh):
    text = 'the quick brown fox\njumps over the lazy dog\n'
    out = body(pipe(sh, PLAIN + text, 'fmt'))
    assert out == ['the  quick brown fox', 'jumps over the  lazy', 'dog']
    assert body(pipe(sh, PLAIN + '.nj\n' + text, 'fmt'))[1] == 'jumps over the lazy'
    assert body(pipe(sh, PLAIN + '.nf\n' + text, 'fmt')) == text.split('\n')[:2]


def test_fmt_requests(sh, files):
    files(more='from a file\n')
    t = lambda s: body(pipe(sh, PLAIN + s, 'fmt'))
    assert t('.ce\nmid\nleft\n') == [' ' * 8 + 'mid', 'left']
    assert t('.in 4\n.ti -2\nfirst\n.br\nnext\n.in -4\nend\n') == ['  first', '    next', 'end']
    assert t('.nr x 5\n.nr x +2\n@nx\n') == ['7']
    assert t('.de PP\n.sp\n$1 and $2\n.en\n.PP a b\n') == ['a and b']
    assert t('.so more\n') == ['from a file']
    assert t('.nf\n.ta 5\na\tb\nx#y @# @.\n') == ['a   b', 'x y # .']
    assert t('.# remark\n.nf\n{ab} {|c|}\n') == ['_\ba_\bb c\bc']
    assert t('  new paragraph\n') == ['  new paragraph']
    assert t('.zz\nstill here\n') == ['still here'] and '".zz"' in sh.errors
    sh('fmt <<!!\n.de X\n.X\n.en\n.X\n!!\n')
    assert 'nested too deeply' in sh.errors


def test_fmt_pages(sh, tmp_path):
    text = ".he 'L'%'Page #'\n.fo '''-#-'\n.nf\n" + ''.join(f'line {i}\n' for i in range(100))
    out = pipe(sh, text, 'fmt').split('\n')
    assert (
        len(out) == 66 * 2 + 1
        and out[2].startswith('L')
        and out[2].endswith('Page 1')
        and len(out[2]) == 65
    )
    assert time.strftime('%Y/') in out[2] and out[5] == 'line 0' and out[63].endswith('-1-')
    assert out[66 + 2].endswith('Page 2')
    only = pipe(sh, text, 'fmt -f 2 -t 2 -po 3').split('\n')
    assert len(only) == 67 and only[2].endswith('Page 2') and only[5].startswith('   line ')
    pipe(sh, text, 'fmt -out pages')
    assert (tmp_path / 'pages').read_text().count('\n') == 132
    assert 'Page 7' in pipe(sh, '.bp 7\n' + text, 'fmt') and pipe(sh, '', 'fmt') == ''
    assert pipe(sh, 'a\n.ne 80\nb\n', 'fmt').count('\n') == 132


# ------------------------------------------------------------------ rights
@pytest.fixture
def mode(files, tmp_path):
    files(f='x')
    (tmp_path / 'f').chmod(0o644)
    return lambda name='f': stat.S_IMODE(os.stat(tmp_path / name).st_mode)


def test_edacl(sh, mode, tmp_path):
    import grp
    import pwd

    user, group = (
        pwd.getpwuid(os.stat('f').st_uid).pw_name,
        grp.getgrgid(os.stat('f').st_gid).gr_name,
    )
    sh('edacl -c %.%.% -none f')
    assert mode() == 0o640
    sh(f'edacl -ar {user} x -d %.{group}.% f')
    assert mode() == 0o700
    assert f'{user}.%.%' in sh('edacl f') and mode() == 0o700
    sh('edacl -a % r f')
    assert mode() == 0o704
    sh('edacl -dr % r f')
    assert mode() == 0o700
    (tmp_path / 'd').mkdir(mode=0o700)
    sh('edacl -file -c % r f d')
    assert mode() == 0o700 and 'no entry' in sh.errors and mode('d') == 0o700
    sh('edacl -cf % -ldir d')
    assert mode('d') == 0o705


@pytest.mark.parametrize(
    'line, why',
    [
        ('edacl -c nobody_here.%.% r f', 'only for'),
        ('edacl -c % zz f', 'not rights'),
        ('edacl -a % r f', 'already'),
        ('edacl -c %', 'needs a sid and rights'),
        ('edacl -c % r', 'needs a pathname'),
        ('edacl -c % s f', 'for a file'),
        ('edacl -ar % w -c % s f', 'for a file'),
    ],
)
def test_edacl_changes_nothing_when_it_is_wrong(sh, mode, line, why):
    sh(line)
    assert why in sh.errors and mode() == 0o644


def test_edacl_asks_about_wildcards(sh, mode):
    sh.shell.query = lambda prompt: 'n'
    sh('edacl -c % -none ?')
    assert mode() == 0o644


def test_umask(sh, tmp_path):
    before = os.umask(0o022)
    try:
        assert sh('umask') == '022\n'
        sh('umask 077; crf new')
        assert stat.S_IMODE(os.stat(tmp_path / 'new').st_mode) == 0o600
        sh('umask 9')
        assert 'digits' in sh.errors and sh('umask') == '077\n'
    finally:
        os.umask(before)


def test_tz(sh, monkeypatch):
    monkeypatch.setenv('TZ', 'UTC0')
    try:
        sh('tz pst')
        assert sh('tz') == 'PST  -8:00\n' and time.localtime().tm_gmtoff == -8 * 3600
        sh('tz 4:30 gst')
        assert sh('tz') == 'GST  4:30\n'
        sh('tz -3:30 nst')
        assert sh('tz') == 'NST  -3:30\n'
        for bad in ('tz 4:15', 'tz mars', 'tz 4:30 a1'):
            sh(bad)
            assert sh.errors
        assert sh('tz') == 'NST  -3:30\n'
    finally:
        monkeypatch.undo()
        time.tzset()


# ------------------------------------------------------------------ help, and what ASK may run
def test_every_dm_command_is_explained(sh):
    from idaios.dm.screen import DisplayManager

    have = {n[4:].upper() for n in dir(DisplayManager) if n.startswith('cmd_')} - {
        'POSITION',
        'LOGOUT',
        'DESKTOP',
    } | {'='}
    have -= {'MAIL', 'HELP', 'CPSCR'}  # only the shell's commands give these, never a person
    entries = pages.dm_entries()
    assert set(entries) == have
    assert sh('help xc').startswith('XC (a DM command)') and 'paste buffer' in sh('help xc')
    assert (
        'man tr' in sh('help tr') and 'Point' not in sh('help dr') and '[point] DR' in sh('help dr')
    )
    assert sh('help lo').startswith('LO (')  # its own page comes first
    assert not re.search(r'\n\n\n', ''.join(entries.values()))


def test_what_ask_may_run_by_itself(tmp_path):
    from idaios.ask import gate

    (tmp_path / '.ssh').mkdir()
    (tmp_path / '.ssh/id').write_text('secret')
    check = lambda s: gate.check(s, str(tmp_path))
    for line in (
        'catf a | srf | dldupl -o',
        'cmf a b',
        'cmt a b',
        'fpatb a -p x',
        'tz',
        'umask',
        "exfld 1-2 '$1' a",
    ):
        assert not check(line).ask, line
    for line in (
        'cmf a b -r c',
        'fpatb a -p x -out y',
        'tee a',
        'fmt a',
        'edacl -c % r a',
        'tz pst',
        'umask 0',
        'srf .ssh/id',
        'lamf .ssh/id',
        'cmf a .ssh/id',
        'dcalc .ssh/id',
        'revl .ssh/?*',
    ):
        assert check(line).ask, line
    assert not check('edacl -c % r a').may_repeat


def test_a_pad_gives_lines_to_commands_that_have_no_prompt(tmp_path, monkeypatch):
    import pygame
    from driver import make

    d = make(tmp_path, monkeypatch)
    try:
        assert d.prompt()
        d.type('dcalc\n6 * 7\n')
        assert d.wait(lambda: '42' in d.dm.transcript.lines)
        d.ctrl('z')
        assert d.wait(lambda: d.dm.transcript.partial_text == '$ ')
        d.type('tlc a-z A-Z | revl\nabc\n')  # read by a thread of the shell
        assert d.wait(lambda: not d.dm.cur.waiting)
        d.ctrl('z')
        assert d.wait(lambda: 'CBA' in d.dm.transcript.lines)
        assert d.wait(lambda: d.dm.transcript.partial_text == '$ ')
        d.type('/bin/sleep 0.5\nargs later\n')  # typed ahead: it waits its turn
        assert d.dm.cur.waiting
        assert d.wait(lambda: 'later' in d.dm.transcript.lines)
    finally:
        d.dm.end_session()
        pygame.quit()


def test_a_link_to_a_web_page_is_not_a_file(sh, tmp_path):
    (tmp_path / 'a').write_text('a\n')
    sh('crl page https://x.y/z?a=1; crl loop loop')
    assert os.readlink(tmp_path / 'page') == 'https://x.y/z?a=1'
    said = '"page" - is a link to a web page.  CV shows it'
    for line in ('catf page', 'fpat page -p a', 'srf page', 'wd page'):
        sh(line)
        assert said in sh.errors, line
    sh('cpf page b')
    assert '(use CPL to copy the link)' in sh.errors
    sh('cpl page b; mvf b c; catf loop')
    assert os.readlink(tmp_path / 'c') == 'https://x.y/z?a=1'
    assert 'web page' not in sh.errors
    sh('dll page c')
    assert not os.path.lexists(tmp_path / 'page')
