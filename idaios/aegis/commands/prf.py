"""PRF: print files."""

from __future__ import annotations

import base64
import os
import re
import shlex
import time
from dataclasses import dataclass, replace

from ...prt import PrintError, page, queue
from .. import names
from ..node import local_node
from ..opts import parse
from ..shell import ERROR, OK, Arg, Ctx, ShellError, command

_PRF = (
    'PRF [pathname ...] [-PR printer] [-S node] [-COP n] [options]  or  PRF -INTER  or  PRF -READ  or  '
    'PRF -CANCEL job  or  PRF -LIST_PRINTERS  (HELP PRF has the options)'
)


@dataclass(frozen=True)
class Option:
    name: str
    least: int  # letters that are enough
    kind: str  # flag, onoff, text, whole, number, or the words to choose from
    default: object = None

    @property
    def short(self) -> str:
        return self.name[: self.least].lower()


_BOTH = 'PORTRAIT LANDSCAPE'
OPTIONS = [
    Option('PRINTER', 2, 'text'),
    Option('SITE', 1, 'text'),
    Option('COPIES', 3, 'whole', 1),
    Option('SIDES', 3, '1 2'),
    Option('BANNER', 3, 'onoff'),
    Option('TEXT', 4, 'flag', False),
    Option('PAPER_SIZE', 5, ' '.join(page.PAPERS), 'A'),
    Option('ORIENTATION', 6, _BOTH, 'PORTRAIT'),
    Option('NPAG', 4, 'flag', False),
    Option('MARGINS', 7, 'onoff', True),
    Option('TOP', 3, 'number', 0.5),
    Option('BOTTOM', 3, 'number', 0.5),
    Option('LEFT', 4, 'number', 0.5),
    Option('RIGHT', 5, 'number', 0.5),
    Option('HEADERS', 7, 'onoff', True),
    Option('HEAD_STRING', 4, 'text', page.Layout.head),
    Option('FOOT_STRING', 4, 'text', ''),
    Option('FTN', 3, 'onoff', False),
    Option('WRAP', 4, 'onoff', False),
    Option('COLUMNS', 3, '1 2', '1'),
    Option('LPI', 3, 'number', 6.0),
    Option('PITCH', 5, 'number', 12.0),
    Option('POINT', 5, 'number'),
    Option('WEIGHT', 6, 'LIGHT MEDIUM BOLD', 'MEDIUM'),
]
# What PRF is to do, on the command line only.
ACTIONS = [
    Option('INTERACTIVE', 5, 'flag'),
    Option('NDB', 3, 'flag'),
    Option('CONFIG_FILE', 6, 'text'),
    Option('READ', 4, 'flag'),
    Option('CANCEL', 3, 'whole'),
    Option('CHECK', 5, 'flag'),
    Option('LIST_PRINTERS', 4, 'flag'),
]


def _option(word: str, among: list[Option]) -> Option | None:
    w = word.lstrip('-').upper()
    exact = [o for o in among if o.name == w]
    fits = exact or [o for o in among if len(w) >= o.least and o.name.startswith(w)]
    return fits[0] if fits else None


def take(words: list, among: list[Option]) -> tuple[dict[str, object], list]:
    """Options with their values, and the other words."""
    got: dict[str, object] = {}
    rest = []
    i = 0
    while i < len(words):
        word = words[i]
        i += 1
        if not (word.startswith('-') and len(word) > 1):
            rest.append(word)
            continue
        o = _option(word, among)
        if o is None:
            m = re.fullmatch(r'(-[A-Za-z_]+)(\d[\d.]*)', word)  # -LPI8
            o = _option(m[1], among) if m else None
            if o is None or o.kind not in ('whole', 'number'):
                raise ShellError(f'"{word}" - unknown option.  HELP PRF lists them')
            words = [*words[:i], m[2], *words[i:]]
        if o.kind == 'flag':
            got[o.name] = True
            continue
        if o.kind == 'onoff':
            on = (
                i >= len(words) or words[i].upper() not in ('ON', 'OFF') or words[i].upper() == 'ON'
            )
            i += i < len(words) and words[i].upper() in ('ON', 'OFF')
            got[o.name] = on
            continue
        if i >= len(words):
            raise ShellError(f'option {word} needs a value')
        got[o.name] = _value(o, word, str(words[i]))
        i += 1
    return got, rest


