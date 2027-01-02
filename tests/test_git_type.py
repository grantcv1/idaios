"""The type "git", which comes with IdaiOS: the page of a repository, and its marks."""

import html
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote

import driver
import pygame
import pytest
from driver import F
from test_formatted import find, reading
from test_marks import words
from test_tree import click

from idaios import SYS_DIR
from idaios.aegis import dirtypes
from idaios.dm.markup import paper_of
from idaios.dm.typed import TypeWindow

TYPE = SYS_DIR / 'TYPES' / 'git'


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in [n for n in os.environ if n.startswith('GIT_')]:
        monkeypatch.delenv(name)
    monkeypatch.setenv('HOME', str(tmp_path))
    (tmp_path / '.gitconfig').write_text('[user]\n\tname = Ann\n\temail = ann@example.com\n')
    repo = tmp_path / 'counter'
    for name in ('a', 'gone', 'rtl/c d.v', 'same'):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text('1\n')
    git(repo, 'init', '-q', '-b', 'main')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'First *one* <b>')
    (repo / 'a').write_text('two\n')
    (repo / 'gone').unlink()
    (repo / 'rtl/c d.v').write_text('two\n')
    (repo / 'new').write_text('')
    return repo


def git(repo, *args):
    done = subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True, check=True)
    return done.stdout


def run(script, repo, where, *words, **env):
    return subprocess.run(
        [sys.executable, '-B', TYPE / script, repo, *words],
        cwd=where,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )


def marks(repo, where):
    lines = run('marks', repo, where).stdout.splitlines()
    return {name: word for word, _, name in (line.partition(' ') for line in lines)}


def test_the_marks_are_what_git_says(repo, tmp_path):
    want = {'a': 'changed', 'new': 'new', 'rtl': 'changed', 'rtl/c d.v': 'changed', '.': 'changed'}
    assert marks(repo, tmp_path) == want
    git(repo, 'add', '.')
    assert marks(repo, tmp_path) == want
    git(repo, 'commit', '-qm', 'Second')
    assert marks(repo, tmp_path) == {}


def test_files_in_conflict(repo, tmp_path):
    git(repo, 'commit', '-qam', 'ours')
    git(repo, 'checkout', '-q', '-b', 'other', 'HEAD~')
    (repo / 'a').write_text('three\n')
    git(repo, 'commit', '-qam', 'theirs')
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, 'rebase', 'main')
    assert marks(repo, tmp_path)['a'] == 'conflict'


def test_a_repository_runs_nothing_of_its_own(repo, tmp_path):
    """Its settings name programs, and each would leave a file behind."""
    (repo / '.gitattributes').write_text('a filter=evil diff=evil\nsame filter=worse\n')
    ran = tmp_path / 'ran'
    ran.mkdir()
    (repo / '.git/more').write_text(f'[filter "worse"]\n\tclean = touch {ran}/included; cat\n')
    for name in (
        'core.fsmonitor',
        'diff.evil.command',
        'diff.evil.textconv',
        'diff.external',
        'filter.evil.clean',
        'filter.evil.process',
        'gpg.program',
    ):
        git(repo, 'config', name, f'touch {ran}/{name}; cat')
    git(repo, 'config', 'filter.evil.required', 'true')
    git(repo, 'config', 'log.showSignature', 'true')
    git(repo, 'config', 'include.path', 'more')
    os.utime(repo / 'same', (1, 1))
    for file in ran.iterdir():  # from the settings above being made
        file.unlink()
    index = (repo / '.git/index').read_bytes()
    assert marks(repo, tmp_path)['a'] == 'changed'
    assert run('show', repo, tmp_path).returncode == 0
    for page in ('file a', 'file same', 'commit ' + git(repo, 'rev-parse', 'HEAD').strip()):
        assert run('show', repo, tmp_path, page).returncode == 0
    assert os.listdir(ran) == [] and (repo / '.git/index').read_bytes() == index


def commits(repo, where):
    """The lines of the graph, without their marks."""
    assert run('show', repo, where).returncode == 0
    page = (where / 'index.html').read_text()
    return unmarked(page.partition('Commits')[2].partition('</pre>')[0])


def unmarked(page):
    return html.unescape(re.sub('<[^>]+>', '', page.partition('<pre>')[2])).splitlines()


def test_the_graph_has_all_branches_and_where_you_are(repo, tmp_path):
    git(repo, 'commit', '-qam', 'On main')
    git(repo, 'tag', 'v1')
    git(repo, 'checkout', '-q', '-b', 'carry', 'HEAD~')
    (repo / 'c').write_text('')
    git(repo, 'add', 'c')
    git(repo, 'commit', '-qm', 'On carry')
    drawn = commits(repo, tmp_path)
    assert [line[0] for line in drawn] == ['●', '│', '│', '●']
    assert '[carry] On carry' in drawn[0] and '[v1]' in drawn[1] and '[main]' in drawn[1]
    assert 'On main' in drawn[1] and drawn[2].strip() == '│╱'
    assert '<b>[carry]</b>' in (tmp_path / 'index.html').read_text()
    at = {line.index('Ann') for line in drawn if 'Ann' in line}
    assert len(at) == 1  # the names are below each other
    git(repo, 'merge', '-q', 'main', '-m', 'Together')
    assert '[carry] Together' in commits(repo, tmp_path)[0]
    git(repo, 'checkout', '-q', '--detach', 'HEAD~')
    assert any('[you are here]' in line for line in commits(repo, tmp_path))


