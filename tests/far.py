"""A node that answers when a test says so: node 32d8, where the home of whoever runs this is."""

import getpass
import json
import os
import threading
import time

import pytest
from records import record

from idaios.aegis import names
from idaios.net import mount, peers


class Far:
    def __init__(self, root):
        self.path = root / 'net' / 'node-32d8'
        self.home = self.path / 'home' / 'grant'
        self.home.mkdir(parents=True)
        self.answers = threading.Event()
        self.off = False
        self.asked = 0

    def ensure(self, node_id):
        assert node_id == '32d8'
        self.asked += 1
        assert self.answers.wait(10)
        if self.off:
            raise peers.NetError('//node_32d8 does not answer')
        return str(self.path)


@pytest.fixture
def far(tmp_path, monkeypatch):
    f, me = Far(tmp_path), getpass.getuser()
    for name in ('ssh', 'user', 'bin'):
        (tmp_path / name).mkdir()
    # for the shells, which are programs of their own
    monkeypatch.setenv('IDAIOS_SSH', str(tmp_path / 'ssh'))
    monkeypatch.setenv('IDAIOS_NET', str(tmp_path / 'net'))
    monkeypatch.setenv('IDAIOS_USER_ROOT', str(tmp_path / 'user'))
    # nor may they mount anything over the directory that stands for the node, or note
    # that it is off
    sshfs = tmp_path / 'bin' / 'sshfs'
    sshfs.write_text('#!/bin/sh\necho not in a test >&2; exit 1\n')
    sshfs.chmod(0o755)
    monkeypatch.setenv('PATH', f'{sshfs.parent}:{os.environ["PATH"]}')
    homes = {me: {'id': '32d8', 'path': '/home/grant', 'since': 1}}
    data = {'nodes': {'32d8': record('32d8')}, 'gone': {}, 'homes': homes}
    (tmp_path / 'ssh' / 'nodes.json').write_text(json.dumps(data))
    (tmp_path / 'user' / me).symlink_to(f.home)
    for module in (peers, names, mount):
        monkeypatch.setattr(module, 'NET_MOUNTS', tmp_path / 'net')
    for module in (peers, names):
        monkeypatch.setattr(module, 'USER_ROOT', tmp_path / 'user')
    monkeypatch.setattr(mount, 'ensure', f.ensure)
    mount._said.clear()
    yield f
    f.answers.set()
    # Nobody's answer is for the next test, not even that for a command which Ctrl+Q has left
    end = time.monotonic() + 10
    while (mount._waiting or mount._asking) and time.monotonic() < end:
        time.sleep(0.01)
    for t in threading.enumerate():
        if t.name in ('question', 'last write'):
            t.join()
