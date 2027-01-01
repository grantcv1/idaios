"""Which commands a model may run without asking the person.

A list of dangerous commands would always miss one, so this works the other
way: a short list of Aegis commands that only look at things runs freely, and
everything else asks, every Linux program included.  A command line also asks
when the check can't see in full what it will do (variables, active functions,
control statements), when it writes to a file, and when it would show a file
that holds keys or passwords, because what a model reads leaves the node.
"""

from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass, field

from ..aegis import archives, names, wild
from ..aegis.parser import For, If, Incomplete, ParseError, Pipeline, Simple, While, Word, parse
from ..aegis.regex import AegisRegexError
from ..aegis.shell import Arg, Shell, lookup_command

#: These only look.
LOOKS = {
    'ACL',
    'ARGS',
    'CATF',
    'CMF',
    'CMT',
    'DATE',
    'DCALC',
    'DLDUPL',
    'DSPST',
    'EQS',
    'EXFLD',
    'EXISTF',
    'FLEN',
    'FMC',
    'FPAT',
    'FPATB',
    'HELP',
    'LAMF',
    'LCNODE',
    'LD',
    'LLKOB',
    'LTY',
    'LUSR',
    'LVOLFS',
    'NETMAP',
    'PAGF',
    'PST',
    'REVL',
    'SRF',
    'STCODE',
    'TLC',
    'VERSION',
}
#: These only look when they are given nothing.
LOOKS_ALONE = {'CASEMODE', 'CSR', 'ND', 'SCRTO', 'TZ', 'UMASK', 'WD'}
#: Of those, the ones that show what is in a file.
SHOWS = {
    'CATF',
    'CMF',
    'CMT',
    'DCALC',
    'DLDUPL',
    'EXFLD',
    'FMC',
    'FPAT',
    'FPATB',
    'HELP',
    'LAMF',
    'PAGF',
    'REVL',
    'SRF',
}
#: The options with which one of them writes a file.
WRITES = {'CMF': '-R', 'FPAT': '-OUT', 'FPATB': '-OUT'}
#: A yes to one of these is never a yes to the next.
EACH_TIME = {
    'BACKUP',
    'BLUETOOTH',
    'CHHDIR',
    'CHPAT',
    'CRP',
    'DLF',
    'DLL',
    'DLT',
    'DLTY',
    'DMTVOL',
    'EDACL',
    'EXPORT',
    'INTY',
    'MTVOL',
    'RBAK',
    'SALVOL',
    'SET',
    'SH',
    'SIGP',
    'SOURCE',
    'SYHDIR',
    'UCTNODE',
    'ULKOB',
    'WBAK',
    'WIFI',
    'XDMC',
    'BASH',
    'DD',
    'DOCKER',
    'ENV',
    'KILL',
    'KILLALL',
    'MAIL',
    'NODE',
    'PERL',
    'PKILL',
    'PYTHON',
    'PYTHON3',
    'RM',
    'SSH',
    'SUDO',
    'XARGS',
}

_PRIVATE = re.compile(
    r'/(\.ssh|\.gnupg|\.aws|\.azure|\.kube|\.docker|\.netrc|\.git-credentials|\.pgpass|\.npmrc|\.pypirc|\.env[^/]*'
    r'|g?shadow-?|environ|keyrings|ssh_host_[^/]*_key)(/|$)'
    r'|/\.config/(gh|anthropic|gcloud)(/|$)|/user_data/ask/key$'
)


@dataclass
class Verdict:
    ask: bool = False
    why: str = ''
    #: The commands in the line.  None is one whose name can't be told.
    commands: list[str | None] = field(default_factory=list)

    @property
    def may_repeat(self) -> bool:
        """Could the person say yes to these commands for a whole question?"""
        return bool(self.commands) and all(
            c is not None and c not in EACH_TIME for c in self.commands
        )

    def needs(self, why: str) -> None:
        self.ask = True
        self.why = self.why or why


def is_private(path: str) -> bool:
    """Does this file usually hold keys or passwords?"""
    places = os.path.normpath('/' + path), os.path.realpath(path), archives.outer(path)
    return any(_PRIVATE.search(p) for p in places)