def test_every_branch_is_listed_here_and_on_the_server(repo, tmp_path, monkeypatch):
    git(tmp_path, 'clone', '-q', '--bare', 'counter', 'hub.git')
    git(repo, 'remote', 'add', 'origin', str(tmp_path / 'hub.git'))
    for name in ('theirs', 'old'):
        git(repo, 'push', '-q', 'origin', f'main:{name}')
    git(repo, 'push', '-q', '-u', 'origin', 'main')
    git(repo, 'branch', '-q', 'mine')
    git(repo, 'checkout', '-q', '-b', 'old', '--track', 'origin/old')
    monkeypatch.setenv('GIT_COMMITTER_DATE', '2040-01-01T12:00:00')  # the newest
    git(repo, 'commit', '-qam', 'More')
    assert run('show', repo, tmp_path).returncode == 0
    page = (tmp_path / 'index.html').read_text()
    listed = unmarked(page.partition('Branches')[2].partition('</pre>')[0])
    said = {line.split()[0]: line[15:].partition('  ')[0] for line in listed}
    assert said == {
        'old': '1 to push, you are here',
        'main': 'as on the server',
        'mine': 'only here',
        'origin/theirs': 'only on the server',
    }
    assert listed[0].startswith('old') and listed[0].endswith('More') and '<b>old' in page


def test_the_page_says_where_you_are_only_if_the_branches_do_not(repo, tmp_path):
    assert '<p>On ' not in page_of(repo, tmp_path)
    git(repo, 'checkout', '-q', '--detach')
    assert 'On no branch, at commit ' in page_of(repo, tmp_path)
    git(repo, 'checkout', '-q', '--orphan', 'fresh')
    assert 'On branch <b>fresh</b>, with no commits yet.' in page_of(repo, tmp_path)


def test_an_old_branch_is_still_in_the_graph(repo, tmp_path):
    git(repo, 'branch', 'old')
    lines = 'commit refs/heads/main\ncommitter Ann <a@example.com> {} +0000\ndata 1\nx\n'
    start = int(git(repo, 'log', '-1', '--format=%ct'))

    def more(n):
        said = ''.join(lines.format(start + i) for i in range(1, n))
        first = lines.format(start) + 'from refs/heads/main^0\n'
        feed = ['git', '-C', repo, 'fast-import', '--quiet', '--force']
        subprocess.run(feed, input=first + said, text=True, check=True)

    more(60)
    assert len(commits(repo, tmp_path)) == 30
    git(repo, 'symbolic-ref', 'HEAD', 'refs/heads/old')
    assert '[old]' in commits(repo, tmp_path)[-1]
    more(400)
    assert '[old]' in commits(repo, tmp_path)[0]
    assert 'many newer ones' in (tmp_path / 'index.html').read_text()


def test_what_git_can_not_read_is_said(repo, tmp_path):
    (repo / 'rtl/.git').mkdir()  # not a repository, though it is in one
    done = run('show', repo / 'rtl', tmp_path)
    assert done.returncode and 'not a git repository' in done.stderr
    done = run('show', repo, tmp_path, PATH='/nowhere')
    assert done.returncode and 'needs Git' in done.stderr
    assert run('marks', repo, tmp_path, PATH='/nowhere').stdout == ''


def test_cv_shows_the_page_and_opd_the_marks(repo, tmp_path, monkeypatch):
    d = driver.make(tmp_path, monkeypatch)
    d.prompt()
    d.cmd(f'cv {repo}')
    win = reading(d)
    text = '\n'.join(d.lines)
    assert isinstance(win, TypeWindow) and d.lines[0] == 'Changed since the last commit'
    assert d.lines[-1] == 'Help'
    for line in ('deleted gone', 'changed rtl/c d.v', 'new new', '●  [main] First *one* <b>  '):
        assert line in text
    d.cmd('wc')
    d.type('opd counter\n')
    assert d.wait(lambda: words(d).get('new') == 'new' and words(d).get('rtl') == 'changed')
    assert not (TYPE / '__pycache__').exists()


def test_without_git_cv_shows_the_files(repo, tmp_path, monkeypatch):
    (tmp_path / 'bin').mkdir()
    for name in ('env', 'python3', 'sh'):
        (tmp_path / 'bin' / name).symlink_to(shutil.which(name))
    d = driver.make(tmp_path, monkeypatch)
    d.prompt()
    monkeypatch.setenv('PATH', str(tmp_path / 'bin'))
    d.cmd(f'cv {repo}')
    assert d.wait(lambda: 'needs Git' in d.dm.dm_output), d.dm.dm_output
    assert d.wait(lambda: getattr(d.dm.cur, 'tree', None))


