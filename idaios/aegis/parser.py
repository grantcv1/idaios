"""Lexer and parser for the Aegis command language.

Syntax handled here (written from the 1987 manuals' descriptions):

``cmd arg -opt``     a command; ``;`` or a newline ends it
``a | b``            pipe;  ``cmd &`` runs in the background
``< > >> <? >? >>?`` redirect standard input/output, ``?`` for error streams
``<<!`` ... ``!``    in-line data: the lines up to one holding only the
                     delimiter become standard input (``<<?`` error input)
``'text'``           quoted, nothing inside is special
``"text"``           quoted, but ``^1``, ``^name`` and ``@`` escapes still work
``@x``               escape: ``x`` loses any special meaning; ``@`` at the end
                     of a line continues the command on the next line
``# ...``            comment (at the start of a word)
``^1 ^*``            script parameters
``^name``            a shell variable (the shell puts it in only after EON,
                     or where an expression is expected)
``^"cmd"`` ``^'cmd'``  the output of a command (an active function), likewise
``((expr))``         an expression: arithmetic, comparison, logic
``(a b c)``          a group of names, for derived names (``cpf (a b) =.bak``)
``name := value``    set a variable

Control statements:
``IF cond THEN ... [ELSE ...] ENDIF``
``WHILE cond DO ... ENDDO``
``FOR v := 1 TO 10 [BY 2] ... ENDFOR`` and ``FOR v IN words [BY WORD|LINE|CHAR] ... ENDFOR``
"""

from __future__ import annotations

from collections.abc import Container
from dataclasses import dataclass, field


class Incomplete(Exception):
    """The text ends in the middle of a command (open quote, IF without ENDIF...)."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


class ParseError(Exception):
    pass


# --------------------------------------------------------------------------
# Words


@dataclass
class Seg:
    kind: str  # 'lit' | 'var' | 'cmd' | 'expr'
    text: str
    quoted: bool = False
    raw: str = ''  # for 'lit': the text with @ escapes kept; 'var', 'cmd': as typed


@dataclass
class Word:
    segs: list[Seg] = field(default_factory=list)
    group: list[Word] | None = None

    def plain(self) -> str | None:
        """The word's text if it is one unquoted literal, else None."""
        if (
            self.group is None
            and len(self.segs) == 1
            and self.segs[0].kind == 'lit'
            and not self.segs[0].quoted
        ):
            return self.segs[0].text
        return None

    def keyword(self) -> str | None:
        p = self.plain()
        return p.upper() if p is not None else None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        if self.group is not None:
            return '(' + ' '.join(map(repr, self.group)) + ')'
        return ''.join(s.text if s.kind == 'lit' else f'<{s.kind}:{s.text}>' for s in self.segs)


@dataclass
class Tok:
    kind: str  # 'word' | 'op' | 'nl'
    value: object = None


_REDIRS = ('>>?', '<<?', '<<', '>>', '>?', '<?', '>', '<')
_NAME_START = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$')
_NAME_CHARS = _NAME_START | set('0123456789')
_SPECIAL_RAW = set('?%*[]{}=@~\\')
_SHELL_SPECIAL = set(' \t;|<>()\'"^#&@')


def raw_escape(text: str) -> str:
    return ''.join('@' + c if c in _SPECIAL_RAW else c for c in text)


