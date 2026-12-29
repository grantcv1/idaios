"""The Domain network, without a network: records, ssh's files, finding nodes,
names, and what the commands do with other nodes' answers.  (For the real
thing between simulated nodes, see tests/two_nodes/nodes.sh.)"""

import json
import os
import stat

import pytest

from idaios.net import connect, info, join, mount, peers, remote

KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI' + 'A' * 43
KEY2 = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI' + 'B' * 43


def record(nid, since=100.0, **more):
    return {
        'id': nid,
        'host': f'box-{nid}',
        'model': 'Pi',
        'user': 'grant',
        'hostkey': KEY,
        'userkey': KEY2,
        'since': since,
    } | more


REAL_ENSURE, REAL_ALIVE = mount.ensure, connect.alive  # the fixture replaces them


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
    monkeypatch.setattr(connect, 'browse', lambda: {})
    peers.merge([record('9e00')])
    return sh


# ------------------------------------------------------------------ records
def test_ssh_files(net, tmp_path):
    ssh = tmp_path / '.ssh'
    assert (ssh / 'idaios/known_hosts').read_text() == f'node-9e00 {KEY}\n'
    assert (ssh / 'authorized_keys').read_text() == f'{KEY2} idaios-node_9e00\n'
    assert stat.S_IMODE((ssh / 'authorized_keys').stat().st_mode) == 0o600
    assert 'StrictHostKeyChecking yes' in (ssh / 'idaios/config').read_text()


def test_a_persons_own_ssh_files_are_kept(net, tmp_path):
    ssh = tmp_path / '.ssh'
    (ssh / 'authorized_keys').write_text('ssh-rsa MINE laptop\n')
    (ssh / 'config').write_text('Host work\n    User g\n')
    peers.merge([record('4e0')])
    assert (ssh / 'authorized_keys').read_text().splitlines()[0] == 'ssh-rsa MINE laptop'
    text = (ssh / 'config').read_text()
    assert text.index('Include') < text.index('Host work') and 'User g' in text
    peers.drop('4e0')
    peers.drop('9e00')
    assert (ssh / 'authorized_keys').read_text() == 'ssh-rsa MINE laptop\n'
    assert (ssh / 'config').read_text() == text  # included once, not again


@pytest.mark.parametrize(
    'bad',
    [
        {'user': 'x\n    ProxyCommand evil'},
        {'user': '-oProxyCommand=evil'},
        {'userkey': KEY + '\nssh-rsa EVIL'},
        {'hostkey': 'nonsense'},
        {'id': '../../x'},
        {'since': 'soon'},
    ],
)
def test_a_bad_record_is_not_taken(net, bad):
    assert peers.merge([record('32d8') | bad]) == []
    assert set(peers.load()['nodes']) == {'9e00'}


def test_newer_news_wins(net):
    peers.merge([record('9e00', 50, model='old')])
    assert peers.load()['nodes']['9e00']['model'] == 'Pi'
    peers.merge([record('9e00', 150, model='new')])
    assert peers.load()['nodes']['9e00']['model'] == 'new'


def test_a_removed_node_stays_out_until_it_is_added_again(net):
    peers.drop('9e00')
    assert peers.merge([record('9e00')]) == []  # from a node that was off meanwhile
    assert peers.merge([record('9e00', 1e12)]) == ['9e00']  # CTNODE again


def test_a_removal_is_passed_on(net):
    peers.merge([], {'9e00': 200.0, '7ffa': 1e12}, me='7ffa')
    assert peers.load()['nodes'] == {} and '7ffa' not in peers.load()['gone']


def test_joining_answers_and_links_the_home(net, tmp_path, monkeypatch):
    (tmp_path / 'user').mkdir()
    news = {
        'from': '4e0',
        'nodes': [record('4e0')],
        'gone': {},
        'home': None,
        'homes': {'grant': {'id': '4e0', 'path': '/home/grant', 'since': 0}},
        'places': {'32d8': ['10.0.0.9', 22]},
    }
    monkeypatch.setenv('SSH_CONNECTION', '10.0.0.4 5555 10.0.0.7 22')
    monkeypatch.setattr(join, 'tell', lambda ids: ids)
    reply = join.joined(news, quiet=False)
    assert reply['from'] == '7ffa' and reply['untold'] == ['9e00']
    assert {n['id'] for n in reply['nodes']} == {'7ffa', '9e00', '4e0'}
    assert reply['homes']['grant'] == news['homes']['grant']
    assert connect.addresses() == {'4e0': ['10.0.0.4', 22], '32d8': ['10.0.0.9', 22]}
    assert os.readlink(tmp_path / 'user/grant') == str(tmp_path / 'net/node-4e0/home/grant')


