"""The Aegis shell interpreter.

One :class:`Shell` holds the state of one shell process: variables, working
and naming directories, command search rules and flags.  It parses text with
:mod:`.parser` and runs it.  Commands written in Python (``LD``, ``FPAT``...)
run inside the shell process; anything else is looked up on the command
search rules and runs as a Linux program.
"""

from __future__ import annotations

import io
import json
import os
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from .. import DN_HOME
from ..net import away, mount
from . import archives, dmnames, names, versions, wild
from .expr import ExprError, evaluate, to_text
from .parser import (
    For,
    If,
    Incomplete,
    ParseError,
    Pipeline,
    Seg,
    Simple,
    While,
    Word,
    parse,
    raw_escape,
)
from .question import is_question
from .regex import AegisRegexError
from .tree import Tree

#: Starts another Aegis shell.  PYTHONPATH, because in a home directory that
#: holds the checkout as "idaios" Python would take that folder for the package.
AEGIS = ['env', f'PYTHONPATH={DN_HOME}', sys.executable, '-m', 'idaios.aegis.main']

#: For a command, and for the rest of one that needs more lines.
PROMPTS = ('$ ', '$_ ')
OPD_PROMPTS = ('OPD> ', 'OPD_> ')  # while the shell has a directory on top

# Status values.  0 is OK and TRUE; IF and WHILE treat anything else as false.
OK = 0
FALSE = 1
WARNING = 2
ERROR = 3


def dm_note(token: str, kind: str, text: str) -> str:
    """A note to the DM, written to standard output: the pad's own token (so that
    text in a file can't pass for one), the kind of note, and what it says.
    ``dm`` runs a DM command (XDMC), in the directory that a ``from`` before it names,
    ``help`` shows a page, ``program`` says who
    has the terminal (see lend_terminal), and ``where`` and ``echo`` are a shell
    on another node telling of its directory and terminal."""
    return f'\x1b]idaios;{token};{kind};{text}\x07'


@contextmanager
def lend_terminal() -> Iterator[None]:
    """Around a program that whoever is at the terminal may type to.  Without it the DM
    keeps what is typed until the next prompt, or until the shell itself reads."""
    token = os.environ.get('IDAIOS_DM', '')
    if not (token and _is_terminal(sys.stdin) and _is_terminal(sys.stdout)):
        yield
        return
    try:
        print(dm_note(token, 'program', '1'), end='', flush=True)
        yield
    finally:
        print(dm_note(token, 'program', ''), end='', flush=True)


#: What programs in a pad are told about it.
PAD_ENV = {
    'TERM': 'dumb',
    'PAGER': 'cat',
    'GIT_PAGER': 'cat',
    # man's page opens in the help window, which is as wide as this: no colour codes.
    'MANPAGER': shlex.join(
        ['env', f'PYTHONPATH={DN_HOME}', sys.executable, '-m', 'idaios.aegis.manpager']
    ),
    'MANWIDTH': '80',
    'GROFF_NO_SGR': '1',
}


class ShellError(Exception):
    """An error the shell reports as ``?(sh) ...``."""


class Done(Exception):
    """A command finished early (it showed -HELP, -USAGE or -VERSION)."""


class LoopExit(Exception):
    pass


class LoopNext(Exception):
    pass


class ReturnSignal(Exception):
    def __init__(self, status: int):
        super().__init__(status)
        self.status = status


class ShellQuit(Exception):
    """Leave the shell (end of input, RETURN at top level of an interactive shell)."""

    def __init__(self, status: int = OK):
        super().__init__(status)
        self.status = status


class Arg(str):
    """A command argument.

    ``raw`` keeps ``@`` escapes so wildcards and derived names can still be
    told apart from literal characters.  ``wild`` is True when the argument
    holds a wildcard that was not quoted.
    """

    raw: str
    wild: bool
    group: int | None

    def __new__(cls, text: str, raw: str | None = None, group: int | None = None) -> Arg:
        self = super().__new__(cls, text)
        self.group = group
        self.raw = (
            raw if raw is not None else ''.join('@' + c if c in '?%*[]{}=@~\\' else c for c in text)
        )
        # A leading "*" means "read names from this file", not a wildcard.  In an address
        # a % is for a letter that addresses can't have.
        self.wild = (
            not text.startswith('-')
            and not names.file_name(text)
            and not self.raw.startswith('*')
            and wild.has_wildcards(self.raw)
        )
        return self


# --------------------------------------------------------------------------
# Command registry


@dataclass
class CommandInfo:
    name: str
    long: str
    func: Callable[[Ctx], int]
    summary: str = ''


COMMANDS: dict[str, CommandInfo] = {}
#: Those of the OPD> prompt alone.  Without a directory on top their names are free.
OPD_COMMANDS: dict[str, CommandInfo] = {}


def command(name: str, long: str = '', summary: str = ''):
    """Register a Python-implemented Aegis command (names ignore case)."""

    def deco(func: Callable[[Ctx], int]) -> Callable[[Ctx], int]:
        info = CommandInfo(name.upper(), (long or name).upper(), func, summary)
        COMMANDS[info.name] = info
        if info.long != info.name:
            COMMANDS.setdefault(info.long, info)
        return func

    return deco


def lookup_command(name: str) -> CommandInfo | None:
    return COMMANDS.get(name.upper())