class _Lexer:
    """Cuts source text into tokens.  ``at`` is the place reached in ``src``."""

    def __init__(self, src: str) -> None:
        self.src = src
        self.at = 0
        self.toks: list[Tok] = []
        # (delimiter, segment to fill) of in-line data that starts on the next line
        self.heredocs: list[tuple[str, Seg]] = []

    def peek(self, ahead: int = 0) -> str:
        """The character here, or further on; '' past the end."""
        return self.src[self.at + ahead : self.at + ahead + 1]

    def take_while(self, chars: Container[str], start: int) -> str:
        """The run of ``chars`` from ``start``, which is then behind us."""
        end = start
        while end < len(self.src) and self.src[end] in chars:
            end += 1
        self.at = end
        return self.src[start:end]

    def take_until(self, char: str, start: int) -> str:
        """What is between ``start`` and ``char``, which are then behind us."""
        end = self.src.find(char, start)
        if end < 0:
            raise Incomplete('unclosed quote')
        self.at = end + 1
        return self.src[start:end]

    # ------------------------------------------------------------- words
    def word(self, stop: str = '') -> Word:
        """Read a word, up to a blank, an operator or one of ``stop``.  It has no
        segments if there is none here."""
        w = Word()
        lit: list[str] = []
        raw: list[str] = []

        def flush() -> None:
            if lit:
                w.segs.append(Seg('lit', ''.join(lit), False, ''.join(raw)))
                lit.clear()
                raw.clear()

        while (c := self.peek()) and c not in ' \t\n;|<>' and c not in stop:
            if c == '@':
                e = self.peek(1)
                if not e:
                    raise Incomplete('line ends with @')
                self.at += 2
                if e == '\n':
                    break
                # "@" hides a shell special character.  Before anything else it
                # is kept, so pattern escapes such as @t and @1 reach FPAT/CHPAT.
                lit.append(e if e in _SHELL_SPECIAL else '@' + e)
                raw.append('@' + e)
                continue
            segs = self.special(c)
            if segs:
                flush()
                w.segs += segs
            else:
                lit.append(c)
                raw.append(c)
                self.at += 1
        flush()
        return w

    def special(self, c: str) -> list[Seg]:
        """The segments of the quotation, expression or ``^`` that begins here, if one does."""
        if c == '(' and self.peek(1) == '(':
            return [self.expression()]
        if c == "'":
            return [_quoted(self.take_until("'", self.at + 1))]
        if c == '"':
            return self.double_quoted()
        if c == '^':
            seg = self.caret()
            return [seg] if seg else []
        return []

    def expression(self) -> Seg:
        """At ``((``: read through the ``))`` that closes it."""
        depth = 0
        for end in range(self.at, len(self.src)):
            if self.src[end] == '(':
                depth += 1
            elif self.src[end] == ')':
                depth -= 1
                if depth == 0:
                    seg = Seg('expr', self.src[self.at + 2 : end - 1])
                    self.at = end + 1
                    return seg
        raise Incomplete('expression has no closing ))')

    def double_quoted(self) -> list[Seg]:
        """At a ``"``: read the quotation, in which ``^`` and ``@`` still work."""
        segs: list[Seg] = []
        text: list[str] = []
        self.at += 1
        while (c := self.peek()) != '"':
            if not c:
                raise Incomplete('unclosed quote')
            e = self.peek(1)
            if c == '@' and e:
                text.append(e if e in '"^@' else '@' + e)
                self.at += 2
                continue
            seg = self.caret() if c == '^' else None
            if seg is None:
                text.append(c)
                self.at += 1
                continue
            if text:
                segs.append(_quoted(''.join(text)))
                text.clear()
            segs.append(seg)
        self.at += 1
        return [*segs, _quoted(''.join(text))]

    def caret(self) -> Seg | None:
        """At a ``^``: read a variable or active function, or return None."""
        start = self.at
        c = self.peek(1)
        if not c:
            return None
        if c in '"\'':
            text = self.take_until(c, start + 2)
            return Seg('cmd', text, raw=self.src[start : self.at])
        if c == '*':
            self.at += 2
            return Seg('var', '*', raw='^*')
        if c.isdigit():
            end = start + 1
            while self.src[end : end + 1].isdigit():
                end += 1
            self.at = end
            return Seg('var', self.src[start + 1 : end], raw=self.src[start:end])
        if c in _NAME_START:
            name = self.take_while(_NAME_CHARS, start + 1)
            return Seg('var', name, raw='^' + name)
        return None

    def group(self) -> Word:
        """At a ``(``: read a group of names, ``(a b c)``."""
        self.at += 1
        members: list[Word] = []
        while True:
            self.take_while(' \t', self.at)
            c = self.peek()
            if not c:
                raise Incomplete('unclosed (')
            if c == ')':
                self.at += 1
                break
            if c == '\n':
                raise ParseError('name group ( ... ) must be on one line')
            before = self.at
            w = self.word(')')
            if w.segs:
                members.append(w)
            elif self.at == before:  # not even an @ that continues the line
                raise ParseError(f'unexpected {c!r} in name group')
        # A group may be followed directly by more word text: (a b).bak
        tail = self.word()
        if tail.segs:
            members = [Word(m.segs + tail.segs) for m in members]
        return Word(group=members)

    # ------------------------------------------------------------- in-line data
    def heredoc(self, op: str) -> None:
        """After ``<<`` or ``<<?``: read the delimiter.  The data comes later."""
        self.take_while(' \t', self.at)
        start = self.at
        while self.peek() and self.peek() not in ' \t\n;':
            self.at += 1
        delim = self.src[start : self.at]
        if not delim:
            raise ParseError(f'{op} needs a delimiter, as in <<! or << /')
        seg = Seg('here', '', True)
        self.toks.append(Tok('word', Word([seg])))
        self.heredocs.append((delim, seg))

    def fill_heredocs(self) -> None:
        """At the start of a line: read the data of each ``<<`` on the line before,
        up to a line that holds only its delimiter."""
        for delim, seg in self.heredocs:
            body: list[str] = []
            while True:
                if self.at >= len(self.src):
                    raise Incomplete(f'in-line data has no closing {delim}')
                line, _, _ = self.src[self.at :].partition('\n')
                self.at = min(self.at + len(line) + 1, len(self.src))
                if line.strip() == delim:
                    break
                body.append(line + '\n')
            seg.text = ''.join(body)
        self.heredocs = []

    # ------------------------------------------------------------- everything
    def operator(self) -> str:
        """The operator that begins here ('' if none does), which is then behind us."""
        c = self.peek()
        op = ''
        if c in (';', '|') or (c == '&' and self.peek(1) in ('', ' ', '\t', '\n', ';')):
            op = c
        elif c in ('<', '>'):
            op = next(r for r in _REDIRS if self.src.startswith(r, self.at))
        self.at += len(op)
        return op

    def tokens(self) -> list[Tok]:
        while c := self.peek():
            if c in ' \t\r':
                self.at += 1
            elif c == '\n':
                self.toks.append(Tok('nl'))
                self.at += 1
                self.fill_heredocs()
            elif c == '@' and self.peek(1) == '\n':
                self.at += 2
            elif c == '#':
                end = self.src.find('\n', self.at)
                self.at = len(self.src) if end < 0 else end
            elif op := self.operator():
                self.toks.append(Tok('op', op))
                if op in ('<<', '<<?'):
                    self.heredoc(op)
            elif c == '(' and self.peek(1) != '(':
                self.toks.append(Tok('word', self.group()))
            else:
                w = self.word()
                if w.segs:
                    self.toks.append(Tok('word', w))
                elif self.peek() and self.peek() not in ' \t\n;|<>':
                    raise ParseError(f'unexpected character {self.peek()!r}')
        if self.heredocs:
            raise Incomplete(f'in-line data has no closing {self.heredocs[0][0]}')
        return self.toks


