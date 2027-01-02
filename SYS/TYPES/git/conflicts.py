"""In the middle of a rebase or a merge: where it is, and the commands that go on with it or
give it up.

Git has stopped because both sides have changed the same lines.  A command to go on is
offered only once that is sorted out, for Git itself would take a file with both sides still
in it."""

import os
import re
from html import escape

import repo
import steps
from differences import clean, link, plain

# Git would ask an editor for the message, which the commit has already.  A pad has none.
GO_ON = {
    'rebase': 'git -c core.editor=true rebase --continue',
    'merge': 'git commit --no-edit',
}
BOTH = re.compile(rb'^(<{7}|>{7}) ', re.MULTILINE)
ONE_SIDE = {'DU', 'UD', 'AU', 'UA', 'DD'}  # as git status has them
MOST = 10_000_000  # bytes of a file in which both sides are looked for


def heading(top, what, about):
    """What is going where."""
    if what == 'merge':
        into = about.get('branch.head', '')
        into = 'the commit you are at' if into == '(detached)' else f'<b>{plain(into)}</b>'
        yield f'<p>A merge is under way. It brings {coming(top)} into {into}.</p>'
        return
    branch = said(top, 'head-name').removeprefix('refs/heads/')
    branch = '' if branch == 'detached HEAD' else branch
    number, last = (said(top, a) or said(top, b) for a, b in (('msgnum', 'next'), ('end', 'last')))
    at = f', at commit {escape(number)} of {escape(last)}' if number and last else ''
    yield (
        f'<p>A rebase is under way{at}. It puts '
        f'{f"<b>{plain(branch)}</b>" if branch else "your commits"} on top of {onto(top)}.</p>'
    )
    status, out, _ = repo.git(top, 'log', '-1', '--format=%h%x00%s', 'REBASE_HEAD', '--')
    if not status and out:
        commit, subject = out.rstrip('\n').split('\0', 1)
        yield f'<p>It has stopped at {link(f"commit {commit}", commit)}  {escape(clean(subject))}</p>'


def said(top, name):
    """What Git has noted about it.  Which of the two places depends on how it was started."""
    for place in ('rebase-merge', 'rebase-apply'):
        path = repo.asked(top, 'rev-parse', '--git-path', f'{place}/{name}').rstrip('\n')
        try:
            with open(os.path.join(top, path), encoding='utf-8', errors='surrogateescape') as file:
                return file.read(4096).strip()
        except OSError:
            pass
    return ''


def onto(top):
    return named(top, said(top, 'onto'))


def named(top, commit):
    """A branch that stands there, or else the commit."""
    if not re.fullmatch('[0-9a-f]{40,64}', commit):
        return 'another commit'
    form = ('--format=%(refname:lstrip=2)', '--sort=-refname', f'--points-at={commit}')
    found = repo.asked(top, 'for-each-ref', *form, 'refs/heads', 'refs/remotes').split('\n')
    found = [name for name in found if name and not name.endswith('/HEAD')]
    trunk = next((n for n in found if n.rpartition('/')[2] in steps.SHARED), None)
    return f'<b>{plain(trunk or found[0])}</b>' if found else link(f'commit {commit}', commit[:7])


def coming(top):
    """What is being merged."""
    return named(top, repo.git(top, 'rev-parse', '--verify', '--quiet', 'MERGE_HEAD')[1].strip())


def listed(top, what, about, found):
    """What to do next."""
    if what == 'merge':
        here, other = 'it is here', coming(top)
        whose = (('ours', 'it is here'), ('theirs', f'{other} has it'))
        undo = 'gives it up. All is then as it was before'
    else:
        here, other = f'it is in {onto(top)}', 'your commit'
        # Git's words are the other way round than one thinks: in a rebase, yours are "theirs"
        whose = (('theirs', 'your commit has it'), ('ours', f'{onto(top)} has it'))
        undo = 'gives it up. Your branch is then as it was before'
    yield '<h2>Next</h2>'
    yield '<ul>'
    both, open_ones = [], []
    unsorted = list(unmerged(top))
    for name, sides in unsorted:
        if sides in ONE_SIDE or not is_text(os.path.join(top, name)):
            open_ones += choose(name, sides, whose)
        elif has_both(os.path.join(top, name)):
            both.append(name)
    if both:
        yield (
            f'<li>Sort out {names(both)}. Between &lt;&lt;&lt;&lt;&lt;&lt;&lt; and '
            f'======= is how {here}, and from there to '
            f'&gt;&gt;&gt;&gt;&gt;&gt;&gt; how {other} has it. Leave what is right, without '
            f'these three lines, and SAVE. The command that goes on is here then.</li>'
        )
    yield from open_ones
    if not both and not open_ones:
        left = unsorted or (about['others'] and set(found.values()) != {'new'})
        add = 'git add -u; ' if left else ''
        yield steps.step(add + GO_ON[what], 'goes on with it, with the files as they are now')
    yield steps.step(f'git {what} --abort', undo)
    yield '</ul>'


def names(files):
    shown = ', '.join(plain(name) for name in files[:5])
    return shown + (f' and {len(files) - 5} more' if len(files) > 5 else '')


def unmerged(top):
    out = repo.asked(
        top,
        'status',
        '--porcelain=v2',
        '-z',
        '--no-renames',
        '--untracked-files=no',
        '--ignore-submodules=dirty',
        settings=repo.without_filters(top),
    )
    for line in out.split('\0'):
        if line.startswith('u '):
            fields = line.split(' ', 10)
            yield fields[10], fields[1]


def is_text(path):
    try:
        if os.path.islink(path) or not os.path.isfile(path):
            return False
        with open(path, 'rb') as file:
            return b'\0' not in file.read(8000)  # as Git itself tells it
    except OSError:
        return False


def has_both(path):
    with open(path, 'rb') as file:
        return bool(BOTH.search(file.read(MOST)))


def choose(name, sides, whose):
    """For a file that Git can't put both sides in."""
    shown, file = plain(name), steps.typed(name)
    if not file:
        yield f'<li>{shown} has to be sorted out. <code>git status</code> says how.</li>'
    elif sides in ONE_SIDE:
        if sides != 'DD':
            yield steps.step(f'git add {file}', f'keeps {shown}, which one side has deleted')
        yield steps.step(f'git rm {file}', f'deletes {shown}')
    else:
        for side, has_it in whose:
            does = f'takes {shown} as {has_it}, for it is not text'
            yield steps.step(f'git checkout --{side} {file}; git add {file}', does)