def load_commands() -> None:
    """Import the command modules, so that they register themselves."""
    from .commands import (  # noqa: F401
        alarm,
        ask,
        backup,
        builtins,
        calc,
        compare,
        compress,
        cpscr,
        edfont,
        files,
        format,
        help,
        homes,
        lineed,
        locks,
        mail,
        mtvol,
        netmap,
        network,
        pattern,
        prf,
        process,
        salvol,
        stats,
        stcode,
        text,
        treecmd,
        types,
        wireless,
    )


# --------------------------------------------------------------------------
# The context handed to every command


@dataclass
class Ctx:
    shell: Shell
    name: str
    args: list[Arg]
    stdin: TextIO
    stdout: TextIO
    stderr: TextIO

    def err(self, msg: str) -> None:
        self.stderr.write(f'?({self.name.lower()}) {msg}\n')
        self.stderr.flush()

    def path(self, name: str, new_link: bool = False) -> str:
        return names.to_linux(name, self.shell.cwd, self.shell.nd, new_link)

    def target(self, name: str, new_link: bool = False) -> str:
        """The path of something to make or change."""
        return names.writable(self.path(name, new_link), name)

    def show(self, path: str) -> str:
        return names.to_aegis(path)

    def expand(self, arg: Arg, must_exist: bool = True, read: bool = True) -> list[wild.Match]:
        """Expand one pathname argument (wildcards, ~, //node, \\).  ``read``: what is in
        the files may be wanted too."""
        if arg.wild:
            matches = wild.expand(arg.raw, self.path, self.shell.ignore_case)
            if not matches and must_exist:
                raise ShellError(f'"{arg}" - no match')
            if read:
                names.unpack([m.path for m in matches])
            return matches
        tags = wild.literal_tags(arg.raw)
        name = wild.unescape(arg.raw) if '@' in arg.raw else str(arg)
        return [wild.Match(name, self.path(name), tags)]

    def query(self, prompt: str) -> str:
        """Ask a yes/no question.  Returns 'y', 'n', 'q' or 'g' (go: yes to all)."""
        return self.shell.query(prompt)

    def names_from(self, arg: Arg) -> list[Arg]:
        """``*file`` reads names from a file, ``*`` alone from standard input."""
        src = str(arg)[1:]
        text = self.stdin.read() if src == '' else Path(self.path(src)).read_text()
        return [Arg(line.strip()) for line in text.splitlines() if line.strip()]


# --------------------------------------------------------------------------


@dataclass
class _Streams:
    """Where a command reads and writes, and the files its redirections opened."""

    stdin: TextIO
    stdout: TextIO
    stderr: TextIO
    opened: list[TextIO] = field(default_factory=list)