def test_it_is_known_by_its_git_and_can_be_turned_off(sh, repo, tmp_path):
    def kinds():
        types = dirtypes.types_in(str(tmp_path))
        return [k.name for k in dirtypes.fitting(str(repo), os.listdir(repo), types)[0]]

    assert kinds() == ['git']
    sh('dlty git')
    assert kinds() == []
    sh('inty git')
    assert kinds() == ['git']


# ------------------------------------------------------------------ what changed
def page_of(repo, where, *words):
    done = run('show', repo, where, *words)
    assert done.returncode == 0, done.stderr
    return (where / 'index.html').read_text()


def rows(page):
    """The listings, without what fills up the colors."""
    found = re.findall('<pre>(.*?)</pre>', page, re.S)
    text = html.unescape(re.sub('<[^>]+>', '', ''.join(found)))
    return [line.rstrip() for line in text.splitlines() if line.strip()]


def test_the_differences_in_a_file(repo, tmp_path):
    long = [f'line {i}' for i in range(1, 41)]
    (repo / 'rtl/c d.v').write_text('\n'.join(long) + '\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Long')
    long[19:20] = ['-- a/x', '<b>\tx\r']  # as if it were a heading of Git's
    (repo / 'rtl/c d.v').write_bytes('\n'.join(long).encode())  # and no newline at the end
    git(repo, 'config', 'diff.noprefix', 'true')
    git(repo, 'config', 'color.ui', 'always')
    page = page_of(repo, tmp_path, 'file rtl/c d.v')
    shown = rows(page)
    assert shown[0] == '... line 9' and shown[1] == '10 10    line 10'  # ten lines around it
    at = shown.index('20     - line 20')
    assert shown[at + 1 : at + 4] == ['   20  + -- a/x', '   21  + <b>     x^M', '21 22    line 21']
    assert shown[-3:] == [
        '40     - line 40',
        '   41  + line 40',
        '(no newline at the end)',
    ]
    assert f'href="{repo}/rtl/c%20d.v"' in page
    git(repo, 'add', '.')
    assert rows(page_of(repo, tmp_path, 'file rtl/c d.v')) == shown
    git(repo, 'commit', '-qm', 'Done')
    assert 'They are the same' in page_of(repo, tmp_path, 'file rtl/c d.v')


def test_what_a_commit_changed(repo, tmp_path):
    (repo / 'same').write_text('unlike the others\n')  # or Git chooses which was renamed
    git(repo, 'commit', '-q', '--amend', '--no-edit', 'same')
    first = git(repo, 'rev-parse', '--short', 'HEAD').strip()
    page = page_of(repo, tmp_path, f'commit {first}')
    assert 'First *one* &lt;b&gt;' in page and 'It is the first' in page and '+ 1' in page
    (repo / 'pic').write_bytes(b'\0\1')
    (repo / 'paper').write_bytes(b'%PDF\n' + b'\1\2\3\n' * 9)
    (repo / 'same').rename(repo / 'other')
    (repo / 'other').chmod(0o755)
    git(repo, 'rm', '-q', '--cached', 'same')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Second\n\nAnd <why>')
    git(repo, 'branch', 'try')
    page = page_of(repo, tmp_path, 'commit ' + git(repo, 'rev-parse', '--short', 'HEAD').strip())
    assert 'And &lt;why&gt;' in page and f'href="?commit%20{first}"' in page
    assert 'here: main, try.' in page
    files = page.partition('<h2>Files')[2]
    listed = [re.sub('<[^>]+>', '', li) for li in re.findall('<li>(.*)</li>', files)]
    assert sorted(listed) == [
        'changed a',
        'changed rtl/c d.v',
        'deleted gone',
        'new new',
        'new paper',
        'new pic',
        'renamed other, was same',
    ]
    for link in re.findall('href="#([^"]+)"', page):
        assert f'id="{link}"' in page
    assert page.count('#file-') == len(listed) and page.count('Not text') == 2


def test_a_merge_is_what_it_brought(repo, tmp_path):
    git(repo, 'commit', '-qam', 'On main')
    git(repo, 'checkout', '-q', '-b', 'side', 'HEAD~')
    (repo / 'c').write_text('side\n')
    git(repo, 'add', 'c')
    git(repo, 'commit', '-qm', 'On side')
    git(repo, 'checkout', '-q', 'main')
    git(repo, 'merge', '-q', 'side', '-m', 'Together')
    page = page_of(repo, tmp_path, 'commit ' + git(repo, 'rev-parse', 'HEAD').strip())
    assert 'It brings' in page and re.findall('<li>new <[^>]+>(.*?)<', page) == ['c']


def test_a_large_commit_is_cut_and_still_names_its_files(repo, tmp_path):
    for name in ('b1', 'b2'):
        (repo / name).write_text('x' * 400 + '\n' + 'y\n' * 3000)
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Large')
    page = page_of(repo, tmp_path, 'commit ' + git(repo, 'rev-parse', 'HEAD').strip())
    assert page.count('There is more of this file') == 2 and 'id="file-5"' in page
    assert max(map(len, rows(page))) < 320 and len(rows(page)) < 1100


