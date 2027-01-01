"""Where the links are: ``~/user_data/links``, with the rest of what sets up a person's desktop.

An extension.  Up to 0.86 they were in ``~/links``.  The home itself is for a person's work, so
the DM moves them, at log-in or when they are next wanted.
"""

from __future__ import annotations

import os

from ..aegis import names

FOLDER = '~/user_data/links'
BEFORE = 'links'
MOST = 1000  # names to look at in search of a link
SAID = f'Your links have moved from ~/{BEFORE} to {FOLDER}.'


def bring(home: str) -> str:
    """Move the links in this home to their place.  Returns what to say about it, if anything."""
    old = os.path.join(home, BEFORE)
    if not _has_links(old):
        return ''  # a directory of that name without a link in it is somebody's work
    _move(old, os.path.join(home, FOLDER[2:]), old)
    return SAID


def _has_links(path: str) -> bool:
    if os.path.islink(path):
        return os.path.isdir(path)
    seen = 0
    for folder, folders, files in os.walk(path):
        for name in (*folders, *files):
            if os.path.islink(os.path.join(folder, name)):
                return True
            seen += 1
            if seen > MOST:
                return False
    return False


def _move(source: str, to: str, top: str) -> None:
    """Nothing that is there already is replaced: SYHDIR may have brought links from a node
    where they had moved, and a node with an older IdaiOS may have made new ones."""
    if os.path.lexists(to):
        if _is_folder(source) and _is_folder(to):
            for name in os.listdir(source):
                _move(os.path.join(source, name), os.path.join(to, name), top)
            os.rmdir(source)
            return
        if os.path.islink(source) and os.path.islink(to):
            text = os.readlink(source)
            if os.readlink(to) in (text, _text(source, to, top)):
                os.unlink(source)
                return
        to = _free(to)
    texts = {
        os.path.relpath(path, source): text
        for path in _links(source)
        if (text := _text(path, _under(to, os.path.relpath(path, source)), top)) is not None
    }
    os.makedirs(os.path.dirname(to), exist_ok=True)
    os.rename(source, to)
    for rel, text in texts.items():
        path = _under(to, rel)
        new = f'{path}.{os.getpid()}'
        os.symlink(text, new)
        os.replace(new, path)


def _is_folder(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path)


def _under(top: str, rel: str) -> str:
    return os.path.normpath(os.path.join(top, rel))


def _free(path: str) -> str:
    n = 2
    while os.path.lexists(f'{path}.{n}'):
        n += 1
    return f'{path}.{n}'


def _links(path: str) -> list[str]:
    if os.path.islink(path):
        return [path]
    return [
        one
        for folder, folders, files in os.walk(path)
        for name in (*folders, *files)
        if os.path.islink(one := os.path.join(folder, name))
    ]


def _text(path: str, to: str, top: str) -> str | None:
    """What a link has to say when it is at ``to``, or None if that is what it says now.
    ``top`` is the directory that moves."""
    text = os.readlink(path)
    if names.web_address(text):
        return None
    if text.startswith('/'):
        for before in (top, names.through_user(top)):
            if before and text.startswith(f'{before}/'):  # from one link to another
                return f'{before[: -len(BEFORE)]}{FOLDER[2:]}{text[len(before) :]}'
        return None
    full = os.path.normpath(os.path.join(os.path.dirname(path), text))
    if full == top or full.startswith(f'{top}/'):
        return None
    # sshfs shows an absolute link on another node as a relative one into /net/node-9e00, and
    # doesn't tell which it was.  The path on its own node is right for both.
    net = f'{names.NET_MOUNTS}/'
    if full.startswith(net):
        return f'/{full[len(net) :].partition("/")[2]}'
    return os.path.relpath(full, os.path.dirname(to))