class Shell:
    def __init__(
        self,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        params: list[str] | None = None,
        interactive: bool = False,
    ) -> None:
        load_commands()
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout
        self.stderr = stderr or sys.stderr
        self.tty_in = self.stdin
        self.vars: dict[str, object] = {}
        self.var_types: dict[str, str] = {}
        self.exported: set[str] = set()
        self.params = params or ['sh']
        self.cwd = os.getcwd()
        self.nd = os.environ.get('HOME', self.cwd)
        self.csr = ['.', '~/com', '/SYS/COM'] + [
            d for d in os.environ.get('PATH', '/usr/bin:/bin').split(':') if d
        ]
        self.flags = {'E': False, 'V': False, 'X': False, 'B': False}
        self.ready = False  # RDYM: tell the time used after each command
        self.ready_mark = _times()
        self.ignore_case = False
        self.prompt1, self.prompt2 = PROMPTS
        self.interactive = interactive
        self.dm_token = os.environ.get('IDAIOS_DM', '')
        self.under_dm = bool(self.dm_token)
        self.remote: RemoteTerminal | None = None  # set in a shell that CRP made
        self.tree: Tree | None = None  # the directory on top of its window (OPD)
        self.status = OK
        self.query_default: str | None = None
        self.depth = 0  # loop nesting

    # ------------------------------------------------------------------ text

    def run_text(self, text: str) -> int:
        """Parse and run ``text``.  Errors are reported, not raised."""
        try:
            stmts = parse(text)
        except Incomplete as exc:
            self.report('sh', f'incomplete command: {exc.why}')
            return ERROR
        except ParseError as exc:
            self.report('sh', str(exc))
            return ERROR
        return self.run_list(stmts)

    def run_list(self, stmts: list) -> int:
        """Run the commands of this shell level, each with its ready message."""
        st = self.status
        for s in stmts:
            st = self.exec_stmt(s)
            if self.ready:
                self.ready_message()
        return st

    def ready_message(self) -> None:
        """Processor and real time since this level's last message (RDYM)."""
        cpu, real = _times()
        was_cpu, was_real = self.ready_mark
        self.ready_mark = cpu, real
        self.stdout.write(f'cpu time: {cpu - was_cpu:.3f}. real time: {real - was_real:.3f}.\n')
        self.stdout.flush()

    def report(self, who: str, msg: str) -> None:
        self.stderr.write(f'?({who.lower()}) {msg}\n')
        self.stderr.flush()

    # ------------------------------------------------------------- execution

    def exec_list(self, stmts: list) -> int:
        st = self.status
        for s in stmts:
            st = self.exec_stmt(s)
        return st

    def exec_stmt(self, s) -> int:
        try:
            if isinstance(s, Pipeline):
                st = self.run_pipeline(s)
            elif isinstance(s, If):
                st = OK
                if self.run_pipeline(s.cond) == OK:
                    st = self.exec_list(s.then)
                elif s.else_:
                    st = self.exec_list(s.else_)
            elif isinstance(s, While):
                st = OK
                self.depth += 1
                try:
                    while self.run_pipeline(s.cond) == OK:
                        try:
                            st = self.exec_list(s.body)
                        except LoopNext:
                            continue
                        except LoopExit:
                            break
                finally:
                    self.depth -= 1
            elif isinstance(s, For):
                st = self.run_for(s)
            else:  # pragma: no cover
                raise ShellError(f'cannot run {s!r}')
        except (ShellError, names.NameError_, AegisRegexError, ExprError) as exc:
            self.report('sh', str(exc).strip())
            st = ERROR
        self.status = st
        return st

    def run_for(self, s: For) -> int:
        words: list[str] = []
        for w in s.spec:
            words.extend(self.expand_word(w, evaluated=True))
        if len(words) < 3:
            raise ShellError('FOR needs: FOR name := start TO end [BY step]  or  FOR name IN words')
        var = words[0]
        if words[1] == ':=':
            # FOR v := a TO b [BY c]
            up = [w.upper() for w in words]
            if 'TO' not in up:
                raise ShellError('FOR ... := needs TO')
            t = up.index('TO')
            by = up.index('BY') if 'BY' in up else len(words)
            look = self.get_var
            start = evaluate(' '.join(words[2:t]), look)
            end = evaluate(' '.join(words[t + 1 : by]), look)
            step = evaluate(' '.join(words[by + 1 :]), look) if by < len(words) else 1
            try:
                start, end, step = int(start), int(end), int(step)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise ShellError('FOR limits must be numbers') from None
            if step == 0:
                raise ShellError('FOR step cannot be 0')
            values: list[object] = list(range(start, end + (1 if step > 0 else -1), step))
        elif words[1].upper() == 'IN':
            rest = words[2:]
            mode = 'WORD'
            if len(rest) >= 2 and rest[-2].upper() == 'BY':
                mode = rest[-1].upper()
                rest = rest[:-2]
            values = []
            for item in rest:
                if mode == 'WORD':
                    values.extend(item.split())
                elif mode == 'LINE':
                    values.extend(item.splitlines())
                elif mode == 'CHAR':
                    values.extend(list(item))
                else:
                    raise ShellError(f'FOR ... BY {mode}: use WORD, LINE or CHAR')
        else:
            raise ShellError('FOR needs := or IN after the variable name')
        st = OK
        self.depth += 1
        try:
            for v in values:
                self.set_var(var, v)
                try:
                    st = self.exec_list(s.body)
                except LoopNext:
                    continue
                except LoopExit:
                    break
        finally:
            self.depth -= 1
        return st

    # ------------------------------------------------------------- variables

    def get_var(self, name: str) -> object:
        if name.isdigit():
            k = int(name)
            return self.params[k] if k < len(self.params) else ''
        if name == '*':
            return ' '.join(self.params[1:])
        key = name.upper()
        if key in self.vars:
            return self.vars[key]
        if name in os.environ:
            return os.environ[name]
        raise ShellError(f'variable "{name}" is not set')

    def set_var(self, name: str, value: object, vtype: str | None = None) -> None:
        key = name.upper()
        vtype = (vtype or self.var_types.get(key) or '').upper()
        if vtype == 'INTEGER':
            try:
                value = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise ShellError(f'"{value}" is not an integer') from None
        elif vtype == 'BOOLEAN':
            s = to_text(value).upper()
            if s not in ('TRUE', 'FALSE'):
                raise ShellError(f'"{value}" is not TRUE or FALSE')
            value = s == 'TRUE'
        if vtype:
            self.var_types[key] = vtype
        self.vars[key] = value
        if key in self.exported:
            os.environ[name] = to_text(value)

    # ------------------------------------------------------------- expansion

    def expand_word(self, w: Word, evaluated: bool = False) -> list[Arg]:
        """Put in what a word's ``^`` and ``((...))`` stand for.

        Script parameters always go in.  Variables and active functions do so
        only after EON, or where an expression stands (``evaluated``): the
        right side of ``:=``, and a FOR's list and limits.
        """
        if w.group is not None:
            out: list[Arg] = []
            for m in w.group:
                for a in self.expand_word(m, evaluated):
                    out.append(Arg(str(a), a.raw, id(w)))
            return out
        text: list[str] = []
        raw: list[str] = []
        for seg in w.segs:
            if seg.kind == 'lit':
                text.append(seg.text)
                raw.append(seg.raw)
                continue
            named = seg.kind == 'cmd' or (
                seg.kind == 'var' and seg.text != '*' and not seg.text.isdigit()
            )
            if named and not (evaluated or self.flags['E']):
                text.append(seg.raw)
                raw.append(raw_escape(seg.raw))
                continue
            if seg.kind == 'var':
                v = to_text(self.get_var(seg.text))
            elif seg.kind == 'expr':
                v = to_text(evaluate(seg.text, self.get_var))
            else:  # active function
                v = self.capture(seg.text).rstrip('\n').replace('\n', ' ')
            text.append(v)
            raw.append(Arg(v).raw)
        return [Arg(''.join(text), ''.join(raw))]

    def capture(self, text: str) -> str:
        """Run ``text`` and return what it wrote to standard output."""
        with tempfile.TemporaryFile('w+', encoding='utf-8') as tmp:
            saved = self.stdout, self.ready
            self.stdout, self.ready = tmp, False
            try:
                self.run_text(text)
            finally:
                self.stdout, self.ready = saved
            tmp.flush()
            tmp.seek(0)
            return tmp.read()

    # ------------------------------------------------------------- pipelines

    def run_pipeline(self, p: Pipeline) -> int:
        if p.background:
            return self.run_background(p)
        # A lone ((expr)) is a test.
        if len(p.cmds) == 1 and len(p.cmds[0].words) == 1 and not p.cmds[0].redirs:
            w = p.cmds[0].words[0]
            if w.group is None and len(w.segs) == 1 and w.segs[0].kind == 'expr':
                v = evaluate(w.segs[0].text, self.get_var)
                if isinstance(v, bool):
                    return OK if v else FALSE
                return OK if to_text(v) not in ('0', '', 'FALSE') else FALSE
        stages = []
        for simple in p.cmds:
            argv = self.expand_words(simple)
            stages.append((simple, argv))
        if len(stages) == 1:
            return self.run_simple(*stages[0], self.stdin, self.stdout)
        return self.run_piped(stages)

    def expand_words(self, simple: Simple) -> list[Arg]:
        """A command's words.  What follows ``:=`` is an expression."""
        argv: list[Arg] = []
        value = False
        for i, w in enumerate(simple.words):
            if (
                i < 2
                and w.group is None
                and w.segs
                and w.segs[0].kind == 'lit'
                and not w.segs[0].quoted
            ):
                head = w.segs[0].text
                value = value or (':=' in head if i == 0 else head.startswith(':='))
            argv.extend(self.expand_word(w, value))
        return argv

    def run_background(self, p: Pipeline) -> int:
        text_cmds = []
        for simple in p.cmds:
            text_cmds.append(self.expand_words(simple))
        # Background jobs run as a child Aegis shell so builtins work there too.
        line = ' | '.join(' '.join(_quote(a) for a in argv) for argv in text_cmds)
        if self.flags['E']:
            line = 'eon; ' + line
        out = None if self.flags['B'] else subprocess.DEVNULL
        proc = subprocess.Popen(
            [*AEGIS, '-c', line],
            cwd=self.cwd,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            start_new_session=True,
        )
        self.stdout.write(f'[{proc.pid}]\n')
        self.stdout.flush()
        return OK

    def run_piped(self, stages) -> int:
        """Run a pipeline.  Python commands run in threads, programs as processes."""
        n = len(stages)
        threads: list[threading.Thread] = []
        statuses = [OK] * n
        prev_r: int | None = None
        for i, (simple, argv) in enumerate(stages):
            if i < n - 1:
                r, w = os.pipe()
            else:
                r, w = None, None
            stdin: TextIO = (
                os.fdopen(prev_r, 'r', encoding='utf-8', errors='replace')
                if prev_r is not None
                else self.stdin
            )
            stdout: TextIO = (
                os.fdopen(w, 'w', encoding='utf-8', errors='replace')
                if w is not None
                else self.stdout
            )

            def target(
                i=i,
                simple=simple,
                argv=argv,
                stdin=stdin,
                stdout=stdout,
                own_in=prev_r is not None,
                own_out=w is not None,
            ):
                try:
                    statuses[i] = self.run_simple(simple, argv, stdin, stdout)
                except BrokenPipeError:
                    statuses[i] = OK
                finally:
                    for f, own in ((stdout, own_out), (stdin, own_in)):
                        if own:
                            try:
                                f.close()
                            except OSError:
                                pass

            t = threading.Thread(target=target, daemon=True)
            t.start()
            threads.append(t)
            prev_r = r
        for t in threads:
            while t.is_alive():
                try:
                    t.join(0.1)
                except KeyboardInterrupt:
                    # The commands had the Ctrl+C too, and end by themselves, unless
                    # one is waiting for a node.
                    if mount.leave(threads):
                        raise
        return statuses[-1]

    # ------------------------------------------------------------- one command

    def run_simple(self, simple: Simple, argv: list[Arg], stdin: TextIO, stdout: TextIO) -> int:
        streams = _Streams(stdin, stdout, self.stderr)
        tty_in = self.tty_in
        try:
            self._redirect(simple, streams)
            if not argv:
                return OK
            if self.flags['X']:
                self.stderr.write('+ ' + ' '.join(argv) + '\n')
                self.stderr.flush()
            # name := value
            if len(argv) >= 2 and argv[1] == ':=':
                return self.assign(argv[0], argv[2:], simple)
            if ':=' in argv[0] and not argv[0].startswith(':='):
                left, _, right = argv[0].partition(':=')
                return self.assign(Arg(left), ([Arg(right)] if right else []) + argv[1:], simple)
            info = lookup_command(argv[0]) or self.opd_command(argv[0])
            if info is not None:
                return self._run_builtin(info, argv[1:], streams)
            return self.run_program(argv, streams.stdin, streams.stdout, streams.stderr)
        except (ShellError, names.NameError_, AegisRegexError, ExprError) as exc:
            self.report('sh', str(exc).strip())
            return ERROR
        except OSError as exc:
            self.report('sh', _os_message(exc))
            return ERROR
        finally:
            self.tty_in = tty_in
            for f in streams.opened:
                f.close()

    def _redirect(self, simple: Simple, streams: _Streams) -> None:
        """Open what a command's redirections name.  run_simple() closes it again."""
        for op, w in simple.redirs:
            if op in ('<<', '<<?'):
                data = io.StringIO(w.segs[0].text)
                streams.opened.append(data)
                if op == '<<':
                    streams.stdin = data
                else:
                    self.tty_in = data
                continue
            target = self.expand_word(w)
            if len(target) != 1:
                raise ShellError(f'{op} needs exactly one file name')
            path = names.to_linux(str(target[0]), self.cwd, self.nd)
            if op in ('<', '<?'):
                f = open(path, encoding='utf-8', errors='replace')  # noqa: SIM115
                if op == '<':
                    streams.stdin = f
                # "<?" (error input) only matters for queries; accept and ignore.
            else:
                names.writable(path, str(target[0]))
                f = open(path, 'a' if op.startswith('>>') else 'w', encoding='utf-8')  # noqa: SIM115
                if op.endswith('?'):
                    streams.stderr = f
                else:
                    streams.stdout = f
            streams.opened.append(f)

    def _run_builtin(self, info: CommandInfo, args: list[Arg], streams: _Streams) -> int:
        ctx = Ctx(self, info.name, args, streams.stdin, streams.stdout, streams.stderr)
        try:
            status = info.func(ctx)
        except (ShellError, names.NameError_, AegisRegexError, ExprError) as exc:
            ctx.err(str(exc).strip())
            status = ERROR
        except Done:
            status = OK
        except KeyboardInterrupt:
            ctx.err('quit')
            status = ERROR
        except BrokenPipeError:
            raise
        except OSError as exc:
            ctx.err(_os_message(exc))
            status = ERROR
        try:
            streams.stdout.flush()
        except (OSError, ValueError):
            pass  # the reader has gone, or the command closed it
        return status

    def opd_command(self, name: str) -> CommandInfo | None:
        """A command that is there only as long as a directory is on top of the window."""
        return OPD_COMMANDS.get(name.upper()) if self.tree else None

    def assign(self, name: Arg, value_args: list[Arg], simple: Simple) -> int:
        # The right side keeps its words: name := a b c  sets "a b c".
        if len(value_args) == 1:
            value: object = str(value_args[0])
            w = simple.words[-1]
            if w.group is None and len(w.segs) == 1 and w.segs[0].kind == 'expr':
                value = evaluate(w.segs[0].text, self.get_var)
        else:
            value = ' '.join(value_args)
        self.set_var(str(name), value)
        return OK

    def find_program(self, name: str) -> tuple[str, bool] | None:
        """Search the command search rules.  Returns (path, is_script)."""
        if '/' in name or name.startswith(('~', '\\')):
            cands = [names.to_linux(name, self.cwd, self.nd)]
        else:
            cands = []
            for d in self.csr:
                try:
                    base = names.to_linux(d, self.cwd, self.nd)
                except OSError:
                    continue
                cands.append(os.path.join(base, name))
                if self.ignore_case and os.path.isdir(base):
                    try:
                        for e in os.listdir(base):
                            if e.lower() == name.lower() and e != name:
                                cands.append(os.path.join(base, e))
                    except OSError:
                        pass  # not a directory we can read: nothing to find in it
        for c in cands:
            if os.path.isfile(c):
                if os.access(c, os.X_OK):
                    return c, False
                if _is_text(c):
                    return c, True
        return None

    def run_program(self, argv: list[Arg], stdin: TextIO, stdout: TextIO, stderr: TextIO) -> int:
        from .commands.help import dm_entries  # which needs this module

        found = self.find_program(argv[0])
        if self.for_the_dm(argv, found[0] if found else ''):
            raise ShellError(dmnames.advice(argv[0], argv[1:], self))
        if found is None:
            if self.start_windows_program(argv):
                return OK
            if self.under_dm and argv[0].upper() in dm_entries():
                raise ShellError(dmnames.advice(argv[0], argv[1:], self))
            raise ShellError(f'"{argv[0]}" - name not found')
        path, is_script = found
        args = self.program_args(argv[1:])
        if is_script:
            return self.run_script(path, args, stdin, stdout, stderr)
        if self.wants_screen(path, args, stdin, stdout):
            return self.borrow_screen(path, args)
        return self.run_linux([path, *args], stdin, stdout, stderr)

    def for_the_dm(self, argv: list[Arg], path: str) -> bool:
        """Is it a DM command, although Linux or Windows may have a program of that name?
        A script of your own, in ~/com for one, comes first."""
        if dmnames.moved(argv[0]):
            return not path or dmnames.is_linux(path)
        return (
            self.under_dm
            and dmnames.is_linux(path)
            and (
                (argv[0].lower() == 'link' and dmnames.linux_link_refuses(argv[1:]))
                or (argv[0].lower() == 'ex' and dmnames.linux_ex_refuses(argv[1:]))
            )
        )

    def start_windows_program(self, argv: list[Arg]) -> bool:
        """In WSL, a name Linux doesn't know may be a program in Windows's Start menu."""
        from .. import wsl

        try:
            found = self.windows_program(str(argv[0]))
            if found:
                wsl.start(*found, self.program_args(argv[1:]), self.cwd)
        except wsl.WindowsError as exc:
            raise ShellError(f'"{argv[0]}" - {exc}') from None
        return found is not None

    def windows_program(self, name: str) -> tuple[str, str] | None:
        from .. import wsl

        if not self.under_dm or self.remote or '/' in name or not wsl.here():
            return None
        return wsl.find(name)

    def wants_screen(self, path: str, args: list[str], stdin: TextIO, stdout: TextIO) -> bool:
        """Is this a desktop program, typed in a pad on IdaiOS's own screen?"""
        from ..borrow import programs

        if (
            not self.under_dm
            or self.remote
            or os.environ.get('DISPLAY')
            or os.environ.get('WAYLAND_DISPLAY')
        ):
            return False
        try:
            if not (stdin.isatty() and stdout.isatty()):
                return False
        except ValueError:
            return False
        return not programs.only_prints(args) and programs.title(os.path.basename(path)) is not None

    def borrow_screen(self, path: str, args: list[str]) -> int:
        python = ['env', f'PYTHONPATH={DN_HOME}', sys.executable, '-m', 'idaios.borrow.client']
        return self.run_linux([*python, path, *args], self.stdin, self.stdout, self.stderr)

    def run_linux(self, argv: list[str], stdin: TextIO, stdout: TextIO, stderr: TextIO) -> int:
        with lend_terminal():
            return self._run_linux(argv, stdin, stdout, stderr)

    def _run_linux(self, argv: list[str], stdin: TextIO, stdout: TextIO, stderr: TextIO) -> int:
        for f in (stdout, stderr, self.stdout):
            try:
                f.flush()
            except (OSError, ValueError):
                pass
        fin, fout, ferr = _fd_or_pipe(stdin), _fd_or_pipe(stdout), _fd_or_pipe(stderr)
        env = os.environ.copy()
        env['PWD'] = self.cwd
        try:
            names.unpack([self.cwd], deep=True)  # it may read whatever is there
        except names.NameError_ as exc:
            self.report('sh', str(exc))
        try:
            proc = subprocess.Popen(
                argv,
                cwd=self.cwd,
                env=env,
                stdin=fin if fin is not None else subprocess.PIPE,
                stdout=fout if fout is not None else subprocess.PIPE,
                stderr=ferr if ferr is not None else subprocess.PIPE,
                restore_signals=True,
            )
        except OSError as exc:
            raise ShellError(f'"{argv[0]}" - {_os_message(exc)}') from None
        pumps = []
        if fin is None:
            pumps.append(threading.Thread(target=_pump_in, args=(stdin, proc.stdin), daemon=True))
        if fout is None:
            pumps.append(
                threading.Thread(target=_pump_out, args=(proc.stdout, stdout), daemon=True)
            )
        if ferr is None:
            pumps.append(
                threading.Thread(target=_pump_out, args=(proc.stderr, stderr), daemon=True)
            )
        for t in pumps:
            t.start()
        old = signal.getsignal(signal.SIGINT)
        try:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        except ValueError:
            old = None  # not in the main thread
        try:
            while True:
                try:
                    code = proc.wait()
                    break
                except KeyboardInterrupt:
                    continue
        finally:
            if old is not None:
                signal.signal(signal.SIGINT, old)
        for t in pumps:
            t.join(2)
        if code < 0:
            code = 128 - code
        return code

    def program_args(self, args: list[Arg]) -> list[str]:
        """Arguments for a Linux program: wildcards and Aegis names expanded."""
        out: list[str] = []
        for a in args:
            if a.wild:
                try:
                    ms = wild.expand(
                        a.raw, lambda n: names.to_linux(n, self.cwd, self.nd), self.ignore_case
                    )
                except (AegisRegexError, OSError):
                    ms = []
                if ms and archives.holds(ms[0].path):
                    out.extend(self.for_program([m.path for m in ms]))
                    continue
                if ms:
                    out.extend(names.drive_path(m.shown) for m in ms)
                    continue
            s = str(a)
            if s.startswith(('//', '~', '/SYS/')) or s == '/SYS':
                try:
                    s = names.to_linux(s, self.cwd, self.nd)
                except OSError:
                    pass  # an unknown node: the program gets the name as it was typed
            elif names.is_user_name(s):
                path = names.to_linux(s, self.cwd, self.nd)
                if not names.is_user_name(path):  # in /home; otherwise the name is right as typed
                    s = path + ('/' if s.endswith('/') else '')
            elif archives.leads_in(s) or versions.leads_in(os.path.join(self.cwd, s)):
                path = names.to_linux(s, self.cwd, self.nd)
                if archives.holds(path):
                    s = path
            out.extend(self.for_program([s]) if archives.holds(s) else [names.drive_path(s)])
        return out

    def for_program(self, paths: list[str]) -> list[str]:
        """Linux has no names for what is in an archive.  It gets where that is, and since
        nobody knows what the program will read, all of it is there."""
        names.unpack(paths, deep=True)
        return paths

    def go_home(self, who: str, first: bool = False) -> None:
        """Start where the account lives, on whichever node that is, as an
        Apollo did.  If that node is off, start in the home on this one.  That is said
        when it is found out and in the ``first`` shell after log-in, not in each one."""
        node = names.account_node()
        try:
            home = names.account_home()
            os.chdir(home)
        except OSError as exc:
            if node and away.is_off(node) and not away.to_be_said(node) and not first:
                return
            why = str(exc) if isinstance(exc, names.NameError_) else (exc.strerror or '').lower()
            self.report(who, f'{why}.  Starting in {names.to_aegis(self.cwd)}')
            return
        except KeyboardInterrupt:  # no need to wait for a node that you know is off
            if node:
                away.went(node)  # nor in the next shell
            self.report(who, f'quit.  Starting in {names.to_aegis(self.cwd)}')
            return
        self.cwd = self.nd = home

    def start_in(self, name: str) -> None:
        """For CP -WD.  The shell goes there itself, since the DM must not wait for
        a node that may be off."""
        try:
            path = names.inside(names.to_linux(name, self.cwd, self.nd))
            os.chdir(path)
        except OSError as exc:
            why = (
                str(exc)
                if isinstance(exc, names.NameError_)
                else f'"{name}" - {(exc.strerror or "").lower()}'
            )
            self.report('sh', f'{why}.  Starting in {names.to_aegis(self.cwd)}')
            return
        except KeyboardInterrupt:
            self.report('sh', f'quit.  Starting in {names.to_aegis(self.cwd)}')
            return
        self.cwd = path

    def run_script(
        self, path: str, args: list[str], stdin=None, stdout=None, stderr=None, flags: str = ''
    ) -> int:
        """Run an Aegis script in a new shell level (its own variables), with
        the shell ``flags`` given turned on."""
        text = Path(path).read_text(encoding='utf-8', errors='replace')
        sub = Shell(
            stdin or self.stdin, stdout or self.stdout, stderr or self.stderr, [path, *args]
        )
        sub.cwd = self.cwd
        sub.nd = self.nd
        sub.csr = list(self.csr)
        sub.ignore_case = self.ignore_case
        sub.tty_in = self.tty_in
        sub.remote = self.remote
        sub.tree = self.tree
        # A script starts with this level's EON and RDYM.  Its own EON or EOFF
        # ends with it; a ready message it turned on stays on.
        sub.flags['E'], sub.ready = self.flags['E'], self.ready
        for f in flags:
            sub.flags[f] = True
        saved = os.getcwd()
        try:
            return sub.run_toplevel(text)
        finally:
            self.ready = self.ready or sub.ready
            self.tree = sub.tree
            os.chdir(saved)

    def run_toplevel(self, text: str) -> int:
        try:
            return self.run_text(text)
        except ReturnSignal as r:
            return r.status
        except (LoopExit, LoopNext):
            self.report('sh', 'EXIT or NEXT outside a loop')
            return ERROR
        except ShellQuit as q:
            return q.status

    # ------------------------------------------------------------- queries

    def query(self, prompt: str) -> str:
        while True:
            self.stderr.write(prompt + ' ')
            self.stderr.flush()
            line = self.tty_in.readline()
            if not line:
                return 'q'
            ans = line.strip().lower()
            if ans == '' and self.query_default:
                ans = self.query_default
            if ans.startswith('d '):
                d = ans[2:].strip()
                self.query_default = {'yes': 'y', 'no': 'n', 'none': None}.get(
                    d, self.query_default
                )
                continue
            if ans[:1] in ('y', 'n', 'q', 'g'):
                return ans[:1]
            self.stderr.write('Answer y (yes), n (no), q (quit) or g (yes to all the rest).\n')

    # ------------------------------------------------------------- interactive

    def dm_command(self, cmd: str) -> bool:
        """Ask the DM to run a DM command.  Returns False when not under a DM."""
        if not self.under_dm:
            return False
        self.dm_note('dm', cmd)
        return True

    def dm_note(self, kind: str, text: str) -> None:
        if kind == 'node' and self.tree:
            self.tree.sent = ''  # CRP: the window forgets it, and is told again afterwards
        self.stdout.write(dm_note(self.dm_token, kind, text))
        self.stdout.flush()

    def tell_tree(self, changed: bool = True) -> None:
        """Have the DM draw the directory on top as it is now; ``changed`` after a command."""
        if self.tree:
            news = self.tree.note(self, changed)
            if news:
                self.dm_note('tree', news)

    def look_until_typed(self) -> None:
        """While nothing is typed, see to it that the directory on top stays true: other
        windows make and delete files too."""
        while self.tree and not select.select([self.stdin], [], [], self.tree.pause())[0]:
            if self.tree.due():
                self.tell_tree(changed=False)

    use_readline = False
    #: The line being run was a question, typed without ASK in front.
    plain_question = False

    def prompts(self) -> tuple[str, str]:
        """For a command, and for the rest of one.  With a directory on top they are OPD's,
        but a prompt that SET gave stays."""
        mine = (self.prompt1, self.prompt2)
        if self.tree is None:
            return mine
        first, rest = (o if m == p else m for m, p, o in zip(mine, PROMPTS, OPD_PROMPTS))
        return first, rest

    def read_line(self, prompt: str) -> str:
        """Read one line of input, showing ``prompt`` when interactive."""
        if self.use_readline:
            try:
                return input(prompt) + '\n'
            except EOFError:
                self.stdout.write('\n')
                return ''
        if self.under_dm and self.interactive:
            self.settle_terminal()
        if self.interactive:
            self.stdout.write(prompt)
            self.stdout.flush()
        if self.under_dm and self.interactive:
            self.look_until_typed()
        return self.stdin.readline()

    _terminal = None

    def settle_terminal(self) -> None:
        """Before a prompt: put back a terminal that a program left with echo
        off, and tell the DM that the next line is a command (RECALL -O looks
        for its output), and what it needs to complete names in it; from another
        node, also where this shell is."""
        import termios

        try:
            if self._terminal is None:
                self._terminal = termios.tcgetattr(self.stdin.fileno())
            else:
                termios.tcsetattr(self.stdin.fileno(), termios.TCSADRAIN, self._terminal)
        except (termios.error, OSError, ValueError):
            pass
        if self.under_dm:
            nd = names.for_other_nodes(self.nd) if self.remote else self.nd
            self.dm_note('prompt', json.dumps({'nd': nd, 'csr': self.csr}))
            if self.tree:
                self.tree.follow(self.cwd)
                self.tell_tree()
        if self.remote:
            self.dm_note('where', names.for_other_nodes(self.cwd))
            self.remote.tell()

    def repl(self) -> int:
        """Read commands from standard input until end of file."""
        buf = ''
        while True:
            try:
                line = self.read_line(self.prompts()[1 if buf else 0])
            except KeyboardInterrupt:
                self.stdout.write('\n')
                buf = ''
                continue
            if not line:
                if self.remote:
                    self.stdout.write('\n')
                    self.stdout.flush()
                return self.status
            if self.flags['V']:
                self.stderr.write(line if line.endswith('\n') else line + '\n')
            self.plain_question = self.interactive and not buf and is_question(line, self)
            buf += line
            try:
                stmts = [_asking(line.strip())] if self.plain_question else parse(buf)
            except Incomplete:
                continue
            except ParseError as exc:
                self.report('sh', str(exc))
                buf = ''
                continue
            buf = ''
            try:
                self.run_list(stmts)
            except KeyboardInterrupt:
                self.stdout.write('\n')
                self.report('sh', 'quit')
            except ReturnSignal as r:
                self.status = r.status
                if not self.interactive:
                    return r.status
            except (LoopExit, LoopNext):
                self.report('sh', 'EXIT or NEXT outside a loop')
            except ShellQuit as q:
                return q.status