@pytest.mark.parametrize('words', ['file nope', 'commit --all', 'commit ffffffff', 'else', 'file '])
def test_words_that_lead_nowhere(repo, tmp_path, words):
    done = run('show', repo, tmp_path, words)
    assert (done.returncode and done.stderr) or 'They are the same' in (
        tmp_path / 'index.html'
    ).read_text()


def test_a_click_opens_the_differences_and_a_commit(start, repo):
    d = start()
    d.cmd(f'cv {repo}')
    main = reading(d)
    find(d, 'rtl/c d.v')
    d.key(pygame.K_RETURN)
    page = reading(d)
    assert page is not main and page.title().endswith('(git: file rtl/c d.v)')
    assert any(paper_of(s.style) for row in page.shown for s in row.spans)  # in color
    find(d, '+ two')
    (repo / 'rtl/c d.v').write_text('three\n')
    d.dm.go_view(main.active)
    d.key(pygame.K_RETURN)
    assert d.wait(lambda: any('+ three' in line for line in page.pad.lines)) and d.dm.cur is page
    find(d, 'the file as it is now')
    d.key(pygame.K_RETURN)
    assert d.lines == ['three']
    d.dm.go_view(main.active)
    find(d, git(repo, 'rev-parse', '--short', 'HEAD').strip())
    d.key(pygame.K_RETURN)
    assert reading(d).pad.lines[0].startswith('First *one*')


# ------------------------------------------------------------------ what to do next
def offered(repo, where, words='', new=False):
    """The commands that the page would write, each with what it says of it.  ``new``: also
    those below the branches, which are always there."""
    page = page_of(repo, where, *([words] if words else []))
    found = re.findall(r'<a href="sh:([^"]*)">[^<]*</a><br>([^<]*)', page)
    found = {unquote(command): said for command, said in found}
    return {
        c: said
        for c, said in found.items()
        if new or not c.startswith(('git switch -c', 'git branch'))
    }


@pytest.fixture
def hub(repo, tmp_path):
    """The repository with all committed, on a branch "mine" that is on a server too, and a
    second clone for somebody else."""
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Second')
    git(repo, 'checkout', '-q', '-b', 'mine')
    git(tmp_path, 'clone', '-q', '--bare', 'counter', 'hub.git')
    git(tmp_path / 'hub.git', 'symbolic-ref', 'HEAD', 'refs/heads/main')  # or it is "mine"
    git(repo, 'remote', 'add', 'origin', str(tmp_path / 'hub.git'))
    for name in ('main', 'mine'):
        git(repo, 'push', '-q', '-u', 'origin', name)
    git(tmp_path, 'clone', '-q', '-b', 'mine', 'hub.git', 'other')
    return tmp_path / 'other'


def commit(repo, name, text='x\n', *more):
    (repo / name).write_text(text)
    git(repo, 'add', name)
    git(repo, 'commit', '-qm', f'With {name}', *more)


def server_steps(repo, where):
    steps = offered(repo, where)
    assert steps.pop('git fetch').startswith('asks the server')
    return steps


def test_the_commands_to_commit_go_by_what_has_changed(repo, tmp_path):
    assert list(offered(repo, tmp_path)) == ['git add -A; git commit -m ""']  # one is new
    (repo / 'new').unlink()
    assert list(offered(repo, tmp_path)) == ['git commit -a -m ""']
    git(repo, 'add', 'a')
    some = offered(repo, tmp_path)
    assert list(some) == ['git commit -m ""', 'git commit -a -m ""']
    assert some['git commit -m ""'] == 'commits what is staged, 1 file'
    git(repo, 'add', '-A')
    assert list(offered(repo, tmp_path)) == ['git commit -m ""']
    assert list(offered(repo, tmp_path, 'file a')) == ['git commit -m "" -- a']
    assert list(offered(repo, tmp_path, 'file rtl/c d.v')) == ['git commit -m "" -- \'rtl/c d.v\'']
    git(repo, 'commit', '-qm', 'Second')
    assert offered(repo, tmp_path) == {}


@pytest.mark.parametrize('name', ["it's", '*', '-x', ':a', '+a', 'a^b', 'a@b', 'a\tb'])
def test_a_name_that_could_mean_something_else_gets_no_command(repo, tmp_path, name):
    (repo / name).write_text('1\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Odd')
    (repo / name).write_text('2\n')
    assert offered(repo, tmp_path, f'file {name}') == {}