def check(line: str, cwd: str, elsewhere: bool = False) -> Verdict:
    """Look at an Aegis command line.  ``elsewhere``: it will run on another
    node, where this one can't follow wildcards and links."""
    v = Verdict()
    try:
        stmts = parse(line)
    except (Incomplete, ParseError):
        v.commands.append(None)
        v.needs("it can't be read")
        return v
    sh = Shell(io.StringIO(), io.StringIO(), io.StringIO())
    sh.cwd = cwd
    for s in stmts:
        if not isinstance(s, Pipeline):
            v.needs('it is a small program')
        elif s.background:
            v.needs('it goes on running')
        for simple in _simples(s):
            _simple(v, simple, sh, elsewhere)
    return v


def _simples(s) -> list[Simple]:
    if isinstance(s, Pipeline):
        return list(s.cmds)
    if isinstance(s, If):
        parts = [s.cond, *s.then, *(s.else_ or [])]
    elif isinstance(s, While):
        parts = [s.cond, *s.body]
    elif isinstance(s, For):
        parts = list(s.body)
    else:
        parts = []
    return [c for p in parts for c in _simples(p)]


def _literal(w: Word) -> list[Arg] | None:
    """The word as the shell will see it, or None if it is worked out later."""
    if w.group is not None:
        members = [_literal(m) for m in w.group]
        return None if any(m is None for m in members) else [a for m in members for a in m]
    if any(seg.kind != 'lit' for seg in w.segs):
        return None
    return [Arg(''.join(s.text for s in w.segs), ''.join(s.raw for s in w.segs))]


def _simple(v: Verdict, simple: Simple, sh: Shell, elsewhere: bool) -> None:
    for op, w in simple.redirs:
        if op == '<':
            target = _literal(w)
            if target is None or any(_hidden(a, sh, elsewhere) for a in target):
                v.commands.append(None)
                v.needs('it may show keys or passwords')
        elif op != '<<':
            v.needs('it writes to a file')
    words = [_literal(w) for w in simple.words]
    if not words:
        return
    if any(w is None for w in words):
        v.commands.append(None)
        v.needs('part of it is worked out as it runs')
        return
    args = [a for w in words for a in w]
    if not args:
        return
    if ':=' in args[0] or (len(args) > 1 and args[1] == ':='):
        v.commands.append('SETVAR')
        v.needs('it sets a variable')
        return
    info = lookup_command(args[0])
    name = info.name if info else os.path.basename(args[0]).upper()
    v.commands.append(name)
    rest = args[1:]
    if info is None:
        v.needs('it runs a Linux program')
    elif name in LOOKS_ALONE:
        if rest:
            v.needs('it changes the shell')
    elif name not in LOOKS:
        v.needs('it can change things')
    elif name in WRITES and any(a.upper() == WRITES[name] for a in rest):
        v.needs('it writes to a file')
    elif name == 'HELP' and any(
        a.startswith('-') and a.upper() not in ('-HELP', '-SEARCH', '-S') for a in rest
    ):
        v.needs("it has an option HELP doesn't have")
    elif name in SHOWS and any(_hidden(a, sh, elsewhere) for a in rest):
        v.commands[-1] = None  # a yes to this file is not a yes to the next
        v.needs('it may show keys or passwords')


def _hidden(a: Arg, sh: Shell, elsewhere: bool) -> bool:
    """Might this argument name a private file?"""
    if a.raw.startswith('*') and not a.raw.startswith('*.'):
        return True  # names taken from a file
    if elsewhere:
        return a.wild or is_private(str(a)) or is_private(wild.unescape(a.raw))
    try:
        if a.wild:
            return any(
                is_private(m.path)
                for m in wild.expand(a.raw, lambda n: names.to_linux(n, sh.cwd, sh.nd))
            )
        return any(
            is_private(names.to_linux(n, sh.cwd, sh.nd)) for n in {str(a), wild.unescape(a.raw)}
        )
    except AegisRegexError:
        return False  # the command will say so too
    except OSError:
        return is_private(str(a))
