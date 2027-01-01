"""Completing a name that is half typed: files, commands, users, nodes, help topics.

An extension: on the Apollo a name was typed to its end, or copied from the
transcript with AGAIN.  The DM asks (see ``dm/completing.py``), because a shell
gets a line only once it is finished.  What the DM can't see for itself, the
naming directory and the command search rules, the shell tells it with each prompt.
"""

from __future__ import annotations

import os
import pwd
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..net import info, peers
from . import archives, names, wild
from .commands.help import dm_entries, topics
from .node import catalogue
from .shell import COMMANDS, load_commands

#: What may stand before a command.
BEFORE_A_COMMAND = {'IF', 'THEN', 'ELSE', 'WHILE', 'DO', 'NOT'}
#: Those that also end the command before them: IF EXISTF a THEN ...
AFTER_A_COMMAND = {'THEN', 'ELSE', 'DO'}
#: Commands that take directories only.
FOR_DIRECTORIES = {'WD', 'ND', 'WORKING_DIRECTORY', 'NAMING_DIRECTORY', 'CD', 'CHHDIR'}
#: The first user ID that belongs to a person.
PEOPLE = 1000
#: Windows's own directories, which WSL puts on the PATH: thousands of files, slow to list.
ON_WINDOWS = re.compile('/mnt/[a-z]/')
#: What is easily taken for a dash.  A node is node-7ffa to Linux and node_7ffa here.
DASHES = str.maketrans(dict.fromkeys('_\u2010\u2011\u2012\u2013\u2014\u2212', '-'))


class Syntax:
    """How a line is cut into words, and which characters a name needs quotes for."""

    def __init__(self, pieces: str, ends: str, others: str, special: str) -> None:
        #: A piece of a word: a quotation, closed or not, an escape, or a character.
        self.piece = re.compile(pieces, re.X)
        one = re.sub(r'\?P<\w+>', '', pieces)
        self.token = re.compile(
            rf'(?P<comment>\#.*) | (?P<word>(?:{one})+) | (?P<end>[{ends}]) | (?P<other>{others})',
            re.X,
        )
        self.special = special


SHELL = Syntax(
    r"""'(?P<single>[^']*)(?:'|$) | "(?P<double>(?:@.|[^"@])*)(?:"|@?$) | @(?P<escaped>.?)
        | &(?![ \t;]|$) | [^ \t;|<>()&'"@]""",
    ';|&',
    r'[<>]\??',
    ' \t;|<>()\'"^&@=',
)
DM_LINE = Syntax(
    r"""'(?P<double>(?:@.|[^'@])*)(?:'|@?$) | @(?P<escaped>.?) | [^ \t;'@]""",
    ';',
    r'\n',
    " \t;'@&",
)
#: The answer to a question such as "Edit file:" is one name, blanks and all.
ANSWER = Syntax('.', r'\n', r'\n', '')


@dataclass(frozen=True)
class Word:
    start: int  # its column in the line
    text: str  # without quotes and escapes
    command: str = ''  # the command it is an argument of, in capitals; '' if it is one itself


@dataclass(frozen=True)
class Place:
    """Where the line is typed.  Names are as Aegis has them."""

    cwd: str
    home: str = ''  # the naming directory, if the shell has told it
    node: str = ''  # "//node_9e00" in a shell that CRP has there
    search: tuple[str, ...] = ()  # the command search rules
    syntax: Syntax = SHELL
    commands: bool = True  # the first word is a command

    def path(self, name: str) -> str:
        """The Linux path of a name typed here.  Raises OSError if its node doesn't answer."""
        home = self.home
        if name.startswith('~') and not home:
            home = names.account_home()
        return names.to_linux(self._there(name), self._linux(self.cwd), self._linux(home))

    def _there(self, name: str) -> str:
        """``/etc`` typed on another node is that node's."""
        own = name.startswith('/') and not name.startswith('//') and not _in_sys(name)
        return self.node + name if own else name

    @staticmethod
    def _linux(name: str) -> str:
        return names.inside(names.to_linux(name, '/', '/')) if name else '/'


