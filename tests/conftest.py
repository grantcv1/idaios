import io
import json
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pygame
import pytest
from driver import UCONSOLE, make
from fake_ollama import Ollama
from far import far  # noqa: F401  (a fixture)
from letters import MAIL, put
from records import KEY, record

from idaios.aegis.shell import Shell
from idaios.ask import local
from idaios.dm.main import STOPS
from idaios.mail import post
from idaios.net import connect, info, mount, peers, remote


class Run:
    """Run Aegis text in a fresh shell and collect what it wrote."""

    def __init__(self, cwd, stdin=''):
        self.out = io.StringIO()
        self.err = io.StringIO()
        self.shell = Shell(io.StringIO(stdin), self.out, self.err)
        self.shell.cwd = str(cwd)
        self.shell.nd = str(cwd)

    def __call__(self, text):
        self.out.seek(0)
        self.out.truncate()
        self.err.seek(0)
        self.err.truncate()
        self.status = self.shell.run_toplevel(text)
        return self.out.getvalue()

    @property
    def errors(self):
        return self.err.getvalue()


@pytest.fixture(autouse=True)
def signals_put_back():
    """A test that runs dm's main() would leave its handlers to the tests after it."""
    kept = {sig: signal.getsignal(sig) for sig in (*STOPS, signal.SIGTSTP)}
    yield
    for sig, handler in kept.items():
        signal.signal(sig, handler)


@pytest.fixture(autouse=True)
def not_your_home(tmp_path_factory, monkeypatch):
    """What a test deletes is kept in the home, which is not to be that of whoever runs it."""
    monkeypatch.setenv('HOME', str(tmp_path_factory.mktemp('home')))


@pytest.fixture(autouse=True)
def unpacked_elsewhere(tmp_path_factory, monkeypatch):
    """What is read from zip and tar files is not to stay in /var/tmp."""
    monkeypatch.setenv('IDAIOS_ARCHIVES', str(tmp_path_factory.mktemp('archives')))


@pytest.fixture
def sh(tmp_path, monkeypatch):
    monkeypatch.setenv('IDAIOS_NODE_ID', '7ffa')
    monkeypatch.setenv('IDAIOS_ETC', str(tmp_path / 'etc'))
    monkeypatch.setenv('IDAIOS_SSH', str(tmp_path / '.ssh' / 'idaios'))
    monkeypatch.chdir(tmp_path)
    return Run(tmp_path)


@pytest.fixture
def files(tmp_path):
    def make(**contents):
        for name, text in contents.items():
            p = tmp_path / name.replace('__', '/')
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        return tmp_path

    return make


@pytest.fixture
def net(sh, tmp_path, monkeypatch):
    """This node is 7ffa and knows 9e00, whose files are a local directory."""
    (tmp_path / '.ssh').mkdir()
    mounts = tmp_path / 'net'
    (mounts / 'node-9e00' / 'etc').mkdir(parents=True)
    (mounts / 'node-9e00' / 'etc' / 'motd').write_text('from 9e00\n')
    from idaios.aegis import names, wild

    for mod in (peers, mount, names, wild):
        monkeypatch.setattr(mod, 'NET_MOUNTS', mounts)
    monkeypatch.setattr(mount, 'ensure', lambda nid: str(mounts / f'node-{nid}'))
    host = tmp_path / 'host.pub'
    host.write_text(KEY + ' root@box\n')
    monkeypatch.setattr(peers, 'HOST_KEY', host)
    monkeypatch.setattr(peers, 'USER_ROOT', tmp_path / 'user')
    monkeypatch.setattr(connect, 'alive', lambda nid: True)
    monkeypatch.setattr(connect, 'browse', dict)
    peers.merge([record('9e00')])
    return sh


@pytest.fixture
def answers(net, monkeypatch):
    box = {'id': '5dc4' + '0' * 60, 'name': 'web', 'image': 'nginx'}
    there = {
        'id': '9e00',
        'model': 'Jetson',
        'boot': 0,
        'now': 0,
        'docker': 'ok',
        'containers': [box],
        'users': [{'user': 'grant', 'tty': 'pts/0', 'since': '2026-12-25 09:00'}],
    }
    monkeypatch.setattr(info, 'containers', lambda: ('none', []))
    monkeypatch.setattr(remote, 'ask', lambda nid, argv, timeout=10: there)
    return there


@pytest.fixture
def d(tmp_path, monkeypatch):
    drv = make(tmp_path, monkeypatch)
    yield drv
    drv.dm.end_session()
    pygame.quit()


@pytest.fixture
def uc(tmp_path, monkeypatch):
    drv = make(tmp_path, monkeypatch, **UCONSOLE)
    yield drv
    drv.dm.end_session()
    pygame.quit()


@pytest.fixture
def dm(tmp_path, monkeypatch):
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('IDAIOS_NODE_ID', '4e0')
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager

    screen = pygame.display.set_mode((1280, 1024))
    d = DisplayManager(screen, require_login=False)
    yield d
    if d.session:
        d.session.close()
    pygame.quit()


@pytest.fixture
def me(tmp_path, monkeypatch):
    """The account grant, with its home here."""
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('LOGNAME', 'grant')
    monkeypatch.setenv('IDAIOS_NODE_ID', '7ffa')
    monkeypatch.setenv('IDAIOS_ETC', str(tmp_path / 'etc'))
    monkeypatch.setenv('IDAIOS_SSH', str(tmp_path / '.ssh' / 'idaios'))
    tried = []
    monkeypatch.setattr(post, 'keep_trying', lambda: tried.append(1))
    return tried


@pytest.fixture
def folder(me, tmp_path):
    for n, (subject, body, new) in MAIL.items():
        put(tmp_path / 'user_data/mail', n, subject, body, new, 9000 - n)
    return tmp_path / 'user_data/mail'


@pytest.fixture
def start(me, tmp_path, monkeypatch):
    drivers = []

    def go(**kw):
        drivers.append(make(tmp_path, monkeypatch, **kw))
        assert drivers[-1].prompt()
        return drivers[-1]

    yield go
    for drv in drivers:
        drv.dm.end_session()
    pygame.quit()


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
            return None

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
