"""The further pages of a repository: what has changed in a file, and what a commit changed.

Git writes the differences, and here they get the numbers of the lines and their colors."""

import os
import re
import time
from html import escape
from urllib.parse import quote

import repo
import steps

MOST_LINES = 2000  # in a page, which has to be laid out
MOST_OF_ONE = 500  # of each file in a commit, so that the others are seen too
MOST_FILES = 200
WIDEST = 300  # columns of a line
NARROWEST = 60  # columns that a color fills, at least
WORDS = {'A': 'new', 'D': 'deleted', 'R': 'renamed', 'C': 'copied'}
COLORS = {'-': '#f3c9c0', '+': '#c4e3c2'}
PLAIN = (  # whatever the settings say, and without the programs that they may name
    '--no-ext-diff',
    '--no-textconv',
    '--no-color',
    '--no-relative',
    '--src-prefix=a/',
    '--dst-prefix=b/',
    '--submodule=short',
    '--ignore-submodules=dirty',
    '-O/dev/null',  # in the order of their names
)
SETTINGS = (
    'core.quotePath=false',
    'diff.autoRefreshIndex=false',  # which would write in the repository
    'diff.suppressBlankEmpty=false',
)
NOT_TEXT = '', '', '', 'Not text, so there are no lines to show.'
HUNK = re.compile(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)')


def clean(text):
    return ''.join(c if c.isprintable() else '?' for c in text)


def plain(text):
    return escape(clean(text))


def link(words, shown):
    """To a further page.  ``shown`` is HTML."""
    return f'<a href="?{quote(os.fsencode(words))}">{shown}</a>'


def page(top, words):
    kind, _, what = words.partition(' ')
    if kind == 'file' and what:
        return of_file(top, what)
    if kind == 'commit' and re.fullmatch(r'[0-9a-f]{4,64}', what):
        return of_commit(top, what)
    raise repo.Trouble(f'has no page "{clean(words)}"')


# ------------------------------------------------------------------ a file
def of_file(top, name):
    """The last commit against the file as it is now, whatever of that is staged."""
    path = os.path.join(top, name)
    lines = [f'<h1>{plain(name)}</h1>']
    if os.path.lexists(path):
        now = f'<a href="{quote(os.fsencode(path))}">the file as it is now</a>'
    else:
        now = 'now, where the file is gone'
    lines.append(f'<p>The last commit, and {now}.</p>')
    asked = ('diff', *PLAIN, '--no-renames')
    what = ('HEAD', '--', f':(top,literal){name}')
    settings = [*SETTINGS, *repo.without_filters(top)]
    if not repo.asked(top, *asked, '--name-only', *what, settings=settings):
        return [*lines, '<p>They are the same.</p>']
    found = read(repo.beginning(top, *asked, '-U10', *what, settings=settings), MOST_LINES)
    lines += steps.of_file(top, name)
    return [*lines, *shown(*found, alone=True)]


# ------------------------------------------------------------------ a commit
def of_commit(top, commit):
    form = '%h%x00%p%x00%an%x00%ct%x00%D%x00%B'
    about = repo.asked(
        top,
        *('log', '-1', '--no-patch', '--no-color', '--encoding=UTF-8', '--decorate=short'),
        *(f'--format={form}', commit, '--'),
    )
    number, parents, who, when, refs, message = about.split('\0', 5)
    subject, _, more = message.strip().partition('\n')
    lines = [f'<h1>{plain(subject) or "A commit without a message"}</h1>']
    at = time.strftime('%Y/%m/%d %H:%M', time.localtime(int(when)))
    lines.append(f'<p>Commit {number} by {plain(who)}, {at}.')
    labels = [n.removeprefix('HEAD -> ').removeprefix('tag: ') for n in refs.split(', ')]
    labels = [n for n in labels if n and n.rpartition('/')[2] != 'HEAD']
    if labels:
        lines.append(f'Branches and tags here: {plain(", ".join(labels))}.')
    before = [link(f'commit {p}', p) for p in parents.split()]
    if len(before) > 1:
        lines.append(f'It brings {" and ".join(before[1:])} into {before[0]}, and this is what')
        lines.append('that changed.')
    else:
        lines.append(f'The one before it is {before[0]}.' if before else 'It is the first.')
    lines.append('</p>')
    if more.strip():
        said = '\n'.join(clean(line.expandtabs()) for line in more.strip('\n').split('\n'))
        lines.append(f'<pre>{escape(said)}</pre>')
    if not steps.under_way(top):
        lines.append(f'<ul>{steps.new_branch(number)}</ul>')
    asked = ('diff-tree', '-r', '--no-commit-id', '-M', *PLAIN)
    between = ('--root', number) if not before else (parents.split()[0], number)
    names = repo.asked(top, *asked, '--name-status', '-z', *between, '--', settings=SETTINGS)
    files = list(listed(names))
    if not files:
        return [*lines, '<p>It changed no files.</p>']
    told = repo.beginning(top, *asked, '-p', *between, '--', settings=SETTINGS)
    found, cut = read(told, MOST_OF_ONE)
    places = {file.name: i for i, file in enumerate(found)}
    lines += ['<h2>Files</h2>', '<ul>']
    for word, old, name in files[:MOST_FILES]:
        text = plain(name)
        if name in places:
            text = f'<a href="#file-{places[name]}">{text}</a>'
        lines.append(f'<li>{word} {text}{f", was {plain(old)}" if old else ""}</li>')
    lines.append('</ul>')
    if len(files) > MOST_FILES:
        lines.append(f'<p>There are {len(files) - MOST_FILES} more.</p>')
    return [*lines, *shown(found, cut)]


