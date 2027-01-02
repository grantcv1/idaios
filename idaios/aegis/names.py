"""The Aegis name translator.

Turns the pathnames people type in IdaiOS into Linux paths, and back.

``//``             the network root: every node in the catalogue
``//node_7ffa/x``  ``/x`` on node 7ffa.  On this node that is just ``/x``.
                   Other nodes' files are at ``/net/node-<id>``, mounted
                   there the first time they are asked for.
``~`` ``~/x``      the naming directory (ND), normally your home
``~grant``         grant's home directory
``\\`` ``\\x``     the parent of the working directory (each ``\\`` goes up one)
``/local_user/x``  ``/home/x``: the homes on a node, here and on other nodes
``/user/grant``    a link to the node where grant's account lives (see
                   :mod:`..net.peers`), so it is one place from every node.
                   Without a link, the home of that name on the node itself
``/windows/x``      ``/mnt/c/x`` in WSL: a drive of Windows that MTVOL has given
                   a name (see :mod:`..volumes`)
``x/parts.zip/y``  ``y`` in the archive ``parts.zip``, which is like a directory that can
                   only be read (see :mod:`.archives`); also in a tar file
``file:///x``      an address as in a browser, for ``/x``.  ``file://node_7ffa/x`` is
                   ``//node_7ffa/x``
``/SYS/...``       the IdaiOS install folder's ``SYS`` (help pages, DM files)

Everything else is an ordinary Linux path, relative to the working directory.
"""

from __future__ import annotations

import getpass
import os
import pwd
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, unquote

from .. import SYS_DIR, volumes
from ..net import mount, peers
from ..net.peers import HOME_ROOT, NET_MOUNTS, USER_ROOT, NetError, alias
from . import archives, versions
from .node import Node, find_node, local_node

NET_ROOT = '//'
_WEB = re.compile(r'https?://\S+', re.I)
_SITE = re.compile(r'www\.[\w-]+(\.[\w-]+)+(/\S*)?', re.I)  # as people write it
_LIKE_A_SITE = re.compile(r'[\w.-]+\.(com|org|net|edu|gov|io|dev)(/\S*)?', re.I)
_FILE = re.compile(r'file:(?://([^/?#]*))?(/[^?#]*)', re.I)
LOCAL_ROOT = Path(os.environ.get('IDAIOS_LOCAL_ROOT', '/local_user'))


class NameError_(OSError):
    """A name that cannot be translated (unknown node, node not reachable)."""


def _node_at(path: str) -> Node | None:
    """The other node that a path leads to, if it does.  Asks nothing of that node."""
    where = path
    if path.startswith(f'{USER_ROOT}/'):  # /user/grant may be a link to the home node
        link = '/'.join(path.split('/')[: len(USER_ROOT.parts) + 1])
        try:
            where = os.readlink(link)
        except OSError:
            pass  # not a link: the home is on this node
    if where.startswith(f'{NET_MOUNTS}/'):
        node = find_node(where[len(str(NET_MOUNTS)) + 1 :].partition('/')[0])
        if node is not None and node.id != local_node().id:
            return node
    return None


def _reach(path: str, name: str) -> str:
    """If a path leads to another node, make sure that node's files are there."""
    node = _node_at(path)
    if node is not None:
        try:
            mount.reach(node.id)
        except NetError as exc:
            raise NameError_(f'"{name}" - {exc}') from None
    return path


def real(path: str) -> str:
    """``os.path.realpath`` as far as this node goes.  What is behind ``/net/node-9e00``
    stays as it is, since looking there could mean waiting for that node."""
    done, left, links = '/', path.split('/'), 0
    while left:
        part = left.pop(0)
        if part in ('', '.'):
            continue
        if part == '..':
            done = os.path.dirname(done)
            continue
        at = os.path.join(done, part)
        if done == str(NET_MOUNTS):
            return os.path.normpath(os.path.join(at, *left))
        try:
            to = os.readlink(at)
        except OSError:  # not a link
            done = at
            continue
        links += 1
        if links > 40:  # they go in circles
            return path
        if to.startswith('/'):
            done = '/'
        left[:0] = to.split('/')
    return done


def leads_away(path: str) -> bool:
    """Is this Linux path on another node?  That node isn't asked."""
    return _node_at(real(path)) is not None


