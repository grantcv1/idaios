"""The DM command language: splitting a line, key definition or script into commands.

``[point] NAME arguments``, separated by ``;`` or newlines.  A point is a line
number, ``+n``/``-n`` lines, ``$`` (the last line), ``[line,column]``,
``(x,y)`` on the screen, ``/pattern/`` or ``\\pattern\\``.  A point on its own
moves the cursor there.  ``@`` takes away the special meaning of the next
character, ``'...'`` quotes, and ``&'prompt'`` in a key definition or script
asks for input on the DM line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


class ScriptError(Exception):
    pass


@dataclass
class Point:
    kind: str  # 'line', 'rel', 'last', 'pos', 'screen', 'fwd', 'back'
    a: int | None = None
    b: int | None = None
    pattern: str = ''


@dataclass
class Command:
    name: str = ''  # upper case; '' for a point on its own
    point: Point | None = None
    args: list[str] = field(default_factory=list)
    options: list[str] = field(default_factory=list)  # upper case, with the '-'
    words: list[str] = field(default_factory=list)  # arguments and options as typed (CP)
    xy: tuple[int, int] | None = None  # a point on the screen, for the window commands
    asks: list[tuple[str, int, int]] = field(default_factory=list)  # unanswered & requests: the
    # prompt, and the answer's place in args and in words
    old: str | None = None  # S and SO: None means "not given"
    new: str | None = None
    kept: object = None  # what it has done already, if it had to wait for a node (waiting.py)


_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]*')
_PAIR = re.compile(r'\s*(\d*)\s*(?:,\s*(\d*)\s*)?')
_KE = re.compile(r'(?:^|(?<=[\s;]))ke(?=\s|;|$)', re.I)
_NUMBER = re.compile(r'-?(\d+\.?\d*|\.\d+)$')


def unescape(s: str) -> str:
    return re.sub(r'@(.)', r'\1', s, flags=re.S)


def strip_comments(text: str) -> str:
    """Drop ``#`` comments (at the start of a line or after a blank, outside quotes)."""
    out = []
    for line in text.split('\n'):
        quoted = False
        i = 0
        while i < len(line):
            c = line[i]
            if c == '@':
                i += 1
            elif c == "'":
                quoted = not quoted
            elif c == '#' and not quoted and (i == 0 or line[i - 1] in ' \t'):
                line = line[:i]
                break
            i += 1
        out.append(line)
    return '\n'.join(out)


def _delimited(s: str, i: int, d: str) -> tuple[str, int, bool]:
    """Text up to the delimiter ``d``: (text, next index, was it closed)."""
    out = []
    while i < len(s) and s[i] != '\n':
        c = s[i]
        if c == '@' and i + 1 < len(s):
            # the pattern keeps its own escapes; only @/ is for us
            out.append(d if s[i + 1] == d else s[i : i + 2])
            i += 2
            continue
        if c == d:
            return ''.join(out), i + 1, True
        out.append(c)
        i += 1
    return ''.join(out), i, False


def _skip(s: str, i: int, chars: str = ' \t') -> int:
    while i < len(s) and s[i] in chars:
        i += 1
    return i


def _point(s: str, i: int) -> tuple[Point | None, int]:
    c = s[i]
    if c in '/\\':
        pat, j, _ = _delimited(s, i + 1, c)
        return Point('fwd' if c == '/' else 'back', pattern=pat), j
    if c in '[(':
        end = ']' if c == '[' else ')'
        m = _PAIR.match(s, i + 1)
        if not m or s[m.end() : m.end() + 1] != end:
            raise ScriptError(f'a point looks like {c}12,5{end}')
        a, b = (int(g) if g else None for g in m.groups())
        return Point('pos' if c == '[' else 'screen', a, b), m.end() + 1
    if c == '$':
        return Point('last'), i + 1
    m = re.compile(r'[+-]?\d+').match(s, i)
    if m:
        return Point('rel' if c in '+-' else 'line', int(m.group())), m.end()
    return None, i


