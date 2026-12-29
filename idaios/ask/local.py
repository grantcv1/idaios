"""A model of your own, on one of your nodes.  The only file here that knows Ollama.

Ollama is the program that holds the model in memory and answers over HTTP.  It
listens only to its own node (127.0.0.1) and asks nobody for a password, so it
stays that way: other nodes reach it through ssh, with the keys that CTNODE set
up.  Nothing opens a port, and only nodes that trust each other get in.

Unlike Claude, a small model on a small node has little room.  Everything it is
told must fit its context, and Ollama silently drops the start of what doesn't.
So this file does the leaving out itself, and keeps what matters.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from ..aegis.node import local_node
from ..net import connect, peers, remote
from ..net.peers import NetError
from . import AskError, load_settings, save_setting
from .models import Answers, Asked, Call, Entry, Model, Said, Show

PORT = int(os.environ.get('IDAIOS_MODEL_PORT', '11434'))
#: The model used when there are several and none was picked.
FIRST_CHOICE = 'granite4.1:3b'
#: Tokens the model can hold at once: what it is told and what it answers.
CONTEXT = 16384
#: Of those, the most it may use for one answer.
ANSWER = 3072
#: Characters of one tool's answer that it is shown.
MOST = 8000
#: Characters a token stands for, on the low side, to be sure that all fits.
PER_TOKEN = 3
#: Reading a model from a memory card takes minutes.
PATIENCE = 600


# ------------------------------------------------------------------ reaching it


@contextmanager
def _line(node: str, timeout: float):
    """An HTTP connection to Ollama on a node; '' is this one.  Closing it stops an answer."""
    http_line = http.client.HTTPConnection('127.0.0.1', PORT, timeout=timeout)
    ssh = None
    errors = tempfile.TemporaryFile()  # noqa: SIM115
    try:
        if node:
            ours, theirs = socket.socketpair()
            ours.settimeout(timeout)
            http_line.sock = ours
            with theirs:
                ssh = subprocess.Popen(
                    remote.through(node, '127.0.0.1', PORT),
                    stdin=theirs,
                    stdout=theirs,
                    stderr=errors,
                    start_new_session=True,
                )
        yield http_line
    except (OSError, http.client.HTTPException) as exc:
        if ssh:  # it knows better why than we do
            try:
                ssh.wait(1)
            except subprocess.TimeoutExpired:
                pass
            errors.seek(0)
            exc.ssh_said = errors.read().decode('utf-8', 'replace').strip()
        raise
    finally:
        http_line.close()
        if ssh:
            ssh.terminate()
            ssh.wait()
        errors.close()


def path_of(node: str) -> str:
    return f'//node_{node}' if node else local_node().path


def _silent(node: str, exc: Exception) -> AskError:
    """Why there was no answer: the node, the way in, or Ollama."""
    if isinstance(exc, NetError):
        return AskError(str(exc))
    said = getattr(exc, 'ssh_said', '')
    if 'does not answer' in said or (node and not connect.alive(node)):
        return AskError(f'{path_of(node)} does not answer')
    if isinstance(exc, TimeoutError):
        return AskError(f'{path_of(node)} is there, but was too slow to answer.  Try again')
    if said and not re.search(r'refused|forwarding (request )?failed', said):
        return AskError(f"can't log in to {path_of(node)}: {said.splitlines()[-1][:200]}")
    return AskError(f"Ollama isn't running on {path_of(node)}.  HELP LOCAL has the steps")


def _get(node: str, path: str, body: dict | None = None, timeout: float = 30) -> dict:
    try:
        with _line(node, timeout) as line:
            line.request('POST' if body else 'GET', path, json.dumps(body) if body else None)
            reply = line.getresponse()
            data = json.loads(reply.read())
    except (OSError, http.client.HTTPException, NetError) as exc:
        raise _silent(node, exc) from None
    except ValueError:
        raise AskError(f"what answers on {path_of(node)} isn't Ollama") from None
    if reply.status != 200 or not isinstance(data, dict):
        raise AskError(f'Ollama on {path_of(node)} says: {_error(data)}')
    return data


def _error(data: object) -> str:
    return str(data.get('error') if isinstance(data, dict) else data)[:300]


def models_on(node: str) -> list[dict]:
    """The models kept there, the newest first: ``[{name, size, ...}]``."""
    return [m for m in _get(node, '/api/tags').get('models') or [] if m.get('name')]


def look_round() -> dict[str, list[dict] | AskError]:
    """The models of every node that has Ollama, or why not: this node first."""

    def one(node: str):
        try:
            return models_on(node)
        except AskError as exc:
            return exc

    nodes = ['', *sorted(peers.load()['nodes'])]
    with ThreadPoolExecutor(len(nodes)) as pool:
        return dict(zip(nodes, pool.map(one, nodes)))


def nowhere(found: dict[str, list[dict] | AskError]) -> str:
    """No model anywhere: what each node said."""
    rows = [str(exc).removesuffix('.  HELP LOCAL has the steps') for exc in found.values()]
    if len(rows) == 1:
        rows.append('this node knows no others: CTNODE introduces them')
    return 'found no model.\n' + '\n'.join(f'  {r}' for r in rows) + '\nHELP LOCAL has the steps'


def use_node(name: str) -> str:
    """Take ``//node_32d8`` as the node to ask from now on."""
    want = name.strip().lower().strip('/').removeprefix('node_')
    if want == local_node().id:
        want = ''
    elif want not in peers.load()['nodes']:
        raise AskError(f'"{name}" - not a node this one knows.  LCNODE lists them')
    if not models_on(want):
        raise AskError(f'there is no model on {path_of(want)} yet.  HELP LOCAL has the steps')
    save_setting('local_node', want or local_node().id)
    return want


