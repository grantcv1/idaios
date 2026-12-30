"""Checking a password at the IdaiOS "Please log in:" prompt.

IdaiOS runs as the node's owner (console autologin starts it), so it can
only check that same user's password, which is all it needs.  It asks PAM
through the ``python-pam`` module when that is installed, and otherwise uses
``unix_chkpwd``, the small helper PAM itself uses to let a user check their
own password without root.
"""

from __future__ import annotations

import getpass
import importlib.util
import os
import shutil
import subprocess


def current_user() -> str:
    return getpass.getuser()


def _helper() -> str | None:
    return shutil.which('unix_chkpwd') or next(
        (p for p in ('/usr/sbin/unix_chkpwd', '/sbin/unix_chkpwd') if os.access(p, os.X_OK)), None
    )


def can_check() -> bool:
    """Is there anything here to check a password with?"""
    return importlib.util.find_spec('pam') is not None or _helper() is not None


def check_password(user: str, password: str) -> tuple[bool, str]:
    """Return (ok, message)."""
    if user != current_user():
        return False, f'only {current_user()} can log in on this node'
    try:
        import pam  # type: ignore[import-not-found]
    except ImportError:
        pam = None
    if pam is not None:
        p = pam.pam()
        if p.authenticate(user, password, service='login'):
            return True, ''
        return False, 'wrong name or password'
    helper = _helper()
    if helper is None:
        return (
            False,
            'cannot check passwords here (install python3-pam, or start dm with --no-login)',
        )
    try:
        r = subprocess.run(
            [helper, user, 'nonull'],
            input=password.encode() + b'\0',
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, 'password check failed to run'
    if r.returncode == 0:
        return True, ''
    return False, 'wrong name or password'
