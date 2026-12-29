"""The key card: what the DM keys do, shown while Ctrl or Shift is held down by itself.

Apollo applications came with a paper card for the function keys, with the
application's name on a tab, and a holder for it above the keyboard.  This is
that card on the screen.  It lies over the windows just above the DM strip, and
only while the key is down: nothing moves for it, and it takes no key and no
click.  KEYCARD puts it there to stay; then it keeps off the cursor, and a click
puts it away.  A numeric keypad can have a card too, beside this one.  The cards
themselves are IdaiOS's own.

There is no card for Fn: nearly every keyboard keeps that key to itself, and
sends only what the key pressed with it comes to.

The legends come from the key definitions, so that a key changed with KD says
what it does now.
"""

from __future__ import annotations

import math
import time

import pygame

from . import keys, script, settings
from .mailwin import BOXES, MailWindow

DELAY = 0.5  # seconds: longer than Ctrl is down before the C of Ctrl+C
SHIFT_DELAY = 0.8  # longer still, for Shift is often down before one knows what to type
CTRL = (pygame.K_LCTRL, pygame.K_RCTRL)
SHIFT = (pygame.K_LSHIFT, pygame.K_RSHIFT)
ALT = (pygame.K_LALT,)  # not the right one: that is AltGr, which types on many keyboards
#: The keys that may bring the card up, with their bits in an event's ``mod``.
HOLDS = {
    'CTRL': (CTRL, pygame.KMOD_CTRL),
    'SHIFT': (SHIFT, pygame.KMOD_SHIFT),
    'ALT': (ALT, pygame.KMOD_LALT),
}
MODS = pygame.KMOD_CTRL | pygame.KMOD_SHIFT | pygame.KMOD_LALT

#: What the standard definitions are called, in eight letters at most: that is
#: what a twelfth of the uConsole's screen holds.
NAMES = {
    'L5': 'CMD',
    'L5S': 'SHELL',
    'L1A': 'COPY',
    'L1AS': 'CUT',
    'L2A': 'PASTE',
    'L2AS': 'UNDO',
    'L3A': 'GROW',
    'L3AS': 'MOVE',
    'L1': 'MARK',
    'L1S': 'INS',
    'L2': 'LINE DEL',
    'L2S': 'KEY CARD',
    'L3': 'CHAR DEL',
    'R2': 'AGAIN',
    'R2S': 'LAST CMD',
    'R3': 'READ',
    'R3S': 'THIS ONE',
    'R4': 'EDIT',
    'R4S': 'SAVE',
    'R5': 'EXIT',
    'R5S': 'ABORT',
    'R6': 'HOLD',
    'R6S': 'HELP',
    '^P': 'POP',
    '^I': 'ICON',
    'LB': 'NEXTWNDW',
    '^TABS': 'NEXTICON',
    '^L': 'LASTWNDW',
    '^G': 'LAST OUT',
    '^Q': 'STOP',
    '^Z': 'END FILE',
    '^V': 'LATEST',
    'L4': 'LINE BEG',
    'L6': 'LINE END',
    'L7': 'SCROLL <',
    'L8': 'UP',
    'L9': 'SCROLL >',
    'LA': 'LEFT',
    'LC': 'RIGHT',
    'LE': 'DOWN',
    'LD': 'PAGE UP',
    'LF': 'PAGE DN',
    'L8S': 'SCRL UP',
    'LES': 'SCRL DN',
    'LDS': 'TOP LINE',
    'LFS': 'BOT LINE',
    '^L1': 'MARK BOX',
    '^LE': 'LATER',
}

#: From the top, as on the keys and on the Apollo's cards: the plain one is lowest.
ROWS = (('Ctrl', 'Ct', pygame.KMOD_LCTRL), ('Shift', 'Sh', pygame.KMOD_LSHIFT), ('', '', 0))