def find_node() -> str:
    """The node that was picked, or else the first one found with a model, which is remembered."""
    kept = load_settings().get('local_node', '')
    if kept == local_node().id:
        return ''
    if kept in peers.load()['nodes']:
        return kept
    found = look_round()
    for node, models in found.items():
        if isinstance(models, list) and models:
            save_setting('local_node', node or local_node().id)
            return node
    if any(isinstance(m, list) for m in found.values()):
        raise AskError('Ollama runs, but it has no model yet.  HELP LOCAL has the steps')
    raise AskError(nowhere(found))


# ------------------------------------------------------------------ the model


class Local(Model):
    """``local`` or ``local/granite4.1:8b``.

    The node is looked for here, not at the first question, so one that is off is known at once."""

    small = True

    def __init__(self, want: str = '') -> None:
        self.node = find_node()
        names = [m['name'] for m in models_on(self.node)]
        if not names:
            raise AskError(
                f'there is no model on {path_of(self.node)} yet.  HELP LOCAL has the steps'
            )
        if not want:
            want = FIRST_CHOICE if FIRST_CHOICE in names else names[0]
        elif want not in names:
            if f'{want}:latest' not in names:
                raise AskError(
                    f'"{want}" - not a model on {path_of(self.node)}.  It has {", ".join(names)}'
                )
            want += ':latest'
        self.model = want
        self.id = f'{want} on {path_of(self.node)}'
        self.name = want.split('/')[-1].split(':')[0].capitalize()
        self.where = f'no further than {path_of(self.node)}'
        about = _get(self.node, '/api/show', {'model': want})
        self.can = about.get('capabilities') or []

    def reply(self, system: str, entries: list[Entry], tools: list, show: Show) -> Said:
        offered = [
            {
                'type': 'function',
                'function': {'name': t.name, 'description': t.description, 'parameters': t.schema},
            }
            for t in tools
        ]
        if 'tools' not in self.can:
            offered = []
        room = (CONTEXT - ANSWER) * PER_TOKEN - len(system) - len(json.dumps(offered))
        request = {
            'model': self.model,
            'messages': [{'role': 'system', 'content': system}, *messages(fitting(entries, room))],
            'tools': offered,
            'stream': True,
            'keep_alive': '1h',
            'options': {'num_ctx': CONTEXT, 'num_predict': ANSWER, 'temperature': 0.2},
        }
        if 'thinking' in self.can:
            request['think'] = False  # at ten tokens a second it isn't worth the wait
        show.thinking(
            'thinking'
            if self._loaded()
            else f'{path_of(self.node)} is loading the model first, which can take a few minutes'
        )
        plain, calls, last = Plain(show), [], {}
        try:
            with _line(self.node, PATIENCE) as line:
                line.request('POST', '/api/chat', json.dumps(request))
                reply = line.getresponse()
                for row in reply:
                    if not row.strip():
                        continue
                    last = json.loads(row)
                    if 'error' in last:
                        raise self._trouble(_error(last))
                    said = last.get('message') or {}
                    if said.get('content'):
                        plain.text(said['content'])
                    for c in said.get('tool_calls') or []:
                        f = c.get('function') or {}
                        calls.append(
                            Call(
                                f'call_{len(entries)}_{len(calls)}',
                                str(f.get('name')),
                                f.get('arguments') or {},
                            )
                        )
        except TimeoutError:
            raise AskError(f'{path_of(self.node)} took too long to answer') from None
        except (OSError, http.client.HTTPException, NetError) as exc:
            if plain.all or calls:
                raise AskError('the answer broke off') from None
            raise _silent(self.node, exc) from None
        except ValueError:
            raise AskError('the answer broke off') from None
        if not last.get('done'):
            raise AskError('the answer broke off')
        plain.end()
        stop = 'cut' if last.get('done_reason') == 'length' else 'calls' if calls else 'done'
        return Said(
            plain.all,
            self.id,
            calls if stop == 'calls' else [],
            stop,
            last.get('prompt_eval_count') or 0,
            last.get('eval_count') or 0,
            0.0,
            seconds=(last.get('eval_duration') or 0) / 1e9,
        )

    def _loaded(self) -> bool:
        """Is it in memory, with room for as much as we send?  If not, Ollama loads it again."""
        try:
            rows = _get(self.node, '/api/ps').get('models') or []
        except AskError:
            return True  # the question itself will say what is wrong
        return any(
            m.get('name') == self.model and (m.get('context_length') or CONTEXT) >= CONTEXT
            for m in rows
        )

    def _trouble(self, what: str) -> AskError:
        if 'memory' in what:
            return AskError(
                f"{path_of(self.node)} hasn't enough free memory for {self.model}.  Try a smaller model, "
                f'or end something there ({what})'
            )
        return AskError(f'Ollama on {path_of(self.node)} says: {what}')