def _value(o: Option, word: str, text: str) -> object:
    if o.kind == 'text':
        return text
    if o.kind in ('whole', 'number'):
        try:
            n = int(text) if o.kind == 'whole' else float(text)
        except ValueError:
            raise ShellError(f'"{text}" is not a number (option {word})') from None
        margin = o.name in ('TOP', 'BOTTOM', 'LEFT', 'RIGHT')
        if not (0 if margin else 1) <= n <= (999_999 if o.name == 'CANCEL' else 100):
            raise ShellError(f'"{text}" is out of range (option {word})')
        return n
    choices = o.kind.split()
    t = text.upper()
    fits = [c for c in choices if c == t] or [
        c
        for c in choices
        if o.name in ('ORIENTATION', 'WEIGHT') and len(t) >= 4 and c.startswith(t)
    ]
    if not fits:
        raise ShellError(f'"{text}" - {word} takes {", ".join(choices)}')
    return fits[0]


def _words(line: str) -> list[str]:
    lexer = shlex.shlex(line, posix=True, punctuation_chars=False)
    lexer.whitespace_split, lexer.commenters, lexer.escape = True, '', ''
    try:
        return list(lexer)
    except ValueError:
        raise ShellError('a quote is not closed') from None


def _isatty(f) -> bool:
    try:
        return f.isatty()
    except ValueError:
        return False


