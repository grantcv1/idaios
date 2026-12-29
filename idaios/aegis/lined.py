"""The line editors ED and EDSTR: their addresses, and what their commands do.

ED works on a file held in memory and has a current line.  EDSTR passes its
input through once.  They share the way lines are addressed and changed.
Written from the 1987 Command Reference's description, not from Apollo source.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from . import names, regex
from .commands.pattern import SafeWriter


class EditError(Exception):
    """What a command that failed has to say."""


# ------------------------------------------------------------------ files
def read_lines(path: str) -> list[str]:
    try:
        with open(path, encoding='utf-8', errors='surrogateescape', newline='') as f:
            text = f.read()
    except OSError as exc:
        raise EditError(f'"{names.to_aegis(path)}" - {exc.strerror.lower()}') from None
    return split_lines(text)


def split_lines(text: str) -> list[str]:
    lines = text.split('\n')  # splitlines() would also split at a form feed
    if lines[-1] == '':
        lines.pop()
    return lines


def write_lines(path: str, lines: list[str], append: bool = False) -> None:
    text = ''.join(s + '\n' for s in lines)
    try:
        if append or not os.path.isfile(path):
            mode = 'a' if append else 'w'
            with open(path, mode, encoding='utf-8', errors='surrogateescape', newline='') as f:
                f.write(text)
            return
        out = SafeWriter(os.path.realpath(path))
        try:
            out.write(text)
        except BaseException:
            out.abort()
            raise
        out.commit()
    except OSError as exc:
        raise EditError(f'"{names.to_aegis(path)}" - {exc.strerror.lower()}') from None


@dataclass
class Files:
    """The files and temporary buffers ($1, $2 ...) that R, W and E use."""

    path: Callable[[str], str]  # a name as typed -> its Linux path
    buffers: dict[str, list[str]] = field(default_factory=dict)

    def read(self, name: str) -> list[str]:
        if _BUFFER.fullmatch(name):
            if name not in self.buffers:
                raise EditError(f'nothing in buffer {name}')
            return list(self.buffers[name])
        return read_lines(self.path(name))

    def write(self, name: str, lines: list[str], append: bool = False) -> None:
        if _BUFFER.fullmatch(name):
            self.buffers[name] = (self.buffers[name] if append else []) + lines
        else:
            write_lines(self.path(name), lines, append)


_BUFFER = re.compile(r'\$\d+')


# ------------------------------------------------------------------ patterns
@dataclass
class Address:
    """One address, such as 17, $ or /pat/+2."""

    kind: str  # 'n' a number, '.', '$', '/' forward, '\\' backward
    n: int = 0
    pattern: regex.AegisPattern | None = None
    offset: int = 0


class Patterns:
    """Compiles patterns.  An empty one is the one before."""

    def __init__(self) -> None:
        self.last: regex.AegisPattern | None = None

    def get(self, source: str) -> regex.AegisPattern:
        if source:
            try:
                self.last = regex.compile(source)
            except regex.AegisRegexError as exc:
                raise EditError(str(exc)) from None
        elif self.last is None:
            raise EditError('there is no pattern before this one')
        return self.last


def until(text: str, i: int, end: str) -> tuple[str, int]:
    """The text from ``i`` up to the next ``end`` that has no @ before it, and the
    place after that.  At the end of the line the ``end`` may be left out."""
    start = i
    while i < len(text) and text[i] != end:
        i += 2 if text[i] == '@' else 1
    return text[start:i], i + 1


_NUMBER = re.compile(r'\d+')
_OFFSET = re.compile(r'\s*([+-])\s*(\d*)')


def parse_addresses(text: str, patterns: Patterns) -> tuple[list[tuple[Address, str]], str]:
    """The addresses a command starts with, each with the separator after it, and
    the rest of the line."""
    found: list[tuple[Address, str]] = []
    i = 0
    while True:
        while i < len(text) and text[i] in ' \t':
            i += 1
        ch = text[i : i + 1]
        number = _NUMBER.match(text, i)
        if number:
            a, i = Address('n', int(number.group())), number.end()
        elif ch and ch in '.$':
            a, i = Address(ch), i + 1
        elif ch and ch in '/\\':
            source, i = until(text, i + 1, ch)
            a = Address(ch, pattern=patterns.get(source))
        elif ch and ch in '+-':  # +2 is .+2
            a = Address('.')
        elif found and found[-1][1]:
            raise EditError('an address is missing')
        else:
            return found, text[i:]
        while more := _OFFSET.match(text, i):
            a.offset += int(more.group(1) + (more.group(2) or '1'))
            i = more.end()
        sep = text[i : i + 1] if text[i : i + 1] in (',', ';') else ''
        found.append((a, sep))
        if not sep:
            return found, text[i:].lstrip()
        i += 1


@dataclass
class Substitute:
    """S/pat/new/GP"""

    pattern: regex.AegisPattern
    new: str
    every: bool
    show: bool

    @classmethod
    def parse(cls, text: str, patterns: Patterns) -> Substitute:
        delimiter = text[:1]
        if not delimiter or delimiter.isspace():
            raise EditError('S needs a pattern: S/old/new/')
        source, i = until(text, 1, delimiter)
        new, i = until(text, i, delimiter)
        how = text[i:].strip().upper()
        if set(how) - set('GP'):
            raise EditError(f'"{text[i:].strip()}" - only G and P go after S/old/new/')
        pattern = patterns.get(source)
        try:
            regex.check_replacement(new, pattern)
        except regex.AegisRegexError as exc:
            raise EditError(str(exc)) from None
        return cls(pattern, new, 'G' in how, 'P' in how)

    def apply(self, line: str) -> tuple[str, bool] | None:
        """The changed line, which may have newlines in it, and whether it still
        ends where it did; without that, the next line joins it.  None: no match."""
        whole = '@n' in self.pattern.source  # it is about the end of the line too
        text, n = self.pattern.sub(self.new, line + '\n' * whole, 0 if self.every else 1)
        if not n:
            return None
        if whole:
            return (text[:-1], True) if text.endswith('\n') else (text, False)
        return text, True


# ------------------------------------------------------------------ ED
class Line:
    """A line of the buffer.  An object, so that G can find it again."""

    __slots__ = ('text',)

    def __init__(self, text: str) -> None:
        self.text = text


class Quit(Exception):
    """Q"""


class Editor:
    """The line editor.  ``source`` gives the lines typed, ``out`` takes what is printed."""

    SCREEN = 23

    def __init__(
        self,
        files: Files,
        source: Iterator[str],
        out: Callable[[str], None],
        counts: bool = True,
    ) -> None:
        self.files, self.source, self.out, self.counts = files, source, out, counts
        self.lines: list[Line] = []
        self.cur = 0
        self.name = ''
        self.changed = False
        self.warned = False  # Q has said once that something isn't written
        self.patterns = Patterns()
        self.screen = self.SCREEN
        self.in_global = False

    # -------------------------------------------------------------- lines
    def where(self, a: Address) -> int:
        if a.kind == 'n':
            n = a.n
        elif a.kind == '.':
            n = self.cur
        elif a.kind == '$':
            n = len(self.lines)
        else:
            n = self.search(a)
        n += a.offset
        if not 0 <= n <= len(self.lines):
            raise EditError('there is no such line')
        return n

    def search(self, a: Address) -> int:
        """From the next line (or the one before) round to this one again."""
        count = len(self.lines)
        step = 1 if a.kind == '/' else -1
        for k in range(1, count + 1):
            n = (self.cur - 1 + step * k) % count
            if a.pattern.search(self.lines[n].text):
                return n + 1
        raise EditError('no match')

    def addresses(self, text: str) -> tuple[list[int], str]:
        found, rest = parse_addresses(text, self.patterns)
        out = []
        for a, sep in found:
            out.append(self.where(a))
            if sep == ';':
                self.cur = out[-1]
        return out[-2:], rest

    def span(self, at: list[int], first: int | None = None, last: int | None = None):
        """The lines meant, as (from, to), or the usual ones for this command."""
        a, b = (
            (at[0], at[-1]) if at else (first or self.cur, last if last is not None else self.cur)
        )
        if a > b:
            raise EditError('the first line comes after the last')
        if a < 1:
            raise EditError('there is no such line')
        return a, b

    def put(self, after: int, texts: list[str]) -> None:
        self.lines[after:after] = [Line(s) for s in texts]
        self.cur = after + len(texts)
        self.changed = self.changed or bool(texts)

    def show(self, a: int, b: int) -> None:
        for line in self.lines[a - 1 : b]:
            self.out(line.text)
        self.cur = b

    def typed_text(self) -> list[str]:
        """The lines that go with A, C and I, up to one with only a period."""
        if self.in_global:
            raise EditError('A, C, I and Q can not be used with G and X')
        texts = []
        for line in self.source:
            if line == '.':
                break
            texts.append(line)
        return texts

    # -------------------------------------------------------------- commands
    def run(self) -> bool:
        """Until Q or the end of what is typed.  True if every command worked."""
        fine = True
        for line in self.source:
            try:
                self.do(line)
            except Quit:
                return fine
            except EditError as exc:
                fine = False
                self.out(f'?  {exc}')
        return fine

    def do(self, line: str) -> None:
        if line.startswith('#'):
            return
        at, rest = self.addresses(line)
        letter, rest = rest[:1].upper(), rest[1:]
        if letter != 'Q':
            self.warned = False
        if letter == '':
            n = at[-1] if at else self.cur + 1
            if not 1 <= n <= len(self.lines):
                raise EditError('there is no such line')
            self.show(n, n)
            return
        fn = _ED.get(letter)
        if fn is None:
            raise EditError(f'"{letter}" - not an ED command')
        fn(self, at, rest)

    def then_print(self, rest: str) -> None:
        """P after another command prints the line it ended on."""
        said = rest.strip().upper()
        if said not in ('', 'P'):
            raise EditError(f'"{rest.strip()}" - not understood')
        if said and self.lines:
            self.show(self.cur, self.cur)

    def append(self, at: list[int], rest: str) -> None:
        self._no_more(rest)
        self.put(at[-1] if at else self.cur, self.typed_text())

    def insert(self, at: list[int], rest: str) -> None:
        self._no_more(rest)
        n = at[-1] if at else self.cur
        texts = self.typed_text()
        self.put(max(0, n - 1), texts)
        if not texts:
            self.cur = n

    def change(self, at: list[int], rest: str) -> None:
        self._no_more(rest)
        a, b = self.span(at)
        texts = self.typed_text()
        self._cut(a, b)
        self.put(a - 1, texts)
        if not texts:
            self.cur = min(a, len(self.lines))

    def _no_more(self, rest: str) -> None:
        if rest.strip():
            raise EditError(f'"{rest.strip()}" - not understood')

    def _cut(self, a: int, b: int) -> list[Line]:
        gone = self.lines[a - 1 : b]
        del self.lines[a - 1 : b]
        self.changed = True
        return gone

    def delete(self, at: list[int], rest: str) -> None:
        a, b = self.span(at)
        self._cut(a, b)
        self.cur = min(a, len(self.lines))
        self.then_print(rest)

    def print(self, at: list[int], rest: str) -> None:
        self._no_more(rest)
        self.show(*self.span(at))

    def browse(self, at: list[int], rest: str) -> None:
        m = re.fullmatch(r'([+.-]?)\s*(\d*)\s*', rest)
        if m is None or m.group(2) == '0':
            raise EditError('say B, B- or B. and how many lines')
        if m.group(2):
            self.screen = int(m.group(2))
        n, size, here = at[-1] if at else self.cur, self.screen, self.cur
        first = {'-': n - size + 1, '.': n - size // 2}.get(m.group(1), n)
        last = n if m.group(1) == '-' else first + size - 1
        if not self.lines:
            raise EditError('there is no such line')
        self.show(max(1, first), min(len(self.lines), last))
        if m.group(1) == '.':
            self.cur = here

    def _to(self, rest: str) -> tuple[int, str]:
        here = self.cur
        to, rest = self.addresses(rest)
        self.cur = here
        if len(to) != 1:
            raise EditError('say after which line')
        return to[0], rest

    def copy(self, at: list[int], rest: str) -> None:
        a, b = self.span(at)
        to, rest = self._to(rest)
        self.put(to, [line.text for line in self.lines[a - 1 : b]])
        self.then_print(rest)

    def move(self, at: list[int], rest: str) -> None:
        a, b = self.span(at)
        to, rest = self._to(rest)
        if a <= to < b:
            raise EditError("lines can't be moved into themselves")
        gone = self._cut(a, b)
        if to >= b:
            to -= len(gone)
        self.lines[to:to] = gone  # the same lines still, for G
        self.cur = to + len(gone)
        self.then_print(rest)

    def substitute(self, at: list[int], rest: str) -> None:
        a, b = self.span(at)
        s = Substitute.parse(rest, self.patterns)
        n, last = a, 0
        for _ in range(b - a + 1):
            if n > len(self.lines):
                break  # joined to the one before
            hit = s.apply(self.lines[n - 1].text)
            if hit is None:
                n += 1
                continue
            text, ends = hit
            if not ends and n < len(self.lines):
                text += self.lines.pop(n).text
            first, *more = text.split('\n')
            self.lines[n - 1].text = first
            self.lines[n:n] = [Line(t) for t in more]
            last = n + len(more)
            n = last + 1
            self.changed = True
        if last:
            self.cur = last
            if s.show:
                self.show(last, last)
        elif not self.in_global:
            raise EditError('no match')

    def number(self, at: list[int], rest: str) -> None:
        here = self.cur
        n = at[-1] if at else here
        self.out(str(n))
        if rest.strip() and n:
            self.cur = n
            self.then_print(rest)
        self.cur = here

    # -------------------------------------------------------------- files
    def _name(self, rest: str) -> str:
        name = rest.strip() or self.name
        if not name:
            raise EditError('say which file')
        return name

    def _count(self, n: int) -> None:
        if self.counts:
            self.out(str(n))

    def edit(self, at: list[int], rest: str) -> None:
        name = self._name(rest)
        texts = self.files.read(name)
        self.name = name
        self.lines = [Line(s) for s in texts]
        self.cur = len(self.lines)
        self.changed = False
        self._count(self.cur)

    def filename(self, at: list[int], rest: str) -> None:
        if rest.strip():
            self.name = rest.strip()
        else:
            self.out(self.name)

    def read(self, at: list[int], rest: str) -> None:
        texts = self.files.read(self._name(rest))
        self.put(at[-1] if at else self.cur, texts)
        self._count(len(texts))

    def write(self, at: list[int], rest: str) -> None:
        name = self._name(rest)
        a, b = self.span(at, 1, len(self.lines)) if at or self.lines else (1, 0)
        self.files.write(name, [line.text for line in self.lines[a - 1 : b]])
        if b - a + 1 == len(self.lines) and not _BUFFER.fullmatch(name):
            self.changed = False
        self._count(b - a + 1)

    def quit(self, at: list[int], rest: str) -> None:
        if self.in_global:
            raise EditError('A, C, I and Q can not be used with G and X')
        if self.changed and not self.warned:
            self.warned = True
            raise EditError('the changes are not written.  W writes them, Q again leaves')
        raise Quit

    # -------------------------------------------------------------- many lines
    def each(self, at: list[int], rest: str, matching: bool = True) -> None:
        if self.in_global:
            raise EditError('G and X can not be used in one another')
        delimiter = rest[:1]
        if not delimiter or delimiter.isspace():
            raise EditError('say G/pattern/command')
        source, i = until(rest, 1, delimiter)
        pattern = self.patterns.get(source)
        commands = [rest[i:]]
        while commands[-1].endswith('@') and not commands[-1].endswith('@@'):
            commands[-1] = commands[-1][:-1]
            commands.append(next(self.source, ''))
        if not self.lines:
            return
        a, b = self.span(at, 1, len(self.lines))
        meant = [x for x in self.lines[a - 1 : b] if bool(pattern.search(x.text)) == matching]
        self.in_global = True
        try:
            place = a - 1
            for line in meant:
                found = self._find(line, place)
                if found is None:
                    continue  # a command for one before it deleted it
                place = found
                self.cur = found + 1
                for command in commands:
                    # an address alone, or nothing, prints: here that is the line itself
                    self.do(command.strip() or 'P')
        finally:
            self.in_global = False

    def _find(self, line: Line, near: int) -> int | None:
        """Its place in the buffer now, looking first where it most likely is."""
        for part in (range(near, len(self.lines)), range(min(near, len(self.lines)))):
            for i in part:
                if self.lines[i] is line:
                    return i
        return None

    def except_for(self, at: list[int], rest: str) -> None:
        self.each(at, rest, matching=False)


_ED = {
    'A': Editor.append,
    'B': Editor.browse,
    'C': Editor.change,
    'D': Editor.delete,
    'E': Editor.edit,
    'F': Editor.filename,
    'G': Editor.each,
    'I': Editor.insert,
    'K': Editor.copy,
    'M': Editor.move,
    'P': Editor.print,
    'Q': Editor.quit,
    'R': Editor.read,
    'S': Editor.substitute,
    'W': Editor.write,
    'X': Editor.except_for,
    '=': Editor.number,
}


# ------------------------------------------------------------------ EDSTR
@dataclass
class Passing:
    """A line of input on its way through, and what goes out with it."""

    text: str
    ends: bool = True  # False: the next line joins it
    gone: bool = False
    before: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)


@dataclass
class StreamCommand:
    where: list[Address]
    letter: str
    file: str = ''  # R and W
    text: list[str] = field(default_factory=list)  # A, C and I
    substitute: Substitute | None = None
    show: bool = False  # P after it


class Stream:
    """EDSTR.  The commands go one after another, each over all the lines it is for.
    Lines keep the numbers they came in with, and text that is added is not edited."""

    def __init__(self, files: Files) -> None:
        self.files = files
        self.patterns = Patterns()
        self.commands: list[StreamCommand] = []
        self.written: set[str] = set()

    def add(self, text: str, more: Iterator[str] | None = None) -> None:
        """Take in a command.  ``more``: the lines after it in a file of commands."""
        if text.startswith('#') or not text.strip():
            return
        found, rest = parse_addresses(text, self.patterns)
        if len(found) > 2:
            raise EditError('two addresses at most')
        where = [a for a, _ in found]
        if any(a.kind == '.' for a in where):
            raise EditError('. has no meaning here: every line is the current line in turn')
        c = StreamCommand(where, rest[:1].upper())
        rest = rest[1:]
        if c.letter == 'S':
            c.substitute = Substitute.parse(rest, self.patterns)
            c.show = c.substitute.show
        elif c.letter in ('R', 'W') and c.letter:
            c.file = rest.strip()
            if not c.file:
                raise EditError(f'{c.letter} needs a file')
        elif c.letter in ('A', 'C', 'I') and c.letter:
            if more is None:
                raise EditError(f'{c.letter} has text after it: put it in a file of commands (-F)')
            for line in more:
                if line == '.':
                    break
                c.text.append(line)
        elif c.letter in ('D', 'P', '=') and rest.strip().upper() in ('', 'P'):
            c.show = bool(rest.strip())
        else:
            raise EditError(f'"{text}" - not an EDSTR command')
        self.commands.append(c)

    def run(self, texts: list[str], quiet: bool = False) -> Iterator[str]:
        top = Passing('', gone=True)  # line 0: what is put before the first line
        lines = [top, *(Passing(s) for s in texts)]
        for c in self.commands:
            self.do(c, lines)
        for x in lines:
            yield from (s + '\n' for s in x.before)
            if not x.gone and not quiet:
                yield x.text + '\n' * (x.ends or x is lines[-1])
            yield from (s + '\n' for s in x.after)

    def do(self, c: StreamCommand, lines: list[Passing]) -> None:
        spans = list(self.spans(c, lines))
        if c.letter == 'W':
            texts = [
                lines[n].text
                for a, b in spans
                for n in range(max(a, 1), b + 1)
                if not lines[n].gone
            ]
            again = c.file in self.written  # a second W to a file adds to it, as sed's w does
            self.files.write(c.file, texts, append=again)
            self.written.add(c.file)
            return
        added = c.text
        if c.letter == 'R':
            added = self.files.read(c.file)
        for a, b in spans:
            for n in range(a, b + 1):
                self.one(c, lines[n], n, added, last=n == b)

    def one(self, c: StreamCommand, x: Passing, n: int, added: list[str], last: bool) -> None:
        if n == 0:
            if c.letter in ('A', 'R'):
                x.after += added
            return
        if x.gone:
            return
        if c.letter in ('A', 'R'):
            x.after += added
        elif c.letter == 'I':
            x.before += added
        elif c.letter in ('C', 'D'):
            x.gone = True
            if c.letter == 'C' and last:
                x.before += added  # in its place, in front of what A added
        elif c.letter == 'P':
            x.before.append(x.text)
        elif c.letter == '=':
            x.before.append(str(n))
        elif c.letter == 'S':
            hit = c.substitute.apply(x.text)
            if hit is None:
                return
            x.text, ends = hit
            x.ends = x.ends and ends
        if c.show and not x.gone:
            x.before.append(x.text)

    def spans(self, c: StreamCommand, lines: list[Passing]) -> Iterator[tuple[int, int]]:
        """Which lines the command is for, as (from, to)."""
        count = len(lines) - 1
        if not c.where:  # each line in turn is the current line
            yield from ((n, n) for n in range(1, count + 1))
            return
        first = self.places(c.where[0], lines)
        if len(c.where) == 1:
            yield from ((n, n) for n in first)
            return
        last = self.places(c.where[1], lines)
        done = 0
        for a in first:
            if a <= done:
                continue
            fixed = c.where[1].kind in 'n$'
            b = next((n for n in last if n >= a), a if fixed and last else count)
            yield a, b
            done = b

    @staticmethod
    def places(a: Address, lines: list[Passing]) -> list[int]:
        """Every line that an address stands for, in order."""
        count = len(lines) - 1
        if a.kind == 'n':
            hits = [a.n]
        elif a.kind == '$':
            hits = [count]
        else:
            hits = [n for n, x in enumerate(lines) if n and not x.gone and a.pattern.search(x.text)]
        return [n + a.offset for n in hits if 0 <= n + a.offset <= count]