@dataclass
class Completion:
    start: int
    text: str  # what goes from there to the cursor
    choices: list[str] = field(default_factory=list)  # when it could be more than one
    looked_for: str = ''  # what no name begins with


def _in_sys(name: str) -> bool:
    return name == '/SYS' or name.startswith('/SYS/')


# ------------------------------------------------------------------ the line
def word_at(line: str, syntax: Syntax = SHELL) -> Word | None:
    """The word that ``line`` ends in.  None after a blank, and in a comment."""
    if syntax is ANSWER:
        return Word(0, line, '-') if line.strip() else None
    command, redirected = '', False
    for m in syntax.token.finditer(line):
        if m['comment']:
            return None
        if m['end']:
            command = ''
        if not m['word']:
            redirected = bool(m['other'])
            continue
        text = _plain(m['word'], syntax)
        if m.end() == len(line):
            return Word(m.start(), text, '>' if redirected else command)
        if m['word'].upper() in AFTER_A_COMMAND:
            command = ''
        elif (not redirected and command == 'XDMC') or (
            not redirected and not command and text.upper() not in BEFORE_A_COMMAND
        ):
            command = text.upper()
        redirected = False
    return None


def _plain(word: str, syntax: Syntax) -> str:
    """The word without its quotes and escapes."""
    out = []
    for m in syntax.piece.finditer(word):
        got = m.groupdict()
        if got.get('single') is not None:
            out.append(got['single'])
        elif got.get('double') is not None:
            escapes = '@(.)' if syntax is DM_LINE else '@(["^@])'
            out.append(re.sub(escapes, r'\1', got['double']))
        else:
            out.append(m[0] if got.get('escaped') is None else got['escaped'])
    return ''.join(out)


def spell(name: str, syntax: Syntax, more: bool = False) -> str:
    """The name as it has to be typed.  Only the parts between slashes that need
    quotes get them, so that a leading ~ keeps its meaning.  ``more``: the end of
    the name is still to be typed, so leave its quote open."""
    if syntax is ANSWER:
        return name
    head = re.match(r'~[^/]*|\\*', name)[0]
    *parts, last = name[len(head) :].split('/')
    out = [_quoted(p, syntax) for p in parts]
    end = _quoted(last, syntax)
    if more and end != last:
        end = end[:-1]
    return head + '/'.join([*out, end])


def _quoted(part: str, syntax: Syntax) -> str:
    plain = not any(c in syntax.special for c in part) and not part.startswith(('#', '~'))
    if plain and not (syntax is SHELL and ('\\' in part or wild.has_wildcards(part))):
        return part
    if syntax is DM_LINE:
        return "'" + re.sub("(['@])", r'@\1', part) + "'"
    if "'" in part:
        return '"' + re.sub('(["^@])', r'@\1', part) + '"'
    return f"'{part}'"


# ------------------------------------------------------------------ what there is
def complete(line: str, col: int, place: Place) -> Completion | None:
    """What to put for the word that ends at ``col``.  None if there is no word."""
    word = word_at(line[:col], place.syntax)
    if word is None or not word.text:
        return None
    head, leaf, found = _look(word, place)
    fits = _beginning(leaf, found)
    if not fits:
        return Completion(word.start, line[word.start : col], looked_for=word.text)
    after = line[col : col + 1]
    if len(fits) == 1:
        name = fits[0]
        if name.endswith('/'):
            return Completion(
                word.start, spell(head + name.rstrip('/'), place.syntax) + '/' * (after != '/')
            )
        blank = '' if after or place.syntax is ANSWER else ' '
        return Completion(word.start, spell(head + name, place.syntax) + blank)
    common = os.path.commonprefix([f.rstrip('/') for f in fits])
    if len(common) <= len(leaf):  # shorter when they differ in capitals
        return Completion(word.start, line[word.start : col], fits)
    return Completion(word.start, spell(head + common, place.syntax, more=True), fits)


