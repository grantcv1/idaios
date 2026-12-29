"""The key card: what F1 to F12 do, shown while Ctrl or Shift is held down by itself.

Apollo applications came with a paper card for the function keys, with the
application's name on a tab, and a holder for it above the keyboard.  This is
that card on the screen.  It lies over the windows just above the DM strip, and
only while the key is down: nothing moves for it, and it takes no key and no
click.  The card itself is IdaiOS's own.

There is no card for Fn: nearly every keyboard keeps that key to itself, and
sends only what the key pressed with it comes to.

The legends come from the key definitions, so that a key changed with KD says
what it does now.
"""

from __future__ import annotations

import math
import time

import pygame

from . import keys, script
from .mailwin import BOXES, MailWindow

DELAY = 0.5               # seconds: longer than Ctrl is down before the C of Ctrl+C
SHIFT_DELAY = 0.8         # longer still, for Shift is often down before one knows what to type
CTRL = (pygame.K_LCTRL, pygame.K_RCTRL)
SHIFT = (pygame.K_LSHIFT, pygame.K_RSHIFT)

#: What the standard definitions are called, in eight letters at most: that is
#: what a twelfth of the uConsole's screen holds.
NAMES = {
    "L5": "CMD", "L5S": "SHELL", "L1A": "COPY", "L1AS": "CUT", "L2A": "PASTE", "L2AS": "UNDO",
    "L3A": "GROW", "L3AS": "MOVE", "L1": "MARK", "L1S": "INS", "L2": "LINE DEL", "L3": "CHAR DEL",
    "R2": "AGAIN", "R2S": "LAST CMD", "R3": "READ", "R3S": "THIS ONE", "R4": "EDIT", "R4S": "SAVE",
    "R5": "EXIT", "R5S": "ABORT", "R6": "HOLD", "R6S": "HELP",
    "^P": "POP", "^I": "ICON", "LB": "NEXTWNDW", "^TABS": "NEXTICON", "^L": "LASTWNDW", "^G": "LAST OUT",
    "^Q": "STOP", "^Z": "END FILE", "^V": "LATEST",
}

#: From the top, as on the keys and on the Apollo's cards: the plain one is lowest.
ROWS = (("Ctrl", "Ct", pygame.KMOD_LCTRL), ("Shift", "Sh", pygame.KMOD_LSHIFT), ("", "", 0))


