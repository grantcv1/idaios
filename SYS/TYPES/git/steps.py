"""What you can do next in a repository: Git's commands for it, each as a link that writes
the command at a prompt.  Nothing here runs one.

There is no command where Git would need one that takes thought, such as in the middle of a
cherry-pick, or to replace commits on a branch that others work on too.  For the middle of a
rebase or a merge see conflicts.py."""

import os
import re
import time
from html import escape
from urllib.parse import quote

import repo

SHARED = {'main', 'master'}  # and what the server calls its HEAD
PLAIN = re.compile(r'[A-Za-z0-9_./][A-Za-z0-9_./+,=-]*')
# not in a name that is put in quotes: what means something there, or to Git in a pathname
SPECIAL = re.compile(r'[\'"@^`*?\[\]\\]|^[-:+]')
MOST_MERGES = 5
UNDER_WAY = (
    ('rebase-merge', 'rebase'),
    ('rebase-apply/applying', 'git am'),
    ('rebase-apply', 'rebase'),
    ('MERGE_HEAD', 'merge'),
    ('CHERRY_PICK_HEAD', 'cherry-pick'),
    ('REVERT_HEAD', 'revert'),
)


def typed(name):
    """A name as the shell takes it, or '' if that isn't safe to say."""
    if PLAIN.fullmatch(name):
        return name
    return f"'{name}'" if name.isprintable() and not SPECIAL.search(name) else ''


def writes(command, shown):
    """A link that puts a command at a prompt."""
    return f'<a href="sh:{quote(os.fsencode(command))}">{escape(shown)}</a>'


def step(command, does):
    return f'<li>{writes(command, command)}<br>{does}</li>'


def times(n, what):
    return f'{n} {what}{"" if n == 1 else "s"}'


def under_way(top):
    """What Git is in the middle of, or ''."""
    places = repo.asked(
        top, 'rev-parse', *(word for name, _ in UNDER_WAY for word in ('--git-path', name))
    ).split('\n')
    for place, (_, what) in zip(places, UNDER_WAY):
        if os.path.exists(os.path.join(top, place)):
            return what
    return ''


def listed(top, about, found):
    """A list of them, for the top of the page."""
    if what := under_way(top):
        yield f'<p>A {what} is under way. <code>git status</code> says how to go on.</p>'
        return
    fetch, *others = list(with_server(top, about)) or ['']
    steps = [*to_commit(top, about, found), fetch, *on_trunk(top, about, found), *others]
    steps = [step for step in steps if step]
    if steps:
        yield '<h2>Next</h2>'
        yield '<ul>'
        yield from steps
        yield '</ul>'


def to_commit(top, about, found):
    if not found or 'conflict' in found.values():
        return
    if unknown := list(who_you_are(top)):
        yield from unknown
        return
    staged, others = about['staged'], about['others']
    if staged:
        yield step('git commit -m ""', f'commits what is staged, {times(staged, "file")}')
    if others and 'new' in found.values():
        yield step('git add -A; git commit -m ""', 'commits all changes and new files')
    elif others:
        yield step('git commit -a -m ""', 'commits all changes')


def who_you_are(top):
    """Git puts your name and address into each commit, and makes none without them."""
    for key, does in (
        ('name', 'says who you are. Git wants that before your first commit'),
        ('email', 'gives your address. Whoever gets your commits can see it'),
    ):
        # what Git itself would take, other than a guess from the name of the node
        given = all(os.environ.get(f'GIT_{who}_{key.upper()}') for who in ('AUTHOR', 'COMMITTER'))
        given = given or (key == 'email' and os.environ.get('EMAIL'))
        if given or setting(top, f'user.{key}'):
            continue
        if not all(setting(top, f'{who}.{key}') for who in ('author', 'committer')):
            yield step(f'git config --global user.{key} ""', does)


def setting(top, name):
    return repo.git(top, 'config', '--get', name)[1].strip()