def test_news_without_homes_does_not_move_one_here(net, monkeypatch):
    import getpass

    monkeypatch.setattr(join, 'tell', lambda ids: ids)
    news = {'from': '4e0', 'nodes': [record('4e0', user=getpass.getuser())], 'gone': {}}
    assert join.joined(news, quiet=True)['homes'] == {}
    news['nodes'] = [record('4e0', 200, user='kim')]  # another account: this one lives here
    assert join.joined(news, quiet=True)['homes'][getpass.getuser()]['id'] == '7ffa'


def home(nid, since=0.0, path='/home/grant'):
    return {'id': nid, 'path': path, 'since': since}


def test_every_node_settles_on_the_same_home(net):
    peers.merge([record('4e0')], homes={'grant': home('9e00')})
    peers.merge([], homes={'grant': home('4e0')})
    assert peers.load()['homes']['grant']['id'] == '4e0'
    peers.merge([], homes={'grant': home('9e00')})
    assert peers.load()['homes']['grant']['id'] == '4e0'
    peers.merge([], homes={'grant': home('9e00', 50)})  # CHHDIR
    peers.merge([], homes={'grant': home('4e0', 20)})
    assert peers.load()['homes']['grant']['id'] == '9e00'


@pytest.mark.parametrize(
    'user, bad',
    [
        ('../x', home('9e00')),
        ('..', home('9e00')),
        ('grant', home('../..')),
        ('grant', home('9e00', path='home')),
        ('grant', home('9e00', path='/home/../etc')),
        ('grant', home('9e00', since='soon')),
        ('grant', '9e00'),
        ('grant', home('beef')),  # a node nobody here knows
    ],
)
def test_a_bad_home_is_not_taken(net, user, bad):
    peers.merge([], homes={user: bad})
    assert peers.load()['homes'] == {}


def test_links_in_user(net, tmp_path):
    import getpass

    me, users = getpass.getuser(), tmp_path / 'user'
    users.mkdir()
    (users / me).symlink_to(os.path.expanduser('~'))  # the installer's
    far = str(tmp_path / 'net/node-9e00/home')
    peers.merge(
        [], homes={me: home('9e00', path=f'/home/{me}'), 'kim': home('9e00', path='/home/kim')}
    )
    assert os.readlink(users / me) == f'{far}/{me}' and os.readlink(users / 'kim') == f'{far}/kim'
    peers.set_home('7ffa', me, '/data/me')
    assert os.readlink(users / me) == '/data/me'
    peers.merge([], homes={me: home('9e00', 1e12, f'/home/{me}')})
    peers.drop('9e00')  # its node is taken out
    assert os.readlink(users / me) == os.path.expanduser('~') and os.listdir(users) == [me]


def test_a_persons_own_place_in_user_is_left_alone(net, tmp_path):
    users = tmp_path / 'user'
    (users / 'kim').mkdir(parents=True)
    (users / 'grant').symlink_to('/srv/grant')
    peers.merge([], homes={'grant': home('9e00'), 'kim': home('9e00', path='/home/kim')})
    assert os.readlink(users / 'grant') == '/srv/grant' and (users / 'kim').is_dir()


def test_the_home_of_an_older_version_is_taken_over(net, tmp_path):
    link = tmp_path / 'user/grant'
    link.parent.mkdir()
    link.symlink_to(tmp_path / 'net/node-9e00/user/grant')
    for old, new in (({'id': '9e00', 'user': 'grant'}, {'grant': home('9e00')}), (None, {})):
        with peers.changing() as data:
            data['home'], data['homes'] = old, {}
        peers.old_home()
        assert 'home' not in peers.load() and peers.load()['homes'] == new
        if new:
            assert os.readlink(link) == str(tmp_path / 'net/node-9e00/home/grant')


