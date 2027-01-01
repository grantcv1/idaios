"""``aegis``: run the IdaiOS Aegis shell.

    aegis                 interactive shell (also what a DM shell pad runs)
    aegis -c "commands"   run commands and exit
    aegis script [args]   run a script

At start an interactive shell runs ``~/user_data/sh/startup`` if it exists.
The shell that the DM opens at log-in (``--login``) then runs
``~/user_data/sh/login`` too, as in SR10.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ..net import mount, peers
from . import archives, names
from .shell import Shell


def _say_waiting(node: str) -> None:
    stop = 'Ctrl+Q' if 'IDAIOS_DM' in os.environ else 'Ctrl+C'
    sys.stderr.write(f'Waiting for {node} ...  {stop} stops it.\n')
    sys.stderr.flush()


def _say_reading(archive: str) -> None:
    _say_waiting(names.to_aegis(archive))


def _say_what_takes_long() -> None:
    if sys.stderr.isatty():
        mount.telling, archives.telling = _say_waiting, _say_reading


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='aegis', description='IdaiOS Aegis shell')
    ap.add_argument('-c', dest='command', help='run these commands and exit')
    ap.add_argument(
        '-n', '--no-startup', action='store_true', help='skip ~/user_data/sh/startup and login'
    )
    ap.add_argument('--login', action='store_true', help='run ~/user_data/sh/login as well')
    ap.add_argument('--wd', help=argparse.SUPPRESS)  # CP -WD
    for name in ('--crp', '--net-join', '--net-door'):  # what nodes say to each other
        ap.add_argument(name, help=argparse.SUPPRESS)
    for name in (
        '--net-info',
        '--net-leave',
        '--net-doors',
        '--net-mail',
        '--net-print',
        '--net-alarm',
        '--mail-wait',
        '--backup-tick',
        '--quiet',
    ):
        ap.add_argument(name, action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('script', nargs='?')
    ap.add_argument('args', nargs=argparse.REMAINDER)
    ns = ap.parse_args(argv)
    peers.old_home()
    _say_what_takes_long()

    if ns.mail_wait:
        from ..mail import post

        post.wait_and_send()
        return 0
    if ns.net_doors:
        from ..net import doors

        doors.keep_calling()
    if ns.backup_tick:
        from ..bak import nightly

        said = nightly.tick()
        if said:
            print(said)
        return 0
    if ns.net_mail:
        return _mail_arrives()
    if ns.net_print:
        return _print_here()
    if ns.net_alarm:
        return _alarm_arrives()
    if ns.crp or ns.net_join or ns.net_info or ns.net_leave or ns.net_door:
        return _for_another_node(ns)
    if ns.command is not None:
        sh = Shell(params=['sh', *ns.args])
        return sh.run_toplevel(ns.command)
    if ns.script:
        sh = Shell(params=[ns.script, *ns.args])
        path = sh.find_program(ns.script)
        if path is None:
            sys.stderr.write(f'?(sh) "{ns.script}" - name not found\n')
            return 3
        return sh.run_script(path[0], ns.args)

    interactive = sys.stdin.isatty()
    sh = Shell(interactive=interactive)
    if interactive:
        _go_to_start(sh, ns.wd, ns.login)
    sh.use_readline = interactive and not sh.under_dm
    if sh.use_readline:
        try:
            import readline  # noqa: F401  (line editing in a plain terminal)
        except ImportError:
            pass
    if interactive and not ns.no_startup:
        for name in ('startup', 'login') if ns.login else ('startup',):
            path = os.path.expanduser(f'~/user_data/sh/{name}')
            if os.path.isfile(path):
                _source(sh, path)
    return sh.repl()


def _go_to_start(sh: Shell, wd: str | None, login: bool) -> None:
    if wd or sh.cwd == os.path.realpath(sh.nd):
        sh.go_home('sh', first=login)
    if wd:
        sh.start_in(wd)


def _for_another_node(ns) -> int:
    from ..net import doors, info, join
    from ..net.remote import unpack

    if ns.crp:
        from .commands.network import arrive

        return arrive(unpack(ns.crp))
    try:
        if ns.net_leave:
            for nid in list(peers.load()['nodes']):
                mount.unmount(nid)
            peers.leave()
            print('{}')
        elif ns.net_door:
            print(json.dumps(doors.frame(ns.net_door)))
        else:
            print(
                json.dumps(
                    info.this() if ns.net_info else join.joined(unpack(ns.net_join), ns.quiet)
                )
            )
    except peers.NetError as exc:
        sys.stderr.write(f'{exc}\n')
        return 3
    return 0


def _mail_arrives() -> int:
    """Another node brings a message for this one's mailbox, on standard input."""
    from ..mail import MailError, box

    try:
        print(json.dumps({'number': box.arrived(json.loads(sys.stdin.read()))}))
    except (MailError, ValueError, OSError) as exc:
        sys.stderr.write(f'{getattr(exc, "strerror", None) or exc}\n')
        return 3
    return 0


def _print_here() -> int:
    """Another node wants something of the printers this one can see."""
    from ..prt import PrintError, queue

    try:
        print(json.dumps(queue.do(json.loads(sys.stdin.read()))))
    except (PrintError, ValueError, KeyError, TypeError) as exc:
        sys.stderr.write(f'{exc}\n')
        return 3
    return 0


def _alarm_arrives() -> int:
    """Another node has an alarm for whoever is at this one's screen."""
    from .. import alarm

    try:
        print(json.dumps(alarm.arrives(json.loads(sys.stdin.read()))))
    except ValueError as exc:
        sys.stderr.write(f'{exc}\n')
        return 3
    return 0


def _source(sh: Shell, path: str) -> None:
    with open(path, encoding='utf-8', errors='replace') as f:
        sh.run_toplevel(f.read())


if __name__ == '__main__':
    sys.exit(main())
