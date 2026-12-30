"""Windows with a picture in them: DSPST's statistics display, NETMAP's map,
and the clock.

All are drawn in the window's own two colours, as programs on the Apollo's
display manager were.
"""

from __future__ import annotations

import json
import math
import textwrap
import time

import pygame

from .editpad import Pad
from .window import EditWindow, ShellWindow


class Figures:
    """What DSPST last sent, and which part of a long list is in view."""

    def __init__(self, text: str) -> None:
        d = json.loads(text)
        self.title = str(d['title'])[:80]
        self.size = str(d.get('font', 'auto'))
        self.sections = [
            (
                str(s['name'])[:40],
                str(s['axis'])[:40],
                s.get('max'),
                [(str(n)[:40], max(0.0, float(v))) for n, v in s['rows'][:400]],
            )
            for s in d['sections'][:4]
        ]
        self.until = time.monotonic() + 3 * min(3600, float(d.get('every', 4))) + 5
        self.top = 0  # the first process shown
        self.shown = 0  # how many fitted, when last drawn

    def scroll(self, n: int) -> None:
        self.top = max(0, self.top + n)

    def text(self) -> str:
        from ..aegis.commands.stats import as_text

        return (
            self.title
            + '\n\n'
            + as_text([{'name': n, 'axis': a, 'max': m, 'rows': r} for n, a, m, r in self.sections])
        )

    def draw(self, dm, win: ShellWindow, area: pygame.Rect) -> None:
        draw_figures(dm, win, area)


