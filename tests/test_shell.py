import os
import re
import signal
import subprocess

from idaios.aegis.shell import ERROR, FALSE


def test_args_and_variables(sh):
    assert sh('eon; x := hello; args ^x') == 'hello\n'
    assert sh('n := 5; args ((n * 2 + 1))') == '11\n'
    assert sh('setvar who "Grant"; args "hi ^who"') == 'hi Grant\n'
    assert sh('args (("a" + "b")) ((3 > 2)) ((7 mod 3))') == 'ab\nTRUE\n1\n'


def test_variables_outside_expressions_need_eon(sh):
    sh('x := hello; n := 2; list := "a b"')
    assert sh('args ^x "say ^x" ^"args hi" ((^n + 1))') == '^x\nsay ^x\n^"args hi"\n3\n'
    assert sh('eon; args ^x "say ^x" ^\'args hi\'') == 'hello\nsay hello\nhi\n'
    assert sh('eoff; args ^x') == '^x\n'
    assert sh('set -eon; args ^x; set -eoff; args ^x') == 'hello\n^x\n'
    # Expressions: the right side of :=, and what FOR steps through.
    assert sh('y := ^x; z:=^"args hi"; args ((y + z))') == 'hellohi\n'
    assert (
        sh('for f in ^list; args ((f)); endfor; for i := ^n to 3; args ((i)); endfor')
        == 'a\nb\n2\n3\n'
    )
    assert not sh.errors


def test_eon_lasts_as_long_as_its_script(sh, files):
    files(
        on='eon\nx := 1\nargs ^x ^1\ninner\n',
        inner='y := 2\nargs ^y ^*\neoff\nargs ^y\n',
        plain="x := 1\nargs ^x ^1 '^1'\n",
    )
    assert sh('x := 9; on p; args ^x') == '1\np\n2\n\n^y\n^x\n'
    assert sh('plain p') == '^x\np\n^1\n'  # parameters always go in
    assert sh('sh -e plain p') == '1\np\n^1\n'
    assert sh('eon; plain p') == '1\np\n^1\n'
    assert sh("sh -c 'x := 5; args ^x'; sh -e -c 'x := 5; args ^x'") == '^x\n5\n'


def test_rdym_tells_the_time_of_each_command(sh, files):
    t = r'cpu time: \d+\.\d{3}\. real time: \d+\.\d{3}\.\n'
    assert re.fullmatch(f'{t}a\n{t}b\n{t}', sh('rdym -on; args a; args b'))
    assert re.fullmatch('', sh('rdym -off'))
    # A loop is one command, and an active function's output holds no messages.
    assert re.fullmatch(
        f'{t}hi\nhi\n{t}', sh('eon; rdym -on; for i := 1 to 2; args ^"args hi"; endfor')
    )
    # Turned on in a script it stays on, with one message more for the script.
    files(on='rdym -on\nargs in\n', off='rdym -off\nargs in\n')
    sh('rdym -off')
    assert re.fullmatch(f'{t}in\n{t}{t}out\n{t}', sh('on; args out'))
    assert re.fullmatch(f'in\n{t}out\n{t}', sh('off; args out'))
    real = re.search(r'slept\n.*real time: (\S+)\.\n', sh("/bin/sh -c 'sleep 0.3; echo slept'"))
    assert 0.3 <= float(real[1]) < 3
    sh('rdym hello')
    assert 'SET -PROMPT1' in sh.errors


def test_unset_variable_is_an_error(sh):
    sh('eon; args ^nope')
    assert 'nope' in sh.errors and sh.status == ERROR


def test_typed_variables(sh):
    sh('setvar n 1 -type integer; n := abc')
    assert 'not an integer' in sh.errors


def test_if_while_for(sh):
    assert sh('if eqs a a then args yes else args no endif') == 'yes\n'
    assert sh('if ((1 > 2)) then\nargs yes\nelse\nargs no\nendif') == 'no\n'
    sh('eon')
    assert sh('i := 0; while ((i < 3)) do; i := ((i + 1)); args ^i; enddo') == '1\n2\n3\n'
    assert sh('for i := 10 to 1 by -4; args ^i; endfor') == '10\n6\n2\n'
    assert sh('for w in "a b c" by word; args ^w; endfor') == 'a\nb\nc\n'


def test_exit_and_next(sh):
    out = sh(
        'eon\nfor i := 1 to 5\nif ((i = 2)) then; next; endif\nif ((i = 4)) then; exit; endif\nargs ^i\nendfor'
    )
    assert out == '1\n3\n'


def test_not_and_exists(sh, files):
    files(a='x')
    assert sh('if existf a then args y endif') == 'y\n'
    assert sh('if not existf b then args none endif') == 'none\n'
    assert sh('if existf ?* then args some endif') == 'some\n'


