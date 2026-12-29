"""A question typed at the $ prompt without ASK in front, and what stays a command."""

import io

import pytest

from idaios import ask as askpkg
from idaios import wsl
from idaios.aegis.question import is_question
from idaios.aegis.shell import Shell
from idaios.ask import local, models
from test_local import jetson, ollama, says  # noqa: F401


@pytest.fixture
def shell(sh, tmp_path):
    """A shell that knows the programs below, and no others."""
    bin_ = tmp_path / 'bin'
    bin_.mkdir()
    for name in ('find', 'date', 'python3', 'ls', 'git'):
        (bin_ / name).write_text('#!/bin/sh\n')
        (bin_ / name).chmod(0o755)
    (tmp_path / 'notes1').write_text('x')
    sh.shell.csr = ['.', str(bin_)]
    real = sh.shell.find_program
    sh.shell.find_program = lambda name: (
        (f'/usr/bin/{name}', False) if name in ('who', 'which') else real(name)
    )
    return sh.shell


@pytest.mark.parametrize(
    'line',
    [
        'how do I rename all my .txt files?',
        'What is a pad?',
        "what's a pad?",
        'what’s a pad?',
        'why?',
        'what does ls -l show?',
        'is 3 > 2?',
        'what does "no match" mean?',
        "who's in bob's house?",
        'what does | do; and & as well?',
        'why (in short) is the sky blue?',
        "isn't it?",
        'what does ^1 mean? ',
        'do I need a key?',
        'Computer, are you there?',
        'explain pads?',
        "tell me what's a pad?",
        '2 plus 2?',
        # words that begin a block
        'if I delete a pad, can I get it back?',
        'for which nodes is backup on?',
        "while I'm away, is anything lost?",
        # programs of the same name
        'who wrote Aegis?',
        'who is logged in?',
        'Who am I?',
        'which node has the printer?',
        'which command deletes a file?',
        'which command lists files?',
        'which printer is on //node_32d8?',
        'which python3 is newer?',
    ],
)
def test_questions(shell, line):
    assert is_question(line, shell)


@pytest.mark.parametrize(
    'line',
    [
        # wildcards, in Aegis commands and programs
        'ld notes?',
        'LD notes?',
        'dlf a?',
        'ld ?',
        'fpat ?* -p what?',
        'args why?',
        'help ?',
        'ls a?',
        'find . -name a?',
        'git add notes?',
        'date of Easter?',
        'find me the big files?',
        'list_directory a?',
        'ld a b; ld notes?',
        'catf notes1 | fpat what?',
        "args 'is it?",
        'ask what is a pad?',
        # the programs WHO and WHICH
        'who',
        'who am i?',
        'who notes?',
        'which python?',
        'which ls python?',
        'which find notes?',
        'which -a python?',
        'which ./a the b?',
        "which 'a' is b?",
        # blocks and variables
        'if eqs a b?',
        'if existf notes?',
        'IF NOT eqs a b?',
        'if ((^x)) = b?',
        'if x a then ld notes?',
        'while existf a?',
        'for i := 1 TO b?',
        'for i:=1 TO b?',
        'for f in a?',
        'how := what?',
        'how:=what?',
        'what; ld notes?',
        # a command typed wrong, or a path
        'ct notes?',
        'gti add -a b?',
        'ctaf a > b?',
        'ctaf x* b?',
        'hlep?',
        './build notes?',
        '~/com/x is it?',
        '/bin/x a b?',
        # no question at all
        '',
        '?',
        '??',
        'what is a pad',
        'what is a pad?!',
        'what is it@?',
        '# what is this?',
        "'what is this?",
        'how? ld',
    ],
)
def test_commands(shell, line):
    assert not is_question(line, shell)


def test_your_own_command_wins(shell, tmp_path):
    for name in ('why', 'who'):
        (tmp_path / name).write_text('args mine')
    shell.find_program = Shell.find_program.__get__(shell)
    assert not is_question('why is the sky blue?', shell) and not is_question(
        'who wrote Aegis?', shell
    )


def test_a_windows_program_wins(shell, monkeypatch):
    shell.under_dm = True
    monkeypatch.setattr(wsl, 'here', lambda: True)
    monkeypatch.setattr(wsl, 'find', lambda name: ('Slack', 'id') if name == 'slack' else None)
    assert not is_question('slack is up?', shell) and is_question('explain pads?', shell)


# ------------------------------------------------------------------ typed at the prompt


def typed(text, cwd, interactive=True):
    """What a shell shows for these lines."""
    out = io.StringIO()
    s = Shell(io.StringIO(text), out, out, interactive=interactive)
    s.cwd = s.nd = str(cwd)
    s.repl()
    return out.getvalue(), s


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)


def test_a_question_goes_to_ask_as_it_was_typed(ollama, no_key, tmp_path):  # noqa: F811
    ollama.replies += [says("A window's text.")]
    out, _ = typed('what\'s a "pad"; is it (like) a <file> | $x ^y @t?\nargs next\n', tmp_path)
    assert ollama.asked[0]['messages'][-1]['content'].endswith(
        'what\'s a "pad"; is it (like) a <file> | $x ^y @t?'
    )
    assert "A window's text.\n" in out and '\n$ next\n' in out and '$_' not in out


def test_wildcards_and_scripts_are_as_they_were(ollama, no_key, tmp_path):  # noqa: F811
    (tmp_path / 'notes1').write_text('x')
    out, _ = typed("ld notes?\nargs 'one\nwhat is this?\n'\n", tmp_path)
    assert 'notes1' in out and 'one\nwhat is this?\n' in out
    out, s = typed('what is this?\n', tmp_path, interactive=False)  # not typed: a file of commands
    assert '"what" - name not found' in out
    (tmp_path / 'script').write_text('what is this?\n')
    assert '"what" - name not found' in typed('script\n', tmp_path)[0]
    assert ollama.asked == []


# ------------------------------------------------------------------ without a key


def test_without_a_key_it_is_your_own_model(jetson, no_key, sh):  # noqa: F811
    jetson.replies += [says('Hello.')]
    assert sh('ask hello') == 'Hello.\n'
    assert '(no API key, so this goes to granite4.1:3b on //node_32d8)' in sh.errors
    assert 'model' not in askpkg.load_settings()  # so a key, once there, is used


def test_what_was_picked_still_wins(ollama, no_key, sh):  # noqa: F811
    pytest.importorskip('anthropic')
    sh('ask -model haiku hello')
    assert 'no API key yet' in sh.errors
    askpkg.save_setting('model', 'claude')
    sh('ask hello')
    assert 'no API key yet' in sh.errors and 'ASK -MODEL local' in sh.errors
    askpkg.save_setting('model', 'local/tiny')
    ollama.replies += [says('Hello.')]
    assert sh('ask hello') == 'Hello.\n' and 'no API key' not in sh.errors


def test_a_key_means_claude(ollama, no_key, sh):  # noqa: F811
    askpkg.private_write(askpkg.key_file(), 'sk-ant-api03-x')
    assert models.usual_model().id == models.MODELS['claude']


def test_neither_a_key_nor_a_model(sh, no_key, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr(local, 'PORT', 9)
    sh('ask hello')
    assert (
        'no API key for Claude, and no model of your own' in sh.errors
        and "Ollama isn't running on" in sh.errors
    )
    assert (
        'ASK -KEY takes a key' in sh.errors
        and sh.errors.count('HELP LOCAL') == 1
        and sh.status == 3
    )
    print(sh.errors)
