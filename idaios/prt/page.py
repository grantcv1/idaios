"""Text laid out as pages, and the pages written as a PDF.

The letters are Courier, which every PDF reader and printer has, so nothing is
embedded and no library is needed.  Measures are in points, 72 to the inch.
"""

from __future__ import annotations

import re
import time
import zlib
from dataclasses import dataclass, field

PAPERS = {  # width and height in points; the name CUPS has for it
    'A': (612, 792, 'na_letter_8.5x11in'),
    'B': (792, 1224, 'na_ledger_11x17in'),
    'LEGAL': (612, 1008, 'na_legal_8.5x14in'),
    'A3': (841.89, 1190.55, 'iso_a3_297x420mm'),
    'A4': (595.28, 841.89, 'iso_a4_210x297mm'),
    'A5': (419.53, 595.28, 'iso_a5_148x210mm'),
    'B4': (728.5, 1031.81, 'jis_b4_257x364mm'),
    'B5': (515.91, 728.5, 'jis_b5_182x257mm'),
}
EDGE = 18  # no printer can be relied on to reach the last quarter inch
GUTTER = 18  # between two columns
FORM = 66  # lines on a page that was laid out before it came here
BOLD, UNDER = 1, 2

_ESCAPES = re.compile(r'\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])')
_DRAWN = str.maketrans(
    dict.fromkeys('─━═╌┄', '-')
    | dict.fromkeys('│┃║╎┆', '|')
    | dict.fromkeys('┌┐└┘├┤┬┴┼╭╮╯╰╔╗╚╝╠╣╦╩╬┏┓┗┛┣┫┳┻╋', '+')
    | {'→': '>', '←': '<', '−': '-', '✓': 'x', '\u2010': '-', '\u2011': '-', '\u202f': ' '}
)


@dataclass
class Layout:
    paper: str = 'A'
    landscape: bool = False
    margins: bool = True
    top: float = 0.5  # inches, all four
    bottom: float = 0.5
    left: float = 0.5
    right: float = 0.5
    headers: bool = True
    head: str = '!/&/Page#'
    foot: str = ''
    pitch: float | None = None  # characters to the inch
    point: float | None = None
    lpi: float | None = None
    columns: int = 1
    wrap: bool = False
    bold: bool = False
    fortran: bool = False


@dataclass
class Pages:
    pdf: bytes
    count: int = 0
    cut: int = 0  # lines that were too long
    width: int = 0  # characters in a line
    unknown: set[str] = field(default_factory=set)  # characters Courier hasn't got


Line = list[tuple[str, int]]  # each column's character and style


def cells(line: str) -> Line:
    """One line as columns.  A letter struck over itself is bold, and over an
    underscore underlined, which is how FMT and man write them."""
    out: Line = []
    at = 0
    for c in line:
        if c == '\b':
            at = max(0, at - 1)
        elif c == '\r':
            at = 0
        elif c == '\t':
            at = at // 8 * 8 + 8
        elif c >= ' ' and c != '\x7f':
            out += [(' ', 0)] * (at + 1 - len(out))
            old, style = out[at]
            if old == ' ':
                out[at] = (c, style)
            elif c == '_' and old != '_':
                out[at] = (old, style | UNDER)
            elif old == '_' and c not in '_ ':
                out[at] = (c, style | UNDER)
            elif c == old:
                out[at] = (c, style | BOLD)
            elif c != ' ':
                out[at] = (c, style)
            at += 1
    return out


def lines(text: str, fortran: bool = False) -> list[Line | None]:
    """The lines of a text.  None is the start of a new page."""
    text = _ESCAPES.sub('', text).replace('\r\n', '\n')
    out: list[Line | None] = []
    if text.endswith('\n'):
        text = text[:-1]
    for line in text.split('\n') if text else []:
        if fortran:
            control, line = line[:1], line[1:]
            if control == '1' and out:
                out.append(None)
            elif control == '+' and out and out[-1] is not None:
                under = ''.join(c for c, _ in out[-1])
                out[-1] = cells(under + '\r' + line)
                continue
            else:
                out += [[]] * {'0': 1, '-': 2}.get(control, 0)
        first, *more = line.split('\f')
        if first or not more:
            out.append(cells(first))
        for i, part in enumerate(more):
            out.append(None)
            if part or i < len(more) - 1:
                out.append(cells(part))
    while out and out[-1] is None:
        out.pop()
    return out


def heading(form: str, name: str, changed: float, page: int, now: float) -> list[str]:
    """The three parts of a header or footer, such as ``!/Page#/%``."""

    def day(t: float) -> str:
        return time.strftime('%Y/%m/%d %H:%M', time.localtime(t))

    parts, i = [''], 0
    while i < len(form):
        c = form[i]
        if c == '@' and i + 1 < len(form):
            i += 1
            parts[-1] += form[i]
        elif c == '/':
            parts.append('')
        else:
            parts[-1] += {
                '#': f' {page} ',
                '%': day(now),
                '!': name,
                '&': day(changed),
                '*': ' ',
            }.get(c, c)
        i += 1
    return [p.strip() for p in (parts + ['', ''])[:3]]