def test_active_function(sh):
    assert sh('eon; args "now ^"args inner""') == 'now inner\n'


def test_wd_and_names(sh, tmp_path):
    (tmp_path / 'sub').mkdir()
    assert sh('wd') == f'{tmp_path}\n'
    sh('wd sub')
    assert sh('wd') == f'{tmp_path}/sub\n'
    sh('wd \\')
    assert sh('wd') == f'{tmp_path}\n'
    sh(f'wd //node_7ffa{tmp_path}/sub')
    assert sh('wd') == f'{tmp_path}/sub\n'  # a file here goes from /, however it was named
    sh('wd ~')
    assert sh('wd') == f'{tmp_path}\n'


def test_unknown_node(sh):
    sh('wd //node_beef/x')
    assert 'node not found' in sh.errors


def test_redirect_and_pipe(sh, tmp_path):
    sh('args one two >out')
    assert (tmp_path / 'out').read_text() == 'one\ntwo\n'
    sh('args three >>out')
    assert sh('catf out | fpat t') == 'two\nthree\n'
    assert sh('catf <out | fpat -c o') == '2\n'


def test_linux_programs_run(sh, tmp_path):
    assert sh('echo from linux') == 'from linux\n'
    assert sh('args a b | sort -r') == 'b\na\n'
    (tmp_path / 'f1.c').write_text('')
    (tmp_path / 'f2.c').write_text('')
    assert sh('echo ?*.c') == 'f1.c f2.c\n'


def test_unknown_command(sh):
    sh('no_such_command_xyz')
    assert '"no_such_command_xyz" - name not found' in sh.errors


def test_command_names_ignore_case(sh):
    assert sh('ARGS x; Args y') == 'x\ny\n'


def test_scripts_on_search_rules(sh, tmp_path):
    (tmp_path / 'com').mkdir()
    (tmp_path / 'com' / 'greet').write_text('args "hello ^1"\nreturn -false\n')
    assert sh('csr -a ~/com; greet you') == 'hello you\n'
    assert sh.status == FALSE


def test_source_keeps_variables(sh, tmp_path):
    (tmp_path / 'setup').write_text('color := green\n')
    assert sh('source setup; eon; args ^color') == 'green\n'


def test_ld(sh, files):
    files(alpha='1', beta='22', dir__x='')
    out = sh('ld')
    assert out.splitlines()[0].startswith('Directory "/tmp/')
    assert 'alpha' in out and 'beta' in out and 'dir' in out
    assert out.rstrip().endswith('3 entries.')
    assert sh('ld -c') == 'alpha\nbeta\ndir\n'
    assert sh('ld ?*a -c') == 'alpha\nbeta\n'
    long = sh('ld -len -nhd')
    assert any(line.split()[0] == '2' and line.endswith('beta') for line in long.splitlines())


def test_ld_network_root(sh):
    out = sh('ld //')
    assert 'node_7ffa' in out and '(this node)' in out


def test_copy_move_rename_delete(sh, tmp_path, files):
    files(a='A', b='B', c='C')
    sh('cpf a a2')
    assert (tmp_path / 'a2').read_text() == 'A'
    sh('cpf a a2')
    assert 'already exists' in sh.errors
    sh('cpf b a2 -r')
    assert (tmp_path / 'a2').read_text() == 'B'
    sh('cpf (a b c) =.bak')
    assert sorted(p.name for p in tmp_path.glob('*.bak')) == ['a.bak', 'b.bak', 'c.bak']
    sh('crd d; mvf a d')
    assert (tmp_path / 'd' / 'a').exists() and not (tmp_path / 'a').exists()
    sh('chn c see')
    assert (tmp_path / 'see').exists()
    sh('chn ?*.bak =.old')
    assert sorted(p.name for p in tmp_path.glob('*.old')) == ['a.bak.old', 'b.bak.old', 'c.bak.old']
    sh('dlf ?*.old -nq')
    assert not list(tmp_path.glob('*.old'))
    sh('dlf d')
    assert 'is a directory' in sh.errors
    sh('dlt d')
    assert not (tmp_path / 'd').exists()


def test_derived_tags(sh, tmp_path, files):
    files(FILE_A='x')
    sh('cpf {FIL}E_{A} @1.@2')
    assert (tmp_path / 'FIL.A').exists()


def test_delete_asks_about_wildcards(tmp_path, monkeypatch):
    import io

    from conftest import Run

    monkeypatch.chdir(tmp_path)
    for n in ('x1', 'x2', 'x3'):
        (tmp_path / n).write_text('')
    run = Run(tmp_path, stdin='y\nn\nq\n')
    run.shell.tty_in = io.StringIO('y\nn\nq\n')
    run('dlf x?')
    assert sorted(p.name for p in tmp_path.iterdir()) == ['x2', 'x3']


