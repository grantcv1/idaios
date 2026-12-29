"""Which screen IdaiOS uses when the machine has more than one.

On the console SDL's kmsdrm driver makes one SDL display for each connected
output of the graphics card, in the card's connector order.  Linux lists the
same outputs under /sys/class/drm (card1-DSI-1, card1-HDMI-A-1, ...), so we
read those to tell the built-in panel from an external monitor, and to give
each screen its own name for remembered settings.

The default is an external monitor when one is plugged in, otherwise the
built-in panel.  ``dm --display panel|external|N`` or IDAIOS_DISPLAY chooses.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DRM = Path('/sys/class/drm')

# Connector types that are a machine's own screen rather than a monitor.
PANEL_KINDS = ('DSI', 'eDP', 'LVDS', 'DPI')


#: Pixels to the inch from which text is too small to read 1:1.
DENSE = 120


@dataclass(frozen=True)
class Output:
    card: str  # "card1"
    name: str  # "HDMI-A-1", "DSI-1"
    connected: bool
    size: tuple[int, int] | None  # preferred mode, e.g. (1920, 1080)
    cid: int | None  # DRM connector id: SDL's display order
    cm: tuple[int, int] | None = None  # the picture's width and height, if the monitor says

    @property
    def panel(self) -> bool:
        return self.name.startswith(PANEL_KINDS)

    def dense(self, mode: tuple[int, int]) -> bool:
        """Are the pixels too small to read 1:1?  A 24" monitor at 1920x1080
        has 92 to the inch, a 15.6" portable one 141."""
        return self.cm is not None and mode[0] / (self.cm[0] / 2.54) >= DENSE

    @property
    def kind(self) -> str:
        return 'panel' if self.panel else 'external'


def _edid_cm(path: Path) -> tuple[int, int] | None:
    """The picture's size from the monitor's own description of itself."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 128 or data[:8] != b'\x00\xff\xff\xff\xff\xff\xff\x00':
        return None
    w, h = data[21], data[22]
    # 0 is "not known", and some put the shape there (16 x 9) instead of a size
    return (w, h) if w and h and (w, h) not in ((16, 9), (16, 10)) else None


def outputs(root: Path = DRM) -> list[Output]:
    found = []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    for d in entries:
        m = re.fullmatch(r'(card\d+)-(.+)', d.name)
        if not m or not (d / 'status').exists():
            continue

        def read(f: str) -> str:
            try:
                return (d / f).read_text().strip()
            except OSError:
                return ''

        size = None
        first = read('modes').splitlines()[:1]
        mm = re.match(r'(\d+)x(\d+)', first[0]) if first else None
        if mm:
            size = (int(mm.group(1)), int(mm.group(2)))
        cid = read('connector_id')
        found.append(
            Output(
                m.group(1),
                m.group(2),
                read('status') == 'connected',
                size,
                int(cid) if cid.isdigit() else None,
                _edid_cm(d / 'edid'),
            )
        )
    return found


def sdl_order(outs: list[Output], sizes: list[tuple[int, int]]) -> list[Output | None]:
    """Guess which output each SDL display is.  SDL uses the first card with
    connected outputs and adds them in connector-id order; without ids we
    match by mode size.  Unknown displays come back as None."""
    cards: dict[str, list[Output]] = {}
    for o in outs:
        if o.connected:
            cards.setdefault(o.card, []).append(o)
    if not cards:
        return [None] * len(sizes)
    card = sorted(cards, key=lambda c: int(c[4:]) if c[4:].isdigit() else 0)[0]
    live = cards[card]
    if all(o.cid is not None for o in live):
        live = sorted(live, key=lambda o: o.cid)
        if len(live) == len(sizes):
            return list(live)
    # match by size, each output used once
    left = list(live)
    order: list[Output | None] = []
    for sz in sizes:
        hit = next((o for o in left if o.size == sz), None)
        if hit:
            left.remove(hit)
        order.append(hit)
    return order


def choose(
    setting: str, sizes: list[tuple[int, int]], outs: list[Output] | None = None
) -> tuple[int, Output | None, str]:
    """Return (SDL display index, its output if known, a note for errors)."""
    n = max(1, len(sizes))
    order = sdl_order(outputs() if outs is None else outs, sizes)
    setting = (setting or 'auto').lower()
    if setting.isdigit():
        i = int(setting)
        if i < n:
            return i, order[i] if i < len(order) else None, ''
        return 0, order[0] if order else None, f'there is no display {i}; using 0'
    want = {
        'hdmi': 'external',
        'monitor': 'external',
        'external': 'external',
        'panel': 'panel',
        'builtin': 'panel',
        'internal': 'panel',
    }.get(setting)
    if setting != 'auto' and want is None:
        return (
            0,
            order[0] if order else None,
            f'"{setting}" is not a display; say auto, panel, external or a number',
        )
    if want is None:  # auto: a monitor if one is plugged in
        want = 'external'
        fallback = True
    else:
        fallback = False
    for i, o in enumerate(order):
        if o is not None and o.kind == want:
            return i, o, ''
    note = '' if fallback else f'no {want} display is connected'
    return 0, order[0] if order else None, note


#: Everything is drawn in software, so a 4K monitor is run at up to this size.
LARGEST = (1920, 1200)


def parse_mode(setting: str) -> tuple[int, int] | None:
    m = re.fullmatch(r'(\d{3,4})x(\d{3,4})', (setting or '').strip().lower())
    return (int(m.group(1)), int(m.group(2))) if m else None


def best_mode(
    out: Output | None,
    current: tuple[int, int],
    modes: list[tuple[int, int]],
    setting: str = 'auto',
) -> tuple[int, int] | None:
    """The size to switch a monitor to, or None to leave it as it is.

    SDL starts from whatever the Linux console is showing.  A monitor plugged
    in after the machine started gets a console no larger than the screen that
    was there first: beside the uConsole's 720x1280 panel that is 720x576, or
    worse, on a monitor that can do 1920x1080.  ``setting`` is auto, current
    or a size such as 1280x720."""
    asked = parse_mode(setting)
    if asked:
        return asked if asked in modes and asked != current else None
    if setting.strip().lower() == 'current' or out is None or out.panel or out.size is None:
        return None
    w, h = out.size
    if w > LARGEST[0] or h > LARGEST[1]:
        fit = [m for m in modes if m[0] <= LARGEST[0] and m[1] <= LARGEST[1]]
        if not fit:
            return None
        # the monitor's own shape if there is one, and then the largest
        w, h = max(fit, key=lambda m: (abs(m[0] / m[1] - w / h) < 0.02, m[0] * m[1]))
    if (w, h) not in modes or w * h <= current[0] * current[1]:
        return None
    return w, h


def env_setting() -> str:
    return os.environ.get('IDAIOS_DISPLAY', 'auto')