def test_chhdir(net, tmp_path, monkeypatch):
    import getpass

    told = []
    monkeypatch.setattr(join, 'tell', lambda ids: told.extend(ids) or [])
    (tmp_path / 'user').mkdir()
    out = net('chhdir //node_9e00/etc')
    me = getpass.getuser()
    assert 'is now //node_9e00/etc, from every node' in out and told == ['9e00']
    assert os.readlink(tmp_path / 'user' / me) == str(tmp_path / 'net/node-9e00/etc')
    net(f'chhdir {tmp_path}/user')
    assert peers.load()['homes'][me]['path'] == str(tmp_path / 'user')
    net('chhdir //node_9e00/nothing')
    assert 'not a directory' in net.errors
    net('chhdir //node_9e00')
    assert 'not the whole node' in net.errors


# ------------------------------------------------------------------ finding
BROWSE = r"""+;wlan0;IPv4;node_9e00;_idaios._tcp;local
=;wlan0;IPv6;node_9e00;_idaios._tcp;local;jetson.local;fe80::1;22;"id=9e00"
=;wlan0;IPv6;node_9e00;_idaios._tcp;local;jetson.local;2001:db8::5;22;"id=9e00"
=;wlan0;IPv4;node_9e00;_idaios._tcp;local;jetson.local;192.168.1.50;22;"id=9e00"
=;lo;IPv4;node_7ffa;_idaios._tcp;local;uconsole.local;127.0.0.1;22;"id=7ffa"
=;eth0;IPv4;some\032printer;_idaios._tcp;local;p.local;192.168.1.9;22;"x=1"
"""


def test_browse():
    assert connect.parse_browse(BROWSE) == {
        '9e00': {'host': 'jetson.local', 'addresses': [['192.168.1.50', 22], ['2001:db8::5', 22]]}
    }


def test_where_a_node_is_looked_for(net, monkeypatch):
    monkeypatch.setattr(connect, 'browse', lambda: {'9e00': {'addresses': [['10.0.0.2', 22]]}})
    monkeypatch.setattr(connect, '_look_up', lambda names: [n for n in names if n == 'node-9e00'])
    connect.remember('9e00', '10.0.0.1', 22)
    assert [a for a, _ in connect.candidates('9e00')] == [
        '10.0.0.1',
        '10.0.0.2',
        'node-9e00',
        '10.0.0.1',
    ]
    connect._addresses_file().write_text(json.dumps({'9e00': ['10.0.0.1', 22, 0]}))  # long ago
    assert [a for a, _ in connect.candidates('9e00')] == ['10.0.0.2', 'node-9e00', '10.0.0.1']


# ------------------------------------------------------------------ names
def test_names_on_another_node(net):
    assert net('catf //node_9e00/etc/motd') == 'from 9e00\n'
    assert net('catf //09E00/etc/motd') == 'from 9e00\n'
    assert (
        net('wd //node_9e00/etc; wd; ld -c; wd \\\\\\; wd')
        == '//node_9e00/etc\nmotd\n//node_9e00\n'
    )
    assert '//node_9e00/etc/motd' in net('ld //node_?*/etc/mot?')


def test_a_name_cannot_climb_out_of_its_node(net, tmp_path):
    from idaios.aegis import names

    assert names.to_linux('//node_9e00/../../etc', '/', '/') == str(tmp_path / 'net/node-9e00/etc')


def test_a_whole_node_is_never_deleted(net, tmp_path):
    net('dlt //node_9e00 -nq')
    assert 'refusing' in net.errors and (tmp_path / 'net/node-9e00/etc/motd').exists()


def test_a_node_that_is_off(net, monkeypatch):
    def off(nid):
        raise peers.NetError(f'//node_{nid} does not answer')

    monkeypatch.setattr(mount, 'ensure', off)
    net('catf //node_9e00/etc/motd')
    assert '//node_9e00 does not answer' in net.errors


def test_files_that_do_not_answer_are_not_waited_for(net, monkeypatch, tmp_path):
    """The node answers a ping, but its files don't, and nothing could interrupt
    whoever waits for them."""
    ensure = REAL_ENSURE
    slow = tmp_path / 'stat'
    slow.write_text('#!/bin/sh\nsleep 60\n')
    slow.chmod(0o755)
    monkeypatch.setattr(mount, '_mounted', lambda path: True)
    monkeypatch.setattr(mount, 'alive', lambda nid: True)
    monkeypatch.setattr(mount, 'QUIET', 0.3)
    monkeypatch.setattr(mount, '_failed', {})
    monkeypatch.setattr(mount, '_answered', {})
    assert ensure('9e00') == str(tmp_path / 'net/node-9e00')
    monkeypatch.setattr(mount, '_answered', {})
    monkeypatch.setenv('PATH', f'{tmp_path}:{os.environ["PATH"]}')
    for _ in range(2):  # the second time it doesn't even look
        with pytest.raises(peers.NetError, match='//node_9e00 does not answer'):
            ensure('9e00')


