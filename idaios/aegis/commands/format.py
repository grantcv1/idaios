"""FMT: format text, by requests that start with a dot.

A line of output is a list of cells, ``(character, style)``, so that a word
that is underlined or bold is measured by what shows.  Underlining and bold
are written as printers of the day took them, by overstriking: ``_``,
backspace, letter; and letter, backspace, letter.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator

from ..opts import parse
from ..shell import OK, Ctx, ShellError, command
from .files import expand_all

PLAIN, UNDER, BOLD = 0, 1, 2
Cells = list[tuple[str, int]]
FIXED = '\ue000'  # a blank that filling leaves alone
DEEP = 100  # macros and .so files inside each other


def write_cells(cells: Cells) -> str:
    out = []
    for c, style in cells:
        c = ' ' if c == FIXED else c
        out.append(
            f'_\b{c}'
            if style & UNDER and c != ' '
            else f'{c}\b{c}'
            if style & BOLD and c != ' '
            else c
        )
    return ''.join(out)


class Formatter:
    def __init__(
        self, ctx: Ctx, out, first: int, last: int | None, offset: int, stop: bool
    ) -> None:
        self.ctx, self.out = ctx, out
        self.first, self.last, self.stop = first, last, stop
        self.sources: list[Iterator[str]] = []
        self.files: list = []
        self.macros: dict[str, list[str]] = {}
        self.registers: dict[str, int] = {}
        self.fill = self.just = True
        self.pl, self.po, self.rm, self.indent, self.ls = 66, offset, 65, 0, 1
        self.m = [3, 2, 2, 3]  # .m1 to .m4
        self.ti: int | None = None
        self.head = {0: '', 1: ''}  # for even and odd pages
        self.foot = {0: '', 1: ''}
        self.center = self.under = self.cont = self.bold = 0
        self.control, self.space, self.tab, self.lead = '.', '#', '\t', ' '
        self.tabs: list[int] = []
        self.page, self.next_page, self.lineno = 0, 1, 0  # lineno 0: between pages
        self.words: list[Cells] = []
        self.from_left = True

    # ------------------------------------------------------------- input
    def feed(self, lines: Iterator[str]) -> None:
        self.sources.append(lines)
        while self.sources:
            line = next(self.sources[-1], None)
            if line is None:
                self.sources.pop()
            elif (
                line.startswith(self.control)
                and len(line) > 1
                and line[1] not in (' ', self.control)
            ):
                self.request(line[1:])
            else:
                self.text(line)

    def push(self, lines: Iterator[str]) -> None:
        if len(self.sources) >= DEEP:
            raise ShellError('FMT: macros or files are nested too deeply')
        self.sources.append(lines)

    def number(self, arg: str, now: int, default: int, least: int = 0) -> int:
        """``n`` sets it, ``+n`` and ``-n`` change it."""
        arg = self.expand_registers(arg.strip())
        m = re.match(r'([-+]?)(\d+)', arg)
        if not m:
            return max(least, default)
        n = int(m[2])
        return max(least, now + n if m[1] == '+' else now - n if m[1] == '-' else n)

    def expand_registers(self, s: str) -> str:
        return re.sub(r'@n(.)', lambda m: str(self.registers.get(m[1], 0)), s)

    def request(self, line: str) -> None:
        m = re.match(r'(\S{1,2})(\S*)\s*(.*)', line)
        name, arg = m[1].lower(), (m[2] + ' ' + m[3]).strip()
        if m[1] in self.macros:
            args = arg.split()
            self.push(
                iter(
                    [
                        re.sub(
                            r'\$([1-9])',
                            lambda k: args[int(k[1]) - 1] if int(k[1]) <= len(args) else '',
                            s,
                        )
                        for s in self.macros[m[1]]
                    ]
                )
            )
            return
        if name[0] == '#':
            return
        fn = getattr(self, 'do_' + name, None)
        if fn is None:
            self.ctx.err(f'"{self.control}{name}" - not a request FMT knows')
            return
        fn(arg)

    # ------------------------------------------------------------- requests
    def do_br(self, arg: str) -> None:
        self.flush()

    def do_bp(self, arg: str) -> None:
        self.flush()
        if self.lineno:
            self.finish_page()
        self.next_page = self.number(arg, self.next_page, self.next_page)

    def do_fi(self, arg: str) -> None:
        self.flush()
        self.fill = True

    def do_nf(self, arg: str) -> None:
        self.flush()
        self.fill = False

    def do_ju(self, arg: str) -> None:
        self.just = True

    def do_nj(self, arg: str) -> None:
        self.just = False

    def do_ce(self, arg: str) -> None:
        self.flush()
        self.center = self.number(arg, 0, 1)

    def do_ul(self, arg: str) -> None:
        self.under, self.cont = self.number(arg, 0, 1), 0

    def do_cu(self, arg: str) -> None:
        self.cont, self.under = self.number(arg, 0, 1), 0

    def do_bd(self, arg: str) -> None:
        self.bold = self.number(arg, 0, 1)

    def do_in(self, arg: str) -> None:
        self.flush()
        self.indent = min(self.number(arg, self.indent, 0), self.rm - 1)
        self.ti = None

    def do_ti(self, arg: str) -> None:
        self.flush()
        self.ti = min(self.number(arg, self.indent, 0), self.rm - 1)

    def do_rm(self, arg: str) -> None:
        self.flush()
        self.rm = self.number(arg, self.rm, 65, self.indent + 1)

    def do_ls(self, arg: str) -> None:
        self.ls = self.number(arg, self.ls, 1, 1)

    def do_pl(self, arg: str) -> None:
        self.flush()
        self.pl = self.number(arg, self.pl, 66, sum(self.m) + 1)

    def do_po(self, arg: str) -> None:
        self.flush()
        self.po = self.number(arg, self.po, 0)

    def do_sp(self, arg: str) -> None:
        self.flush()
        self.blank(self.number(arg, 0, 1))

    def do_st(self, arg: str) -> None:
        self.flush()
        n = self.number(arg.lstrip('-+'), 0, 0)
        to = self.pl - n if arg.startswith('-') else n
        if not self.lineno:
            self.start_page()
        while self.lineno and self.lineno < min(to, self.bottom() + 1):
            self.put([])

    def do_ne(self, arg: str) -> None:
        self.flush()
        if self.lineno and self.lineno + self.number(arg, 0, 1) - 1 > self.bottom():
            self.finish_page()

    def do_ta(self, arg: str) -> None:
        self.tabs = sorted(int(n) for n in re.findall(r'\d+', arg))

    def do_tc(self, arg: str) -> None:
        self.tab = arg[:1] or '\t'

    def do_rc(self, arg: str) -> None:
        self.lead = arg[:1] or ' '

    def do_cc(self, arg: str) -> None:
        self.control = arg[:1] or '.'

    def do_sc(self, arg: str) -> None:
        self.space = arg[:1] or '#'

    def do_nr(self, arg: str) -> None:
        name, _, value = arg.partition(' ')
        if name:
            self.registers[name[0]] = self.number(
                value, self.registers.get(name[0], 0), 0, -(10**9)
            )

    def do_de(self, arg: str) -> None:
        body: list[str] = []
        while True:
            line = next(self.sources[-1], None)
            if line is None or line.lower().rstrip() == self.control + 'en':
                break
            body.append(line)
        if not arg.split():
            raise ShellError('FMT: .de needs a name')
        self.macros[arg.split()[0][:2]] = body

    def do_en(self, arg: str) -> None:
        pass

    def do_so(self, arg: str) -> None:
        try:
            f = open(self.ctx.path(arg), encoding='utf-8', errors='replace')  # noqa: SIM115
        except OSError as exc:
            self.ctx.err(f'"{arg}" - {(exc.strerror or "").lower()}')
            return
        self.files.append(f)
        self.push(s.rstrip('\r\n') for s in f)

    def do_he(self, arg: str) -> None:
        self.head = {0: arg, 1: arg}

    def do_fo(self, arg: str) -> None:
        self.foot = {0: arg, 1: arg}

    def do_eh(self, arg: str) -> None:
        self.head[0] = arg

    def do_oh(self, arg: str) -> None:
        self.head[1] = arg

    def do_ef(self, arg: str) -> None:
        self.foot[0] = arg

    def do_of(self, arg: str) -> None:
        self.foot[1] = arg

    def _margin(i: int):
        def do(self, arg: str) -> None:
            default = [3, 2, 2, 3][i]
            self.m[i] = min(
                self.number(arg, self.m[i], default), self.pl - 1 - sum(self.m) + self.m[i]
            )

        return do

    do_m1, do_m2, do_m3, do_m4 = _margin(0), _margin(1), _margin(2), _margin(3)

    # ------------------------------------------------------------- text
    def cells(self, line: str) -> Cells:
        """Take out the in-line marks and set the tabs."""
        out: Cells = []
        style = PLAIN
        i = 0
        while i < len(line):
            c, two = line[i], line[i : i + 2]
            if c == '@' and i + 1 < len(line):
                if line[i + 1] == 'n' and i + 2 < len(line):
                    out += [(d, style) for d in str(self.registers.get(line[i + 2], 0))]
                    i += 3
                else:
                    out.append((line[i + 1], style))
                    i += 2
                continue
            if two == '{|' and '|}' in line[i + 2 :]:
                style |= BOLD
                i += 2
                continue
            if two == '|}' and style & BOLD:
                style &= ~BOLD
                i += 2
                continue
            if c == '{' and '}' in line[i + 1 :]:
                style |= UNDER
            elif c == '}' and style & UNDER:
                style &= ~UNDER
            elif c == self.tab:
                stop = next((t - 1 for t in self.tabs if t - 1 > len(out)), None)
                if stop is None:
                    stop = len(out) + 1 if self.tabs else (len(out) // 8 + 1) * 8
                out += [(FIXED if self.lead == ' ' else self.lead, PLAIN)] * (stop - len(out))
            else:
                out.append((FIXED if c == self.space else c, style))
            i += 1
        extra = BOLD if self.bold else 0
        self.bold = max(0, self.bold - 1)
        if self.cont:
            self.cont -= 1
            out = [(('_', s) if c == ' ' else (c, s | UNDER)) for c, s in out]
        elif self.under:
            self.under -= 1
            out = [(c, s | UNDER if c.isalnum() else s) for c, s in out]
        return [(c, s | extra) for c, s in out] if extra else out

    def text(self, line: str) -> None:
        if not line.strip():
            self.flush()
            self.blank(1)
            return
        lead = len(line) - len(line.lstrip(' '))
        if lead and self.fill and not self.center:
            self.flush()
            self.ti = min(self.indent + lead, self.rm - 1)
            line = line[lead:]
        cells = self.cells(line.rstrip())
        if self.center:
            self.center -= 1
            while cells and cells[0][0] == ' ':
                cells.pop(0)
            self.ti = max(
                self.indent,
                (self.rm + (self.ti if self.ti is not None else self.indent) - len(cells)) // 2,
            )
            self.put(cells)
        elif not self.fill:
            self.put(cells)
        else:
            word: Cells = []
            for cell in [*cells, (' ', PLAIN)]:
                if cell[0] == ' ':
                    if word:
                        self.word(word)
                    word = []
                else:
                    word.append(cell)
            # a sentence that ends the line gets two spaces after it
            if self.words and self.words[-1][-1][0] in '.!?:':
                self.words[-1] = [*self.words[-1], (' ', PLAIN)]

    def room(self) -> int:
        return self.rm - (self.ti if self.ti is not None else self.indent)

    def width(self, words: list[Cells]) -> int:
        return sum(map(len, words)) + max(0, len(words) - 1)

    def word(self, word: Cells) -> None:
        if self.words and self.width([*self.words, word]) > self.room():
            self.spread()
        self.words.append(word)

    def spread(self) -> None:
        """Write a full line, stretched to the right margin if justifying."""
        words, self.words = self.words, []
        if words[-1][-1][0] == ' ':
            words[-1] = words[-1][:-1]
        gaps = [1] * (len(words) - 1)
        extra = self.room() - self.width(words)
        if self.just and gaps and extra > 0:
            each, left = divmod(extra, len(gaps))
            gaps = [g + each for g in gaps]
            for k in range(left):  # the odd ones from alternate ends
                gaps[k if self.from_left else -1 - k] += 1
            self.from_left = not self.from_left
        cells = list(words[0])
        for gap, w in zip(gaps, words[1:]):
            cells += [(' ', PLAIN)] * gap + w
        self.put(cells)

    def flush(self) -> None:
        if self.words:
            cells: Cells = []
            for w in self.words:
                cells += ([(' ', PLAIN)] if cells else []) + w
            self.words = []
            self.put(cells)

    # ------------------------------------------------------------- pages
    def bottom(self) -> int:
        return self.pl - self.m[2] - self.m[3]

    def write(self, text: str) -> None:
        if self.page >= self.first and (self.last is None or self.page <= self.last):
            self.out.write(text.rstrip(' ') + '\n')

    def title(self, text: str) -> str:
        if not text:
            return ''
        parts = text[1:].split(text[0]) if not text[0].isalnum() and text[0] not in '#%' else [text]
        left, mid, right = [*parts, '', '', ''][:3]
        left, mid, right = (
            s.replace('#', str(self.page)).replace('%', time.strftime('%Y/%m/%d'))
            for s in (left, mid, right)
        )
        row = left.ljust(max(0, (self.rm - len(mid)) // 2)) + mid
        return ' ' * self.po + row.ljust(self.rm - len(right)) + right

    def start_page(self) -> None:
        self.page = self.next_page
        self.next_page += 1
        shown = self.page >= self.first and (self.last is None or self.page <= self.last)
        if self.stop and shown:
            self.out.flush()
            self.ctx.stderr.write('Return for the next page. ')
            self.ctx.stderr.flush()
            self.ctx.shell.tty_in.readline()
        if self.m[0]:
            for _ in range(self.m[0] - 1):
                self.write('')
            self.write(self.title(self.head[self.page % 2]))
        for _ in range(self.m[1]):
            self.write('')
        self.lineno = self.m[0] + self.m[1] + 1

    def finish_page(self) -> None:
        while self.lineno <= self.bottom():
            self.write('')
            self.lineno += 1
        for _ in range(self.m[2]):
            self.write('')
        if self.m[3]:
            self.write(self.title(self.foot[self.page % 2]))
            for _ in range(self.m[3] - 1):
                self.write('')
        self.lineno = 0

    def put(self, cells: Cells) -> None:
        """One line of the page, with the blank ones that .ls asks for."""
        if not self.lineno:
            self.start_page()
        indent = self.ti if self.ti is not None else self.indent
        self.ti = None
        self.write(' ' * (self.po + indent) + write_cells(cells) if cells else '')
        self.lineno += 1
        for _ in range(self.ls - 1):
            if self.lineno <= self.bottom():
                self.write('')
                self.lineno += 1
        if self.lineno > self.bottom():
            self.finish_page()

    def blank(self, n: int) -> None:
        """Blank lines, but none at the top of a page."""
        for _ in range(n):
            if not self.lineno:
                return
            self.write('')
            self.lineno += 1
            if self.lineno > self.bottom():
                self.finish_page()

    def end(self) -> None:
        self.flush()
        if self.lineno:
            self.finish_page()


@command('FMT', 'FORMAT_TEXT', 'format text into pages, by dot requests')
def cmd_fmt(ctx: Ctx) -> int:
    usage = 'FMT [pathname ...] [-F n] [-T n] [-S] [-PO n] [-LF] [-OUT pathname]'
    p = parse(
        ctx,
        {'-F': 'num', '-T': 'num', '-S': 'flag', '-PO': 'num', '-LF': 'flag', '-OUT': 'value'},
        usage,
    )
    # All of them open before anything is written; closed at the end.
    inputs = [
        (m, open(m.path, encoding='utf-8', errors='replace'))  # noqa: SIM115
        for m, _ in expand_all(ctx, p.rest)
    ]
    out = ctx.stdout
    if p.has('OUT'):
        out = open(ctx.target(p.get('OUT')), 'w', encoding='utf-8')  # noqa: SIM115
    f = Formatter(ctx, out, p.int('F', 1), p.int('T'), p.int('PO', 0), p.has('S'))
    f.files = [g for _, g in inputs]
    try:
        for m, g in inputs or [(None, ctx.stdin)]:
            if p.has('LF') and m:
                ctx.stderr.write(f'{m.shown}\n')
            f.feed(s.rstrip('\r\n') for s in g)
        f.end()
    finally:
        for g in f.files:
            g.close()
        if out is not ctx.stdout:
            out.close()
    return OK
