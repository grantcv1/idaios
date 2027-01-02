"""What the page and the marks ask Git about a repository.  It only looks.

The settings in a repository can name programs for Git to run, and somebody else may have
written them.  Git runs none of those here: looking at a directory must be safe.
"""

import os
import re
import subprocess
import sys

NEVER = [
    'core.fsmonitor=',
    'core.hooksPath=/dev/null',
    'log.showSignature=false',
]
MOST = 2_000_000  # bytes that are read of what may have no end


class Trouble(Exception):
    """Git can't read this, and why."""


def environment(top):
    yours = 'GIT_CONFIG_GLOBAL'  # where your own settings are, if not in ~/.gitconfig
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_') or k == yours}
    env.update(
        LC_ALL='C.UTF-8',
        GIT_OPTIONAL_LOCKS='0',  # leaves the index as it is, and out of your way
        GIT_TERMINAL_PROMPT='0',
        GIT_NO_LAZY_FETCH='1',  # a partial clone would ask its server, or a program
        GIT_ALLOW_PROTOCOL='none',
        # a broken .git must not show the repository that this one is in
        GIT_CEILING_DIRECTORIES=os.path.dirname(top),
    )
    return env


def command(top, args, settings):
    options = [word for setting in (*NEVER, *settings) for word in ('-c', setting)]
    return ['git', *options, '-C', top, *args]


def git(top, *args, settings=()):
    try:
        done = subprocess.run(
            command(top, args, settings),
            env=environment(top),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        raise Trouble('needs Git: sudo apt install git') from None
    said = os.fsdecode(done.stderr)
    if 'dubious ownership' in said:
        raise Trouble('belongs to somebody else, so Git does not read it')
    return done.returncode, os.fsdecode(done.stdout), said.strip()


def asked(top, *args, settings=()):
    status, out, said = git(top, *args, settings=settings)
    if status:
        raise Trouble(said.splitlines()[0] if said else 'could not be read')
    return out


def beginning(top, *args, settings=()):
    """What Git says, as far as MOST, after which it is stopped.  Call this only once it has
    answered something else, since it doesn't tell what is wrong."""
    with subprocess.Popen(
        command(top, args, settings),
        env=environment(top),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        out = process.stdout.read(MOST)
        process.kill()
    return os.fsdecode(out)


def without_filters(top):
    """Settings that take away the filters of the repository's own.  Yours stay, such as
    that of Git LFS."""
    _, out, _ = git(
        top,
        'config',
        '--show-scope',
        '--includes',
        '-z',
        '--name-only',
        '--get-regexp',
        r'^filter\.',
    )
    words = out.split('\0')
    for scope, key in zip(words[::2], words[1::2]):
        if scope in ('local', 'worktree'):
            if '=' in key:
                raise Trouble('has a filter with "=" in its name, which could run a program')
            yield f'{key}={"false" if key.endswith(".required") else ""}'


def changes(top, branch=False):
    """The names that are not as in the last commit, each with a word, and what Git says
    of the branch, and how many files are staged, and have changes that are not."""
    found, about = {}, {'staged': 0, 'others': 0}
    options = ['--branch'] if branch else []
    out = asked(
        top,
        'status',
        '--porcelain=v2',
        '-z',
        '--no-renames',
        '--untracked-files=normal',
        '--ignore-submodules=dirty',  # Git in there would go by settings we haven't seen
        *options,
        settings=without_filters(top),
    )
    for line in out.split('\0'):
        kind, _, rest = line.partition(' ')
        if kind == '#':
            key, _, value = rest.partition(' ')
            about[key] = value
        elif kind == '?':
            found[rest] = 'changed' if found.get(rest) == 'deleted' else 'new'
            about['others'] += 1
        elif kind == 'u':
            found[rest.split(' ', 9)[9]] = 'conflict'
        elif kind == '1':
            fields = rest.split(' ', 7)
            found[fields[7]] = _word(*fields[0])
            about['staged'] += fields[0][0] != '.'
            about['others'] += fields[0][1] != '.'
    return {name: word for name, word in found.items() if word}, about


def _word(index, files):
    if 'D' in (index, files):
        return '' if index == 'A' else 'deleted'
    return 'new' if 'A' in (index, files) else 'changed'


def top_of(arguments):
    return os.path.realpath(arguments[1])


def give_up(trouble):
    sys.exit(re.sub(r'\s+', ' ', str(trouble)))
