"""Marking text on a page of a PDF: which words lie between two points.

It goes by whole words, because pdftotext says where each word is but not where
the letters in it are.
"""

from __future__ import annotations

from typing import NamedTuple

from .document import Box, PageText, Size

#: So near to a block of text, in dots at 100%, a drag begins in it and not beside it.
NEAR = 8


class Spot(NamedTuple):
    """A place in the text.  On a word, first and end are its two sides; elsewhere
    they are the same, and it lies before the word with that number."""

    page: int
    line: int
    first: int
    end: int


class Marked(NamedTuple):
    """What is between two spots, in the order of the text."""

    start: tuple[int, int, int]  # page, line, word
    end: tuple[int, int, int]  # the word is the first that is not marked

    @classmethod
    def between(cls, a: Spot, b: Spot) -> Marked | None:
        start, end = min(a[:3], b[:3]), max((*s[:2], s.end) for s in (a, b))
        return cls(start, end) if start < end else None

    def on(self, page: int) -> bool:
        return self.start[0] <= page <= self.end[0]

    def words(self, text: PageText, page: int) -> list[tuple[int, int, int]]:
        """Line, first word and end, for each line of the page that has some."""
        parts = []
        for i, words in enumerate(text.words):
            a = self.start[2] if (page, i) == self.start[:2] else 0
            b = self.end[2] if (page, i) == self.end[:2] else len(words)
            if self.start[:2] <= (page, i) <= self.end[:2] and a < b:
                parts.append((i, a, b))
        return parts

    def boxes(self, text: PageText, page: int) -> list[Box]:
        """One for each line, so that the blanks between the words are in it."""
        boxes = []
        for i, a, b in self.words(text, page):
            left, _, right, _ = around([box for _, _, box in text.words[i][a:b]])
            _, top, _, bottom = line_box(text, i)
            boxes.append((left, top, right, bottom))
        return boxes

    def text(self, pages: list[PageText]) -> str:
        lines = []
        for n in range(self.start[0], min(self.end[0] + 1, len(pages))):
            for i, a, b in self.words(pages[n], n):
                words = pages[n].words[i]
                lines.append(pages[n].lines[i][words[a][0] : words[b - 1][1]])
        return '\n'.join(lines)


def around(boxes: list[Box]) -> Box:
    left, top, right, bottom = zip(*boxes)
    return min(left), min(top), max(right), max(bottom)


def line_box(text: PageText, line: int) -> Box:
    """Around all of a line.  Many fonts claim more room above their letters than
    they need, half of the line before: that much is left out."""
    box = left, top, right, bottom = around([b for _, _, b in text.words[line]])
    if line and text.words[line - 1]:
        x1, y1, x2, y2 = around([b for _, _, b in text.words[line - 1]])
        if y1 < top < y2 < bottom and x1 < right and left < x2:
            return left, y2, right, bottom
    return box


def spot_at(text: PageText, page: int, x: float, y: float, size: Size) -> tuple[Spot, float] | None:
    """The place in the text nearest to a point, and how far its block is from there."""
    w, h = size

    def far(box: Box) -> tuple[float, float]:
        x1, y1, x2, y2 = box
        return max(x1 - x, 0, x - x2) * w, max(y1 - y, 0, y - y2) * h

    blocks = [b for b in text.blocks if any(text.words[b[0] : b[1]])]
    if not blocks:
        return None
    # The block comes first: beside the short last line of a paragraph the line above
    # it may be nearer, and so may a line of the next column.
    first, end, box = min(blocks, key=lambda b: sum(far(b[2])))
    away = sum(far(box))
    lines = [i for i in range(first, end) if text.words[i]]
    if (box[1] - y) * h > NEAR:
        return Spot(page, lines[0], 0, 0), away
    if (y - box[3]) * h > NEAR:
        n = len(text.words[lines[-1]])
        return Spot(page, lines[-1], n, n), away
    line = min(lines, key=lambda i: far(line_box(text, i))[::-1])
    words = [b for _, _, b in text.words[line]]
    n = min(range(len(words)), key=lambda k: sum(far(words[k])))
    if x < words[n][0]:
        return Spot(page, line, n, n), away
    if x > words[n][2]:
        return Spot(page, line, n + 1, n + 1), away
    return Spot(page, line, n, n + 1), away


def same_line(text: PageText, spot: Spot, x: float, y: float) -> Spot | None:
    """Where a drag along the line it began in has come to, also far beside the text,
    where a paragraph above or below may be nearer than this line."""
    left, top, right, bottom = line_box(text, spot.line)
    if not top <= y <= bottom or left <= x <= right:
        return None
    n = 0 if x < left else len(text.words[spot.line])
    return Spot(spot.page, spot.line, n, n)
