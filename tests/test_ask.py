"""ASK: the gate, the tools, the chat and its pad, Claude's side, and the MCP server.

No test talks to Anthropic: Claude's service is played by a small web server.
"""

import asyncio
import json
import os
import stat
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from idaios import ask as askpkg
from idaios.aegis.commands import help as pages
from idaios.ask import AskError, chat, gate, models
from idaios.ask.models import Asked, Call, Said
from idaios.ask.tools import ToolError, Tools

KEY = 'sk-ant-api03-not-a-real-key'


@pytest.fixture
def home(sh, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    return tmp_path


# ------------------------------------------------------------------ the gate


@pytest.mark.parametrize(
    'line',
    [
        'ld',
        'ld ~ -dtm',
        'list_directory /etc',
        'catf notes',
        'catf notes | fpat -i hello',
        'wd',
        'pst -all; date',
        'fpat ?*.txt -p hello',
        'help chn',
        'help -search rename',
        'catf <<!\nsome text\n!',
    ],
)
def test_commands_that_only_look_run_at_once(home, line):
    (home / 'a.txt').write_text('hello\n')
    assert not gate.check(line, str(home)).ask


@pytest.mark.parametrize(
    'line',
    [
        'dlt scratch',
        'xdmc shut',
        'chpat a b',
        'crd new',
        'catf a > b',
        'catf a >> b',
        'ld >? errs',
        'rm -rf x',
        'ls',
        'wd /etc',
        'ld &',
        'catf ^"ld"',
        'catf ^name',
        'x := 5',
        'if eqs a a then ld endif',
        'for i in a b ld endfor',
        'ld; dlf x',
        'ld | xargs rm',
        'fpat x a -out b',
        'crp ld -on 9e00',
        '^cmd x',
        "catf 'unclosed",
        './ld',
        'catf *names',
        'help --pager=x',
    ],
)
def test_everything_else_asks(home, line):
    assert gate.check(line, str(home)).ask


@pytest.mark.parametrize(
    'line',
    [
        'catf .ssh/id',
        'catf ~/.ssh/id',
        'catf .ssh/?*',
        'fpat .ssh/id -p x',
        'catf < .ssh/id',
        'catf link',
        'catf user_data/ask/key',
        'catf ../{0}/.ssh/id',
        'catf (notes .ssh/id)',
        'catf @.ssh/id',
        "catf '.ssh/id'",
        'catf /proc/self/environ',
        'catf .config/gh/hosts.yml',
        'catf //node_7ffa{1}/.ssh/id',
        'help .ssh/id',
    ],
)
def test_files_with_keys_ask(home, line):
    (home / '.ssh').mkdir()
    (home / '.ssh/id').write_text('secret')
    (home / 'link').symlink_to(home / '.ssh/id')
    v = gate.check(line.format(home.name, home), str(home))
    assert v.ask and not v.may_repeat


def test_on_another_node_wildcards_ask(home):
    assert gate.check('catf ?*', str(home), elsewhere=True).ask
    assert gate.check('catf ~/.ssh/id', str(home), elsewhere=True).ask
    assert not gate.check('catf notes; ld ?*', str(home), elsewhere=True).ask


def test_a_yes_for_all_never_covers_deleting(home):
    assert gate.check('crd x', str(home)).may_repeat
    for line in (
        'dlt x',
        'crd x; dlt y',
        'sudo x',
        'chpat a b',
        'xdmc shut',
        '^cmd x',
        'sigp 12 -s',
        'kill 12',
    ):
        assert not gate.check(line, str(home)).may_repeat


# ------------------------------------------------------------------ the tools


def test_variables_go_in_only_after_eon(home):
    """What the model is told about ^name is what the shell does."""
    t = Tools(str(home))
    assert t.run('run_command', {'command': 'x := 5; args ^x'}) == '^x'
    assert t.run('run_command', {'command': 'eon; x := 5; args ^x'}) == '5'


def test_run_command(home):
    (home / 'notes').write_text('hello\n')
    t = Tools(str(home))
    assert t.run('run_command', {'command': 'catf notes'}) == 'hello'
    assert 'status 3' in t.run('run_command', {'command': 'catf nothere'})
    assert t.question('run_command', {'command': 'date'}) is None
    assert t.question('run_command', {'command': 'date', 'node': '//docker_5dc4'}) is not None


def test_a_command_reaches_a_node_as_it_was_written(home):
    t = Tools(str(home))
    line = "args 'a  b' \"it's\" @; ; args two"
    here = t.run('run_command', {'command': line})
    assert t.run('run_command', {'command': line, 'node': '//node_7ffa'}) == here and "it's" in here


def test_naming_this_node_changes_nothing(home, monkeypatch):
    from idaios.aegis.node import local_node

    (home / 'parts').mkdir()
    (home / 'parts' / 'gear').write_text('x')
    monkeypatch.setenv('HOME', str(home.parent))  # going there by CRP would start at home
    t = Tools(str(home))
    me = {'command': 'ld parts', 'node': local_node().path}
    assert 'gear' in t.run('run_command', me) and t.label('run_command', me) == 'ld parts'


def test_run_stops_what_goes_on_too_long(home):
    from idaios.ask.tools import run

    assert 'stopped: it was still running' in run(['sleep', '30'], str(home), 0.3)
    assert 'too much output' in run(['yes'], str(home))


def test_the_command_does_not_see_the_key_or_the_pad(home, monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', KEY)
    monkeypatch.setenv('IDAIOS_DM', 'token')
    out = Tools(str(home)).run('run_command', {'command': 'env'})
    assert KEY not in out and 'IDAIOS_DM' not in out


def test_the_key_never_reaches_the_model(home):
    askpkg.private_write(askpkg.key_file(), KEY)
    (home / 'copy').write_text(f'x {KEY} y')
    assert Tools(str(home)).run('read_pad', {'name': 'copy'}) == 'x (the API key) y'


def test_read_pad(home):
    t = Tools(str(home))
    (home / 'long').write_text(''.join(f'line {n} {"x" * 90}\n' for n in range(1, 1001)))
    first = t.run('read_pad', {'name': '~/long'})
    assert first.startswith('line 1 ') and 'go on with first_line' in first
    assert t.run('read_pad', {'name': 'long', 'first_line': 1000}).startswith('line 1000 ')
    (home / 'odd').write_bytes(b'a\xff\x1b]0;x\x07b')
    t.run('read_pad', {'name': 'odd'}).encode()  # can be sent
    for bad in ('nothere', '.', '/dev/zero'):
        with pytest.raises(ToolError):
            t.run('read_pad', {'name': bad})
    assert t.question('read_pad', {'name': 'long'}) is None
    assert t.question('read_pad', {'name': '~/.ssh/id'})


def test_write_pad(home):
    t = Tools(str(home))
    q = t.question('write_pad', {'name': 'notes', 'text': 'one\n'})
    assert 'new file' in q.title and '+one' in q.detail and q.covers
    t.run('write_pad', {'name': 'notes', 'text': 'one\n'})
    q = t.question('write_pad', {'name': 'notes', 'text': 'two'})
    assert '-one' in q.detail and '+two' in q.detail
    t.run('write_pad', {'name': 'notes', 'text': 'two'})
    assert (home / 'notes').read_text() == 'two\n' and (home / 'notes.bak').read_text() == 'one\n'
    for name in ('.profile', 'user_data/startup_dm', 'com/tool', '/etc/x'):
        assert not t.question('write_pad', {'name': name, 'text': 'x'}).covers


def test_bad_calls_are_explained(home):
    t = Tools(str(home))
    assert 'no tool' in t.problem('fly', {})
    assert 'missing' in t.problem('read_pad', {})
    assert 'whole number' in t.problem('read_pad', {'name': 'x', 'first_line': '1'})
    assert 'no argument' in t.problem('help', {'topic': 'LD', 'x': 'y'})
    assert t.problem('help', {'topic': 'LD'}) == ''


# ------------------------------------------------------------------ help search


def test_help_search(sh):
    assert pages.search('how do I rename all my files?')[0][0] == 'CHN'
    assert pages.search('delete a directory')[0][0] == 'DLT'
    assert pages.search('change the text size')[0][0] == 'SCALE'
    out = sh('help -search renaming files')
    assert out.lstrip().startswith('CHN') and sh.status == 0
    sh('help -search zzyzx')
    assert sh.status == 1
    sh('help -search')
    assert 'say what to look for' in sh.errors


def test_help_search_finds_your_own_pages(home):
    d = home / 'user_data/help'
    d.mkdir(parents=True)
    (d / 'INVOICE.HLP').write_text('INVOICE\n\nMake the monthly bill for a customer.\n')
    assert pages.search('monthly bill')[0][0] == 'INVOICE'
    assert 'monthly' in Tools(str(home)).run('help', {'topic': 'invoice'})


# ------------------------------------------------------------------ the chat


class Actor(models.Model):
    """A model that says its lines."""

    name, id, where = 'Actor', 'actor-1', 'nowhere'

    def __init__(self, *lines):
        self.lines = list(lines)
        self.saw = []

    def reply(self, system, entries, tools, show):
        self.saw.append([*entries])
        line = self.lines.pop(0)
        if isinstance(line, BaseException):
            raise line
        if isinstance(line, tuple):
            return Said(
                '', self.id, [Call(f'c{i}', n, a) for i, (n, a) in enumerate(line)], 'calls'
            )
        show.text(line)
        return Said(line, self.id)


@pytest.fixture
def talk(home, sh):
    def make(*lines, answers='', pad=None, entries=None, width=0):
        left = list(answers)
        asked = []

        def ask(prompt, letters):
            asked.append(prompt)
            return left.pop(0) if left else 'n'

        c = chat.Chat(Actor(*lines), Tools(str(home)), sh.out, sh.err, ask, width, pad, entries)
        c.asked = asked
        return c

    return make


def test_a_question_that_uses_a_tool(talk, sh, home):
    (home / 'notes').write_text('hello\n')
    c = talk((('read_pad', {'name': 'notes'}),), 'It says hello.')
    assert c.question('what is in notes?')
    assert sh.out.getvalue() == 'It says hello.\n' and '(read notes)' in sh.errors and not c.asked
    assert c.entries[2].items[0].text == 'hello'


def test_no_means_no(talk, home):
    (home / 'scratch').mkdir()
    c = talk((('run_command', {'command': 'dlt scratch'}),), 'All right.', answers='n')
    c.question('delete scratch')
    assert (home / 'scratch').exists() and c.entries[2].items[0].failed and 'g:' not in c.asked[0]


def test_yes_to_all_lasts_for_one_question(talk, home):
    lines = [(('run_command', {'command': f'crd d{n}'}),) for n in (1, 2)]
    c = talk(*lines, 'Done.', (('run_command', {'command': 'crd d3'}),), 'Done.', answers='gn')
    c.question('make two directories')
    assert (home / 'd1').is_dir() and (home / 'd2').is_dir() and len(c.asked) == 1
    c.question('and a third')
    assert len(c.asked) == 2 and not (home / 'd3').exists()


def test_a_chat_goes_on_after_a_break(talk):
    c = talk(AskError('no network'), 'Yes?')
    with pytest.raises(AskError):
        c.question('one')
    assert c.entries == []
    c = talk((('help', {'topic': 'LD'}),), KeyboardInterrupt(), 'Yes?')
    assert not c.question('one')
    assert c.question('two')
    assert [type(e).__name__ for e in c.entries] == ['Asked', 'Said', 'Answers', 'Asked', 'Said']


def test_the_pad_keeps_the_chat_and_takes_it_up_again(talk, home):
    c = talk(
        (('run_command', {'command': 'date'}),),
        'It is late.\n[You] is not a mark here',
        pad=chat.ChatPad.fresh(),
    )
    c.question('what time is it?')
    path = c.pad.path
    text = path.read_text()
    assert (
        '[You]\nwhat time is it?' in text
        and '[Ran] date' in text
        and '[Answered by actor-1]\nIt is late.' in text
    )
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    old = chat.ChatPad.read(path)
    assert [type(e) for e in old] == [Asked, Said] and 'date' in old[0].context
    assert old[1].by == 'actor-1' and 'is not a mark' in old[1].text
    assert chat.find_pad('', str(home)) == path == chat.find_pad(path.stem, str(home))
    c = talk('Later.', pad=chat.ChatPad(path, new=False), entries=old)
    c.question('and now?')
    assert len(c.model.saw[0]) == 3 and path.read_text().endswith('[Answered by actor-1]\nLater.\n')


def test_the_key_is_not_kept_in_the_pad(talk, home):
    askpkg.private_write(askpkg.key_file(), KEY)
    c = talk(f'Your key is {KEY}.', pad=chat.ChatPad.fresh())
    c.question(f'is {KEY} my key?')
    assert KEY not in c.pad.path.read_text() and KEY not in c.entries[0].text


def test_lines_are_broken_to_the_pad_and_commands_are_not(sh):
    w = chat.Writer(sh.out, 20)
    for piece in (
        'some words that are ',
        'longer than the li',
        'ne\n  catf a_long_name another_long_name\n\x1b]x\x07ok',
    ):
        w.text(piece)
    w.end()
    lines = sh.out.getvalue().splitlines()
    assert lines[0] == 'some words that are ' or lines[0] == 'some words that are'
    assert '  catf a_long_name another_long_name' in lines and '\x1b' not in sh.out.getvalue()


# ------------------------------------------------------------------ the command


def test_ask_says_what_is_missing(home, sh, monkeypatch):
    pytest.importorskip('anthropic')
    from idaios.ask import local

    monkeypatch.setattr(local, 'PORT', 9)  # this node may have a model of its own
    sh('ask hello')
    assert 'ASK -KEY' in sh.errors and sh.status == 3
    sh('ask -model local hello')
    assert 'found no model' in sh.errors
    sh('ask -model gpt hello')
    assert 'not a model ASK knows' in sh.errors
    sh(f'ask -key {KEY}')
    assert "don't put the key on the command line" in sh.errors and not askpkg.key_file().exists()


def test_dashes_in_a_question_are_not_options(service, sh):
    service[0].append([*events({'type': 'text', 'text': 'A long list.'})])
    assert sh('ask -model sonnet what does ls -l show?') == 'A long list.\n'
    assert service[1][0][1]['messages'][0]['content'][-1]['text'] == 'what does ls -l show?'


def test_ask_default(home, sh):
    assert 'claude-haiku' in sh('ask -default haiku')
    assert models.usual() == 'haiku'
    sh('ask -default nonsense')
    assert models.usual() == 'haiku'


def test_key_from_a_file(home, sh, monkeypatch):
    pytest.importorskip('anthropic')
    import idaios.ask.claude as claude

    (home / 'k.txt').write_text(KEY + '\n')
    monkeypatch.setattr(sh.shell, 'query', lambda prompt: 'y')
    monkeypatch.setattr(claude, 'test_key', lambda key: False)
    sh('ask -key k.txt')
    assert 'Nothing was kept' in sh.errors and not askpkg.key_file().exists()
    monkeypatch.setattr(claude, 'test_key', lambda key: True)
    out = sh('ask -key k.txt')
    assert KEY not in out and askpkg.api_key() == KEY and not (home / 'k.txt').exists()
    assert stat.S_IMODE(askpkg.key_file().stat().st_mode) == 0o600


# ------------------------------------------------------------------ Claude


def events(*blocks, stop='end_turn'):
    yield (
        'message_start',
        {
            'message': {
                'id': 'msg_1',
                'type': 'message',
                'role': 'assistant',
                'model': 'claude-opus-5-6',
                'content': [],
                'stop_reason': None,
                'stop_sequence': None,
                'usage': {'input_tokens': 10, 'output_tokens': 1},
            }
        },
    )
    for i, b in enumerate(blocks):
        if b['type'] == 'text':
            start, delta = {'type': 'text', 'text': ''}, {'type': 'text_delta', 'text': b['text']}
        elif b['type'] == 'thinking':
            start = {'type': 'thinking', 'thinking': '', 'signature': ''}
            delta = {'type': 'signature_delta', 'signature': b['signature']}
        else:
            start = b | {'input': {}}
            delta = {'type': 'input_json_delta', 'partial_json': json.dumps(b['input'])}
        yield 'content_block_start', {'index': i, 'content_block': start}
        yield 'content_block_delta', {'index': i, 'delta': delta}
        yield 'content_block_stop', {'index': i}
    yield (
        'message_delta',
        {'delta': {'stop_reason': stop, 'stop_sequence': None}, 'usage': {'output_tokens': 7}},
    )
    yield 'message_stop', {}


@pytest.fixture
def service(home, monkeypatch):
    """Anthropic's service, played by us: a list of replies, and the requests that came."""
    pytest.importorskip('anthropic')
    replies, requests = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(
                (
                    dict(self.headers),
                    json.loads(self.rfile.read(int(self.headers['Content-Length']))),
                )
            )
            reply = replies.pop(0)
            if isinstance(reply, tuple):
                body = json.dumps(
                    {'type': 'error', 'error': {'type': 'x', 'message': reply[1]}}
                ).encode()
                self.send_response(reply[0])
                self.send_header('x-should-retry', 'false')
                self.send_header('content-type', 'application/json')
            else:
                body = ''.join(
                    f'event: {n}\ndata: {json.dumps({"type": n, **d})}\n\n' for n, d in reply
                ).encode()
                self.send_response(200)
                self.send_header('content-type', 'text/event-stream')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv('ANTHROPIC_BASE_URL', f'http://127.0.0.1:{server.server_port}')
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')
    askpkg.private_write(askpkg.key_file(), KEY)
    yield replies, requests
    server.shutdown()


def test_claude_answers_with_a_tool(service, sh, home):
    replies, requests = service
    (home / 'notes').write_text('hello\n')
    think = {'type': 'thinking', 'signature': 'sig=='}
    use = {'type': 'tool_use', 'id': 'toolu_1', 'name': 'read_pad', 'input': {'name': 'notes'}}
    replies += [
        [*events(think, use, stop='tool_use')],
        [*events({'type': 'text', 'text': 'It says hello.'})],
    ]
    assert sh('ask what is in notes?') == 'It says hello.\n' and sh.status == 0
    first, second = requests[0][1], requests[1][1]
    assert KEY in str(requests[0][0]) and first['model'] == 'claude-opus-5-6'
    assert {t['name'] for t in first['tools']} == {
        'run_command',
        'read_pad',
        'write_pad',
        'help',
        'search_help',
        'list_nodes',
    }
    assert first['system'] == second['system'] and second['messages'][0] == first['messages'][0]
    back = second['messages'][1]['content']  # what Claude sent goes back as it came
    assert (
        back[0]['type'] == 'thinking'
        and back[0]['signature'] == 'sig=='
        and back[1]['id'] == 'toolu_1'
    )
    assert second['messages'][2]['content'][0]['content'] == 'hello'


def test_each_answer_says_what_it_cost(service, sh, home):
    replies, _ = service
    use = {'type': 'tool_use', 'id': 'toolu_1', 'name': 'read_pad', 'input': {'name': 'notes'}}
    (home / 'notes').write_text('hello\n')
    replies += [[*events(use, stop='tool_use')], [*events({'type': 'text', 'text': 'Hello.'})]]
    assert sh('ask what is in notes?') == 'Hello.\n'  # not among what goes into a pipe
    assert '(20 tokens in, 14 out, about $0.0004)' in sh.errors


def test_prices():
    from idaios.ask import claude

    assert claude.cost('claude-opus-5-6', 1_000_000, 0, 0, 100_000) == pytest.approx(6)
    assert claude.cost('claude-opus-5-6', 0, 100_000, 1_000_000, 0) == pytest.approx(0.7)
    assert claude.cost('claude-haiku-5-5-20260901', 100_000, 0, 0, 0) == pytest.approx(0.01)
    assert claude.cost('claude-haiku-5-5', 100_000, 0, 100_000, 0) == pytest.approx(0.055)
    assert claude.cost('claude-new-9', 1, 1, 1, 1) is None
    assert all(m in claude.PRICES for m in models.MODELS.values())


def test_the_chat_adds_up(talk):
    t = talk('one', 'two')
    t = t[0] if isinstance(t, tuple) else t
    notes = []
    t.note = notes.append
    costs = iter([0.05, 0.25, None])
    t.model.reply = lambda *a: Said('x', 'm', tokens_in=1000, tokens_out=10, cost=next(costs))
    for _ in range(3):
        t.question('q')
    assert notes == [
        '(1,000 tokens in, 10 out, about $0.0500)',
        '(1,000 tokens in, 10 out, about $0.25; this chat so far, about $0.30)',
        '(1,000 tokens in, 10 out, price not known; this chat so far, price not known)',
    ]


def test_text_piped_to_ask_goes_along(service, sh, home):
    replies, requests = service
    (home / 'log').write_text('disk full\n')
    replies.append([*events({'type': 'text', 'text': 'The disk is full.'})])
    sh('catf log | ask -model haiku what went wrong?')
    body = requests[0][1]
    assert 'disk full' in json.dumps(body['messages']) and body['model'] == 'claude-haiku-5-5'
    assert 'fallbacks' not in body


@pytest.mark.parametrize(
    'reply, words',
    [
        ((401, 'invalid x-api-key'), "doesn't accept the API key"),
        ((400, 'Your credit balance is too low'), 'no credit left'),
        ((404, 'model'), 'no model by that name'),
        ((529, 'overloaded'), 'has trouble'),
    ],
)
def test_what_goes_wrong_is_said_plainly(service, sh, reply, words):
    service[0].append(reply)
    sh('ask hello')
    assert words in sh.errors and sh.status == 3


def test_a_refusal(service, sh):
    service[0].append([*events(stop='refusal')])
    sh('ask hello')
    assert 'declined' in sh.errors


# ------------------------------------------------------------------ the MCP server


@pytest.mark.parametrize('mode', ['legacy', 'auto'])
def test_mcp_server(home, mode):
    pytest.importorskip('mcp')
    from mcp import Client
    from mcp_types import ElicitResult

    from idaios.ask.server import server

    (home / 'notes').write_text('hello\n')
    asked = []

    async def yes(ctx, params):
        asked.append(params.message)
        return ElicitResult(action='accept', content={'go_ahead': True})

    async def unticked(ctx, params):
        return ElicitResult(action='accept', content={'go_ahead': False})

    async def no(ctx, params):
        return ElicitResult(action='decline')

    async def go(callback, name, args):
        async with Client(server(Tools(str(home))), mode=mode, elicitation_callback=callback) as c:
            r = await c.call_tool(name, args)
            return r.is_error, r.content[0].text

    def call(callback, tool, **args):
        return asyncio.run(go(callback, tool, args))

    assert call(None, 'read_pad', name='notes') == (False, 'hello')
    assert call(None, 'search_help', words='rename files')[1].lstrip().startswith('CHN')
    assert not asked
    for callback in (None, no, unticked):  # nobody to ask, or a no: nothing happens
        assert call(callback, 'run_command', command='crd made')[0]
        assert call(callback, 'write_pad', name='new', text='x')[0]
    assert not (home / 'made').exists() and not (home / 'new').exists()
    assert not call(yes, 'run_command', command='crd made')[0]
    assert (home / 'made').is_dir() and 'crd made' in asked[0]


def test_mcp_over_its_standard_input(home):
    pytest.importorskip('mcp')
    import sys

    from mcp import Client, StdioServerParameters

    from idaios import DN_HOME

    async def go():
        env = {**os.environ, 'PYTHONPATH': str(DN_HOME)}
        async with Client(
            StdioServerParameters(command=sys.executable, args=['-m', 'idaios.ask.server'], env=env)
        ) as c:
            return (await c.call_tool('run_command', {'command': 'wd'})).content[0].text

    assert str(home) in asyncio.run(go())