def listed(names):
    """Each file's word, its former name if it has another now, and its name."""
    words = iter(names.split('\0')[:-1])
    for letter in words:
        name = next(words)
        old = ''
        if letter[0] in 'RC':
            old, name = name, next(words)
        yield WORDS.get(letter[0], 'changed'), old, name


# ------------------------------------------------------------------ what Git wrote
class File:
    def __init__(self, name):
        self.name = name
        self.rows = []  # the line's number before and after, a sign, and the line
        self.cut = False  # are there more?


def read(text, most):
    """The files that differ, each with ``most`` lines or fewer, and whether there are more
    files or lines.  Lines are counted as each part says, since one in a file may look like
    a heading of Git's."""
    files, file, total = [], File(''), 0
    before = after = old = new = 0
    for line in text.split('\n')[:-1]:
        if total >= MOST_LINES:
            return files, True
        sign, rest = line[:1], line[1:]
        if sign == '\\':
            file.rows.append(('', '', '', '(no newline at the end)'))
        elif old or new:
            if len(file.rows) < most:
                numbers = before if sign != '+' else '', after if sign != '-' else ''
                file.rows.append((*numbers, sign, rest))
                total += 1
            else:
                file.cut = True
            if sign != '+':
                before, old = before + 1, old - 1
            if sign != '-':
                after, new = after + 1, new - 1
        elif line.startswith('diff --git '):
            file = File(named(line))
            files.append(file)
            total += 1
        elif part := HUNK.match(line):
            before, after = int(part[1]), int(part[3])
            old, new = (1 if n is None else int(n) for n in (part[2], part[4]))
            if max(before, after) > 1 and not file.cut:
                file.rows.append(('', '', '', f'... {part[5]}'))
        elif line.startswith('rename to '):
            file.name = line.removeprefix('rename to ')
        elif line.startswith('Binary files '):
            file.rows.append(NOT_TEXT)
        elif line.startswith(('old mode ', 'new mode ')):
            file.rows.append(('', '', '', line))
    return files, len(os.fsencode(text)) >= repo.MOST


def named(line):
    """The name in "a/NAME b/NAME", which may have blanks in it."""
    both = line.removeprefix('diff --git ')
    return both[: len(both) // 2].removeprefix('a/')


def shown(files, cut, alone=False):
    for i, file in enumerate(files):
        if not alone:
            yield f'<h2 id="file-{i}">{plain(file.name)}</h2>'
        if not file.rows:
            yield '<p>No line in it is different.</p>'
        elif not_text(file.rows):
            yield from listing([NOT_TEXT])
        else:
            yield from listing(file.rows)
            if file.cut:
                yield '<p>There is more of this file.</p>'
    if cut:
        yield '<p>There is more, which is too long to show here.</p>'


def not_text(rows):
    """Git goes by the zeros at the beginning, and a PDF has none."""
    text = ''.join(row[3] for row in rows)
    return sum(c < ' ' and c not in '\t\r\f' for c in text) > len(text) / 100


def listing(rows):
    texts = [shortened(text) for *_, text in rows]
    number = max(len(str(n)) for row in rows for n in row[:2])
    wide = max(NARROWEST, *map(len, texts))
    yield '<pre>'
    for (before, after, sign, _), text in zip(rows, texts):
        start = f'{before:>{number}} {after:>{number}}  ' if sign else ''
        if color := COLORS.get(sign):
            text = escape(f'{sign} {text}'.ljust(wide + 2))
            yield f'{start}<span style="background:{color}">{text}</span>'
        else:
            yield f'{start}  {escape(text)}' if sign else f'<i>{escape(text)}</i>'
    yield '</pre>'


def shortened(text):
    ending = '^M' if text.endswith('\r') else ''  # as Git has it, or nothing seems different
    text = clean(text.removesuffix('\r').expandtabs()) + ending
    return text if len(text) <= WIDEST else text[: WIDEST - 3] + '...'