#: A numeric keypad: name, what is on the key, column, row, columns wide, rows high.
KEYPAD = (
    ('', 'Nu', 0, 0, 1, 1),
    ('NP/', '/', 1, 0, 1, 1),
    ('NP*', '*', 2, 0, 1, 1),
    ('NP-', '-', 3, 0, 1, 1),
    ('NP7', '7', 0, 1, 1, 1),
    ('NP8', '8', 1, 1, 1, 1),
    ('NP9', '9', 2, 1, 1, 1),
    ('NP+', '+', 3, 1, 1, 2),
    ('NP4', '4', 0, 2, 1, 1),
    ('NP5', '5', 1, 2, 1, 1),
    ('NP6', '6', 2, 2, 1, 1),
    ('NP1', '1', 0, 3, 1, 1),
    ('NP2', '2', 1, 3, 1, 1),
    ('NP3', '3', 2, 3, 1, 1),
    ('NPE', 'En', 3, 3, 1, 2),
    ('NP0', '0', 0, 4, 2, 1),
    ('NP.', '.', 2, 4, 1, 1),
)
#: A Keychron K0 Max has a row above that and a column to its left.  They have names
#: once the keypad is programmed as HELP KEYPAD says.
K0_MAX = (
    ('F13', 'Es', 1, 0, 1, 1),
    ('F14', 'De', 2, 0, 1, 1),
    ('F15', 'Ta', 3, 0, 1, 1),
    ('F16', 'Bk', 4, 0, 1, 1),
    ('F18', 'M1', 0, 1, 1, 1),
    ('F19', 'M2', 0, 2, 1, 1),
    ('PAUSE', 'M3', 0, 3, 1, 1),
    ('F24', 'M4', 0, 4, 1, 1),
    *((name or 'F17', cap, x + 1, y + 1, w, h) for name, cap, x, y, w, h in KEYPAD),
)
PADS = {'on': KEYPAD, 'k0': K0_MAX}


