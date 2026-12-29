"""ASK with a model on one's own node.  Ollama is played by a small web server."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from idaios import ask as askpkg
from idaios.ask import AskError, chat, local, models
from idaios.ask.models import Answer, Answers, Asked, Call, Said
from idaios.net import connect, peers


def says(text='', calls=(), done='stop', **more):
    """The rows Ollama streams for one answer."""
    rows = [{'message': {'role': 'assistant', 'content': ch}} for ch in text]
    rows += [
        {
            'message': {
                'role': 'assistant',
                'content': '',
                'tool_calls': [{'function': {'name': n, 'arguments': a}}],
            }
        }
        for n, a in calls
    ]
    return rows + [
        {
            'message': {'content': ''},
            'done': True,
            'done_reason': done,
            'prompt_eval_count': 100,
            'eval_count': 20,
            'eval_duration': 2_000_000_000,
        }
        | more
    ]


class Ollama:
    def __init__(self):
        self.models = [
            {'name': 'tiny:latest', 'size': 5e8},
            {'name': 'granite4.1:3b', 'size': 2.1e9},
        ]
        self.can = ['completion', 'tools', 'thinking']
        self.replies, self.asked, self.loaded = [], [], []


@pytest.fixture
def ollama(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    o = Ollama()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send({'models': o.loaded if self.path == '/api/ps' else o.models})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path == '/api/show':
                return self.send({'capabilities': o.can})
            o.asked.append(body)
            self.send(*o.replies.pop(0))

        def send(self, *rows):
            body = ''.join(json.dumps(r) + '\n' for r in rows).encode()
            self.send_response(200)
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(local, 'PORT', server.server_port)
    yield o
    server.shutdown()


def test_it_answers_with_the_pages_that_fit(ollama, sh):
    ollama.replies.append(says('Type this:\n```\nchn {?*}.txt @1.bak\n```\nIt **renames** `them`.'))
    out = sh('ask -model local how do I rename all my .txt files?')
    assert out == 'Type this:\n  chn {?*}.txt @1.bak\nIt renames them.\n'
    assert '20 out at 10.0 a second, no charge)' in sh.errors
    (body,) = ollama.asked
    assert body['model'] == 'granite4.1:3b' and body['think'] is False
    assert body['options']['num_ctx'] == local.CONTEXT
    question = body['messages'][-1]['content']
    assert 'CHN (CHANGE_NAME)' in question and question.endswith(
        'how do I rename all my .txt files?'
    )
    # it is to say how, not to do it
    assert [t['function']['name'] for t in body['tools']] == ['help']


def test_it_says_when_the_model_has_to_be_loaded(ollama):
    for loaded, words in (
        ([], 'is loading the model'),
        ([('granite4.1:3b', 4096)], 'is loading the model'),
        ([('granite4.1:3b', local.CONTEXT)], 'thinking'),
    ):
        ollama.loaded = [{'name': n, 'context_length': c} for n, c in loaded]
        ollama.replies.append(says('Hello.'))
        said = []
        show = chat.Writer(open('/dev/null', 'w'), 70, said.append)
        models.find('local').reply('', [Asked('hello')], [], show)
        assert len(said) == 1 and words in said[0]


def test_it_can_look(ollama, sh, tmp_path):
    (tmp_path / 'notes').write_text('hello\n')
    ollama.replies += [
        says(calls=[('read_pad', {'name': str(tmp_path / 'notes')})]),
        says('It says hello.'),
    ]
    assert sh('ask -model local what is in notes?') == 'It says hello.\n'
    call, answer = ollama.asked[1]['messages'][-2:]
    assert answer['content'] == 'hello' and answer['tool_name'] == 'read_pad'
    assert answer['tool_call_id'] == call['tool_calls'][0]['id']


def test_how_do_i_gets_one_help_page_and_then_an_answer(ollama, sh):
    ollama.replies += [says(calls=[('help', {'topic': 'CHN'})]), says('chn a b')]
    assert sh('ask -model local how do I rename a file?') == 'chn a b\n'
    assert ollama.asked[1]['tools'] == [] and ollama.asked[1]['messages'][-1]['content'].endswith(
        chat.NOW_ANSWER
    )


def test_it_is_told_what_a_directory_holds(ollama, sh, tmp_path):
    (tmp_path / 'parts').mkdir()
    (tmp_path / 'parts' / 'gear').write_text('x')
    (tmp_path / 'log').write_text('x')
    ollama.replies.append(says('gear'))
    sh(f'wd {tmp_path}')
    sh('ask -model local which files are in parts and log?')
    (body,) = ollama.asked
    assert 'parts is a directory that holds gear; log is a file.' in body['messages'][-1]['content']
    assert {t['function']['name'] for t in body['tools']} == set(chat.SMALL_TOOLS)


def test_it_cannot_change_anything_and_nobody_is_asked(ollama, sh, tmp_path):
    (tmp_path / 'a').write_text('x')
    ollama.replies += [
        says(calls=[('run_command', {'command': f'dlf {tmp_path}/a'})]),
        says('Type dlf a.'),
    ]
    assert sh('ask -model local delete a') == 'Type dlf a.\n'
    assert (tmp_path / 'a').exists() and 'not run' in sh.errors and 'Go ahead' not in sh.errors
    assert ollama.asked[1]['tools'] == []  # it has to answer now


def test_it_does_not_go_round_in_circles(ollama, sh):
    ollama.replies += [says(calls=[('list_nodes', {})])] * chat.SMALL_ROUNDS + [
        says("I don't know.")
    ]
    assert sh('ask -model local which nodes are there?') == "I don't know.\n"
    assert ollama.asked[-1]['tools'] == [] and ollama.asked[-2]['tools']


@pytest.mark.parametrize(
    'want, got',
    [
        ('local', 'granite4.1:3b'),
        ('local/tiny', 'tiny:latest'),
        ('LOCAL/granite4.1:3b', 'granite4.1:3b'),
    ],
)
def test_which_model(ollama, want, got):
    m = models.find(want)
    assert m.model == got and m.id.startswith(got + ' on //node_')
    assert m.name == ('Tiny' if 'tiny' in got else 'Granite4.1')


def test_a_model_that_is_not_there(ollama):
    with pytest.raises(AskError, match='It has tiny:latest, granite4.1:3b'):
        models.find('local/other')
    ollama.models = []
    with pytest.raises(AskError, match='no model on'):
        models.find('local')


def test_a_model_without_tools_or_thinking(ollama, sh):
    ollama.can = ['completion']
    ollama.replies.append(says('Hello.'))
    sh('ask -model local hello')
    assert ollama.asked[0]['tools'] == [] and 'think' not in ollama.asked[0]


@pytest.mark.parametrize(
    'rows, words',
    [
        (
            [{'error': 'model requires more system memory (9 GiB) than is available (3 GiB)'}],
            "hasn't enough free memory",
        ),
        ([{'error': 'something else'}], 'says: something else'),
        ([{'message': {'content': 'half an ans'}}], 'broke off'),
    ],
)
def test_what_goes_wrong_is_said_plainly(ollama, sh, rows, words):
    ollama.replies.append(rows)
    sh('ask -model local hello')
    assert words in sh.errors and sh.status == 3


def test_no_ollama_anywhere(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr(local, 'PORT', 9)
    sh('ask -model local hello')
    assert "Ollama isn't running on //node_" in sh.errors and 'knows no others' in sh.errors
    assert 'HELP LOCAL' in sh.errors


@pytest.mark.parametrize(
    'script, there, words',
    [
        ("sys.exit('//node_32d8 does not answer')", True, '//node_32d8 does not answer'),
        ('pass', False, '//node_32d8 does not answer'),
        (
            "sys.exit('grant@node-32d8: Permission denied (publickey).')",
            True,
            "can't log in to //node_32d8: grant@",
        ),
        (
            "sys.exit('channel 0: open failed: connect failed: Connection refused')",
            True,
            "isn't running on //node_32d8",
        ),
        ('import time; time.sleep(9)', True, 'too slow'),
    ],
)
def test_it_says_why_a_node_has_no_answer(sh, tmp_path, monkeypatch, script, there, words):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr(local, 'PORT', 9)
    monkeypatch.setattr(
        local.remote, 'through', lambda *a: [sys.executable, '-c', f'import sys; {script}']
    )
    monkeypatch.setattr(peers, 'load', lambda: {'nodes': {'32d8': {}}, 'gone': {}, 'homes': {}})
    monkeypatch.setattr(connect, 'alive', lambda node: there)
    if 'slow' in words:
        monkeypatch.setattr(local._get, '__defaults__', (None, 0.5))
    sh('ask -model local hello')
    assert words in sh.errors


# ------------------------------------------------------------------ on another node


@pytest.fixture
def jetson(ollama, monkeypatch):
    """Ollama is on 32d8, behind something that passes bytes on as ssh -W does; not here."""
    port = local.PORT
    relay = (
        'import socket,sys,threading\n'
        f"s = socket.create_connection(('127.0.0.1', {port})); me = socket.socket(fileno=0)\n"
        'def go(a, b):\n'
        '    while d := a.recv(65536): b.sendall(d)\n'
        'threading.Thread(target=go, args=(me, s), daemon=True).start(); go(s, me)'
    )
    monkeypatch.setattr(local, 'PORT', 9)
    monkeypatch.setattr(
        local.remote, 'through', lambda node, host, p: [sys.executable, '-c', relay]
    )
    monkeypatch.setattr(peers, 'load', lambda: {'nodes': {'32d8': {}}, 'gone': {}, 'homes': {}})
    monkeypatch.setattr(connect, 'alive', lambda node: True)
    return ollama


def test_it_is_found_on_another_node_and_remembered(jetson, sh):
    jetson.replies.append(says('Hello.'))
    assert sh('ask -model local hello') == 'Hello.\n'
    assert askpkg.load_settings()['local_node'] == '32d8'
    assert models.find('local').where == 'no further than //node_32d8'


def test_ask_local_lists_and_picks(jetson, sh):
    out = sh('ask -local //node_32d8')
    assert (
        '//node_32d8\n' in out and '2.1 GB   LOCAL means this one' in out and 'tiny:latest' in out
    )
    sh('ask -local //node_9e00')
    assert 'not a node this one knows' in sh.errors


def test_the_command_that_reaches_a_node(sh, tmp_path, monkeypatch):
    from idaios.net import remote

    monkeypatch.setattr(peers, 'load', lambda: {'nodes': {'32d8': {}}})
    monkeypatch.setattr(peers, 'config', lambda: 'conf')
    assert remote.through('32d8', '127.0.0.1', 11434)[-3:] == ['-W', '127.0.0.1:11434', 'node-32d8']


# ------------------------------------------------------------------ making it fit


def test_old_questions_go_first(sh):
    old = [Asked('one ' * 500), Said('two', 'm')]
    now = [Asked('three'), Said('', 'm', [Call('c1', 'help', {})]), Answers([Answer('c1', 'page')])]
    assert local.fitting(old + now, 100_000) == old + now
    assert local.fitting(old + now, 1000) == now


def test_one_long_question_loses_its_older_goes(sh):
    entries = [Asked('q')]
    for n in range(4):
        entries += [
            Said('', 'm', [Call(f'c{n}', 'help', {})]),
            Answers([Answer(f'c{n}', 'x' * 3000)]),
        ]
    kept = local.fitting(entries, 7000)
    assert kept[0] is entries[0] and kept[-1] is entries[-1] and len(kept) == 5
    assert local.fitting(entries, 1) == [entries[0], *entries[-2:]]


def test_a_long_text_keeps_its_start_and_its_end():
    text = local.shorten('start' + 'x' * 50_000 + 'end')
    assert (
        text.startswith('start')
        and text.endswith('end')
        and 'left out' in text
        and len(text) < 9000
    )
