"""The nodes this one trusts.

``~/.ssh/idaios/nodes.json`` is the record.  From it come:

* ``config``       an ssh configuration with a ``Host node-<id>`` for each node,
                   included from ``~/.ssh/config`` so that ssh, scp, rsync and
                   git know the nodes too
* ``known_hosts``  each node's host key under its node name, so a changed
                   address never matters and a stranger is never let in
* lines in ``~/.ssh/authorized_keys`` that let the other nodes' keys in

A record is ``{id, host, model, user, hostkey, userkey, since}``.  ``gone``
remembers when nodes were removed, so that a node that was switched off at the
time cannot bring a removed one back.  ``homes`` says on which node each
account lives, and from it come the links in ``/user``.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from .. import DN_HOME

HOST_KEY = Path(os.environ.get('IDAIOS_HOST_KEY', '/etc/ssh/ssh_host_ed25519_key.pub'))
USER_ROOT = Path(os.environ.get('IDAIOS_USER_ROOT', '/user'))
HOME_ROOT = Path(os.environ.get('IDAIOS_HOME_ROOT', '/home'))
NET_MOUNTS = Path(os.environ.get('IDAIOS_NET', '/net'))

_KEY = re.compile(r'ssh-ed25519 [A-Za-z0-9+/]+={0,2}')
_ID = re.compile(r'[0-9a-f]{1,8}')
_USER = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}')
_MARK = 'idaios-node_'


class NetError(Exception):
    """Something about the network the person should be told."""


def ssh_dir() -> Path:
    if os.environ.get('IDAIOS_SSH'):
        return Path(os.environ['IDAIOS_SSH'])
    return Path(os.path.expanduser('~/.ssh/idaios'))


def alias(node_id: str) -> str:
    """The name ssh and Linux know a node by."""
    return f'node-{node_id}'


# ------------------------------------------------------------------ the record
_cache: tuple[object, dict] | None = None


def load() -> dict:
    """The record: ``{"nodes": {id: record}, "gone": {id: time}, "homes": {user: home}}``.
    A home is ``{id, path, since}``; ``since`` is 0 until somebody uses CHHDIR."""
    global _cache  # noqa: PLW0603
    path = ssh_dir() / 'nodes.json'
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
        if _cache and _cache[0] == key:
            return _cache[1]
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {'nodes': {}, 'gone': {}, 'homes': {}}
    data.setdefault('homes', {})
    _cache = (key, data)
    return data


@contextmanager
def changing():
    """Change the record, then bring the ssh files into line with it."""
    d = ssh_dir()
    _make_dir(d)
    with open(d / 'lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(json.dumps(load()))
        before = json.loads(json.dumps(data['homes']))
        yield data
        me = _me()
        for user, home in list(data['homes'].items()):
            if home['id'] != me and home['id'] not in data['nodes']:
                del data['homes'][user]
        _write(d / 'nodes.json', json.dumps(data, indent=1) + '\n')
        _write_ssh_files(data)
        if data['homes'] != before:
            _link_homes(data['homes'], before, me)


def _make_dir(d: Path) -> None:
    for p in (d.parent, d):  # ~/.ssh as well, on a new machine
        p.mkdir(mode=0o700, exist_ok=True)


def _write(path: Path, text: str, mode: int = 0o600) -> None:
    try:
        if path.read_text() == text:
            return
    except OSError:
        pass
    path = Path(os.path.realpath(path))  # keep a link to a dotfiles folder a link
    tmp = path.with_name(path.name + '.idaios-new')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
    os.replace(tmp, path)


def clean(rec: object) -> dict | None:
    """A record from another node, checked, since it ends up in ssh's files."""
    if not isinstance(rec, dict):
        return None
    out = {k: str(rec.get(k) or '') for k in ('id', 'host', 'model', 'user', 'hostkey', 'userkey')}
    if not (
        _ID.fullmatch(out['id'])
        and _USER.fullmatch(out['user'])
        and _KEY.fullmatch(out['hostkey'])
        and _KEY.fullmatch(out['userkey'])
    ):
        return None
    out['host'] = re.sub(r'[^A-Za-z0-9.-]', '', out['host'])[:64]
    out['model'] = re.sub(r'[^ -~]', '', out['model'])[:60]
    try:
        out['since'] = float(rec.get('since') or 0)
    except (TypeError, ValueError):
        return None
    return out


