"""update.sh finds versions by number, whatever their branches are called."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / 'install' / 'update.sh'


@pytest.fixture
def node(tmp_path, monkeypatch):
    for k, v in {
        'GIT_AUTHOR_NAME': 't',
        'GIT_AUTHOR_EMAIL': 't@t',
        'GIT_COMMITTER_NAME': 't',
        'GIT_COMMITTER_EMAIL': 't@t',
        'GIT_CONFIG_GLOBAL': '/dev/null',
    }.items():
        monkeypatch.setenv(k, v)
    origin, home = tmp_path / 'origin', tmp_path / 'home'
    monkeypatch.setenv('IDAIOS_ETC', str(tmp_path))

    def git(*args, cwd=origin):
        return subprocess.run(
            ['git', *args], cwd=cwd, check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(version, note, when):
        (origin / 'idaios').mkdir(exist_ok=True)
        (origin / 'install').mkdir(exist_ok=True)
        shutil.copy(SCRIPT, origin / 'install')
        (origin / 'idaios' / '__init__.py').write_text(f'__version__ = "{version}"\n')
        (origin / 'note').write_text(note)
        (origin / 'VERSIONS').write_text('0.1  one\n0.2  two\n0.10  ten\n')
        git('add', '-A')
        monkeypatch.setenv('GIT_COMMITTER_DATE', f'2026-01-{when:02} 00:00:00 +0000')
        git('commit', '-qm', note)

    origin.mkdir()
    git('init', '-qb', 'main')
    git('commit', '-q', '--allow-empty', '-m', 'license')
    for i, (branch, version) in enumerate(
        [('work-xyz', '0.1.0'), ('work-abc', '0.2.0'), ('work-def', '0.10.0')]
    ):
        git('switch', '-qc', branch)
        commit(version, branch, i + 1)
    git('switch', '-q', 'main')
    git('clone', '-q', '-b', 'work-xyz', str(origin), str(home), cwd=tmp_path)

    class Node:
        def update(self, *args):
            r = subprocess.run(
                [str(home / 'install/update.sh'), *args],
                capture_output=True,
                text=True,
                env=os.environ,
            )
            return r.returncode, r.stdout + r.stderr

        def note(self):
            return (home / 'note').read_text()

    n = Node()
    n.git, n.commit, n.home, n.origin = git, commit, home, origin
    return n


def test_switch_by_number_and_latest(node):
    code, out = node.update('0.2')
    assert code == 0 and node.note() == 'work-abc' and 'newest version is 0.10' in out
    code, out = node.update('latest')
    assert code == 0 and node.note() == 'work-def' and 'newest' not in out
    assert node.update('v0.1.0')[0] == 0 and node.note() == 'work-xyz'


def test_plain_update_keeps_the_version_and_gets_fixes(node):
    node.git('switch', '-q', 'work-xyz')
    node.commit('0.1.0', 'a fix', 9)
    code, out = node.update()
    assert code == 0 and node.note() == 'a fix' and 'This is IdaiOS 0.1.0.' in out


def test_list(node):
    code, out = node.update('-list')
    assert code == 0 and out.splitlines()[:3] == ['* 0.1  one', '  0.2  two', '  0.10  ten']


def test_no_such_version(node):
    code, out = node.update('0.7')
    assert code == 2 and 'no version 0.7' in out and node.note() == 'work-xyz'


def test_the_number_is_the_same_everywhere():
    import idaios

    root = SCRIPT.parent.parent
    assert f'version = "{idaios.__version__}"' in (root / 'pyproject.toml').read_text()
    assert f'\n{idaios.__version__.rsplit(".", 1)[0]} ' in (root / 'VERSIONS').read_text()


def test_after_a_branch_is_merged_and_deleted(node):
    node.git('merge', '-q', 'work-xyz')
    node.git('branch', '-D', 'work-xyz')
    code, out = node.update()
    assert code == 0, out
    assert node.git('branch', '--show-current', cwd=node.home) == 'main'


def test_released_versions_are_tags_and_latest_is_not_unfinished_work(node):
    for branch, tag in ('work-xyz', 'v0.1'), ('work-abc', 'v0.2'):
        node.git('tag', tag, branch)
    node.git('merge', '-q', 'work-abc')
    node.git('branch', '-D', 'work-xyz', 'work-abc')  # work-def, 0.10, is still being made
    code, out = node.update('latest')
    assert code == 0 and node.note() == 'work-abc', out
    assert node.git('branch', '--show-current', cwd=node.home) == 'main'
    code, out = node.update('0.1')
    assert code == 0 and node.note() == 'work-xyz' and 'newest version is 0.2' in out, out
    code, out = node.update()
    assert code == 0 and node.note() == 'work-xyz' and 'also 0.10' in out, out
    code, out = node.update('0.10')
    assert code == 0 and node.note() == 'work-def' and 'newest' not in out, out
    assert 'also' not in out and f'It is in {node.home}.' in out
    assert [line[2:6].strip() for line in node.update('-list')[1].splitlines()[:3]] == [
        '0.1',
        '0.2',
        '0.10',
    ]
    assert node.update('latest')[0] == 0 and node.note() == 'work-abc'


def test_it_says_that_the_installer_has_to_run_until_it_has(node):
    ran = node.home.parent / 'installed'
    due = f'{node.home}/install/install.sh\n'
    assert due in node.update()[1] and due in node.update()[1]  # no word that it ever ran
    ran.write_text(node.git('rev-parse', 'HEAD', cwd=node.home))
    assert due not in node.update()[1]
    node.git('switch', '-q', 'work-abc')
    assert due not in node.update('0.2')[1]  # newer, with the same installer
    (node.origin / 'install/install.sh').write_text('new')
    node.commit('0.2.1', 'installer', 9)
    assert due in node.update()[1] and due in node.update()[1]
    ran.write_text(node.git('rev-parse', 'HEAD', cwd=node.home))
    assert due not in node.update()[1]
    assert due not in node.update('0.1')[1]  # going back needs no installer
    ran.write_text('0' * 40)  # the history has been rewritten since
    assert due in node.update()[1]


def test_own_changes_are_not_lost(node):
    (node.home / 'note').write_text('mine')
    assert node.update('0.2')[0] != 0 and node.note() == 'mine'


def test_the_real_version_line_is_one_that_installed_nodes_can_read():
    """Their update.sh looks for double quotes, which Ruff would make single ones."""
    import idaios

    text = (SCRIPT.parent.parent / 'idaios' / '__init__.py').read_text()
    assert f'\n__version__ = "{idaios.__version__}"' in text
