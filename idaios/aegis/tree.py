"""The directory on top of a shell's window: which directories are open, what is selected.

This half belongs to the shell, on whichever node that is.  It hands the DM a list of rows
in a note (``tree``), and ``dm/treewin.py`` draws them.  Nothing changes here but by a
command (OPD, CLD, SEL, UNSEL, WD), so that the transcript tells all of it, and can be run
again as a script.
"""

from __future__ import annotations

import json
import os
import stat
import time
from collections.abc import Callable, Iterator

from ..net import mount, peers
from . import archives, names
from .dirtypes import Registry
from .marks import Marks
from .node import catalogue, local_node

EVERY = 2.0  # seconds between looks at the disk while you do nothing
SOON = 0.1  # seconds, while a type's script is at work
FEW = 500  # rows that a look by itself may ask the disk about
MOST = 10_000  # rows in all


def above(path: str) -> str | None:
    """The directory that a Linux path is in.  Over the top of every node is ``//``."""
    if path == names.NET_ROOT:
        return None
    if path == '/' or os.path.dirname(path) == str(peers.NET_MOUNTS):
        return names.NET_ROOT
    return archives.entry(os.path.dirname(path))


def way_down(path: str, top: str) -> list[str] | None:
    """The directories from ``top`` to ``path``, both included; None if it isn't in there."""
    way, at = [], path
    while at is not None:
        way.append(at)
        if at == top:
            return way[::-1]
        at = above(at)
    return None


def as_typed(full: str, wd: str, nd: str) -> str:
    """The shortest way to type a full Aegis name in a shell that works in ``wd``."""
    if wd != '//' and full.startswith(wd.rstrip('/') + '/'):
        short = full[len(wd.rstrip('/')) + 1 :]
        return f'./{short}' if short[:1] in ('-', '~', '\\') else short
    if nd not in ('', '/') and full.startswith(nd + '/'):
        return '~' + full[len(nd) :]
    return full