def _quoted(text: str) -> Seg:
    return Seg('lit', text, True, raw_escape(text))


def lex(src: str) -> list[Tok]:
    return _Lexer(src).tokens()


# --------------------------------------------------------------------------
# Statements


@dataclass
class Simple:
    words: list[Word] = field(default_factory=list)
    redirs: list[tuple[str, Word]] = field(default_factory=list)


@dataclass
class Pipeline:
    cmds: list[Simple]
    background: bool = False


@dataclass
class If:
    cond: Pipeline
    then: list
    else_: list


@dataclass
class While:
    cond: Pipeline
    body: list


@dataclass
class For:
    spec: list[Word]
    body: list


_BLOCK_KEYWORDS = {'IF', 'WHILE', 'FOR', 'ELSE', 'ENDIF', 'ENDDO', 'ENDFOR', 'THEN', 'DO'}


def _pipelines(toks: list[Tok]) -> list[Pipeline]:
    out: list[Pipeline] = []
    cur = Simple()
    pipe: list[Simple] = []
    i = 0

    def end_cmd(background: bool = False) -> None:
        nonlocal cur, pipe
        if cur.words or cur.redirs:
            pipe.append(cur)
        elif pipe:
            raise ParseError('pipe with nothing after it')
        if pipe:
            out.append(Pipeline(pipe, background))
        cur = Simple()
        pipe = []

    while i < len(toks):
        t = toks[i]
        if t.kind == 'word':
            cur.words.append(t.value)  # type: ignore[arg-type]
        elif t.kind == 'nl' or (t.kind == 'op' and t.value == ';'):
            end_cmd()
        elif t.value == '&':
            end_cmd(background=True)
        elif t.value == '|':
            if not cur.words:
                raise ParseError('pipe with no command before it')
            pipe.append(cur)
            cur = Simple()
        else:  # redirection
            if i + 1 >= len(toks) or toks[i + 1].kind != 'word':
                raise ParseError(f'{t.value} needs a file name')
            cur.redirs.append((t.value, toks[i + 1].value))  # type: ignore[arg-type]
            i += 1
        i += 1
    if pipe and not cur.words:
        raise Incomplete('pipe at end of line')
    end_cmd()
    return out


_ENDERS = ('ELSE', 'ENDIF', 'ENDDO', 'ENDFOR')