def test_crf_crl_dll(sh, tmp_path):
    sh('crf new; crl ln new')
    assert os.readlink(tmp_path / 'ln') == 'new'
    sh('dll new')
    assert 'not a link' in sh.errors
    sh('dll ln')
    assert not os.path.lexists(tmp_path / 'ln')


def test_cpt(sh, tmp_path, files):
    files(t__a='1', t__s__b='2')
    sh('cpt t u')
    assert (tmp_path / 'u' / 's' / 'b').read_text() == '2'


def test_fpat(sh, files):
    files(text='now\nis\nthe\ntime\nfor\nall\ngood\n')
    assert sh('fpat text -p o') == 'now\nfor\ngood\n'
    assert sh('fpat -x -m 5 -l text -p o') == '(  2) is\n(  3) the\n(  4) time\n'
    assert sh('fpat text -p o -l') == '(  1) now\n(  5) for\n(  7) good\n'
    assert sh('fpat -a text -p o d') == 'good\n'
    assert sh("fpat -c text -p '%t'") == '2  text\n'
    sh('fpat text -p zzz')
    assert sh.status == FALSE


def test_chpat_to_stdout_and_in_place(sh, tmp_path, files):
    files(f='This  is   it\nThat  too\n')
    assert sh("chpat f -p '%This' '  *' ' '") == 'This is it\nThat  too\n'
    assert (tmp_path / 'f').read_text() == 'This  is   it\nThat  too\n'
    sh("chpat f -out = -p '{Th}{?*}' '@2@1'")
    assert (tmp_path / 'f').read_text() == 'is  is   itTh\nat  tooTh\n'
    assert sh('args foo | chpat foo bar') == 'bar\n'
    assert sh('args erase-me | chpat @-me') == 'erase\n'


def test_chpat_derived_output(sh, tmp_path, files):
    files(**{'a.pas': 'if x = y\n'})
    sh('chpat ?*.pas -out =.new -p "if x = y" "if (x = y)"')
    assert (tmp_path / 'a.pas.new').read_text() == 'if (x = y)\n'


def test_help(sh):
    out = sh('help ld')
    assert out.startswith('LD (LIST_DIRECTORY)')
    assert sh('HELP LD') == out
    assert sh('help list_directory') == out
    assert sh('ld -help') == out
    assert 'CHPAT' in sh('help commands')
    sh('help no_such_topic')
    assert 'no help' in sh.errors