def reach(path: str) -> str:
    """For a Linux path from before: is the node there still?  Raises NameError_ if not."""
    _reach(real(path), to_aegis(path))
    return path


def node_of(name: str) -> str:
    """The ID of the other node that a name leads to, or '' if its file is on this one.
    That node isn't asked, so this is quick even if it is off."""
    try:
        node = _node_at(_local_user(_translate(name, '/', account_place())))
    except OSError:
        return ''  # using the name says what is wrong with it
    return node.id if node else ''


def unasked(name: str) -> str:
    """The path for a whole name.  If it is on another node, that isn't asked."""
    if node_of(name):
        return _local_user(_translate(name, '/', account_place()))
    return to_linux(name, '/', account_place())


def _in(name: str, root: Path) -> bool:
    return name == str(root) or name.startswith(f'{root}/')


def is_user_name(name: str) -> bool:
    """Is this ``/user`` or ``/local_user``, or something in them?"""
    return _in(name, USER_ROOT) or _in(name, LOCAL_ROOT)


def is_user_root(path: str) -> bool:
    """Is this Linux path ``/user``, here or on another node?"""
    return _split(path)[1] == str(USER_ROOT)


def beside_user_root(path: str) -> str:
    """``/home`` on that node, where what is not in ``/user`` is looked for."""
    return f'{_split(path)[0]}{HOME_ROOT}'


def _split(path: str) -> tuple[str, str]:
    """``/net/node-9e00/etc`` is ``("/net/node-9e00", "/etc")``; a path here is ``("", path)``."""
    if not path.startswith(f'{NET_MOUNTS}/'):
        return '', path
    host, _, tail = path[len(str(NET_MOUNTS)) + 1 :].partition('/')
    return f'{NET_MOUNTS}/{host}', '/' + tail


def _local_user(path: str) -> str:
    """``/local_user`` is Linux's ``/home``, on any node."""
    top, local = _split(path)
    return f'{top}{HOME_ROOT}{local[len(str(LOCAL_ROOT)) :]}' if _in(local, LOCAL_ROOT) else path


def local_name(path: str) -> str:
    """The other way: a path on its own node, with ``/home`` shown as ``/local_user``."""
    return f'{LOCAL_ROOT}{path[len(str(HOME_ROOT)) :]}' if _in(path, HOME_ROOT) else path


def drive_path(path: str) -> str:
    """``/windows/x`` is ``/mnt/c/x``, where WSL has that drive."""
    for entry, target in volumes.links().items():
        if _in(path, entry):
            return target + path[len(entry) :]
    return path


def drives() -> list[str]:
    """The names of drives that are links, such as ``/windows``."""
    return list(volumes.links())


def drive_name(path: str) -> str:
    """The other way: a file on a drive of Windows, by the name MTVOL gave the drive."""
    for entry, target in volumes.links().items():
        if _in(path, target):
            return entry + path[len(target) :]
    return path


def _account(path: str) -> tuple[str, str] | None:
    """``("/user/grant", "/notes")`` for a file in grant's home, on whichever node
    that is: where ``/user/grant`` on this node leads.  None for other places."""
    me = local_node().id
    for user, home in peers.load()['homes'].items():
        target = peers.home_path(home, me)
        if _in(path, Path(target)):
            try:
                if os.readlink(f'{USER_ROOT}/{user}').rstrip('/') == target:
                    return f'{USER_ROOT}/{user}', path[len(target) :]
            except OSError:
                pass
    if _in(path, HOME_ROOT):
        rest = path[len(str(HOME_ROOT)) :]
        first = '/'.join(rest.split('/')[:2])
        # a link the installer made, or no link and so found in /home anyway
        if first and (_links_home(first) or _user(f'{USER_ROOT}{first}') == f'{HOME_ROOT}{first}'):
            return f'{USER_ROOT}{first}', rest[len(first) :]
    return None


def through_user(path: str) -> str | None:
    """The path by way of the link in ``/user``, if it is in a home that has one."""
    account = _account(path)
    return ''.join(account) if account and os.path.islink(account[0]) else None


def is_home(path: str) -> bool:
    """Is this somebody's whole home, or its name in ``/user``?  Not to be deleted."""
    homes, me = peers.load()['homes'], local_node().id
    return path in {
        os.path.expanduser('~'),
        *(f'{USER_ROOT}/{user}' for user in (getpass.getuser(), *homes)),
        *(peers.home_path(home, me) for home in homes.values()),
    }


