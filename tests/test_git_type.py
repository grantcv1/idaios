"""The type "git", which comes with IdaiOS: the page of a repository, and its marks."""

import html
import os
import re
import shutil
import subprocess
import sys

import driver
import pygame
import pytest
from test_formatted import find, reading
from test_marks import words

from idaios import SYS_DIR
from idaios.aegis import dirtypes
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
    return unmarked(page.partition('Commits')[2])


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
    assert isinstance(win, TypeWindow) and d.lines[0] == 'counter' and 'On branch main.' in text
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
def page_of(repo, where, words):
    done = run('show', repo, where, words)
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
    listed = [re.sub('<[^>]+>', '', li) for li in re.findall('<li>(.*)</li>', page)]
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
