"""Aegis pathname wildcards and derived names.

Wildcards (matched one name at a time, never across ``/``):

``?``        any one character
``%``        any run of characters up to, but not including, a period
``*``        zero or more of the item before it, so ``?*`` is any run at all
``[...]``    a character class, ``[~...]`` a negated one
``{...}``    tag part of the name for a derived name (``@1`` .. ``@9``)
``...``      as a whole name: zero or more levels of subdirectory
``@x``       a literal ``x``

Derived names (the second name of CPF, MVF, CHN and friends):

``=``        the leaf name of the first name:  ``cpf memo my=.bak`` -> ``mymemo.bak``
``@1``..``@9`` the text a tag matched:          ``cpf {fil}e_{a} @1.@2`` -> ``fil.a``
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from ..net.peers import NET_MOUNTS
from .regex import AegisRegexError, _parse_class

WILD_CHARS = set('?%*[{')


@dataclass
class Match:
    """One name a wildcard matched."""

    shown: str  # the name as it should be shown (relative if typed relative)
    path: str  # absolute Linux path
    tags: list[str] = field(default_factory=list)


def has_wildcards(raw: str) -> bool:
    """True if ``raw`` (with ``@`` escapes still in place) holds a wildcard."""
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == '@':
            i += 2
            continue
        if c in WILD_CHARS:
            return True
        i += 1
    return any(part == '...' for part in raw.split('/'))


def _component_regex(comp: str) -> str:
    """Translate one wildcard name component into a Python regex."""
    out: list[str] = []
    last: int | None = None
    opens: list[int] = []
    i = 0
    while i < len(comp):
        c = comp[i]
        if c == '?':
            last = len(out)
            out.append(r'[^/\n]')
            i += 1
        elif c == '%':
            last = None
            out.append(r'[^./\n]*')
            i += 1
        elif c == '*':
            if last is None:
                last = len(out)
                out.append(re.escape('*'))
            else:
                if last < len(out) - 1:
                    piece = ''.join(out[last:])
                    del out[last:]
                    out.append(piece)
                out.append('*')
                last = None
            i += 1
        elif c == '[':
            cls, i = _parse_class(comp, i + 1)
            last = len(out)
            out.append(cls)
        elif c == '{':
            opens.append(len(out))
            out.append('(')
            last = None
            i += 1
        elif c == '}':
            if not opens:
                raise AegisRegexError('} without a matching {')
            last = opens.pop()
            out.append(')')
            i += 1
        elif c == '@' and i + 1 < len(comp):
            last = len(out)
            out.append(re.escape(comp[i + 1]))
            i += 2
        else:
            last = len(out)
            out.append(re.escape(c))
            i += 1
    if opens:
        raise AegisRegexError('{ without a matching }')
    return ''.join(out)


def unescape(raw: str) -> str:
    """Drop ``@`` escapes and tag braces, giving the plain name."""
    out = []
    i = 0
    while i < len(raw):
        if raw[i] == '@' and i + 1 < len(raw):
            out.append(raw[i + 1])
            i += 2
        elif raw[i] in '{}':
            i += 1
        else:
            out.append(raw[i])
            i += 1
    return ''.join(out)


def expand(raw: str, translate, ignore_case: bool = False) -> list[Match]:
    """Expand a wildcard name.

    ``translate(name)`` turns the fixed leading part into an absolute Linux
    path (the name translator).  Returns matches sorted by name.
    """
    parts = raw.split('/')
    # Find the first component that holds a wildcard.
    first = next(i for i, p in enumerate(parts) if p == '...' or has_wildcards(p))
    prefix_parts = parts[:first]
    prefix_shown = '/'.join(prefix_parts)
    if first == 0:
        base = translate('')
        shown_base = ''
    else:
        if prefix_shown == '':  # pattern started with "/"
            prefix_shown = '/'
        elif prefix_shown == '/' * len(prefix_shown):
            prefix_shown = '/'
        base = translate(prefix_shown)
        shown_base = prefix_shown if prefix_shown.endswith('/') else prefix_shown + '/'
    rest = parts[first:]
    if first == 2 and raw.startswith('//'):  # //node_?*/etc: the network root's names
        return _expand_nodes(rest, translate, ignore_case)
    flags = re.IGNORECASE if ignore_case else 0
    results: list[Match] = []

    def walk(dirpath: str, shown: str, comps: list[str], tags: list[str]) -> None:
        if not comps:
            results.append(Match(shown.rstrip('/') or '/', dirpath, tags))
            return
        comp, more = comps[0], comps[1:]
        if comp == '...':
            walk(dirpath, shown, more, tags)
            try:
                entries = sorted(os.scandir(dirpath), key=lambda e: e.name)
            except OSError:
                return
            for e in entries:
                # ... stays on this node: /net is where the others' files are
                if (
                    e.is_dir(follow_symlinks=False)
                    and not e.name.startswith('.')
                    and e.path != str(NET_MOUNTS)
                ):
                    walk(e.path, shown + e.name + '/', comps, tags)
            return
        if not has_wildcards(comp):
            name = unescape(comp)
            p = os.path.join(dirpath, name)
            if more and not os.path.isdir(p):
                return
            if not more and not os.path.lexists(p):
                return
            walk(p, shown + name + ('/' if more else ''), more, tags)
            return
        rx = re.compile(_component_regex(comp), flags)
        want_dot = unescape(comp).startswith('.')
        try:
            entries = sorted(os.scandir(dirpath), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            if e.name.startswith('.') and not want_dot:
                continue
            m = rx.fullmatch(e.name)
            if not m:
                continue
            if more and not e.is_dir():
                continue
            walk(
                e.path,
                shown + e.name + ('/' if more else ''),
                more,
                tags + list(g or '' for g in m.groups()),
            )

    walk(base, shown_base, rest, [])
    # De-duplicate (``...`` can reach a name twice) while keeping order.
    seen: set[str] = set()
    unique = []
    for m in results:
        if m.path not in seen:
            seen.add(m.path)
            unique.append(m)
    return unique


def _expand_nodes(comps: list[str], translate, ignore_case: bool) -> list[Match]:
    from .node import catalogue

    if comps[0] == '...':
        raise AegisRegexError('//... would walk every node; name one, or use //node_?*')
    rx = re.compile(_component_regex(comps[0]), re.IGNORECASE if ignore_case else 0)
    out: list[Match] = []
    for node in catalogue():
        m = rx.fullmatch(node.name)
        if not m:
            continue
        tags = [g or '' for g in m.groups()]
        tail = '/'.join(comps[1:])
        if tail and has_wildcards(tail):
            out += [
                Match(x.shown, x.path, tags + x.tags)
                for x in expand(f'{node.path}/{tail}', translate, ignore_case)
            ]
        else:
            name = f'{node.path}/{unescape(tail)}' if tail else node.path
            path = translate(name)
            if os.path.lexists(path):
                out.append(Match(name, path, tags))
    return out


def derive(template_raw: str, source_shown: str, tags: list[str]) -> str:
    """Build a derived name from ``template_raw`` (escapes still in place)."""
    leaf = os.path.basename(source_shown.rstrip('/')) or source_shown
    out: list[str] = []
    i = 0
    while i < len(template_raw):
        c = template_raw[i]
        if c == '=':
            out.append(leaf)
            i += 1
        elif c == '@' and i + 1 < len(template_raw):
            e = template_raw[i + 1]
            if e.isdigit() and e != '0':
                k = int(e)
                if k > len(tags):
                    raise AegisRegexError(f'@{k} refers to a tag the first name does not have')
                out.append(tags[k - 1])
            else:
                out.append(e)
            i += 2
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def is_derived(template_raw: str) -> bool:
    i = 0
    while i < len(template_raw):
        c = template_raw[i]
        if c == '=':
            return True
        if c == '@' and i + 1 < len(template_raw):
            if template_raw[i + 1].isdigit() and template_raw[i + 1] != '0':
                return True
            i += 2
            continue
        i += 1
    return False


def literal_tags(raw: str) -> list[str]:
    """Tags of a name that has ``{...}`` but no other wildcards."""
    tags = []
    i = 0
    depth_start: list[int] = []
    plain = []
    while i < len(raw):
        c = raw[i]
        if c == '@' and i + 1 < len(raw):
            plain.append(raw[i + 1])
            i += 2
            continue
        if c == '{':
            depth_start.append(len(plain))
        elif c == '}' and depth_start:
            s = depth_start.pop()
            tags.append(''.join(plain[s:]))
        else:
            plain.append(c)
        i += 1
    return tags