def account_home() -> str:
    """The home of whoever runs this, wherever their account lives.  Raises
    NameError_ if that node doesn't answer."""
    local = os.path.expanduser('~')
    home = peers.load()['homes'].get(getpass.getuser())
    if home is None or home['id'] == local_node().id:
        return home['path'] if home and os.path.isdir(home['path']) else local
    link = f'{USER_ROOT}/{getpass.getuser()}'
    if not os.path.islink(link):
        return local
    path = follow(_reach(link, link))
    if not os.path.isdir(path):
        raise NameError_(f'"{link}" - name not found')
    return path


def home_to_use() -> tuple[str, str]:
    """Where the account lives; or if that node is off, the home on this one, and why."""
    try:
        return account_home(), ''
    except OSError as exc:
        why = str(exc).rpartition('" - ')[2]
        return os.path.expanduser('~'), why


def account_node() -> str:
    """The ID of the node where the account lives, or '' if it is this one."""
    home = peers.load()['homes'].get(getpass.getuser())
    return home['id'] if home and home['id'] != local_node().id else ''


def account_place() -> str:
    """Where :func:`account_home` is, without a look at whether its node answers."""
    home = peers.load()['homes'].get(getpass.getuser())
    if home and home['id'] != local_node().id:
        if os.path.islink(f'{USER_ROOT}/{getpass.getuser()}'):
            return peers.home_path(home, local_node().id)
        return os.path.expanduser('~')
    return account_home()  # it is on this node


def _links_home(who: str) -> bool:
    """Is /user/grant (``who`` is "/grant") a link to /home/grant on this node,
    as on the node where grant's account lives?"""
    try:
        return os.readlink(f'{USER_ROOT}{who}').rstrip('/') == f'{HOME_ROOT}{who}'
    except OSError:
        return False


def _user(path: str) -> str:
    """What is not in ``/user`` is looked for in ``/home``, here or on another
    node.  What is in ``/user`` comes first, since a link there leads to the
    node where the account lives."""
    top, local = _split(path)
    if not _in(local, USER_ROOT):
        return path
    rest = local[len(str(USER_ROOT)) :]  # "", or "/grant/..."
    first = '/'.join(rest.split('/')[:2])
    if not top and rest != first and _links_home(first):
        return f'{HOME_ROOT}{rest}'  # one path for a file, however it was named
    if os.path.lexists(f'{top}{USER_ROOT}{first}') or not os.path.isdir(f'{top}{HOME_ROOT}{first}'):
        return path
    return f'{top}{HOME_ROOT}{rest}'


def follow(path: str) -> str:
    """``/user/grant``, here or on another node, may be a link to grant's home
    on a third node, or on this one.  That node's files are at a place of their
    own here, and aren't there at all if the node in between hasn't used them.
    Returns where the link leads, or the path as it was."""
    for _ in range(4):  # from node to node, but not in circles
        top, local = _split(path)
        who, _, rest = local[len(str(USER_ROOT)) + 1 :].partition('/')
        if not _in(local, USER_ROOT) or not who:
            break
        link = f'{top}{USER_ROOT}/{who}'
        try:
            target = os.path.normpath(os.path.join(os.path.dirname(link), os.readlink(link)))
        except OSError:
            break
        far = f'{top}{NET_MOUNTS}/'
        if target.startswith(far):  # from there to another node
            host, _, tail = target[len(far) :].partition('/')
            node = find_node(host)
            if node is None:
                break
            path = os.path.join('/', tail, rest).rstrip('/')
            if node.id != local_node().id:
                path = _reach(f'{NET_MOUNTS}/{alias(node.id)}{path}', f'{node.path}{path}')
        elif target.startswith(f'{top}{HOME_ROOT}/'):  # its account lives there
            path = os.path.join(target, rest).rstrip('/')
        else:
            break
        path = _user(path)
    return path


