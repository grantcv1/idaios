"""A picture or a PDF file, and a thread that reads it and draws its pages.

Pictures are read by pygame.  PDFs are drawn by Poppler's programs, pdfinfo,
pdftoppm and pdftotext, each run as a process of its own: a damaged file can
then break only the program, not the DM, and closing the window stops it.  SVG
files are drawn in the same way by librsvg's program, rsvg-convert.

All of it happens away from the DM's own loop.  The file may be on another node,
and a scanned page can take a small computer a second or more.
"""

from __future__ import annotations

import html
import io
import re
import shutil
import struct
import subprocess
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import ClassVar

import pygame

Size = tuple[int, int]
Box = tuple[float, float, float, float]  # left, top, right, bottom, as parts of the page

HEAD = 1 << 18  # bytes; a camera puts a small copy of the photo before its size
MOST_DOTS = 150_000_000  # of a picture that is opened at all
KEEP_DOTS = 60_000_000  # of all pictures that are held in memory as they were read
WHOLE_DOTS = 6_000_000  # a page larger than this is drawn in parts
KEEP_PAGES = 4
PATIENCE = 120  # seconds for one page
AT_ONCE = 0.4  # seconds that CV waits, so that a window opens in its right shape at once
PDF_DPI = 96  # what 100% means for a PDF
WHITE = (255, 255, 255)

NEEDS_POPPLER = 'PDFs need poppler-utils: sudo apt install poppler-utils'
NEEDS_RSVG = 'SVG files need two packages: sudo apt install librsvg2-bin poppler-utils'

_BEFORE_XML = re.compile(rb'\s+|<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^>[]*(?:\[.*?\]\s*)?>', re.S)


class DocumentError(Exception):
    pass


# ------------------------------------------------------------------ what a file is
def kind_of(path: str) -> str | None:
    """'pdf', 'picture', 'svg', or None for anything else.  It goes by what is in the
    file: names are often wrong, or have no .jpg at the end."""
    try:
        with open(path, 'rb') as f:
            head = f.read(8192)  # an SVG file may begin with long comments
    except OSError:
        return None  # opening it as a pad says what is wrong
    return kind_in(head)


