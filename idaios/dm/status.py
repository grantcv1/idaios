"""The indicators at the lower right: unread mail, Wi-Fi, Bluetooth, battery and the time.

An extension to Aegis.  They are drawn in the DM's output window while it has
nothing to say.  The readings come from files the Linux kernel keeps, read by
a thread of their own so that a slow device never holds up the screen.  What a
node doesn't have, or doesn't use, is None and is left out.
"""

from __future__ import annotations

import fcntl
import os
import re
import socket
import struct
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pygame

EVERY = 5.0             # seconds between readings
LOW = 15                # per cent: from here down the battery's number shows too
SYS, PROC = Path("/sys"), Path("/proc")


@dataclass(frozen=True)
class Readings:
    wifi: int | None = None         # signal in per cent, as WIFI -L gives it; 0 is not connected
    bluetooth: int | None = None    # devices connected; None is off
    battery: int | None = None      # per cent
    charging: bool = False
    plugged: bool = False           # on power, charging or not


# ------------------------------------------------------------------ readings
def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:                 # also what a device that has just gone gives
        return ""


def _entries(path: Path) -> list[Path]:
    try:
        return sorted(path.iterdir())
    except OSError:
        return []


def _blocked(device: Path) -> bool:
    """Is this radio switched off (rfkill)?"""
    return any(_read(d / "state") in ("0", "2") for d in _entries(device) if d.name.startswith("rfkill"))


def percent(dbm: float) -> int:
    """NetworkManager's measure, so that WIFI -L and the indicator agree."""
    return max(1, min(100, round(2 * (dbm + 100))))