def test_git_wants_your_name_before_a_commit(repo, tmp_path, monkeypatch):
    config = tmp_path / '.gitconfig'
    config.write_text('')
    name, email = (f'git config --global user.{key} ""' for key in ('name', 'email'))
    assert list(offered(repo, tmp_path)) == [name, email]
    assert list(offered(repo, tmp_path, 'file a')) == [name, email]
    config.write_text('[user]\n\tname = Ann\n')
    assert next(iter(offered(repo, tmp_path))) == email
    monkeypatch.setenv('EMAIL', 'ann@example.com')
    assert next(iter(offered(repo, tmp_path))).startswith('git add')
    config.write_text('[author]\n\tname = Ann\n[committer]\n\tname = Ann\n')
    assert next(iter(offered(repo, tmp_path))).startswith('git add')
    config.rename(tmp_path / 'mine')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(tmp_path / 'mine'))
    assert next(iter(offered(repo, tmp_path))).startswith('git add')
    monkeypatch.delenv('GIT_CONFIG_GLOBAL')
    for who in ('AUTHOR', 'COMMITTER'):
        monkeypatch.setenv(f'GIT_{who}_NAME', 'Ann')
    assert next(iter(offered(repo, tmp_path))).startswith('git add')


def switches(repo, where):
    """What a click on the name of a branch writes."""
    page = page_of(repo, where)
    return {name: unquote(c) for c, name in re.findall(r'<a href="sh:([^"]*)">([^<]*)</a>  ', page)}


def test_the_name_of_a_branch_leads_to_it(repo, hub, tmp_path):
    commit(hub, 'theirs')
    git(hub, 'push', '-q', 'origin', 'mine:gray', 'mine:refs/heads/fix#1', 'mine:at@x')
    git(repo, 'fetch', '-q')
    git(repo, 'branch', '-q', '--no-track', 'fix#1')
    to = {'main': 'git switch main', 'origin/gray': 'git switch --track origin/gray'}
    assert switches(repo, tmp_path) == {**to, 'fix#1': "git switch 'fix#1'"}  # and not "mine"
    for command in to.values():
        git(repo, *command.split()[1:])
    assert git(repo, 'branch', '--show-current') == 'gray\n'
    assert switches(repo, tmp_path).keys() == {'main', 'mine', 'fix#1'}
    git(repo, 'checkout', '-q', '--detach')
    assert switches(repo, tmp_path)['gray'] == 'git switch gray'


def test_another_name_for_the_branch_you_are_on(repo, hub, tmp_path):
    rename = 'git branch -m ""'
    assert 'The server keeps mine until' in offered(repo, tmp_path, new=True)[rename]
    git(repo, 'branch', '-m', 'yours')
    assert offered(repo, tmp_path, new=True)[rename] == 'gives yours another name'
    (command,) = server_steps(repo, tmp_path)
    assert command == 'git push -u origin yours'
    git(repo, *command.split()[1:])
    assert switches(repo, tmp_path)['origin/mine'] == 'git switch --track origin/mine'
    git(repo, 'checkout', '-q', 'main')  # others go by this one
    assert rename not in offered(repo, tmp_path, new=True)
    git(repo, 'remote', 'remove', 'origin')
    assert rename in offered(repo, tmp_path, new=True)
    git(repo, 'checkout', '-q', '--detach')
    assert rename not in offered(repo, tmp_path, new=True)


def branches(page):
    lines = page.pad.lines
    return [line.strip() for line in lines[lines.index('Branches') + 3 :]]


def test_a_click_in_the_tree_adds_nothing_to_a_command_from_the_page(start, repo):
    git(repo, 'branch', 'try')
    d = start()
    d.cmd(f'cv {repo}')
    main = reading(d)
    find(d, 'try')
    d.key(pygame.K_RETURN)
    shell = d.dm.cur
    assert d.prompt() and d.wait(lambda: shell.tree)
    click(d, 'same')
    assert d.wait(lambda: shell.tree.selected) and d.prompt()
    assert shell.in_pad.lines == ['git switch try']  # Return still does it
    d.type(' ')
    click(d, 'same')
    assert shell.in_pad.lines == ['git switch try same']  # now it is you who types
    d.key(F[6])
    d.dm.go_view(main.active)
    d.key(pygame.K_RETURN)
    assert shell.in_pad.lines == ['git switch try']
    click(d, 'rtl')
    assert d.prompt()
    click(d, 'rtl')
    assert d.prompt() and shell.in_pad.lines == ['']  # it isn't for the directory you go to


def test_to_another_branch_from_the_page(start, repo):
    git(repo, 'branch', 'try')
    d = start()
    d.cmd(f'cv {repo}')
    main = reading(d)
    find(d, 'try')
    d.key(pygame.K_RETURN)
    assert d.prompt() and d.dm.cur.in_pad.lines == ['git switch try']
    d.type('\n')  # what has changed comes along
    assert d.wait(lambda: git(repo, 'branch', '--show-current') == 'try\n')
    assert d.wait(
        lambda: branches(main)[0].startswith('try ') and 'changed a' in str(main.pad.lines)
    )
    d.dm.go_view(main.active)
    find(d, 'git switch -c')
    d.key(pygame.K_RETURN)
    d.type('more\n')
    assert d.wait(lambda: branches(main)[0].startswith('more '))  # yours is the first