def merge(records: list, gone: dict | None = None, me: str = '', homes: object = None) -> list[str]:
    """Take in other nodes' records, and where they say accounts live.

    Returns the IDs that are new here."""
    new = []
    with changing() as data:
        for nid, when in (gone or {}).items():
            if _ID.fullmatch(str(nid)) and nid != me and isinstance(when, (int, float)):
                data['gone'][nid] = max(when, data['gone'].get(nid, 0))
                if nid in data['nodes'] and data['nodes'][nid]['since'] <= when:
                    del data['nodes'][nid]
        for raw in records:
            rec = clean(raw)
            if rec is None or rec['id'] == me or rec['since'] <= data['gone'].get(rec['id'], 0):
                continue
            old = data['nodes'].get(rec['id'])
            if old is None or old['since'] < rec['since']:
                if old is None:
                    new.append(rec['id'])
                data['nodes'][rec['id']] = rec
        for user, raw in homes.items() if isinstance(homes, dict) else ():
            home, old = clean_home(user, raw), data['homes'].get(user)
            # The newest CHHDIR wins; without one, every node settles on the same home.
            if home and (old is None or (-home['since'], home['id']) < (-old['since'], old['id'])):
                data['homes'][user] = home
    return new


def drop(node_id: str) -> bool:
    with changing() as data:
        data['gone'][node_id] = time.time()
        return data['nodes'].pop(node_id, None) is not None


def leave() -> None:
    """Forget every node: this one was taken out of the network."""
    with changing() as data:
        data['nodes'], data['gone'], data['homes'] = {}, {}, {}


