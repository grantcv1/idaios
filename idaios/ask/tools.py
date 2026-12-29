"""What a model can do in IdaiOS.

Each tool has a name, a description written for the model, and a function.
:class:`Tools` is all that a chat or the MCP server needs: ``question`` says
whether the person has to agree to a call first, and ``run`` carries it out.
"""

from __future__ import annotations

import difflib
import os
import re
import selectors
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass

from ..aegis import names
from ..aegis.commands import help as pages
from ..aegis.node import local_node
from ..aegis.shell import AEGIS, PAD_ENV, ShellError, _quote
from ..net.peers import NetError
from . import api_key, gate

RUN_TIME = 120.0  # seconds a command may take
MOST = 40_000  # characters of output or file that go to the model at once
PREVIEW = 30  # lines of a change shown to the person


class ToolError(Exception):
    """The tool could not do it.  The model is told why."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: dict[str, dict]
    required: tuple[str, ...] = ()
    looks: bool = True  # it never changes anything

    @property
    def schema(self) -> dict:
        return {
            'type': 'object',
            'properties': self.params,
            'required': list(self.required),
            'additionalProperties': False,
        }


@dataclass
class Question:
    """What to ask the person before a tool runs."""

    title: str  # "run this command"
    detail: str  # the command itself, or the change to the pad
    why: str = ''
    #: What a "yes to all" would cover, or empty when each one is asked about.
    covers: tuple[str, ...] = ()


_NODE = {
    'type': 'string',
    'description': 'A node such as //node_9e00, or a container such as //docker_5dc4. '
    'Leave it out for this node.',
}

TOOLS = {
    t.name: t
    for t in (
        Tool(
            'run_command',
            'Run one Aegis shell command line on an IdaiOS node and get its output. Each call is a new shell in the '
            "person's working directory: a WD or a variable from one call is gone in the next, so use full names, or "
            'join commands with ;. As in Aegis, ^name and ^"command" go into a command\'s words only after EON; without '
            'it they work inside (( )), after := and in FOR. Commands that only look (LD, CATF, FPAT, PST, LCNODE '
            'and the like) run at once. '
            'For anything else, Linux programs included, the person is asked first, and may say no. There is no one '
            "at the command's keyboard: give -NQ to commands that would ask. A command is stopped after two minutes.",
            {
                'command': {
                    'type': 'string',
                    'description': 'The command line, such as: ld ~ -dtm',
                },
                'node': _NODE,
            },
            ('command',),
            looks=False,
        ),
        Tool(
            'read_pad',
            'Read a text file (in IdaiOS every file opens in a pad). Names on other nodes work too: '
            '//node_9e00/etc/hosts. A long file comes in parts; ask for the next with first_line.',
            {
                'name': {
                    'type': 'string',
                    'description': "The file's name, such as ~/notes or //node_9e00/etc/hosts",
                },
                'first_line': {
                    'type': 'integer',
                    'description': 'The line to start at. The first is 1.',
                },
            },
            ('name',),
        ),
        Tool(
            'write_pad',
            'Write a text file, new or in place of what it held. The person sees the change and is asked first. The '
            'file as it was is kept as NAME.bak. Read a file before you replace it.',
            {
                'name': {'type': 'string', 'description': "The file's name"},
                'text': {'type': 'string', 'description': "All of the file's new text"},
            },
            ('name', 'text'),
            looks=False,
        ),
        Tool(
            'help',
            'Read an IdaiOS help page: a command (LD), or a topic such as PATTERNS, SCRIPTS or NETWORK. The topic '
            'COMMANDS lists every command and TOPICS every page. For a name with no page this gives the Linux manual '
            "page. Read a command's page before you use or recommend it.",
            {'topic': {'type': 'string', 'description': "The page's name"}},
            ('topic',),
        ),
        Tool(
            'search_help',
            "Find help pages by what they say, when you know what is wanted but not the command's name. Pages the "
            'person wrote are searched too.',
            {
                'words': {
                    'type': 'string',
                    'description': 'Words to look for, such as: rename files',
                }
            },
            ('words',),
        ),
        Tool(
            'list_nodes',
            'List the nodes on the Domain network that answer, and the Docker containers running on them.',
            {},
        ),
    )
}


def printable(text: str) -> str:
    """Text with nothing in it that a pad or a terminal would act on."""
    return ''.join(
        c
        if c in '\n\t'
        or (
            c >= ' '
            and not '\x7f' <= c <= '\x9f'
            and not '\ud800' <= c <= '\udfff'
            and c not in '\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069'
        )
        else ''
        if c == '\r'
        else '\ufffd'
        for c in text
    )


class Tools:
    def __init__(self, cwd: str) -> None:
        self.cwd = cwd
        self.home = os.path.expanduser('~')

    # ------------------------------------------------------------ before a call
    def problem(self, name: str, args: object) -> str:
        """What is wrong with a call as the model wrote it, or ''."""
        tool = TOOLS.get(name)
        if tool is None:
            return f'there is no tool called {name}'
        if not isinstance(args, dict):
            return 'the arguments must be an object'
        for k in tool.required:
            if k not in args:
                return f'{k} is missing'
        for k, value in args.items():
            if k not in tool.params:
                return f'{name} has no argument {k}'
            want = int if tool.params[k]['type'] == 'integer' else str
            if not isinstance(value, want) or isinstance(value, bool):
                return f'{k} must be {"a whole number" if want is int else "text"}'
            if want is str and '\0' in value:
                return f'{k} holds a null character'
        return ''

    def question(self, name: str, args: dict) -> Question | None:
        """What the person must agree to first, or None."""
        if name == 'run_command':
            line, node = args['command'], self._node(args)
            box = node.lower().startswith('docker_')
            v = gate.check(line, self.cwd, elsewhere=bool(node))
            if not v.ask and not box:
                return None
            where = f' on //{node}' if node else ''
            covers = tuple(f'{c}{where}' for c in v.commands) if v.may_repeat and not box else ()
            return Question(f'run this{where}', line, v.why or 'it runs in a container', covers)
        if name == 'read_pad':
            path = self._path(args['name'])
            if gate.is_private(path):
                return Question(
                    'read this file', names.to_aegis(path), 'it may hold keys or passwords'
                )
        if name == 'write_pad':
            path = self._path(args['name'])
            old = self._text(path) if os.path.exists(path) else None
            real = os.path.realpath(path)
            title = 'make this new file' if old is None else 'change this file'
            return Question(
                title,
                f'{names.to_aegis(real)}\n{_change(old, args["text"])}',
                '',
                ('changes to your files',) if self._plain(real) else (),
            )
        return None

    def label(self, name: str, args: dict) -> str:
        """One line for the transcript: what the model is doing."""
        if name == 'run_command':
            node = self._node(args)
            text = (f'//{node}: ' if node else '') + ' ; '.join(
                args['command'].strip().splitlines()
            )
        elif name == 'read_pad':
            text = 'read ' + args['name']
        elif name == 'write_pad':
            text = 'write ' + args['name']
        elif name == 'help':
            text = 'help ' + args['topic'].lower()
        elif name == 'search_help':
            text = 'help -search ' + args['words']
        else:
            text = 'lcnode'
        text = printable(text).replace('\n', ' ')
        return text if len(text) <= 200 else text[:197] + '...'

    # ------------------------------------------------------------ the call
    def run(self, name: str, args: dict) -> str:
        """Carry out a call.  Anything it needed a yes for has had it."""
        try:
            text = getattr(self, '_do_' + name)(**args)
        except (OSError, NetError, ShellError) as exc:
            raise ToolError(str(getattr(exc, 'strerror', None) or exc)) from None
        return self.without_key(printable(text)) or '(no output)'

    @staticmethod
    def without_key(text: str) -> str:
        """The API key never goes to a model or a transcript, wherever it turns up."""
        for key in {api_key(), os.environ.get('ANTHROPIC_API_KEY', '').strip()}:
            if len(key) >= 8:
                text = text.replace(key, '(the API key)')
        return text

    @staticmethod
    def _node(args: dict) -> str:
        """The node a call names, or '' for this one: small models name it although they needn't,
        and a name such as parts would then be looked for at home, not in the working directory."""
        node = args.get('node', '').strip().strip('/')
        return '' if node.lower() == local_node().path.strip('/') else node

    def _plain(self, path: str) -> bool:
        """An ordinary file of the person's, not one that IdaiOS or Linux acts on by itself."""
        home = os.path.realpath(self.home)
        parts = os.path.relpath(path, home).split('/')
        return not any(p.startswith('.') for p in parts) and parts[0] not in ('user_data', 'com')

    def _path(self, name: str) -> str:
        try:
            return names.to_linux(name, self.cwd, self.home)
        except OSError as exc:
            raise ToolError(str(exc)) from None

    def _text(self, path: str) -> str:
        from ..dm.editpad import PadError, read_text

        if os.path.isdir(path):
            raise ToolError('that is a directory; LD lists it')
        if not os.path.exists(path):
            raise ToolError('there is no such file')
        if not os.path.isfile(path):
            raise ToolError('that is not a text file')
        try:
            return read_text(path)
        except PadError as exc:
            raise ToolError(f'it {exc}') from None
        except OSError as exc:
            raise ToolError((exc.strerror or str(exc)).lower()) from None

    def _do_run_command(self, command: str, node: str = '') -> str:
        node = self._node({'node': node})
        if node:
            if not re.fullmatch(r'[A-Za-z0-9_.-]+', node):
                raise ToolError(f'"{node}" is not a node\'s name')
            command = f'crp {_quote(command)} -on //{node} -quiet'
        return run([*AEGIS, '-c', command], self.cwd)

    def _do_read_pad(self, name: str, first_line: int = 1) -> str:
        lines = self._text(self._path(name)).splitlines()
        first = max(1, first_line)
        if first > max(1, len(lines)):
            raise ToolError(f'the file has only {len(lines)} lines')
        out, size, n = [], 0, first - 1
        for n in range(first - 1, len(lines)):
            size += len(lines[n]) + 1
            if size > MOST and out:
                return (
                    '\n'.join(out)
                    + f'\n(lines {first} to {n} of {len(lines)}; go on with first_line {n + 1})'
                )
            out.append(lines[n][:MOST])
        return '\n'.join(out) or '(the file is empty)'

    def _do_write_pad(self, name: str, text: str) -> str:
        path = os.path.realpath(self._path(name))
        if os.path.isdir(path):
            raise ToolError('that is a directory')
        kept = ''
        if os.path.exists(path):
            shutil.copy2(path, path + '.bak')
            kept = f'  The file as it was is {names.to_aegis(path)}.bak.'
        if text and not text.endswith('\n'):
            text += '\n'
        from ..dm.editpad import write_text

        write_text(path, text)
        return f'Wrote {names.to_aegis(path)}, {len(text.splitlines())} lines.{kept}'

    def _do_help(self, topic: str) -> str:
        topic = topic.strip()
        if not re.fullmatch(r'\w[\w.+:-]*', topic):
            raise ToolError('a topic is one word, such as LD')
        text, missing = pages.help_text([topic])
        if missing:
            raise ToolError(f'there is no page for {topic}; try search_help')
        return cut(text)

    def _do_search_help(self, words: str) -> str:
        return pages.search_text(words)

    def _do_list_nodes(self) -> str:
        return run([*AEGIS, '-c', 'lcnode'], self.cwd)