def of_file(top, name):
    """For the page of one file."""
    if unknown := list(who_you_are(top)):
        yield f'<ul>{"".join(unknown)}</ul>'
    elif name := typed(name):
        does = 'commits this file, and no other'
        yield f'<ul>{step(f"""git commit -m "" -- {name}""", does)}</ul>'


def to_branch(ref, ours):
    """The command that goes to a branch, or '' if that takes more thought.  ``ours`` are the
    names of those that are here."""
    if ref.startswith('refs/heads/'):
        name = typed(ref.removeprefix('refs/heads/'))
        return name and f'git switch {name}'
    name = ref.removeprefix('refs/remotes/')
    if name.partition('/')[2] in ours:
        return ''  # the one of that name here has nothing to do with it
    return f'git switch --track {typed(name)}' if typed(name) else ''


def new_branch(commit=''):
    """Where you are, or from an older commit."""
    command, start = 'git switch -c ""', 'where you are'
    if commit:
        command, start = f'{command} {commit}', 'from this commit'
    return step(command, f'makes a branch that starts {start}, and goes to it')


def rename(top, about):
    """For the branch you are on, unless others go by its name."""
    branch, upstream = about.get('branch.head', ''), about.get('branch.upstream', '')
    server = upstream.removesuffix(f'/{branch}') if upstream.endswith(f'/{branch}') else ''
    if branch == '(detached)' or (server and branch in SHARED | {head_of(top, server)}):
        return ''
    command, does = 'git branch -m ""', f'gives {escape(branch)} another name'
    if server:
        does += f' here. The server keeps {escape(branch)} until it is deleted there'
    return step(command, does)


def with_server(top, about):
    remotes = repo.asked(top, 'remote').split('\n')[:-1]
    if not remotes:
        return
    fetched = repo.asked(top, 'rev-parse', '--git-path', 'FETCH_HEAD').rstrip('\n')
    try:
        when = time.localtime(os.path.getmtime(os.path.join(top, fetched)))
        last = f', last on {time.strftime("%Y/%m/%d at %H:%M", when)}'
    except OSError:
        last = ''  # never since it was cloned
    yield step('git fetch', f'asks the server what is new{last}')
    branch = about.get('branch.head', '')
    if branch == '(detached)' or about.get('branch.oid') == '(initial)' or not typed(branch):
        return
    upstream = about.get('branch.upstream', '')
    server = next((r for r in remotes if upstream == f'{r}/{branch}'), '')
    if not server:
        server = 'origin' if 'origin' in remotes else remotes[0] if len(remotes) == 1 else ''
        if typed(server):
            does = f'puts this branch on the server, as {escape(server)}/{escape(branch)}'
            yield step(f'git push -u {typed(server)} {typed(branch)}', does)
        return
    if 'branch.ab' not in about or not typed(server):
        return  # it is gone from the server, often because it was merged
    ahead, behind = (abs(int(n)) for n in about['branch.ab'].split())
    yours, theirs = times(ahead, 'commit'), times(behind, 'commit')
    if ahead and not behind:
        yield step(f'git push {typed(server)} {typed(branch)}', f'sends your {yours}')
    elif behind and not ahead:
        yield step('git pull --ff-only', f'brings {theirs} from the server')
    elif behind and not rewritten(top, branch, upstream):
        yield step('git pull --rebase', f'brings {theirs} and puts your {yours} on top')
    elif behind and branch in SHARED | {head_of(top, server)}:
        yield (
            f'<li>Commits that are on the server already are different here, as after a rebase. '
            f'Others may have them from {escape(branch)}, so there is no command for it here.</li>'
        )
    elif behind:
        yield step(
            f'git push --force-with-lease --force-if-includes {typed(server)} {typed(branch)}',
            f'puts your {yours} in place of {theirs} on the server, which you have changed '
            f'since, as by a rebase. If somebody else has pushed, it refuses',
        )