def to_linux(name: str, cwd: str, naming_dir: str, new_link: bool = False) -> str:
    """Translate an Aegis pathname into an absolute Linux path.  ``new_link``:
    the name is for a link about to be made, so /user/grant means just that."""
    if name == '':
        return cwd
    at = archives.outer(cwd)  # so that \\ leads out of an archive
    path = _to_linux(name, at, naming_dir, new_link)
    from_inside = at != cwd and f'{at}/'.startswith(f'{path}/') and name[0] not in '/~'
    if not archives.leads_in(f'{path}/'):
        return path if new_link else _version(path, from_inside or name.endswith('/'))
    with _said_of_archives():
        path = archives.enter(path, into=from_inside or name.endswith('/'))
        archives.fill([path])
    return path


def _version(path: str, all_of_them: bool) -> str:
    """For ``gate.v/-1`` a copy of that version, and for ``gate.v/`` a directory with all."""
    with _said_of_archives():
        if at := versions.leads_in(path):
            return versions.find(*at)
        if all_of_them and os.path.isfile(path) and not archives.holds(path):
            return versions.find(path, '')
    return path


@contextmanager
def _said_of_archives() -> Iterator[None]:
    try:
        yield
    except archives.ArchiveError as exc:
        raise NameError_(f'"{to_aegis(exc.archive)}" - {exc}') from None


def inside(path: str) -> str:
    """For a zip or tar file, the directory with what is in it; any other path as it is."""
    with _said_of_archives():
        return archives.inside(path)


def unpack(paths: list[str], deep: bool = False) -> None:
    """Have the contents there of files in archives; with ``deep``, of whole directories."""
    with _said_of_archives():
        archives.fill(paths, deep)


def writable(path: str, name: str = '') -> str:
    """The path, for a command that is about to change what is there."""
    if archives.is_version(path):
        raise NameError_(
            f'"{name or to_aegis(path)}" - is an older version, which can only be read.  '
            'CPF copies it'
        )
    if archives.holds(path):
        raise NameError_(
            f'"{name or to_aegis(path)}" - is in an archive, which can only be read.  '
            'CPF and CPT copy out of it'
        )
    return path


def _to_linux(name: str, cwd: str, naming_dir: str, new_link: bool) -> str:
    path = drive_path(_reach(_local_user(_translate(name, cwd, naming_dir)), name))
    if new_link:
        return path
    path = _user(path)
    # A name for the link itself stays that: DLT must not go through it.
    return follow(path) if len(Path(_split(path)[1]).parts) > len(USER_ROOT.parts) + 1 else path


def _translate(name: str, cwd: str, naming_dir: str) -> str:
    name = file_name(name) or name
    if name == '':
        return cwd
    if name.startswith('//'):
        rest = name[2:]
        if rest.strip('/') == '':
            return NET_ROOT
        node_name, _, tail = rest.partition('/')
        if node_name.lower().startswith('docker_'):
            raise NameError_(
                f'"{name}" - a container has no pathnames here; CRP //{node_name} opens a shell in it'
            )
        node = find_node(node_name)
        if node is None:
            raise NameError_(f'"{name}" - node not found in the node catalogue')
        if node.id == local_node().id:
            return os.path.normpath('/' + tail)
        # normpath on the tail alone: // names never climb out of their node
        return str(NET_MOUNTS / alias(node.id)) + os.path.normpath('/' + tail).rstrip('/')
    if name.startswith('~'):
        head, _sep, tail = name[1:].partition('/')
        if head == '':
            base = naming_dir
        elif head in peers.load()['homes'] and os.path.islink(f'{USER_ROOT}/{head}'):
            base = f'{USER_ROOT}/{head}'
        else:
            try:
                base = pwd.getpwnam(head).pw_dir
            except KeyError:
                raise NameError_(f'"{name}" - no such user "{head}"') from None
        return os.path.normpath(os.path.join(base, tail)) if tail else base
    if name.startswith('\\'):
        base = cwd
        i = 0
        while i < len(name) and name[i] == '\\':
            account = _account(base)
            if account and not account[1]:  # up from /user/grant is /user
                base = str(USER_ROOT) if USER_ROOT.is_dir() else str(HOME_ROOT)
            elif os.path.dirname(base) != str(NET_MOUNTS):
                base = drive_name(base)
                # the top of another node is as far as it goes
                base = os.path.dirname(base) or '/'
            i += 1
        tail = name[i:].lstrip('/')
        return os.path.normpath(os.path.join(base, tail)) if tail else base
    if name == '/SYS' or name.startswith('/SYS/'):
        return os.path.normpath(str(SYS_DIR) + name[4:])
    return os.path.normpath(os.path.join(cwd, name))