def test_a_new_branch_from_here_or_from_a_commit(repo, tmp_path):
    assert 'git switch -c ""' in offered(repo, tmp_path, new=True)
    number = git(repo, 'rev-parse', '--short', 'HEAD').strip()
    (command,) = offered(repo, tmp_path, f'commit {number}', new=True)
    assert command == f'git switch -c "" {number}'
    git(repo, 'checkout', '-q', '--orphan', 'empty')
    assert 'git switch -c ""' not in offered(repo, tmp_path, new=True)


def test_the_commands_for_the_server(repo, hub, tmp_path):
    assert server_steps(repo, tmp_path) == {}
    commit(repo, 'b')
    assert server_steps(repo, tmp_path) == {'git push origin mine': 'sends your 1 commit'}
    commit(hub, 'theirs')
    git(hub, 'push', '-q')
    git(repo, 'fetch', '-q')
    assert list(server_steps(repo, tmp_path)) == ['git pull --rebase']  # both have new ones
    git(repo, 'pull', '-q', '--rebase')
    git(repo, 'push', '-q', 'origin', 'mine')
    commit(hub, 'more')
    git(hub, 'pull', '-q', '--rebase')
    git(hub, 'push', '-q')
    git(repo, 'fetch', '-q')
    assert list(server_steps(repo, tmp_path)) == ['git pull --ff-only']
    git(repo, 'checkout', '-q', '-b', 'fresh', 'origin/main')  # follows another's branch
    assert list(server_steps(repo, tmp_path)) == ['git push -u origin fresh']
    git(repo, 'checkout', '-q', '--detach')
    assert server_steps(repo, tmp_path) == {}


def test_after_a_rebase_the_push_replaces_only_your_own(repo, hub, tmp_path):
    commit(repo, 'b')
    git(repo, 'push', '-q', 'origin', 'mine')
    git(repo, 'commit', '-q', '--amend', '-m', 'Better')
    (command,) = server_steps(repo, tmp_path)
    assert command == 'git push --force-with-lease --force-if-includes origin mine'
    git(hub, 'pull', '-q')
    commit(hub, 'theirs')
    git(hub, 'push', '-q')
    with pytest.raises(subprocess.CalledProcessError):  # the page is behind, and Git isn't
        git(repo, *command.split()[1:])
    git(repo, 'fetch', '-q')
    git(repo, 'remote', 'set-head', 'origin', '-a')
    assert command not in server_steps(repo, tmp_path)
    with pytest.raises(subprocess.CalledProcessError):  # also if you know of it
        git(repo, *command.split()[1:])
    git(repo, 'pull', '-q', '--rebase', '-X', 'theirs')
    git(repo, 'push', '-q', 'origin', 'mine')
    git(repo, 'commit', '-q', '--amend', '-m', 'Best')
    (command,) = server_steps(repo, tmp_path)
    git(repo, *command.split()[1:])
    assert server_steps(repo, tmp_path) == {}
    assert 'Best' in git(tmp_path / 'hub.git', 'log', '-1', '--format=%s', 'mine')


def test_no_command_replaces_what_is_on_main_or_what_the_server_has_as_its_own(repo, hub, tmp_path):
    git(repo, 'checkout', '-q', 'main')
    git(repo, 'commit', '-q', '--amend', '-m', 'Other')
    assert server_steps(repo, tmp_path) == {}
    assert 'Others may have them from main' in (tmp_path / 'index.html').read_text()
    git(repo, 'checkout', '-q', 'mine')
    git(repo, 'commit', '-q', '--amend', '-m', 'Mine')
    assert FORCE in server_steps(repo, tmp_path)
    # Git's fetch does this by itself from 2.48 on
    git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/mine')
    assert server_steps(repo, tmp_path) == {}
    assert 'Others may have them from mine' in (tmp_path / 'index.html').read_text()


def rebases(repo, where):
    return [c for c in offered(repo, where) if c.startswith('git rebase')]


def test_the_rebase_on_what_main_has_by_now(repo, hub, tmp_path):
    commit(repo, 'b')
    git(repo, 'push', '-q', 'origin', 'mine')
    assert rebases(repo, tmp_path) == []
    git(hub, 'switch', '-q', 'main')
    commit(hub, 'theirs')
    git(hub, 'push', '-q')
    git(repo, 'fetch', '-q')
    steps = offered(repo, tmp_path)
    assert list(steps) == ['git fetch', 'git rebase origin/main']
    said = 'puts your 1 commit on top of 1 commit that origin/main has and you don'
    assert steps['git rebase origin/main'].startswith(said)
    (repo / 'new').write_text('more\n')  # Git refuses until you have committed
    assert rebases(repo, tmp_path) == []
    git(repo, 'checkout', '-q', 'new')
    (repo / 'other').write_text('')  # and doesn't for a file that it doesn't know
    assert rebases(repo, tmp_path) == ['git rebase origin/main']
    git(repo, 'rebase', '-q', 'origin/main')
    assert list(server_steps(repo, tmp_path)) == ['git add -A; git commit -m ""', FORCE]
    (repo / 'other').unlink()
    # main here has gone on from the server's
    git(repo, 'switch', '-q', 'main')
    git(repo, 'merge', '-q', '--ff-only', 'origin/main')
    commit(repo, 'merged')
    assert rebases(repo, tmp_path) == []  # main itself goes on top of nothing
    git(repo, 'switch', '-q', 'mine')
    assert rebases(repo, tmp_path) == ['git rebase main']
    git(repo, 'merge', '-q', '--no-edit', 'main')
    git(repo, 'switch', '-q', 'main')
    commit(repo, 'again')
    git(repo, 'switch', '-q', 'mine')
    assert rebases(repo, tmp_path) == []  # it would take the merge apart