def kind_in(head: bytes) -> str | None:
    """The same, by the first bytes."""
    if b'%PDF-' in head[:1024]:
        return 'pdf'
    if (
        head.startswith(
            (b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF87a', b'GIF89a', b'II*\0', b'MM\0*')
        )
        or (head[:4] == b'RIFF' and head[8:12] == b'WEBP')
        or (head[:2] == b'BM' and head[6:10] == bytes(4))
    ):
        return 'picture'
    return 'svg' if _is_svg(head) else None


def _is_svg(head: bytes) -> bool:
    """Is svg the first element?  A web page may have one further on."""
    at = 3 if head.startswith(b'\xef\xbb\xbf') else 0
    # Step by step: one pattern for all of it takes for ever on a file that begins
    # with many blanks or comments and is something else.
    while m := _BEFORE_XML.match(head, at):
        at = m.end()
    return re.compile(rb'<(?:\w+:)?svg[\s>]').match(head, at) is not None


def _jpeg_parts(head: bytes):
    """The marker and the contents of each part before the picture itself."""
    i = 2
    while i + 4 <= len(head) and head[i] == 0xFF:
        n = int.from_bytes(head[i + 2 : i + 4], 'big')
        yield head[i + 1], head[i + 4 : i + 2 + n]
        i += 2 + n


def size_in_head(head: bytes) -> Size | None:
    """A picture's size, before the memory for it is asked for."""
    try:
        if head.startswith(b'\x89PNG'):
            return struct.unpack('>II', head[16:24])
        if head.startswith(b'GIF8'):
            return struct.unpack('<HH', head[6:10])
        if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
            return _webp_size(head)
        if head.startswith(b'BM'):
            w, h = struct.unpack('<ii', head[18:26])
            return w, abs(h)
        if head.startswith(b'\xff\xd8'):
            for marker, part in _jpeg_parts(head):
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack('>HH', part[1:5])
                    return w, h
    except struct.error:
        pass  # cut short: reading it will say so
    return None


def _webp_size(head: bytes) -> Size | None:
    kind = head[12:16]
    if kind == b'VP8X':
        w, h = (int.from_bytes(head[i : i + 3], 'little') + 1 for i in (24, 27))
        return w, h
    if kind == b'VP8L':
        (both,) = struct.unpack('<I', head[21:25])
        return (both & 0x3FFF) + 1, (both >> 14 & 0x3FFF) + 1
    if kind == b'VP8 ':
        w, h = struct.unpack('<HH', head[26:30])
        return w & 0x3FFF, h & 0x3FFF
    return None


def orientation(head: bytes) -> int:
    """How a camera or a phone was held: 1 to 8, as Exif numbers it."""
    if not head.startswith(b'\xff\xd8'):
        return 1
    for marker, part in _jpeg_parts(head):
        if marker != 0xE1 or part[:6] != b'Exif\0\0':
            continue
        tiff = part[6:]
        end = '<' if tiff[:2] == b'II' else '>'
        try:
            (at,) = struct.unpack_from(end + 'I', tiff, 4)
            (n,) = struct.unpack_from(end + 'H', tiff, at)
            for k in range(n):
                tag, _, _, value = struct.unpack_from(end + 'HHIH', tiff, at + 2 + 12 * k)
                if tag == 0x0112:
                    return value if 1 <= value <= 8 else 1
        except struct.error:
            return 1
    return 1


def upright(pic: pygame.Surface, how: int) -> pygame.Surface:
    if how in (2, 4, 5, 7):
        pic = pygame.transform.flip(pic, True, False)
    turn = {3: 180, 4: 180, 5: 90, 6: -90, 7: -90, 8: 90}.get(how, 0)
    return pygame.transform.rotate(pic, turn) if turn else pic


# ------------------------------------------------------------------ pages
@dataclass(frozen=True)
class Job:
    """A page, or a part of it, to be drawn at a size."""

    page: int
    size: Size  # of the whole page as it is seen, after turning
    turn: int = 0  # degrees clockwise
    part: tuple[int, int, int, int] | None = None  # x, y, width, height; None is all of it


def before_turning(job: Job) -> tuple[Size, tuple[int, int, int, int]]:
    """The size of the page, and the part of it, before it is turned."""
    w, h = job.size
    x, y, pw, ph = job.part or (0, 0, w, h)
    if job.turn == 90:
        return (h, w), (y, w - x - pw, ph, pw)
    if job.turn == 180:
        return (w, h), (w - x - pw, h - y - ph, pw, ph)
    if job.turn == 270:
        return (h, w), (h - y - ph, x, ph, pw)
    return (w, h), (x, y, pw, ph)


@dataclass
class PageText:
    """The words on a page: its lines, and where on the page each word is."""

    lines: list[str] = field(default_factory=list)
    words: list[list[tuple[int, int, Box]]] = field(default_factory=list)  # first column, end, box
    blocks: list[tuple[int, int, Box]] = field(default_factory=list)  # first line, end, box

    def boxes(self, line: int, a: int, b: int) -> list[Box]:
        return [box for start, end, box in self.words[line] if start < b and end > a]


class Document:
    """What all kinds have in common: the thread, the programs, and the pages it has drawn."""

    def __init__(self, path: str, wake: Callable[[], object]) -> None:
        self.path = path
        self.pages: list[Size] = []  # their sizes at 100%
        self.problem = ''
        self.opened = threading.Event()  # pages or problem is there
        self.drawn: OrderedDict[Job, pygame.Surface] = OrderedDict()
        self.news = 0  # goes up with everything that is worth drawing the window again for
        self._wake = wake
        self._jobs: list[Job] = []
        self._change = threading.Condition()
        self._closed = False
        self._running: set[subprocess.Popen] = set()
        self.thread = threading.Thread(target=self._run, name='document', daemon=True)
        self.thread.start()

    def ask(self, *jobs: Job) -> None:
        """Have these drawn, the first one first.  What was asked for before and
        isn't here is no longer wanted."""
        with self._change:
            jobs = [j for j in jobs if j not in self.drawn]
            if jobs != self._jobs:
                self._jobs = jobs
                self._change.notify_all()

    def close(self) -> None:
        with self._change:
            self._closed = True
            self._change.notify_all()
        for p in list(self._running):
            p.kill()

    def _run(self) -> None:
        try:
            self._open()
        except (DocumentError, OSError, pygame.error, MemoryError) as exc:
            self._fail(exc)
        self._tell()
        self.opened.set()
        while not self.problem:
            with self._change:
                self._change.wait_for(lambda: self._jobs or self._closed)
                if self._closed:
                    return
                job = self._jobs[0]
            try:
                pic = self._draw(job)
            except (DocumentError, OSError, pygame.error, MemoryError) as exc:
                if not self._closed:
                    self._fail(exc)
                    self._tell()
                return
            with self._change:
                self.drawn[job] = pic
                while len(self.drawn) > KEEP_PAGES:
                    self.drawn.popitem(last=False)
                if job in self._jobs:
                    self._jobs.remove(job)
            self._tell()

    def _fail(self, exc: BaseException) -> None:
        """What to say after the name of the file."""
        if isinstance(exc, DocumentError):
            self.problem = str(exc)
        elif isinstance(exc, MemoryError):
            self.problem = 'needs more memory than there is'
        else:
            self.problem = f'cannot be read: {getattr(exc, "strerror", None) or exc}'

    def _tell(self) -> None:
        self.news += 1
        self._wake()

    def _program(
        self, *command: str, keep: tuple[int, ...] = (), given: bytes | None = None
    ) -> bytes:
        """What it writes.  The files in keep stay open for it, and it can read what is given."""
        p = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL if given is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=keep,
        )
        self._running.add(p)
        if self._closed:  # while it was being started
            p.kill()
        try:
            out, err = p.communicate(given, timeout=PATIENCE)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise DocumentError(f'took more than {PATIENCE} seconds, and was stopped') from None
        finally:
            self._running.discard(p)
        # It complains of small faults in many good files, and draws them all the same.
        if p.returncode or not out:
            raise DocumentError(self._fault(err.decode('utf-8', 'replace')))
        return out

    def _fault(self, said: str) -> str:
        """What a program that failed has said, in our words."""
        raise NotImplementedError

    def _open(self) -> None:
        raise NotImplementedError

    def _draw(self, job: Job) -> pygame.Surface:
        raise NotImplementedError