class Plain:
    """Takes the Markdown out, a line at a time.  A small model writes it whatever it is told."""

    def __init__(self, show: Show) -> None:
        self.show, self.line, self.code, self.all = show, '', False, ''

    def text(self, piece: str) -> None:
        *lines, self.line = (self.line + piece).split('\n')
        for ln in lines:
            self._put(ln, '\n')

    def end(self) -> None:
        if self.line:
            self._put(self.line, '')
            self.line = ''

    def _put(self, ln: str, end: str) -> None:
        if ln.lstrip().startswith('```'):
            self.code = not self.code
            return
        if self.code:
            ln = '  ' + ln if ln.strip() and not ln.startswith('  ') else ln
        else:
            ln = re.sub(r'^#+ +', '', ln)
            ln = re.sub(r'\*\*(\S(?:.*?\S)?)\*\*', r'\1', ln)
            ln = re.sub(r'`([^`]+)`', r'\1', ln)
        self.all += ln + end
        self.show.text(ln + end)


def shorten(text: str, most: int = MOST) -> str:
    """The start and the end of a long text: a listing's head, and an error at the bottom."""
    if len(text) <= most:
        return text
    return f'{text[: most * 2 // 3]}\n(... {len(text) - most} characters left out ...)\n{text[-(most // 3) :]}'


def messages(entries: list[Entry]) -> list[dict]:
    """The conversation as Ollama wants it."""
    out: list[dict] = []
    names: dict[str, str] = {}
    for e in entries:
        if isinstance(e, Asked):
            # What was sent along may be long: half the room at most.
            context = shorten(e.context, CONTEXT * PER_TOKEN // 2)
            out.append(
                {'role': 'user', 'content': '\n\n'.join(t for t in (context, e.text) if t.strip())}
            )
        elif isinstance(e, Answers):
            out += [
                {
                    'role': 'tool',
                    'tool_call_id': a.id,
                    'tool_name': names.get(a.id, ''),
                    'content': shorten(a.text),
                }
                for a in e.items
            ]
        else:
            names |= {c.id: c.name for c in e.calls}
            m: dict = {'role': 'assistant', 'content': e.text}
            if e.calls:
                m['tool_calls'] = [
                    {'id': c.id, 'function': {'name': c.name, 'arguments': c.args}} for c in e.calls
                ]
            out.append(m)
    return out


def fitting(entries: list[Entry], room: int) -> list[Entry]:
    """As much of the end of the conversation as fits.  The question being answered always stays."""
    size = [len(json.dumps(messages([e]))) for e in entries]
    asked = [i for i, e in enumerate(entries) if isinstance(e, Asked)]
    # Whole questions with their answers go first, the oldest before the others.
    start = next((i for i in asked if sum(size[i:]) <= room), asked[-1])
    kept = entries[start:]
    # One question that took many goes at the tools: then its older goes.
    pairs = size[start:]
    while sum(pairs) > room and len(kept) > 3:
        del kept[1:3], pairs[1:3]  # a Said and its Answers
    return kept