def test_first_the_pull_and_then_the_rebase(repo, hub, tmp_path):
    commit(hub, 'theirs')
    git(hub, 'push', '-q')
    git(hub, 'switch', '-q', 'main')
    commit(hub, 'more')
    git(hub, 'push', '-q')
    commit(repo, 'b')
    git(repo, 'fetch', '-q')
    assert list(server_steps(repo, tmp_path)) == ['git pull --rebase']
    git(repo, 'pull', '-q', '--rebase')
    assert rebases(repo, tmp_path) == ['git rebase origin/main']


def test_a_rebase_without_a_server(repo, tmp_path):
    in_conflict(repo, a=('three\n', 'four\n'))
    git(repo, 'rebase', '--abort')
    assert rebases(repo, tmp_path) == ['git rebase main']


FORCE = 'git push --force-with-lease --force-if-includes origin mine'
GO_ON = 'git -c core.editor=true rebase --continue'
GIVE_UP = 'git rebase --abort'


def in_conflict(repo, **files):
    """A rebase of "mine" on main, which has the first text in each file, and mine the
    second.  None: it is deleted there."""
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Second')
    git(repo, 'branch', 'mine')
    for branch, n in (('main', 0), ('mine', 1)):
        git(repo, 'switch', '-q', branch)
        for name, texts in files.items():
            if texts[n] is None:
                (repo / name).unlink()
            else:
                (repo / name).write_text(texts[n])
        git(repo, 'commit', '-qam', f'In {branch}')
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, 'rebase', 'main')


def done(repo, command):
    for part in command.split('; '):
        git(repo, *part.split()[1:])


def test_a_rebase_goes_on_once_the_files_are_sorted_out(repo, tmp_path, monkeypatch):
    for name in ('GIT_EDITOR', 'VISUAL', 'EDITOR'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('TERM', 'dumb')  # as in a pad, where Git finds no editor
    in_conflict(repo, a=('three\n', 'four\n'))
    assert list(offered(repo, tmp_path, new=True)) == [GIVE_UP]
    assert switches(repo, tmp_path) == {}
    page = re.sub('<[^>]*>', '', (tmp_path / 'index.html').read_text())
    assert 'at commit 1 of 1. It puts mine on top of main.' in page and 'In mine' in page
    assert 'Sort out a.' in page and 'On no branch' not in page
    (repo / 'a').write_text('both\n')
    (command, _) = offered(repo, tmp_path)
    assert command == f'git add -u; {GO_ON}'
    git(repo, 'add', 'a')
    assert list(offered(repo, tmp_path)) == [GO_ON, GIVE_UP]
    done(repo, command)
    assert git(repo, 'log', '--format=%s', '-2') == 'In mine\nIn main\n'
    assert (repo / 'a').read_text() == 'both\n' and offered(repo, tmp_path) == {}


def test_a_file_that_can_not_have_both_sides_is_chosen(repo, tmp_path):
    in_conflict(repo, a=('\0main', '\0mine'), same=(None, 'kept\n'), new=('kept\n', None))
    steps = list(offered(repo, tmp_path))
    yours, mains = (f'git checkout --{side} a; git add a' for side in ('theirs', 'ours'))
    assert steps == [
        yours,
        mains,
        'git add new',
        'git rm new',
        'git add same',
        'git rm same',
        GIVE_UP,
    ]
    done(repo, yours)
    done(repo, 'git rm new')
    assert list(offered(repo, tmp_path)) == ['git add same', 'git rm same', GIVE_UP]
    done(repo, 'git add same')
    done(repo, next(iter(offered(repo, tmp_path))))
    assert (repo / 'a').read_text() == '\0mine' and (repo / 'same').exists()
    assert not (repo / 'new').exists() and 'In mine' in git(repo, 'log', '-1')


def test_the_middle_of_a_patch_gets_no_commands(repo, tmp_path):
    in_conflict(repo, a=('three\n', 'four\n'))
    git(repo, 'rebase', '--abort')
    patch = git(repo, 'format-patch', '--stdout', '-1', 'mine')
    (tmp_path / 'patch').write_text(patch)
    git(repo, 'switch', '-q', 'main')
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, 'am', tmp_path / 'patch')
    assert offered(repo, tmp_path, new=True) == {}
    assert 'A git am is under way' in (tmp_path / 'index.html').read_text()


def merges(repo, where):
    return [c for c in offered(repo, where) if c.startswith('git merge')]


