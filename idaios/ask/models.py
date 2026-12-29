"""The models ASK can use, behind one small interface.

A conversation is a list of :class:`Asked`, :class:`Said` and :class:`Answers`,
none of which belongs to any one maker's service.  A model gets the whole list
each time and adds the next :class:`Said`; it keeps nothing itself.  To plug in
another one, write a subclass of :class:`Model` and add it to ``MODELS``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from . import AskError, api_key, load_settings


@dataclass
class Call:
    """The model asks for a tool."""

    id: str
    name: str
    args: object


@dataclass
class Asked:
    """What the person said.  ``context`` is for the model only."""

    text: str
    context: str = ''


@dataclass
class Said:
    """What a model said, and the tools it asks for."""

    text: str
    by: str  # the model's own ID, such as claude-opus-5-6
    calls: list[Call] = field(default_factory=list)
    #: ``done``, ``calls`` (it waits for tools), ``cut`` (it ran out of room) or ``refused``.
    stop: str = 'done'
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float | None = None  # about how many dollars; None if we don't know the price
    seconds: float = 0  # spent writing, when the model says so
    #: The answer in its maker's own form, for that maker's models alone.
    raw: object = None


@dataclass
class Answer:
    id: str
    text: str
    failed: bool = False


@dataclass
class Answers:
    """What the tools gave back."""

    items: list[Answer]


Entry = Asked | Said | Answers


class Show(Protocol):
    """Where a model's words go as they arrive."""

    def text(self, piece: str) -> None: ...

    def thinking(self, what: str = 'thinking') -> None: ...


class Model:
    #: What the prompt and the transcript call it: "Claude".
    name = ''
    #: Which one exactly.
    id = ''
    #: Where the person's words go.
    where = ''
    #: A small model does better with less to choose from: ASK looks up the help
    #: pages for it beforehand, and it can only look at things (see chat.py).
    small = False

    def ready(self) -> None:
        """Raise AskError if it can't be used, for want of a key or anything else."""

    def reply(self, system: str, entries: list[Entry], tools: list, show: Show) -> Said:
        """The next thing the model says.  Raises AskError when there is no answer."""
        raise NotImplementedError


#: The names -MODEL takes, and the models they stand for.  There is also
#: ``local``, and ``local/NAME`` for one of several: see :mod:`.local`.
MODELS = {
    'claude': 'claude-opus-5-6',
    'opus': 'claude-opus-5-6',
    'sonnet': 'claude-sonnet-5-6',
    'haiku': 'claude-haiku-5-5',
}


def usual() -> str:
    """The model picked with ASK -DEFAULT, or Claude if there is a key for it, or ''."""
    return load_settings().get('model') or ('claude' if api_key() else '')


def usual_model() -> Model:
    """The model when none is named.  Without a key for Claude, that is one of the person's own."""
    name = usual()
    if name:
        return find(name)
    try:
        return find('local')
    except AskError as exc:
        why = (
            str(exc)
            .removesuffix('HELP LOCAL has the steps')
            .removeprefix('found no model.\n')
            .rstrip(' .\n')
        )
        raise AskError(
            f'there is no API key for Claude, and no model of your own to ask instead.\n{why}.\n'
            'To use Claude: ASK -KEY takes a key, and HELP ASK says where to get one.\n'
            'To have a model of your own: HELP LOCAL has the steps'
        ) from None


def find(name: str) -> Model:
    """The model for a name such as ``claude``, ``haiku`` or ``claude-opus-5-6``."""
    want = name.strip().lower()
    full = MODELS.get(want, want)
    if full.startswith('claude-'):
        from .claude import Claude

        return Claude(full)
    if want == 'local' or want.startswith('local/'):
        from .local import Local

        return Local(want[len('local/') :])
    raise AskError(f'"{name}" - not a model ASK knows.  It knows {", ".join(MODELS)}, local')
