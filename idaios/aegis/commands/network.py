"""The Domain network: CRP, LCNODE, BLDT, CTNODE, UCTNODE, CHHDIR, LUSR."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from ... import wsl
from ...net import connect, doors, info, join, peers, remote, wire
from ...net.peers import NetError
from .. import names
from ..node import Node, find_node, local_node, normalise_id
from ..opts import parse
from ..shell import (
    AEGIS,
    ERROR,
    OK,
    WARNING,
    Ctx,
    ShellError,
    _fd_or_pipe,
    command,
    dm_note,
    lend_terminal,
)


def node_named(text: str) -> Node:
    """A node specification: ``//node_7ffa``, ``node_7ffa``, ``7ffa`` or ``07ffa``."""
    node = find_node(text.strip('/'))
    if node is None:
        nid = normalise_id(text.strip('/'))
        hint = f'  CTNODE node_{nid} adds it.' if nid else ''
        raise ShellError(f'"{text}" - node not found in the node catalogue.{hint}')
    return node


def _isatty(f) -> bool:
    try:
        return f.isatty()
    except ValueError:
        return False


def _spawn(ctx: Ctx, argv: list[str], tty: bool) -> int:
    """Run ssh (or docker) in this pad until it ends, passing quits on to it."""
    ctx.stdout.flush()
    out = _fd_or_pipe(ctx.stdout)
    stdin = 0 if tty else subprocess.DEVNULL
    if not tty and ctx.stdin is not ctx.shell.stdin:
        stdin = _fd_or_pipe(ctx.stdin)
        stdin = subprocess.DEVNULL if stdin is None else stdin
    quiet = signal.getsignal(signal.SIGINT)
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except ValueError:
        quiet = None  # in a pipeline's thread
    try:
        p = subprocess.Popen(
            argv,
            stdin=stdin,
            stdout=subprocess.PIPE if out is None else out,
            stderr=None if _fd_or_pipe(ctx.stderr) is not None else subprocess.PIPE,
            text=True,
            errors='replace',
            restore_signals=True,
            # a child must not inherit "ignore Ctrl+Q"
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),  # noqa: PLW1509
        )
        got, err = p.communicate()
        if got:
            ctx.stdout.write(got)
        if err:
            ctx.stderr.write(err)
        return p.returncode
    finally:
        if quiet is not None:
            signal.signal(signal.SIGINT, quiet)


def _there(node: Node) -> None:
    if node.id in peers.load()['nodes'] and not connect.alive(node.id):
        raise NetError(f'{node.path} does not answer')


def run_there(ctx: Ctx, node: Node, line: str, **more) -> int:
    """Run an Aegis command line on another node, its output here.  ``stay``: it is
    ours, such as PST, and has no need of the home directory."""
    more.setdefault('stay', True)
    try:
        _there(node)
        cmd = remote.ssh(
            node.id,
            ['aegis', '--crp', remote.pack({'command': line, **more})],
            '-T',
            '-o',
            'ControlMaster=no',
        )
    except NetError as exc:
        raise ShellError(str(exc)) from None
    return _done(ctx, node, _spawn(ctx, cmd, False))


def _done(ctx: Ctx, node: Node, status: int) -> int:
    if status == 255 or status < 0:
        ctx.err(f'lost touch with {node.path}, or it does not answer')
        return ERROR
    if status == 127:
        ctx.err(f'{node.path} needs IdaiOS 0.5 or later')
        return ERROR
    return status


# --------------------------------------------------------------------------
# CRP

_CRP = 'CRP [command] -ON node [-ME | -LOGIN user] [-CPO | -CPS] [-QUIET]'


