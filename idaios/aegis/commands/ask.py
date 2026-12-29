"""ASK: ask a language model, at the $ prompt or in a chat.

An extension: Aegis had nothing like it.  This is only the command; the work is
in :mod:`idaios.ask`.  Claude Code keeps the name ``claude`` for itself.
"""

from __future__ import annotations

import getpass
import os
import shutil
from dataclasses import replace

from ..opts import parse
from ..shell import ERROR, OK, Ctx, ShellError, command

_SPEC = {"-MODEL": "value", "-RESUME": "flag", "-KEY": "flag", "-LOCAL": "flag", "-DEFAULT": "value"}
_ASK = "ASK [-MODEL name] [-RESUME [chat]] [question] | ASK -KEY [file] | ASK -DEFAULT name | ASK -LOCAL [//node]"
MOST_PIPED = 200_000

_CHAT_HELP = """\
Type a question.  These words, alone on the line, are for ASK itself:
  model NAME   go on with another model: claude, sonnet, haiku, local
  quit         end the chat (so does Ctrl+Z)
Ctrl+Q stops an answer.  HELP ASK says more.
"""


@command("ASK", "ASK", "ask a language model a question, or start a chat")
def cmd_ask(ctx: Ctx) -> int:
    from ...ask import AskError

    # Options come first.  After the first word it is a question, dashes and all:
    # ask what does ls -l show?
    n = 0
    while n < len(ctx.args) and ctx.args[n].startswith("-") and len(ctx.args[n]) > 1:
        n += 2 if ctx.args[n].upper() in ("-MODEL", "-DEFAULT") else 1
    p = parse(replace(ctx, args=ctx.args[:n]), _SPEC, _ASK)
    p.rest = ctx.args[n:]
    try:
        if p.has("KEY"):
            return _key(ctx, [str(a) for a in p.rest])
        if p.has("LOCAL"):
            return _local(ctx, [str(a) for a in p.rest])
        if p.has("DEFAULT"):
            return _default(ctx, p.get("DEFAULT") or "")
        sh = ctx.shell
        noted = sh.under_dm and _tty(ctx.stdout)
        if noted:
            sh.dm_note("ask", "on")                # for the window's icon
        try:
            return _ask(ctx, p)
        finally:
            if noted:
                sh.dm_note("ask", "")
    except AskError as exc:
        ctx.err(f"{exc}.")
        return ERROR


def _tty(f) -> bool:
    try:
        return f.isatty()
    except ValueError:
        return False


def _ask(ctx: Ctx, p) -> int:
    from ...ask import chat, models
    from ...ask.tools import Tools

    sh = ctx.shell
    words = [str(a) for a in p.rest]
    pad = entries = None
    if p.has("RESUME"):
        # The first word is the chat's name; the rest is a question to go on with.
        path = chat.find_pad(words.pop(0) if words else "", sh.cwd)
        entries = chat.ChatPad.read(path)
        pad = chat.ChatPad(path, new=False)
    text = " ".join(words).strip()
    named = p.get("MODEL")
    model = models.find(named) if named else models.usual_model()
    if not named and models.usual() == "":
        ctx.stderr.write(f"(no API key, so this goes to {model.id})\n")
    elif sh.plain_question:
        ctx.stderr.write(f"(asking {model.name})\n")
    piped = ""
    if ctx.stdin is not sh.stdin:                  # something | ask, or ask < file
        piped = ctx.stdin.read(MOST_PIPED + 1)
        if len(piped) > MOST_PIPED:
            raise ShellError(f"that is too much to send along: over {MOST_PIPED} characters")
    width = max(30, shutil.get_terminal_size().columns - 1) if _tty(ctx.stdout) else 0

    def ask(prompt: str, letters: str) -> str:
        chat.flush_typed(sh.tty_in)
        while True:
            ctx.stdout.flush()
            ctx.stderr.write(prompt + " ")
            ctx.stderr.flush()
            line = sh.tty_in.readline()
            if not line:                           # nobody there to say yes
                ctx.stderr.write("\n")
                return "n"
            word = line.strip().lower()
            if word in ("yes", "no"):
                word = word[0]
            if word and word in letters:
                return word
            ctx.stderr.write(f"Answer {', '.join(letters[:-1])} or {letters[-1]}.\n")

    talk = chat.Chat(model, Tools(sh.cwd), ctx.stdout, ctx.stderr, ask, width, pad, entries)
    if text:
        return OK if talk.question(text, piped) else ERROR
    if piped or not _tty(ctx.stdin):
        raise ShellError(f"needs a question.  Usage: {_ASK}")
    return _chat(ctx, talk)


def _read(ctx: Ctx, prompt: str) -> str:
    sh = ctx.shell
    if sh.interactive or sh.use_readline:
        return sh.read_line(prompt)
    ctx.stdout.write(prompt)
    ctx.stdout.flush()
    return ctx.stdin.readline()