class KeyCard:
    def __init__(self) -> None:
        self.holds, self.wait, self.pad = settings.key_card()
        self.kept = False  # there until it is sent away, whatever is held
        self.spot = (0, 0)  # where a kept one is, as a place in spots()
        self.rects: list[pygame.Rect] = []  # as last drawn
        # when it shows; inf: no key is held for it, or it was used for something
        self.due = math.inf
        self.held = 0  # Ctrl and Shift, as KMOD bits: which line stands out
        self.was_shown = False  # when last drawn

    @property
    def shown(self) -> bool:
        return self.kept or self.held_long

    @property
    def held_long(self) -> bool:
        return time.monotonic() >= self.due

    def load(self) -> None:
        """A new session: the settings as they were left, and no card."""
        self.holds, self.wait, self.pad = settings.key_card()
        self.kept = False
        self.put_away()

    def toggle(self) -> None:
        """Show it to stay, or send it away."""
        self.kept = not self.kept
        self.spot = (0, 0)
        if not self.kept:
            self.put_away()

    def takes(self, ev: pygame.event.Event, pointer) -> bool:
        """A click on a card that is there to stay sends it away, and does no more:
        what is under it can't be seen."""
        if (
            not self.kept
            or ev.type != pygame.MOUSEBUTTONDOWN
            or ev.button != 1
            or pointer is None
            or not any(r.collidepoint(pointer) for r in self.rects)
        ):
            return False
        self.toggle()
        return True

    def delay(self, key: int) -> float:
        return self.wait or (SHIFT_DELAY if key in SHIFT else DELAY)

    def until(self) -> float:
        """Seconds until it has to be drawn."""
        left = self.due - time.monotonic()
        return left if left > 0 else math.inf

    def put_away(self) -> None:
        self.due = math.inf

    def watch(self, ev: pygame.event.Event, repeated: bool) -> None:
        """Look at an event on its way to the DM, which gets it all the same."""
        if ev.type in (pygame.KEYDOWN, pygame.KEYUP):
            self.held = ev.mod & MODS
        mine = [mods for name, (_, mods) in HOLDS.items() if name in self.holds]
        if ev.type == pygame.KEYDOWN and ev.key in CTRL + SHIFT + ALT:
            brings = any(ev.key in HOLDS[name][0] for name in self.holds)
            # Shift beside a Ctrl or Alt that was already used doesn't bring it up
            beside = ev.key in SHIFT and self.held & ~pygame.KMOD_SHIFT
            if brings and not repeated and not self.held_long and not beside:
                self.due = time.monotonic() + self.delay(ev.key)
        elif ev.type == pygame.KEYDOWN:
            # Ctrl+C, a capital and the like.  A card in view stays for Ctrl+F1 or
            # Shift+F1, and with Ctrl for any key; what is typed with Shift must be seen.
            # Print Screen may want the card in its picture.
            function = pygame.K_F1 <= ev.key <= pygame.K_F12 or keys.is_print_screen(ev.key)
            if not self.held_long or (not function and not self.held & pygame.KMOD_CTRL):
                self.put_away()
        elif ev.type == pygame.KEYUP and ev.key in CTRL + SHIFT + ALT:
            if not any(self.held & mods for mods in mine):  # with two down, it stays for the other
                self.put_away()
        elif ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL, pygame.WINDOWFOCUSLOST):
            self.put_away()

    # ------------------------------------------------------------------ what it says
    def window(self, dm):
        """The window that the card is for; None when the cursor isn't in one."""
        win = dm.cur
        return win if dm.focus == 'pad' and win is not None and win.on_screen else None

    def application(self, dm) -> str:
        """The name on the tab."""
        win = self.window(dm)
        return win.icon_label() if win else 'DM'

    def lit(self) -> str | None:
        """The name of the line for the key that is held; None with both of them."""
        ctrl, shift = self.held & pygame.KMOD_CTRL, self.held & pygame.KMOD_SHIFT
        return None if ctrl and shift else 'Ctrl' if ctrl else 'Shift' if shift else None

    def rows(self, dm) -> list[tuple[str, str, list[str]]]:
        """(name, short name, twelve legends) from the top, without the empty rows."""
        out = []
        for long, short, mod in ROWS:
            legends = [self.legend(dm, keys.key_name(pygame.K_F1 + n, mod)) for n in range(12)]
            if any(legends) or not mod:
                out.append((long, short, legends))
        return out

    def legend(self, dm, name: str | None) -> str:
        if name is None:
            return ''
        if isinstance(self.window(dm), MailWindow) and name in (
            'F1',
            'F2',
            'F3',
            'F4',
            'F5',
            'F6',
            'F7',
            'F8',
        ):
            return BOXES[int(name[1]) - 1].upper()
        body = dm.keys.get(name)
        if not body:
            return ''
        standard = dm.keys.standard
        for known in (name, *NAMES):  # a key given another's work has its name too
            if known in NAMES and standard.get(known) == body:
                return NAMES[known]
        return described(body)

    def pad_legends(self, dm, name: str) -> tuple[str, str]:
        """The upper and the lower legend of a keypad key.  The upper one is with
        Shift, or with Ctrl while Ctrl is held."""
        if not name:
            return '', ''
        with_ctrl = self.lit() == 'Ctrl'
        upper = self.legend(dm, '^' + name if with_ctrl else name + 'S')
        return upper, self.legend(dm, name)

    # ------------------------------------------------------------------ drawing
    def draw(self, dm) -> None:
        self.was_shown = self.shown
        self.rects = []
        if not self.shown or dm.state != 'session':
            return
        rows = self.rows(dm)
        card, pad = self.place(dm, rows)
        self.draw_sheet(dm, card, self.application(dm))
        self.draw_row(dm, card, rows)
        self.rects = [card]
        if pad:
            self.draw_sheet(dm, pad)
            self.draw_pad(dm, pad)
            self.rects.append(pad)

    def colors(self, dm) -> tuple[tuple, tuple]:
        """Ink and paper: those of the window it is for, or the DM line's."""
        win = self.window(dm)
        ink, paper = dm.colors_of(win) if win else (dm.pal.cmd_border, dm.pal.cmd_pad)
        return (ink if ink != paper else dm.pal.text), paper

    def place(self, dm, rows) -> tuple[pygame.Rect, pygame.Rect | None]:
        """Just above the DM strip, with the keypad above that at the left.  One that
        stays goes elsewhere when it would hide the cursor."""
        spots = list(self.spots(dm, rows))
        if not self.kept:
            return spots[0][1]
        at = dm.cursor_xy() if dm.focus != 'dm' else None
        if at is not None:
            here = pygame.Rect(*at, dm.font.w, dm.font.h).inflate(2, 2 * dm.font.h)
            free = [s for s, both in spots if not any(r and r.colliderect(here) for r in both)]
            if free and self.spot not in free:
                self.spot = free[0]
        return dict(spots)[self.spot]

    def spots(self, dm, rows):
        """((top, right), (card, keypad)) for every place, the usual one first."""
        W, ch = dm.screen.get_width(), dm.font.h
        h = (len(rows) + 1) * (ch + 1) + 4
        tab = ch + 4  # sticks out above the card
        grid = PADS.get(self.pad)
        for top in (0, 1):
            y = tab if top else dm.cmd_rect.y - h
            card = pygame.Rect(0, y, W, h)
            if grid is None:
                yield (top, 0), (card, None)
                continue
            w, high = self.pad_cell(dm)
            size = (
                max(k[2] + k[4] for k in grid) * w + 1,
                max(k[3] + k[5] for k in grid) * high + 1,
            )
            for right in (0, 1):
                x = W - size[0] if right else 0
                y = card.bottom + 2 if top else card.y - size[1] - (tab if right else 2)
                yield (top, right), (card, pygame.Rect(x, y, *size))

    def draw_sheet(self, dm, card: pygame.Rect, name: str = '') -> None:
        """An empty card, with the name on a tab."""
        p, s = dm.pal, dm.screen
        ink, paper = self.colors(dm)
        tab = f' {name} '
        ear = pygame.Rect(0, card.y - dm.font.h - 3, len(tab) * dm.font.w + 2, dm.font.h + 4)
        ear.right = card.right  # clear of the prompt
        sheets = (ear, card) if name else (card,)
        for r in sheets:  # a dark line, to stand out from any window
            pygame.draw.rect(s, p.desktop, r.inflate(2, 2))
        if name:
            pygame.draw.rect(s, ink, ear)
            if ink == p.desktop:
                pygame.draw.rect(s, p.legend_text, ear, 1)
            dm.bold.draw(s, ear.x + 1, ear.y + 2, tab, p.legend_text)
        pygame.draw.rect(s, paper, card)
        pygame.draw.rect(s, ink, card, 1)

    def draw_row(self, dm, card: pygame.Rect, rows) -> None:
        """F1 to F12."""
        p, s, f = dm.pal, dm.screen, dm.font
        cw, ch = f.w, f.h
        ink, _ = self.colors(dm)
        roomy = card.w >= 1000
        side = (5 if roomy else 2) * cw + (7 if roomy else 4)  # for "Shift"
        gap = cw // 2  # after F4 and F8, as on a keyboard
        wide = (card.w - side - 2 * gap) / 12
        lit = self.lit()
        foot = card.bottom - ch - 3
        for n in range(12):
            x = side + int(n * wide) + n // 4 * gap
            cell = pygame.Rect(x, card.y, side + int((n + 1) * wide) + n // 4 * gap - x, card.h)
            pygame.draw.rect(s, ink, (cell.x, cell.y, cell.w + (1 if n % 4 < 3 else 0), card.h), 1)
            pygame.draw.rect(s, ink, (cell.x, foot, cell.w, ch + 3))
            room = (cell.w - 2) // cw
            y = card.y + 2
            for long, _, legends in rows:
                if long == lit:  # the line of the key that is held
                    pygame.draw.rect(s, ink, (cell.x, y - 1, cell.w, ch + 1))
                centred(f, s, cell, y, legends[n][:room], p.legend_text if long == lit else p.text)
                y += ch + 1
            centred(dm.bold, s, cell, foot + 1, f'F{n + 1}', p.legend_text)
        y = card.y + 2
        for long, short, _ in rows:
            if long == lit:
                pygame.draw.rect(s, ink, (0, y - 1, side, ch + 1))
            f.draw(s, 3, y, long if roomy else short, p.legend_text if long == lit else p.text)
            y += ch + 1

    @staticmethod
    def pad_cell(dm) -> tuple[int, int]:
        """The size of a key on the keypad's card: two letters for what is on the
        key, eight for each of its two legends."""
        return 10 * dm.font.w + 11, 2 * (dm.font.h + 1) + 3

    def draw_pad(self, dm, pad: pygame.Rect) -> None:
        p, s, f = dm.pal, dm.screen, dm.font
        cw, ch = f.w, f.h
        ink, _ = self.colors(dm)
        w, h = self.pad_cell(dm)
        cap = 2 * cw + 7
        for name, label, col, row, wide, high in PADS[self.pad]:
            cell = pygame.Rect(pad.x + col * w, pad.y + row * h, wide * w + 1, high * h + 1)
            pygame.draw.rect(s, ink, cell, 1)
            pygame.draw.rect(s, ink, (cell.x, cell.y, cap, cell.h))
            dm.bold.draw(
                s,
                cell.x + (cap - len(label) * cw) // 2,
                cell.centery - ch // 2,
                label,
                p.legend_text,
            )
            pygame.draw.line(s, p.desktop, cell.topleft, (cell.x + cap - 1, cell.y))
            face = pygame.Rect(cell.x + cap, cell.y, cell.w - cap, cell.h)
            y = cell.centery - ch
            upper, lower = self.pad_legends(dm, name)
            lit = self.lit() is not None and upper
            if lit:
                pygame.draw.rect(s, ink, (face.x, y - 1, face.w, ch + 1))
            centred(f, s, face, y, upper[:8], p.legend_text if lit else p.text)
            centred(f, s, face, y + ch + 1, lower[:8], p.text)


def centred(font, s: pygame.Surface, cell: pygame.Rect, y: int, text: str, color: tuple) -> None:
    font.draw(s, cell.x + (cell.w - len(text) * font.w + 1) // 2, y, text, color)


def described(body: str) -> str:
    """A definition with no name: the text that it types, or else the commands."""
    try:
        cmd, _ = script.next_command(body, 0)
    except script.ScriptError:
        cmd = None
    if cmd is not None and cmd.name == 'ES' and cmd.args:
        return ' '.join(cmd.args[0].split())
    return ' '.join(body.split())
