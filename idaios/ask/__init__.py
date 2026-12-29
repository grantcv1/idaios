"""ASK: a language model that can work in IdaiOS (an extension; Aegis had nothing like it).

The parts, and what each one knows about:

* :mod:`.tools`   what a model may do here: run a command, read or write a pad,
                  look things up in the help pages, list the nodes.  Knows
                  nothing about any model.
* :mod:`.gate`    which of those need the person's yes first.
* :mod:`.models`  the models, behind one small interface.  :mod:`.claude` is the
                  only file that knows how to talk to Anthropic, :mod:`.local`
                  the only one that knows Ollama, for a model on your own node.
* :mod:`.chat`    the conversation: passes words and tool requests between the
                  person, the model and the tools, and keeps the chat's pad.
* :mod:`.server`  the same tools offered to other programs, as an MCP server.

The person's own files are in ``~/user_data/ask``: ``key`` (the API key, which
only its owner can read), ``settings`` and ``chats/``.
"""

from __future__ import annotations

import os
from pathlib import Path


class AskError(Exception):
    """Something the person should be told, in words for them."""


def folder() -> Path:
    return Path(os.path.expanduser("~/user_data/ask"))


def key_file() -> Path:
    return folder() / "key"


def private_write(path: Path, text: str) -> None:
    """Write a file that only its owner can read, never leaving half of one."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.new")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)
    os.replace(tmp, path)


def api_key() -> str:
    """The Anthropic API key, or '' if there is none."""
    path = key_file()
    try:
        if path.stat().st_mode & 0o077:
            path.chmod(0o600)
        return path.read_text().strip()
    except (OSError, UnicodeDecodeError):
        return os.environ.get("ANTHROPIC_API_KEY", "").strip()


def load_settings() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = (folder() / "settings").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        name, eq, value = line.partition("=")
        if eq and not name.lstrip().startswith("#"):
            out[name.strip().lower()] = value.strip()
    return out


def save_setting(name: str, value: str) -> None:
    now = load_settings() | {name: value}
    private_write(folder() / "settings", "".join(f"{k} = {v}\n" for k, v in now.items()))
