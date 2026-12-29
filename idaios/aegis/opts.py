"""The shared command line parser used by IdaiOS's Aegis commands.

Options start with ``-`` and ignore case.  Every command accepts ``-HELP``
(show its help page), ``-USAGE`` (one-line format) and ``-VERSION``.
Commands that touch pathnames also take the query options:

``-QW``  ask before acting on names that came from a wildcard (the default
         for commands that delete or change things)
``-QA``  ask about every name
``-NQ``  never ask
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import __version__
from .shell import Arg, Ctx, Done, ShellError

__all__ = ['Done', 'Parsed', 'parse', 'split_at_marker', 'QUERY']


@dataclass
class Parsed:
    flags: set[str] = field(default_factory=set)
    values: dict[str, str] = field(default_factory=dict)
    rest: list[Arg] = field(default_factory=list)

    def has(self, *names: str) -> bool:
        return any(n.upper() in self.flags for n in names)

    def get(self, name: str, default: str | None = None) -> str | None:
        return self.values.get(name.upper(), default)

    def int(self, name: str, default: int | None = None) -> int | None:
        v = self.values.get(name.upper())
        if v is None:
            return default
        try:
            return int(v)
        except ValueError:
            raise ShellError(f'"{v}" is not a number (option {name})') from None

    def query_mode(self, default: str = 'QW') -> str:
        for q in ('NQ', 'QA', 'QW'):
            if q in self.flags:
                return q
        return default


QUERY = {'-QW': 'flag', '-QA': 'flag', '-NQ': 'flag'}


def parse(ctx: Ctx, spec: dict[str, str], usage: str, stop_at: str | None = None) -> Parsed:
    """Parse ``ctx.args`` against ``spec``.

    ``spec`` maps option names (``-A``) to ``flag``, ``value`` (takes the
    next argument), or ``num`` (a number, either next argument or attached
    as in ``-M5``).  If ``stop_at`` is given (FPAT's ``-P``), arguments after
    it go into ``rest`` after a marker; only exact option names after it are
    still taken as options, so ``fpat file -p text -l`` works.
    """
    p = Parsed()
    spec_u = {k.upper(): v for k, v in spec.items()}
    args = ctx.args
    after_marker = False
    i = 0
    while i < len(args):
        a = args[i]
        up = a.upper()
        if up in ('-HELP', '-USAGE', '-VERSION'):
            if up == '-USAGE':
                ctx.stdout.write(f'Usage: {usage}\n')
            elif up == '-VERSION':
                ctx.stdout.write(f'{ctx.name} (IdaiOS {__version__})\n')
            else:
                from .commands.help import show_help

                show_help(ctx, ctx.name)
            raise Done
        if stop_at and up == stop_at.upper() and not after_marker:
            p.flags.add(up[1:])
            p.rest.append(Arg('\0' + up))
            after_marker = True
            i += 1
            continue
        if after_marker and up not in spec_u:
            # After -P everything is a pattern, except an exact option name.
            p.rest.append(a)
            i += 1
            continue
        if a.startswith('-') and len(a) > 1 and not a[1:].lstrip('-').isdigit():
            kind = spec_u.get(up)
            if kind is None:
                # attached number, e.g. -M5
                for k, v in spec_u.items():
                    if v == 'num' and up.startswith(k) and up[len(k) :].isdigit():
                        p.values[k[1:]] = up[len(k) :]
                        p.flags.add(k[1:])
                        break
                else:
                    raise ShellError(f'"{a}" - unknown option.  Usage: {usage}')
                i += 1
                continue
            if kind == 'flag':
                p.flags.add(up[1:])
            else:
                if i + 1 >= len(args):
                    raise ShellError(f'option {a} needs a value')
                p.values[up[1:]] = str(args[i + 1])
                p.flags.add(up[1:])
                i += 1
            i += 1
            continue
        p.rest.append(a)
        i += 1
    return p


def split_at_marker(rest: list[Arg]) -> tuple[list[Arg], list[Arg] | None]:
    """Split ``rest`` at the stop_at marker.  Returns (before, after or None)."""
    for i, a in enumerate(rest):
        if a.startswith('\0'):
            return rest[:i], rest[i + 1 :]
    return rest, None