def test_a_branch_on_top_of_main_can_be_merged(repo, hub, tmp_path):
    commit(repo, 'b')
    commit(repo, 'c')
    assert merges(repo, tmp_path) == []  # from main only
    git(hub, 'switch', '-q', '-c', 'theirs')
    commit(hub, 'd')
    git(hub, 'push', '-q', 'origin', 'theirs', 'theirs:mine')
    git(repo, 'fetch', '-q')
    git(repo, 'branch', 'old', 'main~')
    git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')
    git(repo, 'switch', '-q', 'main')
    steps = offered(repo, tmp_path)
    command = 'git merge --ff-only mine'
    assert steps[command] == 'brings 2 commits of mine into main'
    assert set(merges(repo, tmp_path)) == {command, 'git merge --ff-only origin/theirs'}
    (repo / 'a').write_text('more\n')
    assert merges(repo, tmp_path) == []
    git(repo, 'checkout', '-q', 'a')
    done(repo, command)
    # the other one has to be rebased now
    assert list(server_steps(repo, tmp_path)) == ['git push origin main']
    git(repo, 'reset', '-q', '--hard', 'HEAD~2')
    git(hub, 'switch', '-q', 'main')
    commit(hub, 'e')
    git(hub, 'push', '-q')
    git(repo, 'fetch', '-q')
    assert list(server_steps(repo, tmp_path)) == ['git pull --ff-only']


def test_a_merge_with_a_conflict_goes_on_too(repo, tmp_path):
    in_conflict(repo, a=('three\n', 'four\n'), new=('\0main', '\0mine'))
    git(repo, 'rebase', '--abort')
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, 'merge', 'main')
    steps = offered(repo, tmp_path, new=True)
    (ours, theirs, give_up) = steps
    assert ours == 'git checkout --ours new; git add new' and 'as it is here' in steps[ours]
    assert theirs.startswith('git checkout --theirs')
    assert 'as <b>main</b> has it' in page_text(tmp_path)
    assert give_up == 'git merge --abort' and switches(repo, tmp_path) == {}
    assert 'It brings <b>main</b> into <b>mine</b>.' in page_text(tmp_path)
    (repo / 'a').write_text('both\n')
    done(repo, theirs)
    command = next(iter(offered(repo, tmp_path)))
    assert command == 'git add -u; git commit --no-edit'
    done(repo, command)
    assert len(git(repo, 'log', '-1', '--format=%p').split()) == 2
    assert (repo / 'new').read_text() == '\0main' and offered(repo, tmp_path) == {}


def page_text(where):
    return (where / 'index.html').read_text()


def test_the_way_through_a_rebase_from_the_page(start, repo):
    in_conflict(repo, a=('three\n', 'four\n'))
    git(repo, 'rebase', '--abort')
    d = start()
    d.cmd(f'cv {repo}')
    main = reading(d)
    find(d, 'git rebase main')
    d.key(pygame.K_RETURN)
    shell = d.dm.cur
    assert d.prompt() and shell.in_pad.lines == ['git rebase main']
    d.type('\n')
    assert d.wait(lambda: any('Sort out a.' in line for line in main.pad.lines))
    d.cmd(f'ce {repo}/a')
    assert '<<<<<<<' in d.dm.cur.pad.lines[0]
    d.dm.cur.pad.lines[:] = ['both']
    d.type(' ')
    d.key(F[10], pygame.KMOD_SHIFT)  # the page follows when it is saved
    assert d.wait(lambda: any('rebase --continue' in line for line in main.pad.lines))
    d.dm.go_view(main.active)
    find(d, 'git add -u')
    d.key(pygame.K_RETURN)
    assert d.dm.cur is shell and d.prompt()
    d.type('\n')
    # "mine" is in the list all along, but you are on no branch until the rebase is over
    assert d.wait(lambda: re.match('mine .*you are here', branches(main)[0]))
    assert git(repo, 'log', '--format=%s', '-2') == 'In mine\nIn main\n'


def test_a_commit_from_the_page(start, repo):
    d = start()
    d.cmd(f'cv {repo}')
    main = reading(d)
    find(d, 'git add')
    d.key(pygame.K_RETURN)
    shell = d.dm.cur
    assert d.prompt() and 'Write between the quotes' in d.dm.dm_output
    d.type("It's @ last")
    assert shell.in_pad.lines == ['git add -A; git commit -m "It\'s @ last"']
    assert git(repo, 'log', '--format=%s') == 'First *one* <b>\n'  # nothing has run yet
    d.key(pygame.K_RETURN)
    assert d.wait(lambda: 'Nothing.' in main.pad.lines)  # the page keeps up by itself
    assert "It's" in git(repo, 'log', '-1', '--format=%s')
    (repo / 'a').write_text('more\n')
    d.type('\n')
    assert d.wait(lambda: any('changed a' in line for line in main.pad.lines))
    d.dm.go_view(main.active)
    find(d, 'git commit')
    d.key(pygame.K_RETURN)
    assert d.dm.cur is shell and shell.in_pad.lines == ['git commit -a -m ""']  # the same one