def _beginning(leaf: str, found: Iterable[str]) -> list[str]:
    """The names that begin with ``leaf``; if there are none, those that do but for
    capitals and the kind of dash.  Names with a dot in front only if it was typed.
    Never one with a newline or another control character: typed in a shell, it would
    run what follows."""
    every = {n for n in found if n.isprintable() and (leaf[:1] == '.' or n[:1] != '.')}
    exact = [n for n in every if n.startswith(leaf)]
    return sorted(exact or [n for n in every if _alike(n).startswith(_alike(leaf))])


def _alike(name: str) -> str:
    return name.lower().translate(DASHES)


def _look(word: Word, place: Place) -> tuple[str, str, Iterable[str]]:
    """The part of the word that stays, the part to complete, and the names for it.
    A directory's name ends in a slash."""
    text = word.text
    if re.fullmatch('//[^/]*', text):
        return '//', text[2:], _nodes(text[2:])
    if re.fullmatch('~[^/]*', text):
        return '~', text[1:], _users()
    named = '/' in text or text.startswith('\\')
    if not word.command and place.commands and not named:
        return '', text, _commands(text, place)
    if word.command == 'XDMC' and not named:
        return '', text, _dm_commands(text)
    if word.command == 'HELP' and not named:
        load_commands()
        return '', text, _in_case_of(text, {*topics(), *COMMANDS, *dm_entries()})
    head, leaf = re.fullmatch(r'(\\*(?:.*/)?)(.*)', text, re.S).groups()
    return head, leaf, _files(head, leaf, place, word.command in FOR_DIRECTORIES)


def _files(head: str, leaf: str, place: Place, only_directories: bool) -> list[str]:
    path = place.path(head)
    if names.is_user_root(path):
        # Homes, all of them.  To look at one on another node could mean waiting for it.
        found = {name: True for d in (path, names.beside_user_root(path)) for name in _names(d)}
    else:
        with os.scandir(path) as entries:
            typed = _alike(leaf)
            found = {
                e.name: _is_dir(e) or (only_directories and bool(archives.kind(e.name)))
                for e in entries
                if _alike(e.name).startswith(typed)
            }
    if head == '/':  # names that Linux doesn't have
        found |= {entry[1:]: True for entry in names.drives() if entry.count('/') == 1}
        found |= dict.fromkeys(('SYS', names.USER_ROOT.name, names.LOCAL_ROOT.name), True)
    return [n + '/' * d for n, d in found.items() if d or not only_directories]


def _names(path: str) -> list[str]:
    try:
        return os.listdir(path)
    except OSError:
        return []  # a node without /user, or without homes


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _nodes(leaf: str) -> list[str]:
    """Nodes, and once it can't be a node, the containers that are running: each
    node has to be asked for those."""
    if leaf[:1].lower() == 'd':
        return [c.name for c in info.containers_in(info.survey())]
    return [n.name + '/' for n in catalogue()]


def _users() -> list[str]:
    here = [u.pw_name for u in pwd.getpwall() if PEOPLE <= u.pw_uid < 60000]
    return [f'{name}/' for name in {*here, *peers.load()['homes']}]


def _in_case_of(typed: str, found: Iterable[str]) -> list[str]:
    """Names that ignore case, written the way the word was begun."""
    return [n if typed.isupper() else n.lower() for n in found]


def _dm_commands(leaf: str) -> list[str]:
    return _in_case_of(leaf, (n for n in dm_entries() if n.isalpha()))


def _commands(leaf: str, place: Place) -> list[str]:
    if place.syntax is DM_LINE:
        return _dm_commands(leaf)
    load_commands()
    out, typed = _in_case_of(leaf, COMMANDS), _alike(leaf)
    for rule in place.search:
        try:
            folder = place.path(rule)
            if ON_WINDOWS.match(folder + '/'):
                continue
            with os.scandir(folder) as entries:
                out += [
                    e.name for e in entries if _alike(e.name).startswith(typed) and _runs(e, rule)
                ]
        except OSError:
            continue  # the shell passes over it too
    return out


def _runs(entry: os.DirEntry, rule: str) -> bool:
    """Scripts need no execute right, but not every text in the working directory is one."""
    try:
        return entry.is_file() and (rule != '.' or os.access(entry.path, os.X_OK))
    except OSError:
        return False
