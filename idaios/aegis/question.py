"""Is a line typed at the $ prompt a question for ASK, or a command?

An extension: Aegis took every line for a command.  A line that ends in ``?`` may
be either, because ``?`` is also a wildcard: ``ld notes?`` lists notes1 and notes2.
The rule is that a command wins.  A line goes to ASK only if it could not have
worked as a command, and whoever wants to be sure types ASK.
"""

from __future__ import annotations

import re

from ..wsl import WindowsError
from . import wild
from .regex import AegisRegexError

#: Words that questions begin with.
OPENERS = set("""who who's whose whom which what when where why how is are am was were do does did can could will
would shall should may might must has have had""".split())
#: Words that make "which ... ?" a sentence: nobody looks for a program called "the".
SMALL = set("""a an the is are was were do does did has have had can could will would should of in on at for from to
with my your this that these those i you we it they""".split())
#: A first word that can begin a sentence: "what", "what's", "Computer,".
FIRST = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z]+)*,?\??")
#: Any other word of one, with nothing in it that the shell would act on.
ORDINARY = re.compile(r"(?://)?[A-Za-z0-9][\w.,:/'’-]*\??")


def is_question(line: str, shell) -> bool:
    """``shell`` knows which commands and programs there are."""
    words = line.split()
    if not words or not words[-1].endswith("?") or words[-1].endswith("@?") or not FIRST.fullmatch(words[0]):
        return False
    first = words[0].rstrip("?").lower().replace("’", "'")
    if ":=" in "".join(words[1:2]):                           # name := value
        return False
    if first in ("if", "while", "for"):
        return _not_a_block(first, words, shell)
    if first in OPENERS or "'" in first:                     # what, or what's
        path = shell.find_program(words[0])
        if path is not None:
            return _not_a_lookup(first, words, path[0], shell)
        # what; ld a?   runs LD today
        return not any(_known(part, shell) for part in line.split(";")[1:])
    if len(words) < 2 or _known(line, shell):
        return False
    # Neither a word for questions nor a command.  It may be a command typed wrong.
    if re.search(r"[;|&<>*\[{]", line) or any(w.startswith("-") for w in words) or _names_a_file(words[-1], shell):
        return False
    return not _on_windows(words[0], shell)


def _known(text: str, shell) -> bool:
    """Does it begin with the name of a command or a program?"""
    from .shell import lookup_command

    words = text.split()
    return bool(words) and (lookup_command(words[0]) is not None or shell.find_program(words[0]) is not None)


def _on_windows(name: str, shell) -> bool:
    try:
        return shell.windows_program(name) is not None
    except WindowsError:
        return True                                           # the shell will say what is wrong


def _names_a_file(word: str, shell) -> bool:
    if word.startswith("//"):                                 # don't go looking on other nodes
        return False
    try:
        return bool(wild.expand(word, lambda n: _path(n, shell), shell.ignore_case))
    except (AegisRegexError, OSError):
        return False


def _path(name: str, shell) -> str:
    from . import names

    return names.to_linux(name, shell.cwd, shell.nd)


def _not_a_lookup(first: str, words: list[str], path: str, shell) -> bool:
    """WHO and WHICH are Linux programs too.  "which node has the printer?" is no use to the program."""
    if first not in ("who", "which") or not path.startswith(("/usr/bin/", "/bin/")):
        return False                                          # somebody's own command
    if len(words) < 3 or not all(ORDINARY.fullmatch(w) for w in words[1:]) or _names_a_file(words[-1], shell):
        return False
    if first == "who":
        return len(words) > 3 or words[1].lower() != "am"     # who am i
    middle = words[1:-1]
    return any(w.lower() in SMALL for w in middle) or not any(_known(w, shell) for w in middle)


def _not_a_block(first: str, words: list[str], shell) -> bool:
    """IF, WHILE and FOR begin a block, or a sentence: "if I delete a pad, is it gone?" """
    if len(words) < 3 or not ORDINARY.fullmatch(words[1]):
        return False
    if first == "for":                                        # FOR i := 1 TO 3, FOR f IN a?
        return ":=" not in words[1] and words[2][:2] != ":=" and words[2].lower() != "in"
    if {w.lower() for w in words} & {"then", "do"}:
        return False
    return not _known(words[1], shell)
