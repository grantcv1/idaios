"""What moved out of the home: links, pictures of the screen and the tutorial's practice files.

The home is for a person's own work, so what IdaiOS makes by itself is in ``~/user_data``.  Up
to 0.86 it was beside it, in ``~/links``, ``~/screens`` and ``~/tutorial``.  The DM moves these
at log-in; if the home is on another node, each is moved when it is next wanted.

Shared by the DM and the shell, which may have no display.
"""

from __future__ import annotations

import filecmp
import os
import re

from .aegis import names

PLACE = 'user_data'
MOST = 1000  # names to look at in search of a sign that a directory is ours
_PICTURE = re.compile(r'screen_[0-9a-f]+_\d{8}_\d{6}\.png')


def bring(home: str, *which: str) -> str:
    """Move these, or all three, in this home.  Returns what to say about it, if anything."""
    done = []
    for name in which or SIGNS:
        old = os.path.join(home, name)
        if os.path.isdir(old) and SIGNS[name](old):
            _move(old, os.path.join(home, PLACE, name), old)
            _lead_there(home, name)
            done.append(f'~/{name}')
    if not done:
        return ''
    return f'{" and ".join(done)} {"has" if len(done) == 1 else "have"} moved to ~/{PLACE}.'


def in_windows(text: str, home: str) -> str:
    """A file of WSAVE, with the new names of what has moved."""
    for name in SIGNS:
        if os.path.lexists(os.path.join(home, name)):
            continue
        old = os.path.join(home, name)
        for before in {f'~/{name}', old, names.to_aegis(old), names.through_user(old) or old}:
            start = before[: -len(name)]
            text = re.sub(
                rf"(?<![\w/~.-]){re.escape(before)}(?=[/'\s;]|$)",
                lambda m, new=f'{start}{PLACE}/{name}': new,
                text,
            )
    return text


# ------------------------------------------------------------------ is it ours?
# A directory of the same name that has nothing of ours in it is somebody's work.
def _has_links(path: str) -> bool:
    if os.path.islink(path):
        return True
    seen = 0
    for folder, folders, files in os.walk(path):
        for name in (*folders, *files):
            if os.path.islink(os.path.join(folder, name)):
                return True
            seen += 1
            if seen > MOST:
                return False
    return False


def _has_pictures(path: str) -> bool:
    found = [n for n in os.listdir(path)[:MOST] if n.endswith('.png')]
    return any(map(_PICTURE.fullmatch, found)) or any(
        _is_ours(os.path.join(path, n)) for n in found
    )


def _is_ours(path: str) -> bool:
    if not os.path.isfile(path):
        return False
    with open(path, 'rb') as f:
        return b'tEXtSoftware\0IdaiOS' in f.read(200)


def _has_practice(path: str) -> bool:
    found = os.listdir(path)
    return not found or 'albums' in found  # the file that the lessons are about


SIGNS = {'links': _has_links, 'screens': _has_pictures, 'tutorial': _has_practice}


# ------------------------------------------------------------------ moving
def _move(source: str, to: str, top: str) -> None:
    """Nothing that is there already is replaced: SYHDIR may have brought things from a node
    where they had moved, and a node with an older IdaiOS may have made new ones."""
    if os.path.lexists(to):
        if _is_folder(source) and _is_folder(to):
            for name in os.listdir(source):
                _move(os.path.join(source, name), os.path.join(to, name), top)
            os.rmdir(source)
            return
        if _same(source, to, top):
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
        _write_link(_under(to, rel), text)


def _same(source: str, to: str, top: str) -> bool:
    if os.path.islink(source) and os.path.islink(to):
        return os.readlink(to) in (os.readlink(source), _text(source, to, top))
    plain = all(os.path.isfile(p) and not os.path.islink(p) for p in (source, to))
    return plain and filecmp.cmp(source, to, shallow=False)


def _is_folder(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path)


def _under(top: str, rel: str) -> str:
    return os.path.normpath(os.path.join(top, rel))


def _free(path: str) -> str:
    # a file keeps its ending, which programs go by; a link may be named www.boeing.com
    plain = os.path.isfile(path) and not os.path.islink(path)
    stem, end = os.path.splitext(path) if plain else (path, '')
    n = 2
    while os.path.lexists(f'{stem}.{n}{end}'):
        n += 1
    return f'{stem}.{n}{end}'


# ------------------------------------------------------------------ links
def _links(path: str) -> list[str]:
    if os.path.islink(path):
        return [path]
    return [
        one
        for folder, folders, files in os.walk(path)
        for name in (*folders, *files)
        if os.path.islink(one := os.path.join(folder, name))
    ]


def _write_link(path: str, text: str) -> None:
    new = f'{path}.{os.getpid()}'
    os.symlink(text, new)
    os.replace(new, path)


def _on_its_node(path: str) -> str:
    """sshfs shows an absolute link on another node as a relative one into /net/node-9e00, and
    doesn't tell which it was.  The path on its own node is right for both."""
    net = f'{names.NET_MOUNTS}/'
    return f'/{path[len(net) :].partition("/")[2]}' if path.startswith(net) else path


def _leads(path: str) -> str:
    return os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(path)))


def _text(path: str, to: str, top: str) -> str | None:
    """What a link has to say when it is at ``to``, or None if that is what it says now.
    ``top`` is the directory that moves."""
    text = os.readlink(path)
    if names.web_address(text) or text.startswith('/'):
        return None
    full = _leads(path)
    if full == top or full.startswith(f'{top}/'):
        return None
    there = _on_its_node(full)
    return there if there != full else os.path.relpath(full, os.path.dirname(to))


def _lead_there(home: str, name: str) -> None:
    """Links of LINKS that lead to what has just moved."""
    old = os.path.join(home, name)
    for path in _links(os.path.join(home, PLACE, 'links')):
        if names.web_address(os.readlink(path)):
            continue
        full = _on_its_node(_leads(path))
        for before in (_on_its_node(old), names.through_user(old)):
            if before and (full == before or full.startswith(f'{before}/')):
                start = before[: -len(name)]
                _write_link(path, f'{start}{PLACE}/{name}{full[len(before) :]}')
                break