class Picture(Document):
    _held: ClassVar[list[Picture]] = []  # those with their dots in memory, the latest used last
    _holding = threading.Lock()

    def _open(self) -> None:
        self._dots: pygame.Surface | None = None
        self.pages = [self._read().get_size()]

    def _read(self) -> pygame.Surface:
        """The picture as it is in the file.  A folder full of photos would fill
        the memory, so those not looked at for longest are read again when needed."""
        pic = self._dots
        if pic is None:
            with open(self.path, 'rb') as f:
                data = f.read()
            size = size_in_head(data[:HEAD])
            if size and size[0] * size[1] > MOST_DOTS:
                raise DocumentError(f'is too large to show ({size[0]} x {size[1]} dots)')
            try:
                read = pygame.image.load(io.BytesIO(data))
            except pygame.error as exc:
                raise DocumentError(f'is damaged, or a kind that cannot be shown ({exc})') from None
            pic = pygame.Surface(read.get_size(), 0, 24)
            pic.fill(WHITE)  # behind what is transparent
            pic.blit(read, (0, 0))
            del read
            self._dots = pic = upright(pic, orientation(data[:HEAD]))
        with Picture._holding:
            held = Picture._held
            if self in held:
                held.remove(self)
            if not self._closed:
                held.append(self)
            while len(held) > 1 and sum(p.pages_dots() for p in held) > KEEP_DOTS:
                held.pop(0)._dots = None
        return pic

    def pages_dots(self) -> int:
        pic = self._dots
        return pic.get_width() * pic.get_height() if pic else 0

    def close(self) -> None:
        super().close()
        with Picture._holding:
            if self in Picture._held:
                Picture._held.remove(self)

    def _draw(self, job: Job) -> pygame.Surface:
        pic = self._read()
        (w, h), (x, y, pw, ph) = before_turning(job)
        W, H = pic.get_size()
        if (pw, ph) != (w, h):  # only the dots that this part needs, whole ones
            x1, y1 = x * W // w, y * H // h
            x2, y2 = min(W, -(-(x + pw) * W // w)), min(H, -(-(y + ph) * H // h))
            whole = max(1, (x2 - x1) * w // W), max(1, (y2 - y1) * h // H)
            pic = pic.subsurface((x1, y1, x2 - x1, y2 - y1))
            big = _resized(pic, whole)
            out = pygame.Surface((pw, ph), 0, 24)
            out.blit(big, (x1 * w // W - x, y1 * h // H - y))
        else:
            out = _resized(pic, (w, h))
        return pygame.transform.rotate(out, -job.turn) if job.turn else out


def _resized(pic: pygame.Surface, size: Size) -> pygame.Surface:
    if size == pic.get_size():
        return pic.copy()
    if size[0] >= 3 * pic.get_width():  # so near that the dots themselves are of interest
        return pygame.transform.scale(pic, size)
    return pygame.transform.smoothscale(pic, size)


class PDF(Document):
    def __init__(self, path: str, wake: Callable[[], object]) -> None:
        self.text: list[PageText] | None = None
        self.text_problem = ''
        self._reading: threading.Thread | None = None
        super().__init__(path, wake)

    @staticmethod
    def can() -> bool:
        return all(shutil.which(p) for p in ('pdfinfo', 'pdftoppm', 'pdftotext'))

    def _fault(self, said: str) -> str:
        if 'ncorrect password' in said:
            return 'is locked with a password.  A browser can ask for it'
        return 'is damaged, or not a PDF file'

    def _poppler(self, program: str, *options: str, to: tuple[str, ...] = ()) -> bytes:
        return self._program(program, *options, self.path, *to)

    def _open(self) -> None:
        said = self._poppler('pdfinfo', '-f', '1', '-l', '999999').decode('utf-8', 'replace')
        turned = {int(p): int(r) for p, r in re.findall(r'^Page +(\d+) rot: +(\d+)', said, re.M)}
        for p, w, h in re.findall(r'^Page +(\d+) size: +([\d.]+) x ([\d.]+)', said, re.M):
            size = [max(1, round(float(n) * PDF_DPI / 72)) for n in (w, h)]
            self.pages.append(tuple(size[::-1] if turned.get(int(p), 0) % 180 else size))
        if not self.pages:
            raise DocumentError('has no pages')

    def _draw(self, job: Job) -> pygame.Surface:
        (w, h), (x, y, pw, ph) = before_turning(job)
        page = str(job.page + 1)
        part = ('-x', x, '-y', y, '-W', pw, '-H', ph) if job.part else ()
        size = ('-scale-to-x', w, '-scale-to-y', h, *part)
        data = self._poppler(
            *('pdftoppm', '-q', '-cropbox', '-f', page, '-l', page), *map(str, size)
        )
        m = re.match(rb'P6\s+(\d+)\s+(\d+)\s+255\s', data)
        if not m or len(data) - m.end() < 3 * int(m[1]) * int(m[2]):
            raise DocumentError('has a page that cannot be drawn')
        size = int(m[1]), int(m[2])
        pic = pygame.image.frombuffer(memoryview(data)[m.end() :], size, 'RGB')
        return pygame.transform.rotate(pic, -job.turn) if job.turn else pic

    # -------------------------------------------------------------- its text
    def read_text(self) -> threading.Thread:
        """Begin to read the words, for a search or a copy."""
        if self._reading is None:
            self._reading = threading.Thread(target=self._words, name='pdf text', daemon=True)
            self._reading.start()
        return self._reading

    def _words(self) -> None:
        try:
            out = self._poppler('pdftotext', '-q', '-cropbox', '-bbox-layout', to=('-',))
            self.text = words_of(out.decode('utf-8', 'replace'))
        except (DocumentError, OSError, MemoryError) as exc:
            self.text, self.text_problem = [], f'Its text cannot be read: {exc}.'
        self._tell()


class SVG(PDF):
    """One drawing.  It is drawn anew at each size, so it is sharp at every one.  Its
    size and its words are those of a PDF that is made of it once."""

    @staticmethod
    def can() -> bool:
        return PDF.can() and shutil.which('rsvg-convert') is not None

    def _open(self) -> None:
        # without a name, so that it is gone with the window, or with the DM
        self._as_pdf = tempfile.TemporaryFile()  # noqa: SIM115
        self._as_pdf.write(self._program('rsvg-convert', '-f', 'pdf', self.path))
        self._as_pdf.flush()
        super()._open()

    def _poppler(self, program: str, *options: str, to: tuple[str, ...] = ()) -> bytes:
        fd = self._as_pdf.fileno()
        return self._program(program, *options, f'/dev/fd/{fd}', *to, keep=(fd,))

    def _fault(self, said: str) -> str:
        where = re.search(r' on (line \d+)', said)
        return f'has a fault{" in " + where[1] if where else ""}, or is not an SVG file'

    def _draw(self, job: Job) -> pygame.Surface:
        (w, h), (x, y, pw, ph) = before_turning(job)
        data = self._program(
            *('rsvg-convert', '-b', 'white', '-w', str(w), '-h', str(h)),
            *(f'--left={-x}', f'--top={-y}', f'--page-width={pw}', f'--page-height={ph}'),
            self.path,
        )
        pic = pygame.image.load(io.BytesIO(data))
        return pygame.transform.rotate(pic, -job.turn) if job.turn else pic


_PART = re.compile(
    r'<page width="([\d.]+)" height="([\d.]+)"'
    r'|<(line)\b'
    r'|<(block|word) xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">'
    r'(?:([^<]*)</word>)?',
    re.S,
)

#: Letters that a font joins into one sign.  Nobody types them in a search, and a
#: command that is pasted with one in it doesn't run.
_JOINED = str.maketrans(
    {'\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi', '\ufb04': 'ffl'}
)


def words_of(said: str) -> list[PageText]:
    """What pdftotext -bbox-layout writes, page by page."""
    pages: list[PageText] = []
    w = h = 1.0
    for m in _PART.finditer(said):
        if m[1]:
            w, h = float(m[1]) or 1.0, float(m[2]) or 1.0
            pages.append(PageText())
        elif m[3]:
            pages[-1].lines.append('')
            pages[-1].words.append([])
            first, _, box = pages[-1].blocks[-1]
            pages[-1].blocks[-1] = first, len(pages[-1].lines), box
        else:
            page = pages[-1]
            x1, y1, x2, y2 = (float(n) for n in m.group(5, 6, 7, 8))
            box = x1 / w, y1 / h, x2 / w, y2 / h
            if m[4] == 'block':
                page.blocks.append((len(page.lines), len(page.lines), box))
                continue
            start = len(page.lines[-1]) + bool(page.lines[-1])
            word = html.unescape(m[9]).translate(_JOINED)
            page.lines[-1] = f'{page.lines[-1]} {word}'.lstrip(' ')
            page.words[-1].append((start, len(page.lines[-1]), box))
    return pages