class Printing:
    """The options in force, which last from file to file in interactive mode."""

    def __init__(self, ctx: Ctx, database: bool = True, config: str = '') -> None:
        self.ctx, self.database, self.config = ctx, database, config
        self.settings: dict[str, object] = {}
        self.last: tuple[str, int] | None = None  # the node and number of the last job
        self.start()

    def start(self) -> None:
        self.settings = {}
        own = os.path.expanduser('~/user_data/startup.prf')
        if self.database and os.path.isfile(own):
            self.read_options(own)
        if self.config:
            self.read_options(self.ctx.path(self.config))

    def read_options(self, path: str) -> None:
        """One option to a line, without its hyphen."""
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                rows = f.read().splitlines()
        except OSError as exc:
            raise ShellError(f'"{self.ctx.show(path)}" - {(exc.strerror or "").lower()}') from None
        for n, row in enumerate(rows, 1):
            words = _words(row)
            if not words:
                continue
            try:
                got, rest = take(['-' + words[0].lstrip('-'), *words[1:]], OPTIONS)
                if rest:
                    raise ShellError(f'"{rest[0]}" is one word too many')
            except ShellError as exc:
                raise ShellError(f'{self.ctx.show(path)}, line {n}: {exc}') from None
            self.settings |= got

    def get(self, name: str):
        o = next(o for o in OPTIONS if o.name == name)
        return self.settings.get(name, o.default)

    def site(self) -> str:
        from .network import node_named

        return node_named(str(self.get('SITE'))).id if self.get('SITE') else ''

    def where(self) -> tuple[str, str]:
        return queue.find(str(self.get('PRINTER') or ''), self.site())

    # ------------------------------------------------------------------ printing
    def layout(self) -> page.Layout:
        get = self.get
        return page.Layout(
            paper=str(get('PAPER_SIZE')),
            landscape=get('ORIENTATION') == 'LANDSCAPE',
            margins=bool(get('MARGINS')) and not get('NPAG'),
            headers=bool(get('HEADERS')),
            top=get('TOP'),
            bottom=get('BOTTOM'),
            left=get('LEFT'),
            right=get('RIGHT'),
            head=str(get('HEAD_STRING')),
            foot=str(get('FOOT_STRING')),
            pitch=self.settings.get('PITCH'),
            point=self.settings.get('POINT'),
            lpi=self.settings.get('LPI'),
            columns=int(get('COLUMNS')),
            wrap=bool(get('WRAP')),
            bold=get('WEIGHT') == 'BOLD',
            fortran=bool(get('FTN')),
        )

    def send(self, data: bytes, name: str, changed: float | None, place: tuple[str, str]) -> None:
        """Queue one file.  ``name`` is "" for standard input."""
        shown = f'"{name}"' if name else 'Standard input'
        kind = _kind(data)
        if kind == '':
            raise ShellError(
                f"{shown} is not text, a PDF, PostScript or a picture, so it can't be printed"
            )
        if len(data) > queue.LARGEST:
            raise ShellError(f'{shown} is too large to print')
        node, printer = place
        ask = {
            'do': 'print',
            'printer': printer,
            'title': name.rsplit('/', 1)[-1] or 'standard input',
            'copies': self.get('COPIES'),
            'sides': int(self.get('SIDES') or 0),
            'banner': self.get('BANNER'),
            'landscape': self.get('ORIENTATION') == 'LANDSCAPE',
        }
        if kind == 'text' or (self.get('TEXT') and kind == 'postscript'):
            how = self.layout()
            try:
                made = page.make(data.decode('utf-8', 'replace'), how, name, changed)
            except ValueError as exc:
                raise ShellError(str(exc)) from None
            if not made.count:
                raise ShellError(f'{shown} is empty')
            if made.cut:
                self.ctx.err(
                    f'{made.cut} line{"s" if made.cut > 1 else ""} of {shown} cut off at column {made.width}.  '
                    '-WRAP prints all of it'
                )
            if made.unknown:
                self.ctx.err(
                    f"{shown} has characters the printer's font lacks, printed as ?: "
                    + ' '.join(sorted(made.unknown)[:10])
                )
            data = made.pdf
            ask['media'] = page.PAPERS[how.paper][2]
        else:
            ask['picture'] = kind == 'picture'
            if 'PAPER_SIZE' in self.settings:
                ask['media'] = page.PAPERS[str(self.get('PAPER_SIZE'))][2]
        ask['data'] = base64.b64encode(data).decode()
        job = queue.at(node, ask)['job']
        self.last = (node, job)
        site = f' at //node_{node}' if node != local_node().id else ''
        self.ctx.stdout.write(f'{shown} queued for printing{site}.  Job {job} on {printer}.\n')
        self.ctx.stdout.flush()

    def files(self, args: list[Arg]) -> int:
        """Queue files, or standard input.  One that fails doesn't stop the others."""
        place = self.where()
        if not args:
            data, changed = _standard_input(self.ctx), None
            self.send(data, '', changed, place)
            return OK
        st = OK
        todo = []
        for a in args:
            for one in self.ctx.names_from(a) if a.startswith('*') else [a]:
                todo.append(one)
        for a in todo:
            try:
                for m in self.ctx.expand(a):
                    if a.wild and os.path.isdir(m.path):
                        continue
                    try:
                        with open(m.path, 'rb') as f:
                            data = f.read(queue.LARGEST + 1)
                            changed = os.fstat(f.fileno()).st_mtime
                    except OSError as exc:
                        why = names.why_not(m.path, (exc.strerror or '').lower())
                        raise ShellError(f'"{m.shown}" - {why}') from None
                    self.send(data, names.to_aegis(m.path), changed, place)
            except (ShellError, PrintError) as exc:
                self.ctx.err(str(exc))
                st = ERROR
        return st

    # ------------------------------------------------------------------ the queues
    def read(self, printer: str = '') -> int:
        """List what waits: for one printer, at one node, or everywhere."""
        name = printer or str(self.get('PRINTER') or '')
        if name:
            node, name = queue.find(name, self.site())
            found: dict = {node: queue.at(node, {'do': 'jobs'})}
        elif self.site():
            found = {self.site(): queue.at(self.site(), {'do': 'jobs'})}
        else:
            found = queue.everywhere('jobs')
        me, out, st = local_node().id, self.ctx.stdout.write, OK
        rows, says = [], {}
        for nid, answer in found.items():
            if isinstance(answer, Exception):
                self.ctx.err(str(answer))
                st = ERROR
                continue
            for j in answer['jobs']:
                if not name or j['printer'] == name:
                    rows.append((j, nid))
                    if j['printer'] in answer['says']:
                        says[j['printer']] = answer['says'][j['printer']]
        if not rows:
            if st == OK:
                out('Nothing is waiting to be printed' + (f' on {name}' if name else '') + '.\n')
            return st
        w = max(4, *(len(j['title']) for j, _ in rows))
        out(f'{"Job":>5}  {"User":<10}  {"Queued":<11}  {"File":<{w}}  Printer\n')
        for j, nid in rows:
            when = time.strftime('%m/%d %H:%M', time.localtime(j['when'])) if j['when'] else ''
            out(
                f'{j["job"]:>5}  {j["user"]:<10}  {when:<11}  {j["title"]:<{w}}  {j["printer"]}'
                + (f' at //node_{nid}' if nid != me else '')
                + ('  (printing)' if j['now'] else '')
                + '\n'
            )
        for p, text in says.items():
            out(f'{p} says: {text}.\n')
        return st

    def cancel(self, job: int | None) -> int:
        if job is None:
            if self.last is None:
                raise ShellError('which job?  READ lists them')
            node, job = self.last
        elif self.site():
            node = self.site()
        elif self.last and self.last[1] == job:
            node = self.last[0]
        else:
            node = self._holder(job)
        queue.at(node, {'do': 'cancel', 'job': job})
        self.ctx.stdout.write(f'Job {job} cancelled.\n')
        return OK

    @staticmethod
    def _holder(job: int) -> str:
        """The node where a job waits.  Each node numbers its own."""
        found = queue.everywhere('jobs')
        nodes = [
            nid
            for nid, a in found.items()
            if isinstance(a, dict) and any(j['job'] == job for j in a['jobs'])
        ]
        if len(nodes) > 1:
            raise ShellError(
                f'there is a job {job} at '
                + ' and at '.join(f'//node_{n}' for n in nodes)
                + '.  Say which with -S'
            )
        if not nodes:
            for a in found.values():
                if isinstance(a, Exception):
                    raise a
            raise ShellError(f'there is no job {job} waiting')
        return nodes[0]

    def check(self) -> int:
        node, printer = self.where()
        self.ctx.stdout.write(
            f'{printer} is there'
            + (f', at //node_{node}' if node != local_node().id else '')
            + '.\n'
        )
        return OK

    def list_printers(self) -> int:
        me, st = local_node().id, OK
        site = self.site()
        found = {site: queue.at(site, {'do': 'printers'})} if site else queue.everywhere('printers')
        seen: dict[str, list[str]] = {}
        for nid, answer in found.items():
            if isinstance(answer, Exception):
                self.ctx.err(str(answer))
                st = ERROR
                continue
            for p in answer['printers']:
                seen.setdefault(p, []).append(nid)
        if not seen:
            self.ctx.stdout.write('No printer answers.  Is it on, and on the same network?\n')
            return st
        w = max(7, *map(len, seen))
        self.ctx.stdout.write(f'{"Printer":<{w}}  Seen from\n')
        for p, nodes in seen.items():
            self.ctx.stdout.write(
                f'{p:<{w}}  '
                + ', '.join(f'//node_{n}' + (' (this node)' if n == me else '') for n in nodes)
                + '\n'
            )
        return st

    # ------------------------------------------------------------------ interactive mode
    def prompt(self) -> int:
        ctx = self.ctx
        while True:
            try:
                ctx.stdout.write('PRF> ')
                ctx.stdout.flush()
                line = ctx.stdin.readline()
                if not line:
                    ctx.stdout.write('\n')
                    return OK
                if not self.command(line.strip()):
                    return OK
            except KeyboardInterrupt:
                ctx.stdout.write('\n')
            except (ShellError, PrintError) as exc:
                ctx.err(str(exc))

    def command(self, line: str) -> bool:
        """Do one line.  False is QUIT."""
        first, _, more = line.partition(' ')
        word, more = first.upper(), more.strip()

        def is_(name: str, least: int) -> bool:
            return len(word) >= least and name.startswith(word)

        if not word:
            return True
        if word.startswith('-'):
            got, rest = take(_words(line), OPTIONS)
            if rest:
                raise ShellError(f'"{rest[0]}" - to print a file, type PRINT and its name')
            self.settings |= got
        elif is_('QUIT', 1):
            return False
        elif is_('PRINT', 1):
            got, rest = take([Arg(w, w) for w in _words(more)], OPTIONS)
            if not rest:
                raise ShellError('print which file?')
            kept = self.settings
            self.settings = kept | got  # these are for this file only
            try:
                self.files(rest)
            finally:
                self.settings = kept
        elif is_('READ', 1):
            self.read(more)
        elif is_('CANCEL', 3):
            if more and not (more.isascii() and more.isdecimal()):
                raise ShellError(f'"{more}" - CANCEL takes a job\'s number; READ lists them')
            self.cancel(int(more) if more else None)
        elif is_('GET', 3):
            self.show(more)
        elif is_('INITIALIZE', 4):
            self.start()
        elif word == 'WD':
            self.ctx.shell.run_toplevel(f'wd {more}')
        elif is_('SHELL', 2):
            self.ctx.shell.run_toplevel(more or 'sh')
        elif is_('HELP', 1):
            self.ctx.shell.run_toplevel('help prf')
        else:
            raise ShellError(
                f'"{first}" - not a command here.  PRINT, READ, CANCEL, GET, INIT, WD, SHELL, QUIT, '
                'or an option such as -PR'
            )
        return True

    def show(self, word: str) -> None:
        o = _option(word, OPTIONS)
        if o is None:
            raise ShellError(f'"{word}" - not an option.  HELP lists them')
        v = self.settings.get(o.name, o.default)
        if o.name == 'PRINTER' and v is None:
            v = self.where()[1]
        text = (
            {True: 'on', False: 'off', None: 'not set'}.get(v)
            if v is None or isinstance(v, bool)
            else (f'{v:g}' if isinstance(v, float) else str(v))
        )
        self.ctx.stdout.write(f'{o.short} = {text}\n')