def cut(text: str) -> str:
    return (
        text
        if len(text) <= MOST
        else text[:MOST] + f'\n(cut here: only the first {MOST} characters)'
    )


def _change(old: str | None, new: str) -> str:
    """What a write changes, for the person to look at."""
    if old is None:
        lines = ['+' + ln for ln in new.splitlines()]
    else:
        diff = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm='', n=1)
        lines = list(diff)[2:] or ['(no change)']
    if len(lines) > PREVIEW:
        lines = lines[:PREVIEW] + [f'... and {len(lines) - PREVIEW} more lines']
    return '\n'.join(ln[:200] for ln in lines)


def run(argv: list[str], cwd: str, limit: float = RUN_TIME) -> str:
    """Run a command with nobody at its keyboard; its output and errors, in order."""
    env = {
        k: v for k, v in os.environ.items() if k != 'IDAIOS_DM' and not k.startswith('ANTHROPIC_')
    } | PAD_ENV
    p = subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    data, note, end = bytearray(), '', time.monotonic() + limit
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout, selectors.EVENT_READ)
            while True:
                left = end - time.monotonic()
                if left <= 0 or not sel.select(left):
                    note = f'(stopped: it was still running after {limit:.0f} seconds)'
                    break
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk:
                    break
                data += chunk
                if len(data) > 4 * MOST:
                    note = '(stopped: too much output)'
                    break
        if not note:
            try:
                p.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                note = f'(stopped: it was still running after {limit:.0f} seconds)'
    finally:  # Ctrl+Q as well
        if p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        p.stdout.close()
    text = cut(data.decode('utf-8', 'replace')).rstrip('\n')
    if not note and p.returncode:
        note = f'(status {p.returncode})'
    return '\n'.join(filter(None, [text, note]))
