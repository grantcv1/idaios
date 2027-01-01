"""What has to be done to make two homes the same."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from . import Home, Thing, check
from .history import History, is_fresh, note, unchanged
from .look import fingerprint, same_contents, within

GIT = 'a git repository that changed on both nodes: use git to bring them together'
CLASH = 'a directory on one node and something else on the other'


@dataclass
class Plan:
    homes: list[Home]
    old: History | None
    #: (name, the home it comes from), each
    copies: list[tuple[str, int]] = field(default_factory=list)
    folders: list[tuple[str, int]] = field(default_factory=list)
    #: (name, the home it is deleted from)
    deletes: list[tuple[str, int]] = field(default_factory=list)
    empties: list[tuple[str, int]] = field(default_factory=list)
    #: (name, the home with the newer one, the name that the older one gets)
    both: list[tuple[str, int, str]] = field(default_factory=list)
    #: What stays as it is, and why
    left: dict[str, str] = field(default_factory=dict)
    #: The history as it will be
    things: dict[str, list] = field(default_factory=dict)

    def was(self, rel: str) -> list | None:
        return self.old.things.get(rel) if self.old else None

    def thing(self, rel: str, side: int) -> Thing | None:
        return self.homes[side].things.get(rel)

    def size(self, side: int) -> int:
        """Bytes that go to this home."""
        size = sum(self.thing(rel, src).size for rel, src in self.copies if src != side)
        for rel, _, _ in self.both:  # the older one only gets another name where it is
            size += self.thing(rel, 1 - side).size
        return size


def plan(homes: list[Home], old: History | None) -> Plan:
    p = Plan(homes, old)
    closed = {**homes[0].closed, **homes[1].closed}
    p.left = {rel: why for rel, why in closed.items() if why}
    a, b = homes[0].things, homes[1].things
    for rel in a.keys() & b.keys():
        if (a[rel].kind == 'd') != (b[rel].kind == 'd') and not within(rel, closed):
            closed[rel] = p.left[rel] = CLASH
    for rel in sorted(a.keys() | b.keys()):
        if within(rel, closed):
            continue
        try:
            _one(p, rel)
        except OSError as exc:
            check(homes, exc)
            p.left[rel] = f"can't be read: {exc.strerror.lower()}"
    _repositories(p)
    _keep_folders(p, closed)
    # What is left alone is still known from before.
    for rel in p.old.things if p.old else ():
        if within(rel, closed) or within(rel, p.left):
            p.things[rel] = p.was(rel)
    return p


def _one(p: Plan, rel: str) -> None:
    pair, was = [p.thing(rel, 0), p.thing(rel, 1)], p.was(rel)
    if None in pair:
        side = 0 if pair[1] is None else 1
        _on_one_side(p, rel, side, pair[side], was[side] if was else None)
        return
    if pair[0].kind == 'd':
        _same(p, rel, pair)
        return
    changed = [not was or not unchanged(p.homes[i], rel, pair[i], was[i]) for i in (0, 1)]
    if not any(changed) or _alike(p, rel, pair, known=bool(was)):
        _same(p, rel, pair)
    elif all(changed):
        newer = 0 if pair[0].when >= pair[1].when else 1
        p.both.append((rel, newer, _another_name(p, rel, 1 - newer)))
    else:
        p.copies.append((rel, changed.index(True)))


def _on_one_side(p: Plan, rel: str, side: int, thing: Thing, was: list | None) -> None:
    gone = was is not None and unchanged(p.homes[side], rel, thing, was)
    if thing.kind == 'd':
        (p.empties if gone else p.folders).append((rel, side))
    else:
        # changed here and deleted there: the change counts
        (p.deletes if gone else p.copies).append((rel, side))


def _alike(p: Plan, rel: str, pair: list[Thing], known: bool) -> bool:
    one, other = pair
    if one.kind != other.kind or one.size != other.size or one.to != other.to:
        return False
    if one.kind == 'l' or not one.size:
        return True
    # The same size and date to the second is taken for the same file, as rsync does; but not
    # if the history says that one of them has changed.
    return (not known and one.when == other.when) or same_contents(*p.homes, rel)


def _same(p: Plan, rel: str, pair: list[Thing]) -> None:
    prints = ['', '']
    if any(is_fresh(h, t) for h, t in zip(p.homes, pair)):
        prints = [fingerprint(h, rel) for h in p.homes]
        if prints[0] != prints[1]:
            return  # changed this very moment: the next run sees it
    p.things[rel] = [note(h, t, x) for h, t, x in zip(p.homes, pair, prints)]


def _another_name(p: Plan, rel: str, side: int) -> str:
    """``report.node_9e00.md`` for the report from 9e00.  The end stays, since CV and other
    programs go by it."""
    stem, end = os.path.splitext(rel)
    name, n = f'{stem}.node_{p.homes[side].node}{end}', 2
    taken = {new for _, _, new in p.both}
    while name in taken or any(os.path.lexists(h.at(name)) for h in p.homes):
        name = f'{stem}.node_{p.homes[side].node}.{n}{end}'
        n += 1
    return name


def _keep_folders(p: Plan, closed: dict[str, str]) -> None:
    """A directory that was deleted on one node stays on the other if something in it does."""
    used: list[set[str]] = [set(), set()]
    for rel, side in (*p.copies, *p.folders):
        used[side].update(_above(rel))
    stuck = {top for rel in closed for top in _above(rel)}
    for one in list(p.empties):
        rel, side = one
        if rel in used[side]:
            p.empties.remove(one)
            p.folders.append(one)
        elif rel in stuck:
            p.empties.remove(one)
            p.things[rel] = p.was(rel)  # or it would be taken for a new one the next time


def _above(rel: str) -> list[str]:
    parts = rel.split('/')
    return ['/'.join(parts[:n]) for n in range(1, len(parts))]


def _repositories(p: Plan) -> None:
    """The files of a git repository only make sense together.  One that changed on one
    node is carried over; one that changed on both is not for us to join."""
    roots = {rel[: -len('/.git')] for h in p.homes for rel in h.things if rel.endswith('/.git')}
    if not roots:
        return
    came_from: dict[str, set[int]] = {}
    moves = [
        *p.copies,
        *((rel, 1 - side) for rel, side in p.deletes),
        *((rel, side) for rel, _, _ in p.both for side in (0, 1)),
    ]
    for rel, side in moves:
        if root := _root(rel, roots):
            came_from.setdefault(root, set()).add(side)
    stay = {root for root, sides in came_from.items() if len(sides) > 1}
    for todo in (p.copies, p.folders, p.deletes, p.empties, p.both):
        todo[:] = [one for one in todo if not within(one[0], stay)]
    for rel in [r for r in p.things if within(r, stay)]:
        del p.things[rel]
    p.left.update(dict.fromkeys(stay, GIT))


def _root(rel: str, roots: set[str]) -> str:
    """The outermost repository that a file is in."""
    return next((top for top in _above(rel) if top in roots), '')