def test_a_node_that_is_off_is_not_looked_for_all_the_time(net, monkeypatch):
    looked = []
    monkeypatch.setattr(connect, '_answered', {})
    monkeypatch.setattr(connect, 'connect', lambda nid: looked.append(nid))
    monkeypatch.setattr(
        connect.subprocess, 'run', lambda *a, **k: connect.subprocess.CompletedProcess(a, 1)
    )
    connect.heard({'9e00': ['192.0.2.7', 22]})
    assert not REAL_ALIVE('9e00') and not REAL_ALIVE('9e00') and looked == ['9e00']
    now = connect.time.time()
    monkeypatch.setattr(connect.time, 'time', lambda: now + connect.SILENT + 1)
    assert not REAL_ALIVE('9e00') and len(looked) == 2


# ------------------------------------------------------------------ commands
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


def test_network_root_lists_containers(net, answers):
    out = net('ld //')
    assert 'node_9e00' in out and 'docker_5dc4  web (nginx)' in out and '3 entries' in out


def test_lcnode_and_lusr(net, answers, monkeypatch):
    monkeypatch.setattr(connect, 'browse', lambda: {'32d8': {}, '9e00': {}})
    out = net('lcnode')
    assert '2 nodes responded' in out and '//docker_5dc4  on //node_9e00' in out
    assert '//node_32d8 is on this network but not in the catalogue' in out
    assert net('lcnode -count') == '2 nodes responded.\n'
    assert '//node_9e00' in net('lusr -n 9e00')


def test_containers_with_like_ids_get_longer_names():
    found = {
        '1': {'containers': [{'id': '5dc4a', 'name': 'a', 'image': ''}]},
        '2': {'containers': [{'id': '5dc4b', 'name': 'b', 'image': ''}]},
    }
    assert [c.name for c in info.containers_in(found)] == ['docker_5dc4a', 'docker_5dc4b']


@pytest.fixture
def spawned(net, monkeypatch):
    from idaios.aegis.commands import network

    calls = []
    monkeypatch.setattr(network, '_spawn', lambda ctx, argv, tty: calls.append(argv) or 0)
    return calls


def sent(argv):
    return remote.unpack(argv[-1].split()[-1])


def test_crp_runs_a_command(net, spawned):
    net('crp "pst -all" -on //node_9e00')
    assert spawned[0][-2] == 'node-9e00' and sent(spawned[0])['command'] == 'pst -all'
    net('pst -all -n 9e00 -long')
    assert sent(spawned[1])['command'] == 'PST -all -long'


def test_crp_me_takes_directories_along(net, spawned, tmp_path):
    net('crp wd //node_9e00 -me')
    assert sent(spawned[0])['wd'] == f'//node_7ffa{tmp_path}'


def test_crp_to_a_container_goes_by_its_node(net, answers, spawned):
    net('crp ls -me //docker_5dc4')
    assert (
        spawned[0][-2] == 'node-9e00'
        and sent(spawned[0])['container']['id'] == answers['containers'][0]['id']
    )
    net('crp ls //docker_web')
    assert sent(spawned[1])['container']['path'] == '//docker_5dc4'


def test_crp_needs_a_known_node(net, spawned):
    net('crp ls -on 4e0')
    assert 'CTNODE node_4e0 adds it' in net.errors and not spawned
    net('crp -on 9e00')
    assert 'needs a pad' in net.errors and not spawned


def test_ctnode_stops_when_the_code_is_wrong(net, monkeypatch):
    monkeypatch.setattr(join, 'find', lambda nid, at: ('10.0.0.2', 22, KEY))
    monkeypatch.setattr(join, 'join', lambda *a: pytest.fail('logged in'))
    monkeypatch.setattr(net.shell, 'query', lambda prompt: 'n')
    out = net('ctnode node_4e0')
    assert peers.code(KEY) in out and 'Not added' in out