def _heading_line(parts: list[str], width: int) -> Line:
    left, middle, right = parts
    at = max(0, (width - len(middle)) // 2)
    room = max(4, (at if middle else width - len(right)) - 2)
    if len(left) > room:  # the end of a pathname says more than its start
        left = '...' + left[len(left) - room + 3 :]
    row = [' '] * width
    for start, part in ((width - len(right), right), (at, middle), (0, left)):
        for i, c in enumerate(part):
            if 0 <= start + i < width:
                row[start + i] = c
    return [(c, 0) for c in row]


def make(
    text: str, how: Layout, name: str = '', changed: float | None = None, now: float | None = None
) -> Pages:
    now = time.time() if now is None else now
    changed = now if changed is None else changed
    w, h, _ = PAPERS[how.paper]
    if how.landscape:
        w, h = h, w
    pitch = how.pitch or (120 / how.point if how.point else 12)
    size = how.point or 120 / pitch  # a Courier letter is 0.6 of its size wide
    step = 72 / pitch
    if how.margins:
        top, bottom, left, right = (
            max(m * 72, 0) for m in (how.top, how.bottom, how.left, how.right)
        )
        leading = 72 / (how.lpi or 6)
    else:
        top = bottom = left = right = EDGE
        # PAGF and FMT count on 66 lines, whatever the paper
        leading = 72 / how.lpi if how.lpi else (h - 2 * EDGE) / FORM
    across = (w - left - right - GUTTER * (how.columns - 1)) / how.columns
    width = int(across / step + 1e-6)
    full = int((w - left - right) / step + 1e-6)
    head = how.head if how.headers and how.margins else ''
    foot = how.foot if how.headers and how.margins else ''
    rows = int((h - top - bottom) / leading + 1e-6) - (2 if head else 0) - (2 if foot else 0)
    if width < 1 or rows < 1:
        raise ValueError('the margins leave no room on the paper')

    result = Pages(b'', width=width)
    columns: list[list[Line]] = [[]]
    for line in lines(text, how.fortran):
        if line is None:  # to the next sheet, not the next column
            columns += [[] for _ in range(how.columns - (len(columns) - 1) % how.columns)]
            continue
        while line and line[-1] == (' ', 0):
            line.pop()
        pieces = [line]
        if len(line) > width:
            if how.wrap:
                pieces = [line[i : i + width] for i in range(0, len(line), width)]
            else:
                result.cut += 1
                pieces = [line[:width]]
        for piece in pieces:
            if len(columns[-1]) == rows:
                columns.append([])
            columns[-1].append(piece)

    sheets = []
    first = h - top - leading * 0.8  # the baseline of the first line
    for start in range(0, len(columns), how.columns):
        page = start // how.columns + 1
        draw = _Drawing(size, step, how.bold, result.unknown)
        if head:
            draw.line(left, first, _heading_line(heading(head, name, changed, page, now), full))
        for c, column in enumerate(columns[start : start + how.columns]):
            x = left + c * (across + GUTTER)
            for r, line in enumerate(column):
                draw.line(x, first - (r + (2 if head else 0)) * leading, line)
        if foot:
            draw.line(
                left,
                bottom + leading * 0.2,
                _heading_line(heading(foot, name, changed, page, now), full),
            )
        sheets.append(draw.stream())
    result.count = len(sheets)
    result.pdf = _pdf(sheets, w, h, name)
    return result


class _Drawing:
    def __init__(self, size: float, step: float, bold: bool, unknown: set[str]) -> None:
        self.size, self.step, self.bold, self.unknown = size, step, bold, unknown
        self.out: list[bytes] = []

    def line(self, x: float, y: float, line: Line) -> None:
        i = 0
        while i < len(line):
            style, j = line[i][1], i
            while j < len(line) and line[j][1] == style:
                j += 1
            at = x + i * self.step
            text = ''.join(c for c, _ in line[i:j])
            if text.strip():
                font = 'F2' if self.bold or style & BOLD else 'F1'
                # Tc makes up the difference when -POINT and -PITCH are both given
                space = self.step - self.size * 0.6
                self.out.append(
                    b'BT /%s %.2f Tf %.3f Tc %.2f %.2f Td (%s) Tj ET'
                    % (font.encode(), self.size, space, at, y, self.letters(text))
                )
            if style & UNDER:
                self.out.append(
                    b'%.2f %.2f %.2f %.2f re f'
                    % (at, y - self.size * 0.15, (j - i) * self.step, self.size * 0.05)
                )
            i = j

    def letters(self, text: str) -> bytes:
        out = b''
        for c in text.translate(_DRAWN):
            try:
                b = c.encode('cp1252')
            except UnicodeEncodeError:
                self.unknown.add(c)
                b = b'?'
            out += b'\\' + b if b in b'()\\' else b
        return out

    def stream(self) -> bytes:
        return b'\n'.join(self.out)


def _pdf(sheets: list[bytes], w: float, h: float, title: str) -> bytes:
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'',
        *(
            b'<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>' % f
            for f in (b'Courier', b'Courier-Bold')
        ),
        b'<< /Title <%s> /Producer (IdaiOS) >>'
        % (b'\xfe\xff' + title.encode('utf-16-be', 'replace')).hex().encode(),
    ]
    kids = []
    for sheet in sheets:
        data = zlib.compress(sheet)
        n = len(objects) + 1
        kids.append(b'%d 0 R' % n)
        objects.append(
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R '
            b'/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>' % (w, h, n + 1)
        )
        objects.append(
            b'<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(data) + data + b'\nendstream'
        )
    objects[1] = b'<< /Type /Pages /Count %d /Kids [%s] >>' % (len(kids), b' '.join(kids))
    out, places = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n'), []
    for n, body in enumerate(objects, 1):
        places.append(len(out))
        out += b'%d 0 obj\n' % n + body + b'\nendobj\n'
    start = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    out += b''.join(b'%010d 00000 n \n' % p for p in places)
    out += b'trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (
        len(objects) + 1,
        start,
    )
    return bytes(out)