def draw_figures_icon(s: pygame.Surface, area: pygame.Rect, ink: tuple) -> None:
    """DSPST as an icon: always the same small bar chart, not the figures of the
    moment.  The idea is the PROCESS STATISTICS icon of 1988; the drawing is ours."""
    bars = (0.95, 0.3, 0.6, 0.2, 0.45, 0.3)
    pitch = max(3, (area.h - 2) // len(bars))
    thick = 2 if pitch >= 5 else 1
    high = pitch * len(bars) + 1
    x, y = area.x + area.w // 8, area.y + max(0, (area.h - high) // 2)
    s.fill(ink, (x, y, thick, high))
    for i, far in enumerate(bars):
        s.fill(
            ink, (x, y + 1 + i * pitch + (pitch - thick) // 2, round(far * (area.right - x)), thick)
        )


def draw_map_icon(s: pygame.Surface, area: pygame.Rect, ink: tuple) -> None:
    """NETMAP as an icon: the network's line, three nodes on it with this one
    filled in, and a container.  Always the same, whatever is on the network."""
    small = area.h < 32
    drop, box_h, sub_h = (3, 8, 5) if small else (6, 11, 8)
    box_w = area.w // 4 // 2 * 2 + 1  # odd, so that the stems are in the middle
    y = area.y + max(0, (area.h - (2 + 2 * drop + box_h + sub_h)) // 2)
    s.fill(ink, (area.x, y, area.w, 2))
    top = y + 2 + drop
    for i, x in enumerate((area.x + 2, area.centerx - box_w // 2, area.right - 2 - box_w)):
        mid = x + box_w // 2
        s.fill(ink, (mid, y, 2, drop + 2))
        pygame.draw.rect(s, ink, (x, top, box_w + 1, box_h), 0 if i == 1 else 2)
        if i == 2:
            s.fill(ink, (mid, top + box_h, 2, drop))
            pygame.draw.rect(s, ink, (x + 2, top + box_h + drop, box_w - 3, sub_h), 1)


QUESTION = (
    ' ##### ',
    '##   ##',
    '##   ##',
    '     ##',
    '    ## ',
    '   ##  ',
    '   ##  ',
    '       ',
    '   ##  ',
    '   ##  ',
)


def draw_ask_icon(s: pygame.Surface, area: pygame.Rect, ink: tuple) -> None:
    """ASK as an icon: a big question mark."""
    n = max(1, area.h // len(QUESTION))
    x = area.x + (area.w - n * len(QUESTION[0])) // 2
    y = area.y + (area.h - n * len(QUESTION)) // 2
    for row, dots in enumerate(QUESTION):
        for col, dot in enumerate(dots):
            if dot == '#':
                s.fill(ink, (x + n * col, y + n * row, n, n))


def full_scale(rows, most) -> float:
    from ..aegis.commands.stats import full_scale as scale

    return most or scale(rows)


def draw_figures(dm, win: ShellWindow, area: pygame.Rect) -> None:
    """The layout is the Apollo's: names in boxes, a figure, and a bar under
    a ruled scale."""
    fig, s = win.figures, dm.screen
    ink = dm.colors_of(win)[0]
    big = dm.fonts('7x13')
    lines = sum(len(r) + 1 for *_, r in fig.sections)
    head = big.h + 8
    font = big
    if fig.size == 'small' or (
        fig.size != 'large' and (head + lines * (big.h + 6) > area.h or area.w < 74 * big.w)
    ):
        font = dm.fonts('6x10')
    cw, ch = font.w, font.h
    pitch = ch + 6
    big.draw(s, area.x + max(4, (area.w - len(fig.title) * big.w) // 2), area.y + 4, fig.title, ink)

    room = max(1, (area.h - head) // pitch)
    sections = list(fig.sections)
    # In a small window the processes come first: drop the last sections until
    # there is room for a few of them, and scroll the rest of the list.
    while len(sections) > 1 and room - sum(len(r) + 1 for *_, r in sections[1:]) < 5:
        sections.pop()
    rest = sum(len(r) + 1 for *_, r in sections[1:])

    box_w = 16 * cw + 5
    x0 = area.x + 6
    figure_x = x0 + box_w + 7 * cw  # right end of the figure
    left = figure_x + 3 * cw
    right = max(left + 10, area.right - 3 * cw)
    y = area.y + head
    for i, (name, axis, most, rows) in enumerate(sections):
        cpu = most == 100
        if i == 0:
            fig.shown = max(1, room - rest - 1)
            fig.top = min(fig.top, max(0, len(rows) - fig.shown))
            if len(rows) > fig.shown:
                name += f'  {fig.top + 1}-{fig.top + fig.shown} of {len(rows)}'
            top = full_scale(rows, most)
            rows = rows[fig.top : fig.top + fig.shown]
        else:
            top = full_scale(rows, most)
        # the scale: a line with ten divisions, and its names above it
        font.draw(s, x0, y + 1, name, ink)
        base = y + ch + 2
        first, last = '0%' if cpu else '0', f'{top:g}%' if cpu else f'{top:,.0f}'
        room_for = (right - left) // cw
        if room_for >= len(first) + len(last) + 1:
            font.draw(s, left, y + 1, first, ink)
            font.draw(s, right - len(last) * cw, y + 1, last, ink)
        if room_for >= len(axis) + 2 * max(len(first), len(last)) + 4:
            font.draw(s, left + 5 * cw, y + 1, axis, ink)
        pygame.draw.line(s, ink, (left, base), (right, base))
        for k in range(11):
            x = left + (right - left) * k // 10
            pygame.draw.line(s, ink, (x, base), (x, base + (3 if k % 5 == 0 else 1)))
        y += pitch
        for label, value in rows:
            pygame.draw.rect(s, ink, (x0, y + 1, box_w, ch + 3), 1)
            font.draw(s, x0 + 3, y + 2, label[:16], ink)
            figure = f'{value:.1f}%' if cpu else f'{value:,.0f}'
            font.draw(s, figure_x - len(figure) * cw, y + 2, figure, ink)
            w = round((right - left) * min(value, top) / top)
            if w or value > 0:
                pygame.draw.rect(s, ink, (left, y + 1, max(1, w), ch + 3))
            y += pitch


class NetMap:
    """What NETMAP last sent.  A network is a line with its nodes hanging from
    it, and a node's containers hang from the node."""

    title = 'Network Map'

    def __init__(self, text: str) -> None:
        d = json.loads(text)
        m = d['map']
        self.networks = [
            {
                'name': str(net['name'])[:40],
                'nodes': [
                    {
                        'id': str(n['id'])[:8],
                        'state': str(n['state']),
                        'containers': [
                            (str(c)[:40], str(label)[:60]) for c, label in n['containers'][:100]
                        ],
                    }
                    for n in net['nodes'][:200]
                ],
            }
            for net in m['networks'][:50]
        ]
        self.silent, self.new = ([str(n)[:8] for n in m[k][:200]] for k in ('silent', 'new'))
        self.mute = [(str(n)[:8], str(why)[:200]) for n, why in m.get('mute', [])[:200]]
        self.until = time.monotonic() + 3 * min(3600, float(d['every'])) + 30
        self.top = 0  # how far down it is scrolled, in lines of text
        self.shown = 1  # how many lines fit, when last drawn

    def scroll(self, n: int) -> None:
        self.top = max(0, self.top + n)

    def text(self) -> str:
        from ..net.map import as_text

        return (
            self.title
            + '\n\n'
            + as_text(
                {
                    'networks': self.networks,
                    'silent': self.silent,
                    'mute': self.mute,
                    'new': self.new,
                }
            )
        )

    def groups(self) -> list[tuple[str, list[dict], bool]]:
        """What to draw, from the top: a heading, nodes, and whether they are on a line."""
        from ..net.map import network_name

        def loose(ids: list, state: str) -> list[dict]:
            return [{'id': n, 'state': state, 'containers': []} for n in ids]

        out = [(network_name(net['name']), net['nodes'], True) for net in self.networks]
        if self.silent:
            out.append(('Not answering', loose(self.silent, 'silent'), False))
        if self.new:
            out.append(('Not in the catalogue: CTNODE adds them', loose(self.new, 'up'), False))
        return out

    def draw(self, dm, win: ShellWindow, area: pygame.Rect) -> None:
        big, s = dm.fonts('7x13'), dm.screen
        ink, pad = dm.colors_of(win)
        head = big.h + 8
        view = pygame.Rect(area.x, area.y + head, area.w, max(1, area.h - head))
        font = big
        if self.lay_out(None, big, view, ink, pad) > view.h:
            font = dm.fonts('6x10')
        tall = -(-self.lay_out(None, font, view, ink, pad) // font.h)
        self.shown = max(1, view.h // font.h)
        self.top = min(self.top, max(0, tall - self.shown))
        title = self.title
        if tall > self.shown:
            title += '  (more below)' if self.top + self.shown < tall else '  (more above)'
        big.draw(s, area.x + max(4, (area.w - len(title) * big.w) // 2), area.y + 4, title, ink)
        # text takes no notice of set_clip, only of a surface's edges
        seen = view.clip(s.get_rect())
        if seen.w and seen.h:
            self.lay_out(
                s.subsurface(seen), font, view.move(-seen.x, -seen.y - self.top * font.h), ink, pad
            )

    def lay_out(self, s, font, view: pygame.Rect, ink: tuple, pad: tuple) -> int:
        """Draw the map from the top of ``view``, or with no surface only
        measure it.  Returns its height."""
        cw, ch = font.w, font.h
        left, right = view.x + 2 * cw, view.right - 2 * cw
        box_h, drop = ch + 5, ch

        def text(x: int, y: int, what: str, color=ink) -> None:
            if s:
                font.draw(s, x, y, what, color)

        y = view.y + 2
        for name, nodes, on_line in self.groups():
            widest = max((len(c) for n in nodes for c, _ in n['containers']), default=0)
            wide = max(12, widest + 5) * cw
            across = max(1, (right - left) // wide)
            text(left, y, name[: max(1, (right - left) // cw)])
            y += ch + 3
            before = None  # the row above, on the same network
            for i in range(0, len(nodes), across):
                row = nodes[i : i + across]
                if on_line:
                    if s:
                        pygame.draw.line(s, ink, (left, y), (right, y), 2)
                        if before is not None:  # one network, folded to fit
                            pygame.draw.line(s, ink, (left, before), (left, y), 2)
                    before = y
                    y += drop
                for k, n in enumerate(row):
                    if s:
                        self.draw_node(s, font, left + cw + k * wide, y, wide, n, on_line, ink, pad)
                y += box_h + max((len(n['containers']) for n in row), default=0) * (2 * ch + 4) + ch
        if self.mute:
            from ..net.map import MUTE

            columns = max(10, (right - left) // cw)
            for line in (MUTE, *(f'  {n.upper()}  {why}' for n, why in self.mute)):
                for part in textwrap.wrap(line, columns, subsequent_indent='    '):
                    text(left, y, part)
                    y += ch
        return y - view.y

    def draw_node(
        self, s, font, x: int, y: int, wide: int, n: dict, on_line: bool, ink: tuple, pad: tuple
    ) -> None:
        cw, ch = font.w, font.h
        name = n['id'].upper()
        box = pygame.Rect(x, y, max(6, len(name) + 2) * cw, ch + 5)
        silent, here = n['state'] == 'silent', n['state'] == 'here'
        if on_line:
            dashes(s, ink, (box.centerx, y - ch), (box.centerx, y - 1), silent)
        if here:
            pygame.draw.rect(s, ink, box)  # this node, the other way round
        else:
            r, b = box.right - 1, box.bottom - 1
            for a, z in (((x, y), (r, y)), ((x, b), (r, b)), ((x, y), (x, b)), ((r, y), (r, b))):
                dashes(s, ink, a, z, silent)
        font.draw(s, box.centerx - len(name) * cw // 2, y + 3, name, pad if here else ink)
        stem, at = x + cw, box.bottom
        for c, label in n['containers']:
            middle = at + 3 + ch // 2
            pygame.draw.line(s, ink, (stem, box.bottom), (stem, middle))
            pygame.draw.line(s, ink, (stem, middle), (stem + cw, middle))
            font.draw(s, stem + cw + 3, at + 3, c, ink)
            font.draw(s, stem + cw + 3, at + 3 + ch, label[: max(1, (wide - 4 * cw) // cw)], ink)
            at += 2 * ch + 4


def dashes(
    s: pygame.Surface, ink: tuple, a: tuple[int, int], b: tuple[int, int], broken: bool
) -> None:
    """An upright or level line, broken for what isn't there."""
    if not broken:
        pygame.draw.line(s, ink, a, b)
        return
    down = a[0] == b[0]
    for i in range(0, (b[1] - a[1] if down else b[0] - a[0]) + 1, 6):
        x, y = (a[0], a[1] + i) if down else (a[0] + i, a[1])
        pygame.draw.line(s, ink, (x, y), (x, min(b[1], y + 2)) if down else (min(b[0], x + 2), y))


class ClockWindow(EditWindow):
    """A clock, after the one of the X Window System as Apollos ran it: a white
    square and nothing round it.  To everything else it is a read-only pad with
    nothing in it."""

    def __init__(self, seconds: bool = False) -> None:
        super().__init__(Pad('edit', [''], readonly=True, title='Clock'))
        self.seconds = seconds
        self.shown = self.now()

    def title(self) -> str:
        return 'Clock'

    def name(self) -> str:
        return 'Clock'

    def icon_label(self) -> str:
        return time.strftime('%H:%M')

    def now(self) -> int:
        """Changes when the picture does."""
        return int(time.time()) // (1 if self.seconds else 60)

    def ticked(self) -> bool:
        before, self.shown = self.shown, self.now()
        return self.shown != before


def draw_clock(s: pygame.Surface, area: pygame.Rect, ink: tuple, seconds: bool = False) -> None:
    """Sixty ticks, longer at the hours, and two hands that taper from the middle."""
    t = time.localtime()
    r = max(4.0, min(area.w, area.h) / 2 * 0.88)
    cx, cy = area.x + (area.w - 1) / 2, area.y + (area.h - 1) / 2

    def at(turn: float, far: float) -> tuple[int, int]:
        a = 2 * math.pi * turn
        return round(cx + far * r * math.sin(a)), round(cy - far * r * math.cos(a))

    n = 60 if r >= 30 else 12
    for k in range(n):
        hour = k % (n // 12) == 0
        pygame.draw.line(
            s, ink, at(k / n, 0.89 if hour else 0.95), at(k / n, 1.0), 2 if hour and r >= 60 else 1
        )

    def hand(turn: float, far: float) -> None:
        a, wide = 2 * math.pi * turn, 0.09 * r
        dx, dy = wide * math.cos(a), wide * math.sin(a)
        pygame.draw.polygon(
            s,
            ink,
            [
                at(turn, far),
                (round(cx + dx), round(cy + dy)),
                at(turn + 0.5, 0.09),
                (round(cx - dx), round(cy - dy)),
            ],
        )
        pygame.draw.line(s, ink, (round(cx), round(cy)), at(turn, far))

    hand((t.tm_hour % 12 + t.tm_min / 60) / 12, 0.42)
    hand((t.tm_min + (t.tm_sec / 60 if seconds else 0)) / 60, 0.7)
    if seconds:
        pygame.draw.line(s, ink, (round(cx), round(cy)), at(t.tm_sec / 60, 0.86))