def _chat(ctx: Ctx, talk) -> int:
    from ...ask import AskError, chat, models

    out = ctx.stdout
    talk.model.ready()                             # no key: say so before the first question
    resumed = talk.pad is not None
    if resumed:
        out.write(f"Going on with {talk.pad.path.name}.\n")
    out.write(f"This is {talk.model.id}.  QUIT ends the chat, HELP says what else there is.\n"
              f"What you type, and what it reads here, goes {talk.model.where}.\n")
    while True:
        try:
            line = _read(ctx, f"{talk.model.name}> ")
        except KeyboardInterrupt:
            out.write("\n")
            continue
        text = line.strip()
        word = text.lower()
        if not line or word in ("quit", "exit"):
            if not line:
                out.write("\n")
            break
        if not text:
            continue
        if word in ("help", "?"):
            out.write(_CHAT_HELP)
            continue
        try:
            if word == "model" or (word.startswith("model ") and len(word.split()) == 2):
                if word != "model":
                    talk.model = models.find(word.split()[1])
                    talk.model.ready()
                out.write(f"This is {talk.model.id}, {talk.model.where}.\n")
                continue
            if talk.pad is None and not talk.entries:
                try:
                    talk.pad = chat.ChatPad.fresh()
                except OSError as exc:
                    ctx.err(f"this chat can't be kept: {(exc.strerror or '').lower()}")
            talk.question(text)
        except AskError as exc:
            ctx.err(f"{exc}.")
    if talk.pad and talk.entries:
        out.write(f"Kept as {ctx.show(str(talk.pad.path))}\n"
                  f"ASK -RESUME goes on with it.  Tokens: {talk.tokens_in:,} in, {talk.tokens_out:,} out, {chat.dollars(talk.cost)}.\n")
    return OK


def _key(ctx: Ctx, rest: list[str]) -> int:
    """Take an API key and keep it where only its owner can read it."""
    from ...ask import AskError, key_file, private_write
    from ...ask.claude import test_key

    if len(rest) > 1 or (rest and rest[0].startswith("sk-")):
        raise ShellError("don't put the key on the command line, where it stays in the pad.  "
                         "Type ASK -KEY alone and give it when asked"
                         + (".  Delete the key you just showed, and make a new one" if len(rest) == 1 else ""))
    path = ctx.path(rest[0]) if rest else ""
    if path:
        with open(path, encoding="utf-8", errors="replace") as f:
            key = f.read(4096).strip()
    else:
        if not _tty(ctx.stdin):
            raise ShellError("asks for the key, so it needs a pad.  Or ASK -KEY file")
        try:
            key = getpass.getpass("API key (it won't show): ").strip()
        except EOFError:
            key = ""
    if not key:
        raise ShellError("no key given")
    if not key.startswith("sk-ant-") or len(key.split()) != 1 or not key.isascii():
        raise ShellError("that isn't an Anthropic API key.  They begin with sk-ant-")
    if key.startswith("sk-ant-admin"):
        raise ShellError("that is an admin key.  ASK needs an ordinary API key")
    said = "Anthropic knows this key."
    try:
        if not test_key(key):
            raise ShellError("Anthropic doesn't know this key.  Nothing was kept")
    except AskError as exc:
        said = f"It couldn't be tried out: {exc}."
    private_write(key_file(), key + "\n")
    ctx.stdout.write(f"{said}\nKept in {ctx.show(str(key_file()))}, which only you can read.\n")
    if path and os.path.realpath(path) != os.path.realpath(key_file()):
        if ctx.query(f'Delete "{rest[0]}" now, so there is one copy? (y/n)') == "y":
            os.unlink(path)
    return OK


def _local(ctx: Ctx, rest: list[str]) -> int:
    """Pick the node whose model LOCAL is, or list what the nodes have."""
    from ...ask import AskError, local

    if len(rest) > 1:
        raise ShellError(f"takes one node.  Usage: {_ASK}")
    if rest:
        local.use_node(rest[0])
    found = local.look_round()
    if not any(isinstance(m, list) for m in found.values()):
        raise AskError(local.nowhere(found))
    try:
        usual = local.Local()
    except AskError:
        usual = None
    for node, models in found.items():
        if isinstance(models, AskError):
            if node:                               # that this one has none is no news
                ctx.stdout.write(f"({models})\n")
            continue
        ctx.stdout.write(f"{local.path_of(node)}\n")
        for m in models:
            here = usual and (usual.node, usual.model) == (node, m["name"])
            size = f"{(m.get('size') or 0) / 1e9:.1f} GB"
            ctx.stdout.write(f"  {m['name']:<28} {size:>8}{'   LOCAL means this one' if here else ''}\n")
        if not models:
            ctx.stdout.write("  no model yet: HELP LOCAL\n")
    return OK


def _default(ctx: Ctx, name: str) -> int:
    from ...ask import models, save_setting

    model = models.find(name)
    save_setting("model", name.lower())
    ctx.stdout.write(f"ASK will use {model.id}, {model.where}.\n")
    return OK