class RemoteTerminal:
    """In a shell that CRP made on this node for a pad on another: the DM there
    can't see this terminal, so tell it when a program turns echo off (to read
    a password) and on again."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.paused = False  # another CRP is running, and speaks for itself
        self.echo = True
        if token:
            threading.Thread(target=self._watch, daemon=True).start()

    def _now(self) -> bool:
        import termios

        try:
            return bool(termios.tcgetattr(0)[3] & termios.ECHO)
        except termios.error:
            return True

    def tell(self) -> None:
        self.echo = self._now()
        os.write(1, dm_note(self.token, 'echo', 'on' if self.echo else 'off').encode())

    def _watch(self) -> None:
        while True:
            time.sleep(0.05)
            if not self.paused and self._now() != self.echo:
                try:
                    self.tell()
                except OSError:
                    return


# --------------------------------------------------------------------------
# helpers


def _times() -> tuple[float, float]:
    """Processor time this process and its finished programs used, and the clock."""
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system, time.monotonic()


def _asking(question: str) -> Pipeline:
    """The command ASK 'question', whatever quotes and other marks are in it."""
    return Pipeline(
        [Simple([Word([Seg('lit', t, True, raw_escape(t))]) for t in ('ask', question)])]
    )


def _quote(a: str) -> str:
    if a and all(c.isalnum() or c in '-_./=+,:' for c in a):
        return a
    return "'" + a.replace("'", "'@''") + "'"


def _is_text(path: str) -> bool:
    try:
        with open(path, 'rb') as f:
            head = f.read(512)
    except OSError:
        return False
    return b'\0' not in head


def _is_terminal(f) -> bool:
    try:
        return f.isatty()
    except (AttributeError, ValueError):
        return False


def _fd_or_pipe(f) -> int | None:
    try:
        return f.fileno()
    except (AttributeError, io.UnsupportedOperation, ValueError):
        return None


def _pump_in(src: TextIO, dst) -> None:
    try:
        for line in src:
            dst.write(line.encode())
            dst.flush()
    except (OSError, ValueError):
        pass
    finally:
        try:
            dst.close()
        except OSError:
            pass


def _pump_out(src, dst: TextIO) -> None:
    try:
        for chunk in iter(lambda: src.read1(4096), b''):
            dst.write(chunk.decode('utf-8', 'replace'))
            dst.flush()
    except (OSError, ValueError):
        pass


def _os_message(exc: OSError) -> str:
    msg = exc.strerror or str(exc)
    if exc.filename:
        return f'"{exc.filename}" - {msg.lower()}'
    return msg.lower()