class Tree:
    def __init__(self, top: str) -> None:
        self.top = top = archives.entry(top)
        self.open = {top}
        self.selected: list[str] = []
        self.at = top  # what the last command was about: the DM keeps it in view
        self.wd = ''
        self.sent = ''
        self._far: dict[str, list[tuple[str, str]]] = {}  # what other nodes' directories had
        self._far_stats: dict[str, os.stat_result] = {}
        self._types: dict[tuple, str] = {}
        self._kinds = Registry()  # of directories
        self._marks = Marks(self._kinds)
        self._looked = 0.0
        self._count = 0

    # -------------------------------------------------------------- what the commands do
    def show(self, path: str) -> None:
        """Open what is above it, or start the tree there if it is somewhere else."""
        path = archives.entry(path)
        way = way_down(path, self.top)
        if way is None:
            up = way_down(self.top, path)
            self.top = path
            self.open.update(up[:-1] if up else [path])
        else:
            self.open.update(way[:-1])
        self.at = path

    def open_directory(self, path: str) -> None:
        self.show(path)
        self.open.add(archives.entry(path))

    def close_directory(self, path: str) -> None:
        path = archives.entry(path)
        self.open.discard(path)
        self.at = path
        self.selected = [s for s in self.selected if s == path or way_down(s, path) is None]

    def follow(self, cwd: str) -> None:
        """After WD: open the directory you are in now."""
        if cwd != self.wd:
            if self.wd:
                self.open_directory(cwd)
            self.wd = cwd

    # -------------------------------------------------------------- what is there
    def inside(self, path: str) -> list[tuple[str, str]]:
        """The names in a directory, and their paths.  For another node's, what it had last
        if that node doesn't answer: the prompt must not wait for it."""
        if path == names.NET_ROOT:
            me = local_node().id
            return [
                (n.name, '/' if n.id == me else str(peers.NET_MOUNTS / peers.alias(n.id)))
                for n in catalogue()
            ]
        away = names.leads_away(path)
        try:
            if away:
                _reach_now(path)
            with os.scandir(names.inside(path)) as entries:
                found = sorted((e.name, e.path) for e in entries if not e.name.startswith('.'))
        except (OSError, mount.NotYet):
            return self._far.get(path, [])
        if away:
            self._far[path] = found
        return found

    def rows(self, name_of: Callable[[str], str]) -> list[list]:
        """What to draw: depth, kind, name, full name, type, length, date, node, selected,
        for a link the type of the directory that it leads to, and the word beside it."""
        self._marks.look()
        return [
            row
            for row, _ in zip(self._walk(self.top, name_of(self.top), '', 0, name_of), range(MOST))
        ]

    def _walk(
        self, path: str, name: str, full: str, depth: int, name_of: Callable[[str], str]
    ) -> Iterator[list]:
        node = _node(path)
        top = above(path) in (None, names.NET_ROOT)  # of the network, or of a node
        st = None if top else self._stat(path, node)
        if st is None and not top and not node:
            return  # gone this moment
        is_open = path in self.open
        kind, what, length, when, to = 'dir', 'dir', '', '', ''
        if st is None:
            if not top and not is_open:
                kind, what = 'file', ''  # its node has not said anything about it
        else:
            when = time.strftime('%Y/%m/%d %H:%M', time.localtime(st.st_mtime))
            if stat.S_ISLNK(st.st_mode):
                what = 'link'
                # what is on another node is taken for a directory: asking could mean waiting
                kind = 'dir' if names.leads_away(path) or os.path.isdir(path) else 'file'
                if names.web_link(path):
                    kind = 'file'  # something to read
                elif kind == 'dir' and not names.leads_away(path):
                    to = self._kinds.through(path)
                try:
                    name += ' -> ' + names.leads_to(path)
                except OSError:
                    pass  # the name alone will do
            elif not stat.S_ISDIR(st.st_mode):
                kind, length = 'file', str(st.st_size)
                what = self._type(path, st, bool(node))
                if archive := archives.kind(name):  # which opens as a directory does
                    kind, what = 'dir', archive
            elif not node:  # looking into it there could mean waiting
                what = self._kinds.name_for(path, st.st_mtime_ns) or 'dir'
        full = full or name_of(path)
        if is_open and kind != 'file':
            kind = 'open'
        mark = ''
        if not node and path != names.NET_ROOT and not archives.leads_in(path):
            mark = self._marks.word(path, kind == 'open')
        chosen = path in self.selected
        yield [depth, kind, name, full, what, length, when, node, chosen, to, mark]
        if kind != 'open':
            return
        for name_, path_ in self.inside(path):
            below = '' if path == names.NET_ROOT else f'{full.rstrip("/")}/{name_}'
            yield from self._walk(path_, name_, below, depth + 1, name_of)

    def _stat(self, path: str, node: str) -> os.stat_result | None:
        try:
            if not node:
                return os.lstat(path)
            _reach_now(path)
            self._far_stats[path] = os.lstat(path)
        except (OSError, mount.NotYet):
            pass  # gone, or its node is quiet: then what it said last will do
        return self._far_stats.get(path)

    def _type(self, path: str, st: os.stat_result, away: bool) -> str:
        """LD's word for it.  That takes a look in the file, so not over the network."""
        from .commands.files import _sys_type

        if away:
            return 'file'
        key = (path, st.st_mtime_ns, st.st_size)
        if key not in self._types:
            if len(self._types) > 2 * MOST:
                self._types.clear()
            self._types[key] = _sys_type(path, st)
        return self._types[key]

    # -------------------------------------------------------------- telling the DM
    def note(self, shell, changed: bool = True) -> str:
        """The news for the DM, or '' if there is none.  ``changed`` after a command."""
        name_of = names.for_other_nodes if shell.remote else names.to_aegis
        self._kinds.refresh()
        self.selected = [s for s in self.selected if names.leads_away(s) or os.path.lexists(s)]
        rows = self.rows(name_of)
        self._marks.start(changed)
        self._looked, self._count = time.monotonic(), len(rows)
        types = self._kinds.types
        used = {row[9] or row[4] for row in rows if row[1] != 'file'}
        said = json.dumps(
            {
                'rows': rows,
                'at': name_of(self.at),
                'wd': name_of(shell.cwd),
                'nd': name_of(shell.nd),
                'case': not shell.ignore_case,
                'more': len(rows) == MOST,
                'small': {t: types[t].small for t in sorted(used) if t in types},
            }
        )
        if said == self.sent:
            return ''
        self.sent = said
        return said

    def due(self) -> bool:
        """Time for another look, for files that other windows made?  Not with a long list,
        since a Pi has better things to do."""
        if self._marks.news():
            return True
        return self._count <= FEW and time.monotonic() - self._looked >= EVERY

    def pause(self) -> float:
        """Seconds until it is worth asking whether a look is due."""
        return SOON if self._marks.running else EVERY

    def close(self) -> None:
        self._marks.close()


def _reach_now(path: str) -> None:
    """As names.reach, but NotYet if its node has to be asked first.  It is, meanwhile."""
    try:
        with mount.no_waiting():
            names.reach(path)
    except mount.NotYet as exc:
        mount.ask(exc.node)
        raise


def _node(path: str) -> str:
    """The ID of the other node that this is on, or '' here."""
    if not path.startswith(f'{peers.NET_MOUNTS}/'):
        return ''
    return path[len(str(peers.NET_MOUNTS)) + 1 :].partition('/')[0].removeprefix('node-')