@command('CRP', 'CREATE_PROCESS', 'open a shell, or run a command, on another node')
def cmd_crp(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {
            '-ON': 'value',
            '-ME': 'flag',
            '-LOGIN': 'value',
            '-CP': 'flag',
            '-CPO': 'flag',
            '-CPS': 'flag',
            '-N': 'value',
            '-NWP': 'flag',
            '-QUIET': 'flag',
        },
        _CRP,
    )
    words = [str(a) for a in p.rest]
    where = p.get('ON')
    for i in (0, -1):  # crp -me //docker_5dc4: a bare node name needs no -ON
        if where is None and words and re.fullmatch('//[^/]+/?', words[i]):
            where = words.pop(i)
    if where is None:
        raise ShellError(f'needs a node.  Usage: {_CRP}')
    if p.has('ME') and p.has('LOGIN'):
        raise ShellError('use -ME or -LOGIN, not both')
    line = ' '.join(words)
    sh = ctx.shell
    tty = _isatty(ctx.stdin) and _isatty(ctx.stdout)
    if not line and not tty:
        raise ShellError('a shell needs a pad to run in; give CRP a command')

    ask: dict = {'token': sh.dm_token if tty else '', 'command': line}
    try:
        if where.strip('/').lower().startswith('docker_'):
            if p.has('LOGIN', 'CPO', 'CPS'):
                raise ShellError('-LOGIN, -CPO and -CPS are for nodes, not containers')
            box = info.find_container(where)
            node, title = node_named(box.node), box.path
            ask['container'] = {'id': box.id, 'path': box.path}
        else:
            node = node_named(where)
            title = node.path
            if p.has('ME'):
                ask['wd'], ask['nd'] = names.for_other_nodes(sh.cwd), names.for_other_nodes(sh.nd)
        if node.id == local_node().id and not p.has('LOGIN'):
            return _here(ctx, ask, title, tty, p.has('QUIET'), p.has('CPO', 'CPS'))
        if p.has('CPO', 'CPS'):
            if not line:
                raise ShellError('-CPO and -CPS need a command to run')
            return run_there(
                ctx,
                node,
                line,
                detach=True,
                stay=False,
                **{k: ask[k] for k in ('wd', 'nd') if k in ask},
            )
        _there(node)
        options = ['-tt' if tty else '-T', '-o', 'ControlMaster=no']
        cmd = remote.ssh(
            node.id, ['aegis', '--crp', remote.pack(ask)], *options, login=p.get('LOGIN') or ''
        )
    except NetError as exc:
        raise ShellError(str(exc)) from None
    return _visit(ctx, cmd, node, title, tty and not line and not p.has('QUIET'), tty)


def _visit(ctx: Ctx, cmd: list[str], node: Node, title: str, say: bool, tty: bool) -> int:
    sh = ctx.shell
    if say:
        ctx.stdout.write(f'Connected to {title}.\n')
    if sh.remote:
        sh.remote.paused = True
    noted = tty and sh.under_dm
    if noted:
        sh.dm_note('node', title)  # for the window's icon
    try:
        code = _spawn(ctx, cmd, tty)
        if (code == 255 or code < 0) and noted:
            sh.dm_note('lost', '')
        st = _done(ctx, node, code)
    finally:
        if noted:
            sh.dm_note('node', local_node().path if sh.remote else '')
            sh.dm_note('where', '')  # the pad is this shell's again
            sh.dm_note('echo', '')
        if sh.remote:
            sh.remote.paused = False
            sh.remote.tell()
    if say:
        ctx.stdout.write(f'Back on {local_node().path}.\n')
    return st


def _here(ctx: Ctx, ask: dict, title: str, tty: bool, quiet: bool, detach: bool) -> int:
    """CRP to this node itself, or to a container on it."""
    if detach:
        ask['detach'] = True
    cmd = [*AEGIS, '--crp', remote.pack(ask)]
    return _visit(ctx, cmd, local_node(), title, tty and not ask['command'] and not quiet, tty)


def container_command(box: dict, line: str, tty: bool) -> list[str]:
    """docker exec for a shell or one command line in a container.  bash without
    its own line editing, since the pad does that; sh where there is no bash."""
    run = ['docker', 'exec', '-i'] + (['-t', '-e', 'TERM=dumb'] if tty else []) + [box['id']]
    if line:
        return [*run, 'sh', '-c', line]
    return [
        *run,
        'sh',
        '-c',
        'command -v bash >/dev/null 2>&1 && exec bash --noediting -i; exec sh -i',
    ]