# ------------------------------------------------------------------ a pad on another node
def test_a_pad_follows_the_shell_on_another_node():
    pytest.importorskip('pygame')
    from idaios.dm.window import ShellWindow

    class Session:
        where, remote_echo, alive = '', None, True

    w = ShellWindow(1)
    w.session = Session()
    note = '\x1b]idaios;' + w.token + ';{};{}\x07'
    w.node = '//node_9e00'
    w.feed(note.format('where', '//node_9e00/etc') + note.format('echo', 'off'))
    assert w.title() == 'pad0000   //node_9e00   /etc' and w.session.remote_echo is False
    for where, legend in (
        ('//node_9e00', '//node_9e00   /'),
        ('//node_32d8/etc', '//node_9e00   //node_32d8/etc'),
    ):
        w.feed(note.format('where', where))
        assert w.title() == f'pad0000   {legend}'
    w.feed(note.format('help', 'LD;' + 'SEVMUA=='))
    assert w.transcript.dm_commands[0].startswith("help -file '") and w.transcript.dm_commands[
        0
    ].endswith("'LD'")
    os.unlink(w.transcript.dm_commands[0].split("'")[1])
    w.feed(note.format('where', '') + note.format('echo', ''))
    assert w.session.where == '' and w.session.remote_echo is None
    w.session = None


def test_a_crp_window_closes_only_after_it_got_there():
    pytest.importorskip('pygame')
    from idaios.dm.window import ShellWindow

    class Session:
        where, remote_echo, alive = '', None, True

    def window(crp):
        w = ShellWindow(1)
        if crp:
            w.for_command()
        w.session = Session()
        return w, lambda kind, text: w.feed(f'\x1b]idaios;{w.token};{kind};{text}\x07')

    w, note = window(True)
    assert not w.autoclose  # no answer, or a wrong password
    note('where', '//node_9e00/home/grant')
    assert w.autoclose
    w.autoclose = False  # WC -S
    note('where', '//node_9e00/etc')
    assert not w.autoclose
    w, note = window(True)
    note('where', '//node_9e00')
    note('lost', '')
    assert not w.autoclose
    w, note = window(False)  # an ordinary shell that lost a CRP goes on as before
    note('lost', '')
    assert w.autoclose
    w.session = None


def test_a_password_asked_for_on_dev_tty_is_handed_over(tmp_path):
    """ssh reads passwords from /dev/tty, not standard input."""
    import sys
    import time

    from idaios.dm.session import ShellSession

    out = []
    s = ShellSession(
        out.append,
        lambda code: None,
        command=[
            sys.executable,
            '-c',
            "t = open('/dev/tty'); print('ask: ', end='', flush=True); print('got', t.readline())",
        ],
    )
    try:
        end = time.time() + 5
        while 'ask' not in ''.join(out) and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.2)
        assert s.wants_input(True)
    finally:
        s.close()


# ------------------------------------------------------------------ /user as /home
@pytest.fixture
def homes(net, tmp_path, monkeypatch):
    from idaios.aegis import names

    monkeypatch.setattr(names, 'USER_ROOT', tmp_path / 'user')
    monkeypatch.setattr(names, 'HOME_ROOT', tmp_path / 'home')
    (tmp_path / 'home/kim').mkdir(parents=True)
    (tmp_path / 'home/kim/notes').write_text('kim here\n')
    return net


def test_user_is_home(homes, tmp_path):
    u, h = tmp_path / 'user', tmp_path / 'home'
    from idaios.aegis import names

    tr = lambda n: names.to_linux(str(n), '/', '/')
    assert tr(u) == str(h)  # no /user at all
    assert 'kim here' in homes(f'catf {u}/kim/notes')
    u.mkdir()
    assert tr(u) == str(u)
    assert tr(u / 'kim/new') == str(h / 'kim/new')
    assert tr(u / 'nobody') == str(u / 'nobody')
    assert tr(str(u) + 's/kim') == str(u) + 's/kim'
    (u / 'kim').symlink_to(tmp_path)  # what is in /user comes first
    assert tr(u / 'kim/new') == str(u / 'kim/new')