def on_trunk(top, about, found):
    """The rebase that puts your branch on top of what main has by now.  On main, the merges
    of branches where that is done: these have no conflicts."""
    branch, trunk = about.get('branch.head', ''), trunk_of(top, about)
    if not typed(trunk) or branch == '(detached)' or about.get('branch.oid') == '(initial)':
        return
    if about['staged'] or set(found.values()) - {'new'}:
        return  # Git makes none before you have committed
    upstream = about.get('branch.upstream', '')
    behind = not about.get('branch.ab', '-0').endswith('-0')
    if branch == trunk.removeprefix(f'{server_of(top, about)}/'):
        if not behind:
            yield from merges(top, branch)
        return
    if behind and upstream != trunk and not rewritten(top, branch, upstream):
        return  # first the commits that the server has of this branch
    both = repo.asked(top, 'rev-list', '--left-right', '--count', f'{trunk}...HEAD', '--')
    theirs, yours = (int(n) for n in both.split())
    if not theirs or not yours:
        return
    if int(repo.asked(top, 'rev-list', '--count', '--merges', f'{trunk}..HEAD', '--')):
        return  # it would take merges apart, and ask again for what was sorted out in them
    does = f'puts your {times(yours, "commit")} on top of {times(theirs, "commit")} that '
    yield step(f'git rebase {typed(trunk)}', f"{does}{escape(trunk)} has and you don't")


def merges(top, branch):
    """Those that are on top of this one, the newest first."""
    form = ('--format=%(symref)%00%(refname)', '--sort=-committerdate')
    which = ('--contains=HEAD', '--no-merged=HEAD', 'refs/heads', 'refs/remotes')
    found = [
        line.partition('\0')[2]
        for line in repo.asked(top, 'for-each-ref', *form, *which).split('\n')
        if line.startswith('\0')  # or it is a second name, as origin/HEAD
    ]
    ours = repo.asked(top, 'for-each-ref', '--format=%(refname:lstrip=2)', 'refs/heads').split('\n')
    names = []
    for ref in found:
        name = ref.removeprefix('refs/heads/').removeprefix('refs/remotes/')
        # the one of that name here is yours, and may be further
        if typed(name) and (name in ours or name.partition('/')[2] not in ours):
            names.append((name, ref))
    for name, ref in names[:MOST_MERGES]:
        count = int(repo.asked(top, 'rev-list', '--count', f'HEAD..{ref}', '--'))
        does = f'brings {times(count, "commit")} of {escape(name)} into {escape(branch)}'
        yield step(f'git merge --ff-only {typed(name)}', does)


def server_of(top, about):
    remotes = repo.asked(top, 'remote').split('\n')[:-1]
    upstream = about.get('branch.upstream', '')
    server = next((r for r in remotes if upstream.startswith(f'{r}/')), '')
    return server or ('origin' if 'origin' in remotes else ''.join(remotes[:1]))


def trunk_of(top, about):
    """The branch that others start from: the server's, or main here if that is further."""
    server = server_of(top, about)
    for name in (server and head_of(top, server), 'main', 'master'):
        here, there = f'refs/heads/{name}', f'refs/remotes/{server}/{name}'
        if name and server and exists(top, there):
            ahead = exists(top, here) and not exists(top, f'{here}..{there}')
            return name if ahead and exists(top, f'{there}..{here}') else f'{server}/{name}'
        if name and exists(top, here):
            return name
    return ''


def exists(top, what):
    """Is there such a commit, or any in such a range?"""
    status, out, _ = repo.git(top, 'rev-list', '-1', what, '--')
    return not status and bool(out)


def rewritten(top, branch, upstream):
    """Was what the server has once this branch here?  Then it is you who changed it."""
    theirs = repo.asked(top, 'rev-parse', f'refs/remotes/{upstream}').strip()
    status, out, _ = repo.git(top, 'log', '-g', '--format=%H', f'refs/heads/{branch}', '--')
    return not status and theirs in out.split('\n')


def head_of(top, server):
    _, out, _ = repo.git(top, 'symbolic-ref', '--quiet', f'refs/remotes/{server}/HEAD')
    return out.strip().removeprefix(f'refs/remotes/{server}/')