def _ask_signal() -> int | None:
    """For kernels without /proc/net/wireless."""
    try:
        r = subprocess.run(["nmcli", "-t", "-f", "IN-USE,SIGNAL", "device", "wifi", "list", "--rescan", "no"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
                           env=os.environ | {"LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"^\*:(\d+)$", r.stdout, re.M)
    return max(1, min(100, int(m[1]))) if m else None


def wifi(sys: Path = SYS, proc: Path = PROC, ask=_ask_signal) -> int | None:
    radios, cable = [], False
    for dev in _entries(sys / "class/net"):
        up = _read(dev / "operstate") == "up"
        if (dev / "phy80211").exists() or (dev / "wireless").exists():
            if not _blocked(dev / "phy80211"):
                radios.append((dev.name, up))
        elif up and (dev / "device").exists():      # a real one: not Docker's, not the loopback
            cable = True
    joined = [name for name, up in radios if up]
    if not joined:
        return 0 if radios and not cable else None  # on a cable, Wi-Fi isn't missed
    levels = dict(re.findall(r"^\s*(\S+):\s+\S+\s+\S+\s+(-\d+)", _read(proc / "net/wireless"), re.M))
    known = [percent(float(levels[n])) for n in joined if n in levels]
    return max(known) if known else ask()


def _adapters_up() -> set[str] | None:
    """The Bluetooth adapters that are powered, or None if it can't be asked."""
    HCIGETDEVLIST, MOST = 0x800448D2, 16
    try:
        with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI) as s:
            buf = bytearray(struct.pack("HH", MOST, 0) + bytes(8 * MOST))
            fcntl.ioctl(s, HCIGETDEVLIST, buf)
    except (OSError, AttributeError):       # AttributeError: a Python built without Bluetooth
        return None
    count = struct.unpack_from("H", buf)[0]
    devices = (struct.unpack_from("HxxI", buf, 4 + 8 * i) for i in range(min(count, MOST)))
    return {f"hci{n}" for n, flags in devices if flags & 1}


def bluetooth(sys: Path = SYS, up=_adapters_up) -> int | None:
    """The kernel lists adapters as hci0, and each connection as hci0:64."""
    names = [d.name for d in _entries(sys / "class/bluetooth")]
    adapters = {n for n in names if ":" not in n and not _blocked(sys / "class/bluetooth" / n)}
    powered = up() if adapters else None
    if powered is not None:
        adapters &= powered
    if not adapters:
        return None
    return sum(1 for n in names if ":" in n and n.split(":")[0] in adapters)


def battery(sys: Path = SYS) -> tuple[int | None, bool, bool]:
    """The node's own battery: its level, is it charging, is the node on power.
    A keyboard's or mouse's says its scope is Device.  A laptop on power need not
    be charging: many stop at 80% to spare the battery, and all do when it is full."""
    levels, charging, plugged = [], False, False
    for d in _entries(sys / "class/power_supply"):
        if _read(d / "scope") == "Device":
            continue
        if _read(d / "type") != "Battery":     # Mains, or USB
            plugged = plugged or _read(d / "online") in ("1", "2")
            continue
        if _read(d / "present") == "0":
            continue
        level = _read(d / "capacity")
        if level.isdecimal():
            levels.append(min(100, int(level)))
            charging = charging or _read(d / "status") == "Charging"
    return (round(sum(levels) / len(levels)), charging, plugged or charging) if levels else (None, False, False)


def take() -> Readings:
    return Readings(wifi(), bluetooth(), *battery())


def clock(hours: int = 12) -> str:
    now = time.localtime()
    if hours == 24:
        return time.strftime("%H:%M", now)
    return f"{now.tm_hour % 12 or 12}:{now.tm_min:02} {'PM' if now.tm_hour >= 12 else 'AM'}"


class Status:
    """What the indicators show now."""

    def __init__(self) -> None:
        self.on = True
        self.hours = 12
        self.now = Readings()
        self.mail = 0               # unread messages (see mail/watch.py)
        self.shown: tuple | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread is None:
            self.thread = threading.Thread(target=self._watch, name="status", daemon=True)
            self.thread.start()

    def _watch(self) -> None:
        while True:
            if self.on:
                self.now = take()
            time.sleep(EVERY)

    def changed(self) -> bool:
        """Is there something new to draw?"""
        if not self.on:
            return False
        look = (self.now, self.mail > 0, clock(self.hours))
        if look == self.shown:
            return False
        self.shown = look
        time.tzset()                # Linux may have been given another time zone
        return True

    def text(self) -> str:
        """The numbers, short enough for the small screen."""
        r = self.now
        said = [] if r.wifi is None else [f"WiFi {r.wifi}%" if r.wifi else "WiFi none"]
        if r.bluetooth is not None:
            said.append(f"BT {r.bluetooth}")
        if r.battery is not None:
            said.append(f"Bat {r.battery}%{'+' if r.charging else ' AC' if r.plugged else ''}")
        if self.mail:
            said.append(f"Mail {self.mail}")
        return "  ".join(said) or clock(self.hours)


# ------------------------------------------------------------------ drawing
HEIGHT = 9
RUNE = ("..#..", "..##.", "#.#.#", ".###.", "..#..", ".###.", "#.#.#", "..##.", "..#..")
#: Beside the battery: it is charging; it is on power, but not charging (a plug).
BOLT = ("....#", "...#.", "..##.", ".##..", "#####", "..##.", ".##..", ".#...", "#....")
PLUG = (".#.#.", ".#.#.", "#####", "#####", "#####", ".###.", "..#..", "..#..", "..#..")

#: A mailbox on its post with the flag up, two dots taller than the others.
MAILBOX = (".........###...", ".........###...", ".........#.....", "..#######.####.", ".#..#....#....#",
           "#....#...#....#", "#....#........#", "#....#........#", "###############", "......##.......",
           "......##.......")


def bars(signal: int) -> int:
    """Four bars, at the levels where nmcli changes its own."""
    return sum(signal > level for level in (5, 30, 55, 80))


def _dots(s: pygame.Surface, x: int, y: int, rows: tuple, ink: tuple) -> None:
    for j, row in enumerate(rows):
        for i, dot in enumerate(row):
            if dot == "#":
                s.fill(ink, (x + i, y + j, 1, 1))


def _draw_wifi(s: pygame.Surface, x: int, y: int, ink: tuple, signal: int) -> None:
    for k in range(4):
        h = 3 + 2 * k if k < bars(signal) else 1
        s.fill(ink, (x + 3 * k, y + HEIGHT - h, 2, h))


def _draw_bluetooth(s: pygame.Surface, x: int, y: int, ink: tuple, count: int) -> None:
    _dots(s, x + 4, y, RUNE, ink)
    if count:
        s.fill(ink, (x + 1, y + 4, 2, 1))
        s.fill(ink, (x + 10, y + 4, 2, 1))


def _draw_battery(s: pygame.Surface, x: int, y: int, ink: tuple, level: int) -> None:
    pygame.draw.rect(s, ink, (x, y, 17, HEIGHT), 1)
    s.fill(ink, (x + 17, y + 3, 2, 3))
    s.fill(ink, (x + 2, y + 2, max(1, round(13 * level / 100)), HEIGHT - 4))


def draw(s: pygame.Surface, area: pygame.Rect, font, ink: tuple, status: Status) -> pygame.Rect:
    """Right-aligned in ``area``.  Where it is narrow the first ones go; the
    time goes last.  Returns the part used."""
    r = status.now
    ty = area.y + (area.h - font.h) // 2
    y = ty + (font.h - HEIGHT) // 2
    parts = []                      # width, and how to draw it at x
    if status.mail:
        parts.append((15, lambda x: _dots(s, x, y - 1, MAILBOX, ink)))
    if r.wifi is not None:
        parts.append((11, lambda x: _draw_wifi(s, x, y, ink, r.wifi)))
    if r.bluetooth is not None:
        parts.append((13, lambda x: _draw_bluetooth(s, x, y, ink, r.bluetooth)))
    if r.battery is not None:
        number = f"{r.battery}%" if r.battery <= LOW else ""
        before = len(number) * font.w + 3 if number else 0
        sign = BOLT if r.charging else PLUG if r.plugged else ()
        beside = 7 if sign else 0

        def power(x: int) -> None:
            font.draw(s, x, ty, number, ink)
            _dots(s, x + before, y, sign, ink)
            _draw_battery(s, x + before + beside, y, ink, r.battery)

        parts.append((before + beside + 19, power))
    now = clock(status.hours)
    parts.append((len(now) * font.w, lambda x: font.draw(s, x, ty, now, ink)))

    gap = font.w + 2
    x = area.right
    for width, paint in reversed(parts):
        left = x - width - (gap if x < area.right else 0)
        if left < area.x:
            break
        paint(left)
        x = left
    return pygame.Rect(x, area.y, area.right - x, area.h)