def test_user_is_home_on_another_node(homes, tmp_path, monkeypatch):
    from pathlib import Path
    from idaios.aegis import names

    monkeypatch.setattr(names, 'USER_ROOT', Path('/user'))
    monkeypatch.setattr(names, 'HOME_ROOT', Path('/home'))
    far = tmp_path / 'net/node-9e00'
    (far / 'home/kim').mkdir(parents=True)
    assert names.to_linux('//node_9e00/user/kim/x', '/', '/') == str(far / 'home/kim/x')
    (far / 'user/kim').mkdir(parents=True)
    assert names.to_linux('//node_9e00/user/kim/x', '/', '/') == str(far / 'user/kim/x')


def test_a_home_link_on_another_node_is_followed(homes, tmp_path, monkeypatch):
    """The link on 9e00 leads back here, or to a node 9e00 has not used yet."""
    from pathlib import Path
    from idaios.aegis import names
    from idaios.aegis.node import local_node

    me = local_node().id
    monkeypatch.setattr(names, 'USER_ROOT', Path('/user'))
    mounts = tmp_path / 'net'
    far = mounts / 'node-9e00'
    (far / 'user').mkdir(parents=True)

    def link(node):  # as sshfs shows an absolute link
        (far / 'user/kim').unlink(missing_ok=True)
        (far / 'user/kim').symlink_to(
            os.path.relpath(f'{far}{mounts}/node-{node}/user/kim', far / 'user')
        )

    tr = lambda n: names.to_linux(n, '/', '/')
    link(me)
    assert tr('//node_9e00/user/kim/notes') == str(tmp_path / 'home/kim/notes')
    # the link itself, for DLT and the like
    assert tr('//node_9e00/user/kim') == str(far / 'user/kim')
    assert 'notes' in homes('ld //node_9e00/user/kim')
    homes('wd //node_9e00/user/kim')
    assert homes('catf notes') == 'kim here\n'
    peers.merge([record('4e0')])
    link('4e0')
    (mounts / 'node-4e0/user/kim').mkdir(parents=True)
    assert tr('//node_9e00/user/kim/x') == str(mounts / 'node-4e0/user/kim/x')
    link('beef')  # a node nobody here knows
    assert tr('//node_9e00/user/kim/x') == str(far / 'user/kim/x')


def test_crl_can_still_make_a_link_in_user(homes, tmp_path):
    (tmp_path / 'user').mkdir()
    homes(f'crl -r {tmp_path}/user/kim //node_9e00/user/kim')
    assert os.readlink(tmp_path / 'user/kim') == str(tmp_path / 'net/node-9e00/user/kim')


def test_linux_programs_take_user_names(homes, tmp_path):
    assert homes(f'/bin/echo {tmp_path}/user/kim/ {tmp_path}/user/nobody/').split() == [
        f'{tmp_path}/home/kim/',
        f'{tmp_path}/user/nobody/',
    ]


def test_a_home_directory_is_shown_in_user(homes, tmp_path):
    from idaios.aegis import names

    u, h = tmp_path / 'user', tmp_path / 'home'
    show = lambda p: names.to_aegis(str(p))
    assert show(h / 'kim/notes') == f'{u}/kim/notes'  # no /user
    u.mkdir()
    (u / 'kim').symlink_to(h / 'kim')  # as the installer makes it
    assert show(h / 'kim') == f'{u}/kim'
    assert show(h / 'kim/notes') == f'{u}/kim/notes'
    assert show(h) == '/local_user' and show(str(h) + 'x/kim') == f'{h}x/kim'
    assert names.to_linux(f'{u}/kim/notes', '/', '/') == str(h / 'kim/notes')
    assert names.to_linux(f'{u}/kim', '/', '/') == str(u / 'kim')  # the link itself
    homes(f'wd {h}/kim')
    assert homes('wd; wd \\; wd') == f'{u}/kim\n{u}\n'  # up from there is /user


def test_local_user(homes, tmp_path):
    from idaios.aegis import names

    h = tmp_path / 'home'
    assert names.to_linux('/local_user/kim/notes', '/', '/') == str(h / 'kim/notes')
    assert names.to_linux('local_user/kim', '/', '/') == str(h / 'kim')
    homes(f'wd {h}/kim')
    homes('crl /local_user/kim/again notes')  # a link made there, not one of that name
    assert os.path.islink(h / 'kim/again')
    assert homes('/bin/echo /local_user/kim/ /local_users').split() == [f'{h}/kim/', '/local_users']
    far = tmp_path / f'net/node-9e00{h}/kim'
    far.mkdir(parents=True)
    assert names.to_linux('//node_9e00/local_user/kim', '/', '/') == str(far)
    assert names.to_aegis(str(far)) == '//node_9e00/local_user/kim'