def _split_enders(pipes: list[Pipeline]) -> list[Pipeline]:
    """Inside an open block, ELSE/ENDIF/ENDDO/ENDFOR end a command even without ``;``.

    So ``if eqs a b then args yes else args no endif`` works on one line.
    """
    out: list[Pipeline] = []
    depth = 0
    for p in pipes:
        parts = [p]
        if len(p.cmds) == 1:
            words = p.cmds[0].words
            kw0 = words[0].keyword() if words else None
            if kw0 in ('IF', 'WHILE', 'FOR'):
                depth += 1
            cut = [j for j, w in enumerate(words) if j > 0 and w.keyword() in _ENDERS]
            if cut and (depth > 0):
                parts = []
                start = 0
                for j in [*cut, len(words)]:
                    if j > start:
                        parts.append(
                            Pipeline(
                                [
                                    Simple(
                                        words[start:j], p.cmds[0].redirs if j == len(words) else []
                                    )
                                ],
                                p.background if j == len(words) else False,
                            )
                        )
                    start = j
        for q in parts:
            kw = q.cmds[0].words[0].keyword() if q.cmds[0].words else None
            if q is not p and kw in ('IF', 'WHILE', 'FOR'):
                depth += 1
            if kw in ('ENDIF', 'ENDDO', 'ENDFOR'):
                depth = max(0, depth - 1)
            out.append(q)
    return out


def _items(pipes: list[Pipeline]) -> list:
    """Turn pipelines into a flat item list with block markers split out."""
    items: list = []
    for p in _split_enders(pipes):
        first = p.cmds[0]
        kw = first.words[0].keyword() if first.words else None
        if kw in ('IF', 'WHILE'):
            want = 'THEN' if kw == 'IF' else 'DO'
            last = p.cmds[-1]
            k = next(
                (
                    j
                    for j, w in enumerate(last.words)
                    if w.keyword() == want and not (last is first and j == 0)
                ),
                None,
            )
            cond_cmds = [Simple(c.words[:], c.redirs[:]) for c in p.cmds]
            cond_cmds[0].words = cond_cmds[0].words[1:]
            rest: Pipeline | None = None
            if k is not None:
                off = 1 if last is first else 0
                tail_words = cond_cmds[-1].words[k - off + 1 :]
                cond_cmds[-1].words = cond_cmds[-1].words[: k - off]
                if tail_words:
                    rest = Pipeline([Simple(tail_words, cond_cmds[-1].redirs)], p.background)
                    cond_cmds[-1].redirs = []
            if not cond_cmds[0].words:
                raise ParseError(f'{kw} needs a condition')
            items.append((kw, Pipeline(cond_cmds), k is not None))
            if rest:
                items.append(rest)
            continue
        if kw == 'FOR':
            if len(p.cmds) > 1:
                raise ParseError('FOR cannot be piped')
            items.append(('FOR', first.words[1:]))
            continue
        if kw in ('ELSE', 'ENDIF', 'ENDDO', 'ENDFOR', 'THEN', 'DO'):
            items.append((kw,))
            tail = first.words[1:]
            if tail or len(p.cmds) > 1:
                items.append(Pipeline([Simple(tail, first.redirs), *p.cmds[1:]], p.background))
            continue
        items.append(p)
    return items


def parse(src: str) -> list:
    """Parse source text into a list of statements.

    Raises :class:`Incomplete` if more lines are needed.
    """
    items = _items(_pipelines(lex(src)))
    pos = 0

    def is_marker(it, *names: str) -> bool:
        return isinstance(it, tuple) and it[0] in names

    def seq(terms: tuple[str, ...]) -> tuple[list, str | None]:
        nonlocal pos
        body: list = []
        while pos < len(items):
            it = items[pos]
            if is_marker(it, *terms):
                pos += 1
                return body, it[0]
            pos += 1
            if isinstance(it, Pipeline):
                body.append(it)
            elif it[0] in ('IF', 'WHILE'):
                kw, cond, has_kw = it
                want = 'THEN' if kw == 'IF' else 'DO'
                if not has_kw:
                    if pos >= len(items):
                        raise Incomplete(f'{kw} without {want}')
                    if not is_marker(items[pos], want):
                        raise ParseError(f'{kw} needs {want}')
                    pos += 1
                if kw == 'IF':
                    then, t = seq(('ELSE', 'ENDIF'))
                    if t is None:
                        raise Incomplete('IF without ENDIF')
                    els: list = []
                    if t == 'ELSE':
                        els, t2 = seq(('ENDIF',))
                        if t2 is None:
                            raise Incomplete('IF without ENDIF')
                    body.append(If(cond, then, els))
                else:
                    b, t = seq(('ENDDO',))
                    if t is None:
                        raise Incomplete('WHILE without ENDDO')
                    body.append(While(cond, b))
            elif it[0] == 'FOR':
                b, t = seq(('ENDFOR',))
                if t is None:
                    raise Incomplete('FOR without ENDFOR')
                body.append(For(it[1], b))
            else:
                raise ParseError(f'{it[0]} without a matching statement')
        return body, None

    body, _t = seq(())
    return body