def test_user_help_pages(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    (tmp_path / 'user_data' / 'help').mkdir(parents=True)
    (tmp_path / 'user_data' / 'help' / 'Mine.hlp').write_text('my page\n')
    assert sh('help MINE') == 'my page\n'


def test_every_command_has_a_help_page(sh):
    from idaios.aegis.commands.help import find_page
    from idaios.aegis.shell import COMMANDS

    missing = sorted(
        {
            i.name
            for i in COMMANDS.values()
            if i.summary and find_page(i.name) is None and i.name not in ('BON', 'BOFF')
        }
    )
    assert missing == []


def test_extensions_to_aegis_are_marked():
    """Pages say what is not Aegis, and EXTENSIONS.HLP lists the same pages."""
    import re

    from idaios import SYS_DIR
    from idaios.aegis.commands.help import commands_text

    pages = {p.stem: p.read_text() for p in (SYS_DIR / 'HELP').glob('*.HLP')}
    section = '\nExtensions to Aegis\n'
    marked = {n for n, t in pages.items() if section in t}
    whole = {n for n, t in pages.items() if t.partition('\n')[0].endswith('Aegis extension')}
    assert {n for n, t in pages.items() if '[ext]' in t} <= marked
    assert {n for n, t in pages.items() if section + '  All of it.' in t} == whole

    listing = pages['EXTENSIONS'].split('\nCommands that are all ours\n')[1]
    ours = listing.split('\n\n')[0]
    row = r'^  ([A-Z_]+)  +\S'
    assert set(re.findall(row, ours, re.M)) == whole
    assert set(re.findall(row, listing.split(section)[0], re.M)) == marked

    commands = commands_text()
    assert re.search(r'^  NETMAP .*\[ext\]', commands, re.M)
    assert not re.search(r'^  LD .*\[ext\]', commands, re.M)


def test_usage_and_unknown_option(sh):
    assert sh('ld -usage').startswith('Usage: LD')
    sh('ld -bogus')
    assert 'unknown option' in sh.errors


def test_dm_command_outside_dm(sh):
    sh('xdmc lo')
    assert 'not running under' in sh.errors


def test_dm_command_under_dm(sh):
    sh.shell.under_dm, sh.shell.dm_token = True, 'idaios-k3y'
    note = '\x1b]idaios;idaios-k3y;{};{}\x07'
    assert sh('xdmc lo') == note.format('from', sh.shell.cwd) + note.format('dm', 'lo')


def test_casemode(sh, files):
    files(Readme='x')
    assert sh('ld readme -c') == ''
    sh('casemode -ignore')
    assert sh('ld r?* -c') == 'Readme\n'


def test_set_flags(sh):
    sh('xon; args a; xoff')
    assert '+ args a' in sh.errors


def test_help_falls_back_to_man(sh, tmp_path, monkeypatch):
    fake = tmp_path / 'bin'
    fake.mkdir()
    man = fake / 'man'
    # A pretend man that prints bold (x\bx) and underline (_\bx) like the real one.
    man.write_text(
        '#!/bin/sh\nif [ "$1" = docker ]; then printf "D\\bDO\\bOC\\bCK\\bKE\\bER\\bR(1)\\n  _\\bru_\\bn  width=$MANWIDTH pager=$MANPAGER\\n"; exit 0; fi\nexit 16\n'
    )
    man.chmod(0o755)
    monkeypatch.setenv('PATH', f'{fake}:{os.environ["PATH"]}')
    monkeypatch.setenv('COLUMNS', '100')
    assert sh('help docker') == 'DOCKER(1)\n  run  width=100 pager=cat\n'
    assert sh('help ld').startswith('LD (LIST_DIRECTORY)')  # our own page wins
    sh('help nothing_here')
    assert 'no Linux manual page' in sh.errors


def test_in_line_data(sh, tmp_path):
    sh('catf >ps_data <<!\nfirst line\n  second ^not_expanded\n!\nargs after')
    assert (tmp_path / 'ps_data').read_text() == 'first line\n  second ^not_expanded\n'
    assert sh.out.getvalue() == 'after\n'
    assert sh('chpat a b << /\nabc\naaa\n/') == 'bbc\nbbb\n'
    assert sh('sort <<END\nb\na\nEND') == 'a\nb\n'  # Linux programs too
    assert sh('eon; for i := 1 to 2; fpat ^i <<!\n1 one\n2 two\n!\nendfor') == '1 one\n2 two\n'


def test_in_line_data_answers_queries(sh, tmp_path):
    for n in ('q1', 'q2'):
        (tmp_path / n).write_text('')
    sh('dlf q? <<?!\ny\nn\n!')
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith('q')) == ['q2']


def test_ld_long_columns_fit_big_files(sh, files):
    d = files(**{'a.txt': 'x'})
    with open(d / 'big', 'wb') as f:
        f.truncate(1073741824)  # sparse 1 GiB file, like /swapfile
    out = sh('ld -a')
    rows = [
        ln for ln in out.splitlines() if ln.endswith((' big', ' a.txt')) or ln.startswith('type')
    ]
    name_at = {ln.rindex(' ') for ln in rows}
    assert len(name_at) == 1, out  # every name starts in the same column


def test_version_names_this_release(sh):
    from idaios import __version__

    number, _, title = sh('version').rstrip().removeprefix('IdaiOS ').partition('  ')
    assert number == __version__ and title  # every release has a line in VERSIONS


def test_a_folder_called_idaios_is_not_taken_for_the_package(tmp_path):
    import subprocess

    from idaios.aegis.shell import AEGIS

    (tmp_path / 'idaios').mkdir()  # a checkout in the home directory
    r = subprocess.run([*AEGIS, '-c', 'args ok'], cwd=tmp_path, capture_output=True, text=True)
    assert r.stdout == 'ok\n'


def test_sigp_stop_ends_a_process_even_a_paused_one(sh):
    def state(p):
        return open(f'/proc/{p.pid}/stat').read().rpartition(')')[2].split()[0]

    for stop in ('-s', '-stop'):
        p = subprocess.Popen(['sleep', '60'])
        try:
            sh(f'sigp {p.pid} -pause')
            os.waitid(os.P_PID, p.pid, os.WSTOPPED)
            assert state(p) == 'T'
            sh(f'sigp {p.pid} {stop}')
            assert p.wait(5) == -signal.SIGTERM and not sh.errors
        finally:
            p.kill()


def test_a_name_group_goes_on_over_the_end_of_a_line(sh):
    assert sh('args (a @\nb c)') == 'a\nb\nc\n'


def test_an_unfinished_name_group_does_not_end_the_shell(sh):
    sh('args (@\n')
    assert sh('args still here') == 'still\nhere\n'