@pytest.fixture
def away(homes, tmp_path, monkeypatch):
    """The account of whoever runs this lives on 9e00; there is a home here too."""
    import getpass

    me = getpass.getuser()
    far = tmp_path / f'net/node-9e00/home/{me}'
    far.mkdir(parents=True)
    (far / 'todo').write_text('on 9e00\n')
    (tmp_path / 'user').mkdir()
    (tmp_path / 'home' / me).mkdir()
    monkeypatch.setenv('HOME', str(tmp_path / 'home' / me))
    monkeypatch.setenv('IDAIOS_SSH', str(tmp_path / '.ssh/idaios'))
    peers.merge([], homes={me: home('9e00', path=f'/home/{me}')})
    homes.me, homes.far = me, far
    return homes


def test_a_home_on_another_node_goes_by_its_name_in_user(away, tmp_path):
    """WD doesn't say on which node the files are; the user needn't know."""
    from idaios.aegis import names

    mine = f'{tmp_path}/user/{away.me}'
    assert away(f'catf {mine}/todo ~{away.me}/todo') == 'on 9e00\n' * 2
    assert away(f'wd {mine}; wd; wd \\; wd') == f'{mine}\n{tmp_path}/user\n'
    assert names.to_aegis(str(away.far / 'todo')) == f'{mine}/todo'
    assert names.to_aegis(f'{tmp_path}/home/{away.me}') == f'/local_user/{away.me}'
    away(f'dlt {mine} //node_9e00/home/{away.me} -nq')
    assert away.errors.count('refusing') == 2 and (away.far / 'todo').exists()


def test_one_node_tells_another_the_full_name(away, tmp_path):
    from idaios.aegis import names

    assert (
        names.for_other_nodes('/etc') == '//node_7ffa/etc'
        and names.for_other_nodes('/') == '//node_7ffa'
    )
    assert (
        names.for_other_nodes(str(away.far / 'todo'))
        == f'//node_7ffa{tmp_path}/user/{away.me}/todo'
    )
    assert (
        names.for_other_nodes(f'{tmp_path}/net/node-9e00/etc')
        == names.to_aegis(f'{tmp_path}/net/node-9e00/etc')
        == '//node_9e00/etc'
    )


def test_a_link_into_a_home_names_no_node(away, tmp_path):
    """So it still leads there after CHHDIR; with a // it stays on that node."""
    from idaios.aegis import names

    mine, links = f'{tmp_path}/user/{away.me}', tmp_path / 'links'
    links.mkdir()
    away(
        f'wd {links}; crl a {mine}/todo; crl b ~{away.me}/todo; crl c //node_9e00/home/{away.me}/todo'
    )
    assert os.readlink(links / 'a') == os.readlink(links / 'b') == f'{mine}/todo'
    assert os.readlink(links / 'c') == str(away.far / 'todo')
    out = away('ld -lt')
    assert f'a -> {mine}/todo\n' in out and f'c -> //node_9e00/home/{away.me}/todo\n' in out
    os.symlink(f'../..{mine}/todo', away.far / 'd')  # /user/... as sshfs shows it
    assert names.leads_to(str(away.far / 'd')) == f'{mine}/todo'
    assert away('catf a b c') == 'on 9e00\n' * 3


def test_a_shell_starts_where_the_account_lives(away, tmp_path, monkeypatch):
    from idaios.aegis import names

    monkeypatch.chdir(tmp_path)
    away.shell.go_home('crp')
    assert os.getcwd() == str(away.far) and away('catf ~/todo') == 'on 9e00\n'
    assert away('nd') == away('wd') == names.to_aegis(str(away.far)) + '\n'


def test_a_shell_starts_here_when_that_node_is_off(away, tmp_path, monkeypatch):
    def off(nid):
        raise peers.NetError(f'//node_{nid} does not answer')

    monkeypatch.setattr(mount, 'ensure', off)
    local = f'{tmp_path}/home/{away.me}'
    monkeypatch.chdir(local)
    away.shell.cwd = away.shell.nd = local
    away.shell.go_home('crp')
    assert away.shell.cwd == away.shell.nd == os.getcwd() == local
    assert away.errors.strip().endswith(
        f'//node_9e00 does not answer.  Starting in /local_user/{away.me}'
    )
