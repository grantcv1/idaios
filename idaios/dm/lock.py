"""The password after the screen saver.

Only a session that began with a password asks for one again.  That log-in has
shown that passwords can be checked on this node, so nobody is locked out of a
node where they can't, or of a DM that was started with --no-login.

While it waits the DM is in the state 'locked'.  The windows are not drawn, and
what a program asks of the DM waits as well: a script could otherwise move the
cursor out of the password, or bring a borrowed screen back.
"""

from __future__ import annotations

import time

from .. import borrow
from . import login, settings
from .editpad import Pad
from .window import View

WRONG = 1.0  # seconds that a wrong password costs


class Lock:
    """Mixed into the DisplayManager."""

    def usual_lock(self) -> None:
        self.proved = False  # this session began with a password
        self.kept: dict[str, object] = {}  # the DM line as it was, while locked
        self.back_to_program = False  # the borrowed screen was locked, not ours
        self.called = False  # something waits for the user, and has lit the screen

    @property
    def locks(self) -> bool:
        return self.proved and settings.lock()

    def lock(self, back_to_program: bool = False) -> None:
        if self.state != 'session':
            return
        if self.band:
            self.cancel_band()
        names = ('dm_view', 'dm_prompt', 'mask_dm', 'asking', 'focus')
        self.kept = {n: getattr(self, n) for n in names}
        self.state, self.focus = 'locked', 'dm'
        # a line of its own: nothing of the password stays in the DM's
        self.dm_view = View(Pad('input'))
        self.dm_prompt, self.mask_dm = 'Password: ', True
        self.asking = self.drag = self.icon_press = self.link_menu = None
        self.card.put_away()
        self.back_to_program, self.called = back_to_program, False
        self.dm_output = f'Locked by {login.current_user()}.'
        if borrow.is_running():
            borrow.keep_back(True)
        self.dirty = True

    def password_entered(self, word: str) -> None:
        if not word:  # Return, to light the screen
            return
        if login.can_check():
            ok, msg = login.check_password(login.current_user(), word)
            if not ok:
                time.sleep(WRONG)
                self.dm_output = f'?(login) {msg}'
                return
            self.dm_output = ''
        else:
            self.dm_output = "Passwords can't be checked here any more."
        self.unlock()

    def unlock(self) -> None:
        typing = self.kept.pop('focus') == 'dm'
        for name, value in self.kept.items():
            setattr(self, name, value)
        self.kept = {}
        self.state = 'session'
        if not typing:
            self.home()  # its window may have closed meanwhile
        borrow.keep_back(False)
        if self.back_to_program and borrow.is_running():
            self.lending = True
        self.dirty = True

    def call_user(self) -> None:
        """Light the screen, once, when an alarm or a script waits for the user."""
        if (
            self.state == 'locked'
            and not self.called
            and (self.waiting_commands or not self.alarms.waiting.empty())
        ):
            self.called = True
            self.timeout.stir()
            self.dm_output = 'Something is waiting for you.'
            self.dirty = True
