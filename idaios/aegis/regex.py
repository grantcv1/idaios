"""Aegis regular expressions, translated to Python's ``re``.

This is the one translator shared by every IdaiOS command that takes a
pattern: FPAT and CHPAT, and the DM's searches and S/SO.
It is written from the behaviour described in the 1987 Command Reference,
not from any Apollo source.

Aegis pattern notation
----------------------
``%``       at the very start: the start of a line (elsewhere a plain ``%``)
``$``       at the very end: the end of a line (elsewhere a plain ``$``)
``?``       any one character except newline
``*``       zero or more of the item just before it (a closure); ``?*`` is
            "anything".  A ``*`` with nothing before it is a plain ``*``.
``[abc]``   a character class; ``[a-z]`` ranges; ``[~abc]`` a negated class.
            Inside a class ``% $ ? *`` are ordinary characters.
``{...}``   a tagged group, numbered 1-9 from the left
``@``       escape: ``@n`` newline, ``@t`` tab, ``@f`` form feed, and ``@x``
            for any other ``x`` means a literal ``x``

Replacement notation (CHPAT, S, SO)
-----------------------------------
``&``       the whole matched text (``@&`` is a plain ampersand)
``@1..@9``  the text of a tagged group
``@n @t @f`` newline, tab, form feed;  ``@x`` a literal ``x``

A closure never matches a newline, so negated classes exclude newline too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "AegisRegexError",
    "translate",
    "compile",
    "AegisPattern",
    "expand_replacement",
    "check_replacement",
]


class AegisRegexError(ValueError):
    """Raised for a pattern Aegis would reject (bad class, unbalanced tag...)."""


_ESCAPES = {"n": "\n", "t": "\t", "f": "\f"}
_MAX_TAGS = 9


def _class_char_kind(c: str) -> str:
    if c.isdigit():
        return "digit"
    if c.islower():
        return "lower"
    if c.isupper():
        return "upper"
    return "other"


def _escape_in_class(c: str) -> str:
    if c in "\\]^-[":
        return "\\" + c
    if c == "\n":
        return "\\n"
    if c == "\t":
        return "\\t"
    if c == "\f":
        return "\\f"
    return c


def _parse_class(pat: str, i: int) -> tuple[str, int]:
    """Parse a class starting just after ``[``. Return (python, next index)."""
    negate = False
    if i < len(pat) and pat[i] == "~":
        negate = True
        i += 1
    items: list[str] = []
    # Each entry in ``chars`` is (char, was_escaped)
    chars: list[tuple[str, bool]] = []
    closed = False
    while i < len(pat):
        c = pat[i]
        if c == "]":
            closed = True
            i += 1
            break
        if c == "@":
            if i + 1 >= len(pat):
                raise AegisRegexError("pattern ends with an escape character")
            e = pat[i + 1]
            chars.append((_ESCAPES.get(e, e), True))
            i += 2
            continue
        chars.append((c, False))
        i += 1
    if not closed:
        raise AegisRegexError("character class has no closing ]")
    if not chars:
        raise AegisRegexError("empty character class")
    k = 0
    while k < len(chars):
        c, esc = chars[k]
        is_range = (
            k + 2 < len(chars)
            and chars[k + 1] == ("-", False)
        )
        if is_range:
            hi, _ = chars[k + 2]
            if _class_char_kind(c) != _class_char_kind(hi) or _class_char_kind(c) == "other":
                raise AegisRegexError(f"bad range in character class: {c}-{hi}")
            if ord(hi) < ord(c):
                raise AegisRegexError(f"backwards range in character class: {c}-{hi}")
            items.append(_escape_in_class(c) + "-" + _escape_in_class(hi))
            k += 3
            continue
        items.append(_escape_in_class(c))
        k += 1
    body = "".join(items)
    if negate:
        return "[^" + body + "\\n]", i
    return "[" + body + "]", i


def translate(pattern: str) -> str:
    """Translate an Aegis pattern into Python ``re`` syntax.

    Tagged groups ``{...}`` become numbered capture groups in the same order,
    so ``@1`` in a replacement is ``group(1)``.
    """
    if pattern == "":
        raise AegisRegexError("empty pattern")
    out: list[str] = []
    # ``atoms`` holds the index in ``out`` where each closable item starts,
    # or None for items a following ``*`` may not apply to.
    last_atom: int | None = None
    open_tags: list[int] = []  # index in ``out`` where each open group starts
    tag_count = 0
    i = 0
    n = len(pattern)

    if pattern[0] == "%":
        out.append("^")
        i = 1

    while i < n:
        c = pattern[i]
        if c == "$" and i == n - 1:
            out.append(r"(?=\n|\Z)")
            last_atom = None
            i += 1
            continue
        if c == "?":
            last_atom = len(out)
            out.append(r"[^\n]")
            i += 1
            continue
        if c == "*":
            if last_atom is None:
                last_atom = len(out)
                out.append(re.escape("*"))
            else:
                # Wrap a multi-piece atom (a closed group) so * applies to all of it.
                if last_atom < len(out) - 1:
                    piece = "".join(out[last_atom:])
                    del out[last_atom:]
                    out.append(piece)
                out.append("*")
                last_atom = None
            i += 1
            continue
        if c == "[":
            cls, i = _parse_class(pattern, i + 1)
            last_atom = len(out)
            out.append(cls)
            continue
        if c == "{":
            tag_count += 1
            if tag_count > _MAX_TAGS:
                raise AegisRegexError("more than 9 tagged expressions")
            open_tags.append(len(out))
            out.append("(")
            last_atom = None
            i += 1
            continue
        if c == "}":
            if not open_tags:
                raise AegisRegexError("} without a matching {")
            start = open_tags.pop()
            out.append(")")
            last_atom = start
            i += 1
            continue
        if c == "@":
            if i + 1 >= n:
                raise AegisRegexError("pattern ends with an escape character")
            e = pattern[i + 1]
            last_atom = len(out)
            out.append(re.escape(_ESCAPES.get(e, e)))
            i += 2
            continue
        last_atom = len(out)
        out.append(re.escape(c))
        i += 1

    if open_tags:
        raise AegisRegexError("{ without a matching }")
    return "".join(out)


def expand_replacement(repl: str, m: re.Match[str]) -> str:
    """Build the replacement text for one match."""
    out: list[str] = []
    i = 0
    n = len(repl)
    while i < n:
        c = repl[i]
        if c == "&":
            out.append(m.group(0))
            i += 1
        elif c == "@" and i + 1 < n:
            e = repl[i + 1]
            if e.isdigit() and e != "0":
                g = int(e)
                if g > (m.re.groups or 0):
                    raise AegisRegexError(f"@{g} refers to a tag the pattern does not have")
                out.append(m.group(g) or "")
            else:
                out.append(_ESCAPES.get(e, e))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


@dataclass
class AegisPattern:
    """A compiled Aegis pattern."""

    source: str
    regex: re.Pattern[str]

    def search(self, text: str, pos: int = 0) -> re.Match[str] | None:
        return self.regex.search(text, pos)

    def finditer(self, text: str):
        return self.regex.finditer(text)

    def sub(self, repl: str, text: str, count: int = 0) -> tuple[str, int]:
        """Replace matches; return (new text, number of replacements)."""
        # Validate the replacement up front so errors surface even without a match.
        _check_replacement(repl, self.regex.groups)
        return self.regex.subn(lambda m: expand_replacement(repl, m), text, count=count)


def check_replacement(repl: str, pattern: "AegisPattern") -> None:
    """Raise if ``repl`` uses a tag the pattern does not have."""
    _check_replacement(repl, pattern.regex.groups)


def _check_replacement(repl: str, groups: int) -> None:
    i = 0
    while i < len(repl):
        if repl[i] == "@" and i + 1 < len(repl):
            e = repl[i + 1]
            if e.isdigit() and e != "0" and int(e) > groups:
                raise AegisRegexError(f"@{e} refers to a tag the pattern does not have")
            i += 2
        else:
            i += 1


def compile(pattern: str, ignore_case: bool = False) -> AegisPattern:  # noqa: A001
    """Compile an Aegis pattern.

    Shell commands (FPAT, CHPAT) are case-sensitive unless asked otherwise;
    the DM's searches ignore case by default and pass ``ignore_case=True``.
    """
    flags = re.MULTILINE
    if ignore_case:
        flags |= re.IGNORECASE
    try:
        rx = re.compile(translate(pattern), flags)
    except re.error as exc:  # pragma: no cover - translate() should prevent this
        raise AegisRegexError(str(exc)) from exc
    return AegisPattern(pattern, rx)
