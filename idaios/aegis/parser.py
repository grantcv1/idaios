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
    group: list['Word'] | None = None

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


def lex(src: str) -> list[Tok]:
    toks: list[Tok] = []
    i = 0
    n = len(src)

    def read_word(stop: str) -> tuple[Word, int]:
        nonlocal i
        w = Word()
        lit: list[str] = []
        raw: list[str] = []

        def flush(quoted: bool = False) -> None:
            if lit or raw:
                w.segs.append(Seg('lit', ''.join(lit), quoted, ''.join(raw)))
                lit.clear()
                raw.clear()

        # An expression ((...)) as a whole word or part of one.
        while i < n:
            c = src[i]
            if c in ' \t\n;|<>' or c in stop:
                break
            if c == '@':
                if i + 1 >= n:
                    raise Incomplete('line ends with @')
                if src[i + 1] == '\n':
                    i += 2
                    break
                e = src[i + 1]
                # "@" hides a shell special character.  Before anything else it
                # is kept, so pattern escapes such as @t and @1 reach FPAT/CHPAT.
                lit.append(e if e in _SHELL_SPECIAL else '@' + e)
                raw.append('@' + e)
                i += 2
                continue
            if c == '(' and src.startswith('((', i):
                flush()
                depth = 0
                j = i
                while j < n:
                    if src[j] == '(':
                        depth += 1
                    elif src[j] == ')':
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                if j >= n:
                    raise Incomplete('expression has no closing ))')
                w.segs.append(Seg('expr', src[i + 2 : j - 1]))
                i = j + 1
                continue
            if c == "'":
                flush()
                j = src.find("'", i + 1)
                if j < 0:
                    raise Incomplete('unclosed quote')
                text = src[i + 1 : j]
                w.segs.append(Seg('lit', text, True, raw_escape(text)))
                i = j + 1
                continue
            if c == '"':
                flush()
                i += 1
                buf: list[str] = []
                while True:
                    if i >= n:
                        raise Incomplete('unclosed quote')
                    d = src[i]
                    if d == '"':
                        i += 1
                        break
                    if d == '@' and i + 1 < n:
                        e = src[i + 1]
                        buf.append(e if e in '"^@' else '@' + e)
                        i += 2
                        continue
                    if d == '^':
                        seg = _read_caret()
                        if seg is not None:
                            if buf:
                                t = ''.join(buf)
                                w.segs.append(Seg('lit', t, True, raw_escape(t)))
                                buf.clear()
                            w.segs.append(seg)
                            continue
                    buf.append(d)
                    i += 1
                t = ''.join(buf)
                w.segs.append(Seg('lit', t, True, raw_escape(t)))
                continue
            if c == '^':
                seg = _read_caret()
                if seg is not None:
                    flush()
                    w.segs.append(seg)
                    continue
            lit.append(c)
            raw.append(c)
            i += 1
        flush()
        return w, i

    def _read_caret() -> Seg | None:
        """At a ``^``: read a variable or active function, or return None."""
        nonlocal i
        if i + 1 >= n:
            return None
        d = src[i + 1]
        if d in '"\'':
            j = src.find(d, i + 2)
            if j < 0:
                raise Incomplete('unclosed quote')
            seg = Seg('cmd', src[i + 2 : j], raw=src[i : j + 1])
            i = j + 1
            return seg
        if d.isdigit():
            j = i + 1
            while j < n and src[j].isdigit():
                j += 1
            seg = Seg('var', src[i + 1 : j], raw=src[i:j])
            i = j
            return seg
        if d == '*':
            i += 2
            return Seg('var', '*', raw='^*')
        if d in _NAME_START:
            j = i + 1
            while j < n and src[j] in _NAME_CHARS:
                j += 1
            seg = Seg('var', src[i + 1 : j], raw=src[i:j])
            i = j
            return seg
        return None

    heredocs: list[tuple[str, Seg]] = []  # (delimiter, segment to fill) waiting for the next line

    while i < n:
        c = src[i]
        if c in ' \t\r':
            i += 1
            continue
        if c == '\n':
            toks.append(Tok('nl'))
            i += 1
            # In-line data (<< or <<?) starts on the next line and runs up to a
            # line holding only the delimiter.
            for delim, seg in heredocs:
                body: list[str] = []
                while True:
                    if i >= n:
                        raise Incomplete(f'in-line data has no closing {delim}')
                    j = src.find('\n', i)
                    line = src[i:] if j < 0 else src[i:j]
                    i = n if j < 0 else j + 1
                    if line.strip() == delim:
                        break
                    body.append(line + '\n')
                seg.text = ''.join(body)
            heredocs = []
            continue
        if c == '@' and i + 1 < n and src[i + 1] == '\n':
            i += 2
            continue
        if c == '@' and i + 1 >= n:
            raise Incomplete('line ends with @')
        if c == '#':
            j = src.find('\n', i)
            i = n if j < 0 else j
            continue
        if c == ';':
            toks.append(Tok('op', ';'))
            i += 1
            continue
        if c == '|':
            toks.append(Tok('op', '|'))
            i += 1
            continue
        if c == '&' and (i + 1 >= n or src[i + 1] in ' \t\n;'):
            toks.append(Tok('op', '&'))
            i += 1
            continue
        if c in '<>':
            for op in _REDIRS:
                if src.startswith(op, i):
                    toks.append(Tok('op', op))
                    i += len(op)
                    break
            if op in ('<<', '<<?'):
                while i < n and src[i] in ' \t':
                    i += 1
                j = i
                while j < n and src[j] not in ' \t\n;':
                    j += 1
                delim = src[i:j]
                if not delim:
                    raise ParseError(f'{op} needs a delimiter, as in <<! or << /')
                i = j
                seg = Seg('here', '', True)
                toks.append(Tok('word', Word([seg])))
                heredocs.append((delim, seg))
            continue
        if c == '(' and not src.startswith('((', i):
            # A group of names: (a b c)
            i += 1
            members: list[Word] = []
            while True:
                while i < n and src[i] in ' \t':
                    i += 1
                if i >= n:
                    raise Incomplete('unclosed (')
                if src[i] == ')':
                    i += 1
                    break
                if src[i] == '\n':
                    raise ParseError('name group ( ... ) must be on one line')
                w, i = read_word(')')
                if not w.segs:
                    raise ParseError(f'unexpected {src[i]!r} in name group')
                members.append(w)
            # A group may be followed directly by more word text: (a b).bak
            tail, i = read_word('')
            g = Word(group=members)
            if tail.segs:
                g.group = [Word(m.segs + tail.segs) for m in members]
            toks.append(Tok('word', g))
            continue
        w, i = read_word('')
        if w.segs:
            toks.append(Tok('word', w))
        elif i < n and src[i] not in ' \t\n;|<>':
            raise ParseError(f'unexpected character {src[i]!r}')
    if heredocs:
        raise Incomplete(f'in-line data has no closing {heredocs[0][0]}')
    return toks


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
                for j in cut + [len(words)]:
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
                items.append(Pipeline([Simple(tail, first.redirs)] + p.cmds[1:], p.background))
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

    body, t = seq(())
    return body