def to_aegis(path: str) -> str:
    """Show a Linux path as a person on this node names it: ``/user/grant/notes``.
    Only a file on another node goes by ``//node_9e00/...``.

    A home is /user/<name>, on whichever node its files are.  A home on this node
    that is not where the account lives is in /local_user.  Paths inside the
    install's SYS folder are /SYS/...
    """
    path = archives.outer(path)
    account = _account(path)
    return ''.join(account) if account else place(path)


def place(path: str) -> str:
    """The same, but a home on another node goes by where its files are: what a
    link in ``/user`` leads to."""
    if path == NET_ROOT:
        return '//'
    path = archives.outer(path)
    sysd = str(SYS_DIR)
    if path == sysd or path.startswith(sysd + '/'):
        return '/SYS' + path[len(sysd) :]
    mounts = str(NET_MOUNTS)
    if path.startswith(mounts + '/'):
        host, _, tail = path[len(mounts) + 1 :].partition('/')
        node = find_node(host)
        if node is not None:
            return (node.path + local_name('/' + tail)).rstrip('/')
    return local_name(drive_name(path))


def leads_to(link: str) -> str:
    """What the link says, as LD -LT shows it."""
    to = os.readlink(link)
    if to.startswith('/'):
        return place(to)
    # On another node's disk, sshfs has made "/user/grant/x" "../../user/grant/x".
    top, there = _split(os.path.normpath(os.path.join(os.path.dirname(link), to)))
    return there if top and _in(there, USER_ROOT) else to


def file_name(address: str) -> str:
    """``//node_7ffa/x`` for ``file://node_7ffa/x``, or '' if this isn't such an address.
    One without a node, ``file:///x``, is for this one, as in any browser."""
    m = _FILE.match(address)
    if not m or not (path := unquote(m[2])).isprintable():
        return ''
    if drive := re.match(r'/([A-Za-z])[:|](?=/|$)', path):  # from Windows
        path = f'/mnt/{drive[1].lower()}{path[drive.end() :]}'
    node = unquote(m[1] or '')
    return path if node.lower() in ('', 'localhost') else f'//{node}{path}'


def file_address(path: str) -> str:
    """The other way, for a Linux path on this node."""
    return 'file://' + quote(path)


def node_name(name: str) -> str:
    """The node that ``//node_7ffa/x`` begins with, if there is one of that name, or ''."""
    first = name[2:].partition('/')[0] if name.startswith('//') else ''
    return first if first and find_node(first) else ''


def web_address(text: str) -> str:
    """The address that this is, with the https:// that people leave out before www, or ''."""
    if _WEB.fullmatch(text):
        return text
    return f'https://{text}' if _SITE.fullmatch(text) else ''


def web_link(path: str) -> str:
    """The web address that a link leads to, by way of others if need be, or ''.  A link
    has only text in it, so CRL can put an address there."""
    for _ in range(40):  # as many as Linux follows
        try:
            to = os.readlink(path)
        except OSError:
            return ''
        path = os.path.join(os.path.dirname(path), to)
        if (address := web_address(to)) and (address == to or not os.path.lexists(path)):
            return address
    return ''


def leads_nowhere(path: str) -> str:
    """What to say of a link to a name that isn't there, or '' if this is none."""
    if not os.path.islink(path) or os.path.exists(path) or web_link(path):
        return ''
    to = os.readlink(path)
    hint = '.  A web address begins with https://' if _LIKE_A_SITE.fullmatch(to) else ''
    return f'leads to "{leads_to(path)}", which is not there{hint}'


def why_not(path: str, said: str) -> str:
    """What to say when a file can't be read: ``said``, or that there is only a link."""
    if web_link(path):
        return 'is a link to a web page.  CV shows it'
    return leads_nowhere(path) or said


def for_other_nodes(path: str) -> str:
    """A name that means the same on every node, ``//node_7ffa/tmp/notes``.  For
    what one node tells another, such as a shell that tells the DM where it is;
    people are shown :func:`to_aegis`."""
    name = to_aegis(path)
    if name.startswith(('//', '/SYS/')) or name == '/SYS':
        return name
    return local_node().path + (name if name != '/' else '')