# ------------------------------------------------------------------ this node
def _key() -> str:
    path = ssh_dir() / 'id_ed25519'
    if not path.exists():
        _make_dir(path.parent)
        try:
            subprocess.run(
                ['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'idaios', '-f', str(path)],
                check=True,
                stdin=subprocess.DEVNULL,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError):
            raise NetError("could not make this node's ssh key") from None
    return ' '.join(path.with_name('id_ed25519.pub').read_text().split()[:2])


def host_key() -> str:
    try:
        return ' '.join(HOST_KEY.read_text().split()[:2])
    except OSError:
        raise NetError('this node has no ssh server yet: run install/install.sh again') from None


def this_node() -> dict:
    import getpass

    from ..aegis.node import local_node

    me = local_node()
    return {
        'id': me.id,
        'host': me.host,
        'model': me.model,
        'user': getpass.getuser(),
        'hostkey': host_key(),
        'userkey': _key(),
        'since': time.time(),
    }


def code(hostkey: str) -> str:
    """A node's network code: the start of its host key's SHA-256, for people to compare."""
    import base64
    import hashlib

    h = hashlib.sha256(base64.b64decode(hostkey.split()[1])).hexdigest()
    return ' '.join(h[i : i + 4] for i in range(0, 20, 4))


# ------------------------------------------------------------------ ssh's files
def config_text(data: dict) -> str:
    d = ssh_dir()
    connect = f'env PYTHONPATH={shlex.quote(str(DN_HOME))} {shlex.quote(sys.executable)} -m idaios.net.connect %n'
    for name in ('IDAIOS_SSH', 'IDAIOS_ETC'):
        if os.environ.get(name):
            connect = connect.replace('env ', f'env {name}={shlex.quote(os.environ[name])} ', 1)
    out = ['# Written by IdaiOS (CTNODE, UCTNODE).  Changes here are overwritten.\n']
    for nid, rec in sorted(data['nodes'].items()):
        out.append(f"""
Host {alias(nid)}
    User {rec['user']}
    HostKeyAlias {alias(nid)}
    HostKeyAlgorithms ssh-ed25519
    UserKnownHostsFile "{d}/known_hosts"
    StrictHostKeyChecking yes
    UpdateHostKeys no
    IdentityFile "{d}/id_ed25519"
    IdentitiesOnly yes
    ProxyCommand {connect}
    ProxyUseFdpass yes
    ConnectTimeout 10
    ServerAliveInterval 5
    ServerAliveCountMax 4
    ControlMaster auto
    ControlPath "{d}/mux-%C"
    ControlPersist 60
    LogLevel ERROR
""")
    return ''.join(out)


def _write_ssh_files(data: dict) -> None:
    d = ssh_dir()
    nodes = sorted(data['nodes'].items())
    _write(d / 'known_hosts', ''.join(f'{alias(nid)} {r["hostkey"]}\n' for nid, r in nodes))
    _write(d / 'config', config_text(data))

    auth = d.parent / 'authorized_keys'
    try:
        text = auth.read_text()
    except OSError:
        text = ''
    keep = [s for s in text.splitlines() if not re.search(rf' {_MARK}[0-9a-f]+$', s)]
    keep += [f'{r["userkey"]} {_MARK}{nid}' for nid, r in nodes]
    if keep or text:
        _write(auth, ''.join(s + '\n' for s in keep))

    # ssh reads the first setting it meets, so the include goes first.
    conf = d.parent / 'config'
    line = f'Include "{d}/config"'
    try:
        text = conf.read_text()
    except OSError:
        text = ''
    if line not in text.splitlines():
        _write(conf, f"# IdaiOS's nodes\n{line}\n\n{text}".rstrip('\n') + '\n')


def config() -> str:
    """The ssh configuration to use, brought up to date (IdaiOS may have moved)."""
    data = load()
    path = ssh_dir() / 'config'
    if data['nodes']:
        _write(path, config_text(data))
    return str(path)


# ------------------------------------------------------------------ /user/<name>
def _me() -> str:
    from ..aegis.node import local_node

    return local_node().id


def clean_home(user: object, home: object) -> dict | None:
    """Where an account lives, from another node, checked: it becomes a link."""
    if not (isinstance(home, dict) and _USER.fullmatch(str(user)) and user not in ('.', '..')):
        return None
    nid, path = str(home.get('id') or ''), str(home.get('path') or '')
    if not (
        _ID.fullmatch(nid)
        and path.startswith('/')
        and path.isprintable()
        and os.path.normpath(path) == path
    ):
        return None
    try:
        return {'id': nid, 'path': path, 'since': float(home.get('since') or 0)}
    except (TypeError, ValueError):
        return None


def first_home(node_id: str, user: str, path: str) -> None:
    """The account lives on this node, unless it is known to live somewhere."""
    if user not in load()['homes']:
        with changing() as data:
            data['homes'].setdefault(user, {'id': node_id, 'path': path, 'since': 0})


def set_home(node_id: str, user: str, path: str) -> None:
    with changing() as data:
        # Later than the one before, also on a node whose clock is slow: the latest wins.
        since = max(time.time(), data['homes'].get(user, {'since': 0})['since'] + 1)
        data['homes'][user] = {'id': node_id, 'path': path, 'since': since}


def home_path(home: dict, me: str) -> str:
    """Where a home's files are, as this node sees them."""
    return home['path'] if home['id'] == me else f'{NET_MOUNTS / alias(home["id"])}{home["path"]}'


def _link_homes(homes: dict, before: dict, me: str) -> None:
    """Make ``/user/<name>`` lead to where each account lives.  A link that
    somebody made to a place of their own is left alone, and so is what is not a
    link.  When an account's node is taken out, its owner here has the home on
    this node again, and other links go."""
    import getpass

    mine = getpass.getuser()
    for user in {*homes, *before}:
        if homes.get(user) == before.get(user):
            continue
        link = USER_ROOT / user
        ours = re.compile(
            rf'({re.escape(str(NET_MOUNTS))}/node-[0-9a-f]+)?'
            rf'({re.escape(str(HOME_ROOT))}|{re.escape(str(USER_ROOT))}|/user)/{re.escape(user)}'
        )
        known = {os.path.expanduser('~')} if user == mine else set()
        if user in before:
            known.add(home_path(before[user], me))
        want = (
            home_path(homes[user], me)
            if user in homes
            else os.path.expanduser('~')
            if user == mine
            else None
        )
        try:
            if os.path.lexists(link):
                now = os.readlink(link).rstrip('/')
                if now not in known and not ours.fullmatch(now):
                    continue
            if want is None:
                link.unlink(missing_ok=True)
                continue
            new = link.with_name(f'.{link.name}.idaios-new')
            new.unlink(missing_ok=True)
            new.symlink_to(want)
            os.replace(new, link)
        except OSError:
            pass  # no /user here (not installed), or not a link: names still work without it


def old_home() -> None:
    """Versions 0.5 to 0.14.2 kept one ``home``, the node where the network
    began.  Take it over, so that /user leads there again without being told."""
    if 'home' not in load():
        return
    with changing() as data:
        home = data.pop('home')
        user = str((home or {}).get('user'))
        where = clean_home(user, {**(home or {}), 'path': f'{HOME_ROOT}/{user}'})
        if where:
            data['homes'].setdefault(user, where)