def _kind(data: bytes) -> str:
    """What a file holds, by how it starts: "" if it can't be printed."""
    if data.startswith(b'%PDF'):
        return 'pdf'
    if data.startswith((b'%!', b'\x04%!')):
        return 'postscript'
    if data.startswith((b'\x89PNG\r\n', b'\xff\xd8\xff')):
        return 'picture'
    return '' if b'\0' in data[:8192] else 'text'


def _standard_input(ctx: Ctx) -> bytes:
    if _isatty(ctx.stdin):
        ctx.stdout.write('Type what to print.  Ctrl+Z on a line of its own ends it.\n')
        ctx.stdout.flush()
    raw = getattr(ctx.stdin, 'buffer', None)
    return (
        raw.read(queue.LARGEST + 1)
        if raw is not None
        else ctx.stdin.read().encode('utf-8', 'replace')
    )


@command('PRF', 'PRINT_FILE', 'print files')
def cmd_prf(ctx: Ctx) -> int:
    for a in ctx.args:
        if a.upper() in ('-HELP', '-USAGE', '-VERSION'):
            parse(replace(ctx, args=[a]), {}, _PRF)
    got, rest = take(list(ctx.args), OPTIONS + ACTIONS)
    does = {k: got.pop(k) for k in [o.name for o in ACTIONS] if k in got}
    acts = [k for k in ('INTERACTIVE', 'READ', 'CANCEL', 'CHECK', 'LIST_PRINTERS') if k in does]
    if len(acts) > 1:
        raise ShellError(f'one thing at a time.  Usage: {_PRF}')
    if acts and rest:
        raise ShellError(f'"{rest[0]}" - no file goes with -{acts[0]}')
    it = Printing(ctx, 'NDB' not in does, str(does.get('CONFIG_FILE') or ''))
    it.settings |= got
    try:
        if not acts:
            return it.files(rest)
        if acts[0] == 'INTERACTIVE':
            return it.prompt()
        if acts[0] == 'READ':
            return it.read()
        if acts[0] == 'CANCEL':
            return it.cancel(int(does['CANCEL']))  # type: ignore[call-overload]
        return it.check() if acts[0] == 'CHECK' else it.list_printers()
    except PrintError as exc:
        raise ShellError(str(exc)) from None