class KeyCard:
    def __init__(self) -> None:
        self.due = math.inf                   # when it shows; inf: no key is held for it, or it was used for something
        self.held = 0                         # Ctrl and Shift, as KMOD bits: which line stands out
        self.was_shown = False                # when last drawn

    @property
    def shown(self) -> bool:
        return time.monotonic() >= self.due

    def until(self) -> float:
        """Seconds until it has to be drawn."""
        left = self.due - time.monotonic()
        return left if left > 0 else math.inf

    def put_away(self) -> None:
        self.due = math.inf

    def watch(self, ev: pygame.event.Event, repeated: bool) -> None:
        """Look at an event on its way to the DM, which gets it all the same."""
        if ev.type in (pygame.KEYDOWN, pygame.KEYUP):
            self.held = ev.mod & (pygame.KMOD_CTRL | pygame.KMOD_SHIFT)
        if ev.type == pygame.KEYDOWN and ev.key in CTRL + SHIFT:
            if ev.key in CTRL and not repeated and not self.shown:
                self.due = time.monotonic() + DELAY
            elif ev.key in SHIFT and not repeated and not self.held & pygame.KMOD_CTRL:
                self.due = time.monotonic() + SHIFT_DELAY
        elif ev.type == pygame.KEYDOWN:
            # Ctrl+C, a capital and the like.  A card in view stays for Ctrl+F1 or
            # Shift+F1, and with Ctrl for any key; what is typed with Shift must be seen.
            function = pygame.K_F1 <= ev.key <= pygame.K_F12
            if not self.shown or not function and not self.held & pygame.KMOD_CTRL:
                self.put_away()
        elif ev.type == pygame.KEYUP and ev.key in CTRL + SHIFT:
            if not self.held:                 # with both down, it stays for the other
                self.put_away()
        elif ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL, pygame.WINDOWFOCUSLOST):
            self.put_away()

    # ------------------------------------------------------------------ what it says
    def window(self, dm):
        """The window that the card is for; None when the cursor isn't in one."""
        win = dm.cur
        return win if dm.focus == "pad" and win is not None and win.on_screen else None

    def application(self, dm) -> str:
        """The name on the tab."""
        win = self.window(dm)
        return win.icon_label() if win else "DM"

    def lit(self) -> str | None:
        """The name of the line for the key that is held; None with both of them."""
        ctrl, shift = self.held & pygame.KMOD_CTRL, self.held & pygame.KMOD_SHIFT
        return None if ctrl and shift else "Ctrl" if ctrl else "Shift" if shift else None

    def rows(self, dm) -> list[tuple[str, str, list[str]]]:
        """(name, short name, twelve legends) from the top.  A row with nothing in it is left out."""
        out = []
        for long, short, mod in ROWS:
            legends = [self.legend(dm, keys.key_name(pygame.K_F1 + n, mod)) for n in range(12)]
            if any(legends) or not mod:
                out.append((long, short, legends))
        return out

    def legend(self, dm, name: str | None) -> str:
        if name is None:
            return ""
        if (isinstance(self.window(dm), MailWindow)
                and name in ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8")):
            return BOXES[int(name[1]) - 1].upper()
        body = dm.keys.get(name)
        if not body:
            return ""
        standard = dm.keys.standard
        for known in (name, *NAMES):          # a key given another's work has its name too
            if known in NAMES and standard.get(known) == body:
                return NAMES[known]
        return described(body)

    # ------------------------------------------------------------------ drawing
    def draw(self, dm) -> None:
        self.was_shown = self.shown
        if not self.shown or dm.state != "session":
            return
        p, s, f = dm.pal, dm.screen, dm.font
        cw, ch = f.w, f.h
        rows = self.rows(dm)
        win = self.window(dm)                                    # in its colours, or the DM line's
        ink, paper = dm.colors_of(win) if win else (p.cmd_border, p.cmd_pad)
        ink = ink if ink != paper else p.text
        W = s.get_width()
        side = (5 if W >= 1000 else 2) * cw + (7 if W >= 1000 else 4)       # for "Shift"
        h = (len(rows) + 1) * (ch + 1) + 4
        card = pygame.Rect(0, dm.cmd_rect.y - h, W, h)
        tab = f" {self.application(dm)} "
        ear = pygame.Rect(0, card.y - ch - 3, len(tab) * cw + 2, ch + 4)
        ear.right = W                                            # clear of the prompt
        for r in (ear, card):                                    # a dark line, to stand out from any window
            pygame.draw.rect(s, p.desktop, r.inflate(2, 2))
        pygame.draw.rect(s, ink, ear)
        if ink == p.desktop:
            pygame.draw.rect(s, p.legend_text, ear, 1)
        dm.bold.draw(s, ear.x + 1, ear.y + 2, tab, p.legend_text)
        pygame.draw.rect(s, paper, card)
        pygame.draw.rect(s, ink, card, 1)
        gap = cw // 2                                            # after F4 and F8, as on a keyboard
        wide = (W - side - 2 * gap) / 12
        lit = self.lit()
        foot = card.bottom - ch - 3
        for n in range(12):
            x = side + int(n * wide) + n // 4 * gap
            cell = pygame.Rect(x, card.y, side + int((n + 1) * wide) + n // 4 * gap - x, h)
            pygame.draw.rect(s, ink, (cell.x, cell.y, cell.w + (1 if n % 4 < 3 else 0), h), 1)
            pygame.draw.rect(s, ink, (cell.x, foot, cell.w, ch + 3))
            room = (cell.w - 2) // cw
            y = card.y + 2
            for long, _, legends in rows:
                if long == lit:                                  # the line of the key that is held
                    pygame.draw.rect(s, ink, (cell.x, y - 1, cell.w, ch + 1))
                centred(f, s, cell, y, legends[n][:room], p.legend_text if long == lit else p.text)
                y += ch + 1
            centred(dm.bold, s, cell, foot + 1, f"F{n + 1}", p.legend_text)
        y = card.y + 2
        for long, short, _ in rows:
            if long == lit:
                pygame.draw.rect(s, ink, (0, y - 1, side, ch + 1))
            f.draw(s, 3, y, long if W >= 1000 else short, p.legend_text if long == lit else p.text)
            y += ch + 1


def centred(font, s: pygame.Surface, cell: pygame.Rect, y: int, text: str, color: tuple) -> None:
    font.draw(s, cell.x + (cell.w - len(text) * font.w + 1) // 2, y, text, color)


def described(body: str) -> str:
    """A definition with no name: the text that it types, or else the commands."""
    try:
        cmd, _ = script.next_command(body, 0)
    except script.ScriptError:
        cmd = None
    if cmd is not None and cmd.name == "ES" and cmd.args:
        return " ".join(cmd.args[0].split())
    return " ".join(body.split())