def arrive(ask: dict) -> int:
    """``aegis --crp``: the far end of CRP, on the node it goes to."""
    from ..shell import PAD_ENV, RemoteTerminal, Shell

    line, token = ask.get('command') or '', ask.get('token') or ''
    if token:
        os.environ.update(PAD_ENV)
        os.environ['IDAIOS_DM'] = token
    tty = os.isatty(0) and os.isatty(1)
    if ask.get('container'):
        os.environ.pop('IDAIOS_DM', None)  # the container is not told the pad's token
        if token:
            if not line:
                os.write(1, dm_note(token, 'where', ask['container']['path']).encode())
            os.write(1, dm_note(token, 'echo', 'on').encode())
        cmd = container_command(ask['container'], line, tty)
        os.execvp(cmd[0], cmd)
    os.chdir(os.path.expanduser('~'))
    sh = Shell(interactive=not line)
    if ask.get('wd'):
        # -ME brings the caller's directories, which are on the caller's node.
        try:
            wd = names.inside(names.follow(sh_path(sh, ask['wd'])))
            nd = names.inside(names.follow(sh_path(sh, ask['nd'])))
            os.chdir(wd)
            sh.cwd, sh.nd = wd, nd
        except OSError as exc:
            why = (
                str(exc)
                if isinstance(exc, names.NameError_)
                else f'"{ask["wd"]}" - {(exc.strerror or "").lower()}'
            )
            sh.report('crp', f'{why}.  Starting in {names.to_aegis(sh.cwd)}')
    elif not ask.get('stay'):
        sh.go_home('crp')
    if ask.get('detach'):
        proc = subprocess.Popen(
            [*AEGIS, '-c', line],
            cwd=sh.cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        print(f'[{proc.pid}] on {local_node().path}')
        return OK
    if line:
        return sh.run_toplevel(line)
    sh.remote = RemoteTerminal(token)
    sh.use_readline = not sh.under_dm
    if sh.use_readline:
        try:
            import readline  # noqa: F401
        except ImportError:
            pass
    startup = os.path.expanduser('~/user_data/sh/startup')
    if os.path.isfile(startup):
        with open(startup, encoding='utf-8', errors='replace') as f:
            sh.run_toplevel(f.read())
    return sh.repl()


def sh_path(sh, name: str) -> str:
    return names.to_linux(name, sh.cwd, sh.nd)


# --------------------------------------------------------------------------
# LCNODE, BLDT, LUSR


def _clock(t: float) -> str:
    return time.strftime('%Y/%m/%d %H:%M', time.localtime(t))


def _by_cable(ids: list[str]) -> set[str]:
    """Those of these nodes that answer on the cable."""
    cable = wsl.here() or (bool(wire.ports()) and wire.has_address(local_node().id))

    def answers(node_id: str) -> bool:
        # One that called this node has an address of Windows's choosing
        door = doors.is_open(node_id)
        return door == 'wire' if door else cable and wire.ask(node_id) is not None

    with ThreadPoolExecutor(len(ids) or 1) as pool:
        return {n for n, yes in zip(ids, pool.map(answers, ids)) if yes}


@command('LCNODE', 'LIST_CONNECTED_NODES', 'list the nodes that answer on the network')
def cmd_lcnode(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {
            '-ME': 'flag',
            '-M': 'flag',
            '-BRIEF': 'flag',
            '-B': 'flag',
            '-COUNT': 'flag',
            '-C': 'flag',
            '-ID': 'flag',
        },
        'LCNODE [-ME] [-BRIEF [-ID]] [-COUNT]',
    )
    me = local_node()
    out = ctx.stdout.write
    if p.has('ME', 'M'):
        out(f'This node is {me.path}' + (f', {me.model}' if me.model else '') + '.\n')
        try:
            out(f'Its network code is {peers.code(peers.host_key())}.\n')
        except NetError as exc:
            ctx.err(str(exc))
            return ERROR
        address, ports = connect.own_address(), wire.ports()
        cable = ports and wire.has_address(me.id)
        if address or not cable:
            out(f'Its address here is {address}.\n' if address else 'It is not on a network.\n')
        if cable:
            out(f'Its address on the cable is {wire.address(me.id)}.\n')
        elif ports and not wsl.here():
            out('It has a cable in, but no address there.  To set that up, run install.sh again.\n')
        return OK
    seen: dict = {}
    cabled: set[str] = set()
    if not p.has('BRIEF', 'B', 'COUNT', 'C'):
        with ThreadPoolExecutor(2) as pool:  # look for strangers meanwhile
            looking = pool.submit(connect.browse)
            asking = pool.submit(_by_cable, sorted(peers.load()['nodes']))
            found = info.survey()
            seen, cabled = looking.result(), asking.result()
    else:
        found = info.survey()
    up = {nid: i for nid, i in found.items() if isinstance(i, dict)}
    boxes = info.containers_in(up)
    if p.has('COUNT', 'C'):
        out(f'{len(up)} node{"s" if len(up) != 1 else ""} responded.\n')
        return OK
    if p.has('BRIEF', 'B'):
        for nid in up:
            out((f'{nid:>8}  ' if p.has('ID') else '') + f'//node_{nid}\n')
        return OK
    out(
        f'{"Node ID":>8}  {"Started":<16}  {"Time there":<16}  {"Entry directory":<16}  '
        f'{"Reached by":<15}  Machine\n\n'
    )
    for nid, i in up.items():
        way = '' if nid == me.id else 'cable' if nid in cabled else 'Wi-Fi or router'
        out(
            f'{nid.upper():>8}  {_clock(i["boot"]):<16}  {_clock(i["now"]):<16}  {"//node_" + nid:<16}  '
            f'{way:<15}  {i["model"]}{"  (this node)" if nid == me.id else ""}'.rstrip()
            + '\n'
        )
    out(f'\n{len(up)} node{"s" if len(up) != 1 else ""} responded.\n')
    if boxes:
        out('\nContainers:\n\n')
        w = max(len(c.path) for c in boxes)
        for c in boxes:
            out(f'  {c.path:<{w}}  on //node_{c.node}  {c.label} ({c.image})\n')
    for nid, i in found.items():
        if isinstance(i, NetError):
            out(f'\n{i}.\n')
        elif i['docker'] == 'denied':
            out(
                f'\n//node_{nid} runs Docker, but you may not use it there: sudo usermod -aG docker $USER,\n'
                'then restart that node.\n'
            )
    known = {me.id, *peers.load()['nodes']}
    for nid in sorted(set(seen) - known, key=lambda n: int(n, 16)):
        out(
            f'\n//node_{nid} is on this network but not in the catalogue.  CTNODE node_{nid} adds it.\n'
        )
    return OK


@command('BLDT', 'BUILD_TIME', 'show which version of IdaiOS a node has, and when it was made')
def cmd_bldt(ctx: Ctx) -> int:
    usage = 'BLDT [//node] [-N node ...] [-A]'
    # -N takes all the nodes after it, which is the same as leaving it out
    p = parse(ctx, {'-N': 'flag', '-A': 'flag'}, usage)
    if (p.has('N') and not p.rest) or (p.has('A') and p.rest):
        raise ShellError(f'Usage: {usage}')
    me = local_node()
    if p.has('A'):
        found = info.survey()
    else:
        ids = list(dict.fromkeys(node_named(str(a)).id for a in p.rest)) or [me.id]
        others = [n for n in ids if n != me.id]
        answers = remote.ask_all(others, ['--net-info']) if others else {}
        found = {n: info.this() if n == me.id else answers[n] for n in ids}
    st = OK
    for nid, i in found.items():
        if isinstance(i, NetError):
            ctx.err(str(i))
            st = WARNING
            continue
        made = i.get('built')  # not said by a node before 0.102
        when = (
            time.strftime(', built on %A, %Y/%m/%d %H:%M (%Z)', time.localtime(made))
            if made
            else ''
        )
        ctx.stdout.write(
            f'**** Node {nid.upper()} ****  "//node_{nid}"\nIdaiOS, version {i["version"]}{when}\n'
        )
    return st


@command('LUSR', 'LIST_USER', 'list who is logged in on each node')
def cmd_lusr(ctx: Ctx) -> int:
    p = parse(ctx, {'-ME': 'flag', '-N': 'value'}, 'LUSR [-ME | -N node]')
    if p.has('ME'):
        found: dict = {local_node().id: info.this()}
    elif p.get('N'):
        node = node_named(p.get('N'))
        found = (
            {node.id: info.this()}
            if node.id == local_node().id
            else remote.ask_all([node.id], ['--net-info'])
        )
    else:
        found = info.survey()
    st = OK
    ctx.stdout.write(f'{"User":<12}  {"Since":<16}  {"Terminal":<8}  Node\n\n')
    for nid, i in found.items():
        if isinstance(i, NetError):
            ctx.err(str(i))
            st = WARNING
            continue
        for u in i['users']:
            ctx.stdout.write(f'{u["user"]:<12}  {u["since"]:<16}  {u["tty"]:<8}  //node_{nid}\n')
    return st


# --------------------------------------------------------------------------
# CTNODE, UCTNODE


def _untold(ctx: Ctx, ids: list[str]) -> None:
    if ids:
        ctx.stdout.write(
            'Did not answer, so not told yet: '
            + ', '.join(f'//node_{n}' for n in ids)
            + '.\nThe DM tells them when they are back.  CTNODE -UPDATE does it at once.\n'
        )


@command('CTNODE', 'CATALOG_NODE', 'add a node to the network')
def cmd_ctnode(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-AT': 'value', '-LOGIN': 'value', '-UPDATE': 'flag'},
        'CTNODE node [-AT address] [-LOGIN user]   or   CTNODE -UPDATE',
    )
    me = local_node()
    try:
        if p.has('UPDATE'):
            others = list(peers.load()['nodes'])
            missed = join.tell(others)
            now = len(peers.load()['nodes'])
            ctx.stdout.write(f'{now + 1} nodes in the catalogue.\n')
            _untold(ctx, missed)
            return WARNING if missed else OK
        if len(p.rest) != 1:
            raise ShellError(
                'needs one node, such as CTNODE node_9e00.  LCNODE shows new nodes it can see'
            )
        nid = normalise_id(p.rest[0].strip('/'))
        if nid is None:
            raise ShellError(f'"{p.rest[0]}" - a node is named by its hex ID, such as node_9e00')
        if nid == me.id:
            raise ShellError(f'{me.path} is this node')
        user = p.get('LOGIN') or peers.this_node()['user']
        if not peers._USER.fullmatch(user):
            raise ShellError(f'"{user}" - not a user name')
        address, port, key = join.find(nid, p.get('AT'))
        ctx.stdout.write(
            f'Found //node_{nid} at {address}.\n'
            f'Its network code is {peers.code(key)}.\n'
            'The installer showed the code there; LCNODE -ME, typed there, shows it again.\n'
        )
        ctx.stdout.flush()
        if ctx.query('Is it the same? (y/n)') != 'y':
            ctx.stdout.write('Not added.\n')
            return WARNING
        ctx.stdout.write(f'Log in to //node_{nid} once, as {user}.\n')
        ctx.stdout.flush()
        with lend_terminal():  # ssh asks for the password
            _new, missed = join.join(nid, address, port, key, user)
    except NetError as exc:
        raise ShellError(str(exc)) from None
    ctx.stdout.write(f'//node_{nid} is in the catalogue, and the two nodes trust each other.\n')
    _untold(ctx, missed)
    return OK


@command('UCTNODE', 'UNCATALOG_NODE', 'take a node out of the network')
def cmd_uctnode(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'UCTNODE node ...')
    if not p.rest:
        raise ShellError('needs a node, such as UCTNODE node_9e00')
    for a in p.rest:
        nid = normalise_id(a.strip('/'))
        if nid is None or nid not in peers.load()['nodes']:
            listed = nid is not None and find_node(nid) is not None and nid != local_node().id
            raise ShellError(
                f'"{a}" - '
                + (
                    'listed by hand in /etc/idaios/nodes; take it out there'
                    if listed
                    else 'not a node CTNODE added'
                )
            )
        cwd = ctx.shell.cwd
        if cwd.startswith(f'{names.NET_MOUNTS}/{peers.alias(nid)}'):
            raise ShellError(f"this shell's working directory is on //node_{nid}; WD ~ first")
        try:
            missed = join.part(nid)
        except NetError as exc:
            raise ShellError(str(exc)) from None
        ctx.stdout.write(f'//node_{nid} is out of the catalogue, and can no longer log in here.\n')
        _untold(ctx, missed)
    return OK


@command('CHHDIR', 'CHANGE_HOME_DIRECTORY', 'change where your home is, for every node')
def cmd_chhdir(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'CHHDIR pathname')
    if len(p.rest) != 1:
        raise ShellError(
            'needs the name of your new home directory, such as //node_9e00/local_user/grant'
        )
    path = names.follow(ctx.path(p.rest[0]))
    if path == names.NET_ROOT or not os.path.isdir(path):
        raise ShellError(f'"{p.rest[0]}" - not a directory')
    nid = local_node().id
    if path.startswith(f'{names.NET_MOUNTS}/'):
        host, _, tail = path[len(str(names.NET_MOUNTS)) + 1 :].partition('/')
        node = find_node(host)
        if node is None or node.id not in peers.load()['nodes']:
            raise ShellError(f'"{p.rest[0]}" - not on a node CTNODE added')
        nid, path = node.id, '/' + tail
    if path == '/':
        raise ShellError('a home is a directory on a node, not the whole node')
    user = peers.this_node()['user']
    try:
        peers.set_home(nid, user, path)
        missed = join.pass_on()
    except NetError as exc:
        raise ShellError(str(exc)) from None
    ctx.stdout.write(
        f'{names.USER_ROOT}/{user} is now //node_{nid}{names.local_name(path)}, from every node.\n'
    )
    _untold(ctx, missed)
    return OK
