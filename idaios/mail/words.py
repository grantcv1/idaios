"""The commands of the ``Mail>`` prompt, and how little of them has to be typed.

As in the programs of Mentor Graphics on the Apollo, a word is typed as far as
it takes to tell it from the others.  The transcript has it in full, with the
letters that are needed in capitals, so that one learns them on the way.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

#: Each command, with its switches.
COMMANDS: dict[str, tuple[str, ...]] = {
    'read': (),
    'next': (),
    'reply': (),
    'write': (),
    'forward': (),
    'delete': (),
    'undelete': (),
    'find': (),
    'list': ('-all', '-new'),
    'do': (),
    'help': (),
    'quit': ('-keep',),
}


def meant(typed: str, words: Iterable[str]) -> list[str]:
    """The words that ``typed`` can stand for: one, if it is clear."""
    typed = typed.lower()
    if typed in words:
        return [typed]
    # a dash alone is a slip, even where there is only one switch
    return [w for w in words if w.startswith(typed)] if typed.strip('-') else []


def spelled(word: str, words: Iterable[str]) -> str:
    """``word`` with the letters that are needed in capitals: REPly."""
    n = next((n for n in range(1, len(word)) if meant(word[:n], words) == [word]), len(word))
    return word[:n].upper() + word[n:]


def in_full(line: str) -> str:
    """A command line with its command and switches written out.  What isn't clear
    stays as it is, and so do names, numbers and the blanks between them."""
    parts = re.split(r'(\s+)', line)
    at = 0 if parts[0] else 2  # after blanks at the start
    command = meant(parts[at], COMMANDS) if at < len(parts) else []
    if len(command) != 1:
        return line
    switches = COMMANDS[command[0]]
    parts[at] = spelled(command[0], COMMANDS)
    for i in range(at + 2, len(parts), 2):
        switch = meant(parts[i], switches)
        if len(switch) == 1:
            parts[i] = spelled(switch[0], switches)
    return ''.join(parts)


def trouble(line: str) -> str:
    """What is wrong with the command in ``line``; nothing if it is clear."""
    typed = (line.split() or [''])[0]
    can_be = meant(typed, COMMANDS)
    if not typed or len(can_be) == 1:
        return ''
    if can_be:
        return f'"{typed}" can be {" or ".join(spelled(w, COMMANDS) for w in can_be)}'
    return f'"{typed}" - not a mail command.  HELP lists them'