def next_command(s: str, i: int, prompts: bool = False) -> tuple[Command | None, int]:
    """Parse one command starting at ``i``: (command or None at the end, next index)."""
    i = _skip(s, i, ' \t\r\n;')
    if i >= len(s):
        return None, i
    cmd = Command()
    cmd.point, i = _point(s, i)
    i = _skip(s, i)
    if i >= len(s) or s[i] in ';\n':
        return cmd, i
    if s[i] == '=':
        cmd.name = '='
        return cmd, i + 1
    m = _NAME.match(s, i)
    if not m:
        raise ScriptError(f'"{s[i : i + 20].strip()}" - not a DM command')
    cmd.name = m.group().upper()
    i = m.end()
    if cmd.name in ('S', 'SO'):
        return _substitute(cmd, s, i)
    if cmd.name == 'KD':
        return _keydef(cmd, s, i)
    # ordinary arguments
    while True:
        i = _skip(s, i)
        if i >= len(s) or s[i] in ';\n':
            return cmd, i
        word: list[str] = []
        quoted = False
        while i < len(s) and s[i] not in ' \t;\n':
            c = s[i]
            if c == '@' and i + 1 < len(s):
                word.append(s[i + 1])
                quoted = True
                i += 2
            elif c == "'":
                quoted = True
                i += 1
                while i < len(s) and s[i] != "'":
                    if s[i] == '@' and i + 1 < len(s):
                        i += 1
                    word.append(s[i])
                    i += 1
                if i >= len(s):
                    raise ScriptError('a quote is not closed')
                i += 1
            elif c == '&' and prompts and not word:
                m = re.compile(r"&\s*'([^']*)'|&").match(s, i)
                assert m
                cmd.asks.append((m.group(1) or 'Input: ', len(cmd.args), len(cmd.words)))
                i = m.end()
                break
            else:
                word.append(c)
                i += 1
        else:
            w = ''.join(word)
            cmd.words.append(w)
            if w.startswith('-') and len(w) > 1 and not quoted and not _NUMBER.match(w):
                cmd.options.append(w.upper())
            else:
                cmd.args.append(w)


def _substitute(cmd: Command, s: str, i: int) -> tuple[Command, int]:
    i = _skip(s, i)
    if i >= len(s) or s[i] != '/':
        return cmd, i
    first, i, closed = _delimited(s, i + 1, '/')
    if not closed:
        cmd.new = first
        return cmd, i
    j = _skip(s, i)
    if j >= len(s) or s[j] in ';\n':  # S/new/: the last substitution's pattern
        cmd.new = first
        return cmd, i
    cmd.old = first
    cmd.new, i, _ = _delimited(s, i, '/')
    return cmd, i


def _keydef(cmd: Command, s: str, i: int) -> tuple[Command, int]:
    i = _skip(s, i)
    if i < len(s) and s[i] == "'":
        j = s.find("'", i + 2)  # so ''' names the quote key
        if j < 0:
            raise ScriptError('a quote is not closed')
        cmd.args.append(s[i + 1 : j])
        i = j + 1
    else:
        m = re.compile(r'[^\s;]+').match(s, i)
        if not m:
            raise ScriptError('KD needs a key name')
        cmd.args.append(m.group())
        i = m.end()
    m = _KE.search(s, i)
    if m:
        cmd.args.append(unescape(s[i : m.start()].strip().rstrip(';')))
        return cmd, m.end()
    if _skip(s, i, ' \t;') < len(s) and s[_skip(s, i, ' \t;')] != '\n':
        raise ScriptError('a key definition ends with KE')
    return cmd, i


def escape_definition(text: str) -> str:
    """Write a definition so that reading it back in a script gives it again."""
    text = text.replace('@', '@@').replace('#', '@#')
    return re.sub(r'(?i)((?:^|(?<=[\s;]))ke);', r'\1@;', text)
