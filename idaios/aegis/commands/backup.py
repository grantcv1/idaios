"""WBAK and RBAK, and BACKUP for the nightly backup."""

from __future__ import annotations

import os
import re
import secrets
import shutil
import time

from ...bak import BackupError, archive, nightly
from ...bak.restore import Restorer, from_tape, part_of, swap
from ...bak.tape import Tape, is_tape
from ...net import peers
from .. import names
from ..node import find_node, local_node
from ..opts import parse
from ..shell import ERROR, OK, WARNING, Arg, Ctx, ShellError, command
from .files import expand_all

_WBAK = (
    'WBAK pathname ... [-DEV folder | -TO file [-R] | -STDOUT] [-F number|END] [-FID id] '
    '[-FULL | -INCR | -AF date | -BEF date] [-NHI] [-NSLA] [-L | -LD | -LF | -LL]'
)
_RBAK = (
    'RBAK pathname [-AS pathname] ... | -ALL  [-DEV folder | -FROM file | -STDIN] [-F number] [-FID id] [-BEF date] '
    '[-INDEX] [-CR | -R | -MS | -MD] [-DACL] [-PDT] [-NSLA] [-L | -LD | -LF | -LL]'
)
_BACKUP = (
    'BACKUP  or  BACKUP -ON [directory ...] [-TO node|folder] [-AT hh:mm] [-DAY weekday] [-KEEP n]  or  '
    'BACKUP -NOW [-FULL]  or  BACKUP -OFF  or  BACKUP -SKIP|-NSKIP directory ...'
)
_LIST = {'-L': 'flag', '-LD': 'flag', '-LF': 'flag', '-LL': 'flag'}
_KINDS = {'f': 'file', 'd': 'dir', 'l': 'link'}
HISTORY = 'backup_history'


# ------------------------------------------------------------------ small things
def _one_of(p, usage: str, *names_: str) -> str:
    """Which of these options was given, if any.  They don't go together."""
    given = [n for n in names_ if p.has(n)]
    if len(given) > 1:
        raise ShellError(f"-{given[0]} and -{given[1]} don't go together.  Usage: {usage}")
    return given[0] if given else ''


def _date(text: str) -> float:
    """``yy/mm/dd.hh:mm``, or either half of it: midnight, or today."""
    m = re.fullmatch(
        r'(?:(\d\d|\d{4})/(\d\d?)/(\d\d?))?(?:(?:^|(?<=\d)[.])(\d\d?)[:.](\d\d)(?:[:.](\d\d))?)?',
        text,
    )
    try:
        if not m or not text:
            raise ValueError
        year, month, day = (int(m[i]) for i in (1, 2, 3)) if m[1] else time.localtime()[:3]
        if year < 100:
            year += 1900 if year >= 80 else 2000
        clock = f'{m[4] or 0}:{m[5] or 0}:{m[6] or 0}'
        return time.mktime(time.strptime(f'{year}/{month}/{day} {clock}', '%Y/%m/%d %H:%M:%S'))
    except (ValueError, OverflowError):
        raise ShellError(
            f'"{text}" is not a date: write yy/mm/dd.hh:mm, yy/mm/dd or hh:mm'
        ) from None


def _when(t: float) -> str:
    return time.strftime('%Y/%m/%d %H:%M', time.localtime(t))


def _size(n: float) -> str:
    for unit in ('bytes', 'KB', 'MB', 'GB'):
        if n < 1000 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit == 'bytes' or n >= 10 else f'{n:.1f} {unit}'
        n /= 1000
    raise AssertionError


def _count(n: int, what: str) -> str:
    return f'{n} {what}{"" if n == 1 else "s"}'


def _kind(label: dict) -> str:
    return {'full': 'full', 'incr': 'incremental', 'part': 'some files'}[label['kind']]


def _listed(p) -> str:
    """The kinds of object that -L, -LF, -LD and -LL ask to see."""
    return 'fdl' if p.has('L') else ''.join(k for k in 'fdl' if p.has(f'L{k}'))


def _show_label(ctx: Ctx, label: dict) -> None:
    out = ctx.stdout.write
    out('Label:\n')
    if label['no']:
        out(f'   Number:   {label["no"]}\n')
    out(
        f'   File ID:  {label["id"] or "(none)"}\n   Written:  {_when(label["date"])} on //node_{label["node"]}\n'
        f'   Kind:     {_kind(label)}'
        + (f', after number {label["base"]}' if label.get('base') else '')
        + '\n\n'
    )


def _name(ctx: Ctx, typed: str) -> str:
    """The name under which something is saved: as it was typed if that is
    relative, and otherwise in full."""
    if not typed.startswith(('/', '~', '\\')):
        name = os.path.normpath(typed)
        if name != '.' and not name.startswith('..'):
            return name
    return names.to_aegis(ctx.path(typed))


def _tape(ctx: Ctx, p) -> Tape:
    dev = p.get('DEV')
    if dev is None:
        return nightly.tape()
    return Tape(ctx.path(dev), dev)


# ------------------------------------------------------------------ WBAK
@command('WBAK', 'WRITE_BACKUP', 'back up files and directories')
def cmd_wbak(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {
            '-DEV': 'value',
            '-TO': 'value',
            '-STDOUT': 'flag',
            '-R': 'flag',
            '-F': 'value',
            '-FID': 'value',
            '-TID': 'value',
            '-FULL': 'flag',
            '-INCR': 'flag',
            '-AF': 'value',
            '-BEF': 'value',
            '-NHI': 'flag',
            '-SLA': 'flag',
            '-NSLA': 'flag',
        }
        | _LIST,
        _WBAK,
    )
    where = _one_of(p, _WBAK, 'TO', 'STDOUT', 'DEV')
    _one_of(p, _WBAK, 'FULL', 'INCR', 'AF')
    _one_of(p, _WBAK, 'FULL', 'INCR', 'BEF')
    file_id = p.get('FID') or p.get('TID') or ''
    if len(file_id) > 17:
        raise ShellError('a file ID has 17 characters at most')
    if not p.rest:
        raise ShellError(f'say what to back up.  Usage: {_WBAK}')
    roots = []
    for m, _ in expand_all(ctx, p.rest):
        if not os.path.lexists(m.path):
            raise ShellError(f'"{m.shown}" - name not found')
        # what a link leads to is saved
        roots.append((_name(ctx, m.shown), os.path.realpath(m.path)))
    if not roots:
        return ERROR
    after, before = p.get('AF'), p.get('BEF')
    after, before = _date(after) if after else None, _date(before) if before else None
    kind = (
        'part' if after is not None or before is not None else 'incr' if p.has('INCR') else 'full'
    )

    def wanted(entry: dict) -> bool:
        return (after is None or entry['m'] >= after * 1e9) and (
            before is None or entry['m'] < before * 1e9
        )

    show, kinds, notes = where != 'STDOUT' and not p.has('NSLA'), _listed(p), where != 'STDOUT'

    def start(label: dict) -> None:
        if show:
            _show_label(ctx, label)
        if notes:
            if p.has('INCR') and label['kind'] == 'full':
                ctx.stdout.write('There is no earlier backup to go on from, so this one is full.\n')
            ctx.stdout.write('Starting write:\n')
            ctx.stdout.flush()

    def listing(entry: dict) -> None:
        if notes and entry['t'] in kinds:
            ctx.stdout.write(f'({_KINDS[entry["t"]]}) "{_plain(entry["n"])}" written.\n')

    how = {
        'start': start,
        'listing': listing,
        'wanted': wanted if kind == 'part' else None,
        'trouble': lambda name, why: ctx.err(f'"{_plain(name)}" - {why}'),
    }
    try:
        if where in ('TO', 'STDOUT'):
            if p.has('F'):
                raise ShellError('-F is for a tape, and this goes to a file')
            label = _to_file(ctx, p, roots, kind, file_id, how)
        else:
            tape = Tape.make(ctx.path(p.get('DEV')), p.get('DEV')) if where else nightly.tape()
            label = tape.write(roots, kind=kind, file_id=file_id, no=_position(p, tape), **how)
    except BackupError as exc:
        raise ShellError(str(exc)) from None
    if notes:
        ctx.stdout.write(
            f'Write complete.  {_count(label["saved"], "file")} saved, {_size(label["size"])}'
            + (
                f'; {label["files"] - label["saved"]} not changed'
                if label['kind'] == 'incr' and label['files'] > label['saved']
                else ''
            )
            + '.\n'
        )
    return WARNING if label['troubles'] else OK


def _plain(name: str) -> str:
    return name.encode('utf-8', 'surrogateescape').decode('utf-8', 'replace')


def _position(p, tape: Tape) -> int:
    f = (p.get('F') or 'END').upper()
    if f == 'END':
        return 0
    if not f.isascii() or not f.isdigit() or int(f) == 0:
        raise ShellError(f'"{f}" - the position is END or a number')
    if int(f) < tape.next():
        raise ShellError(
            f'the tape is written up to number {tape.next() - 1}, and nothing on it is written over.  '
            'Leave -F out to add this at the end'
        )
    return int(f)


def _to_file(ctx: Ctx, p, roots: list, kind: str, file_id: str, how: dict) -> dict:
    """-TO and -STDOUT: no index, so an incremental one goes by backup_history."""
    began = time.time()
    since = {name: _last_backup(path) for name, path in roots} if kind == 'incr' else {}
    if since:
        if None in since.values():
            kind = 'full'
        else:

            def wanted(entry: dict) -> bool:
                t = next(t for name, t in since.items() if part_of(entry, name) is not None)
                return max(entry['m'], entry['c']) >= t * 1e9

            how['wanted'] = wanted
    start = how.pop('start')
    label = archive.new_label(0, kind, file_id, [{'n': name} for name, _ in roots], began)
    start(label)
    if p.has('STDOUT'):
        raw = getattr(ctx.stdout, 'buffer', None)
        if raw is None or ctx.stdout.isatty():
            raise ShellError('a backup is not text: send it to a file or a pipe')
        archive.save(raw, label, roots, skip=is_tape, **how)
        raw.flush()
        place = 'standard output'
    else:
        dest = ctx.path(p.get('TO'))
        if os.path.lexists(dest) and not p.has('R'):
            raise ShellError(f'"{p.get("TO")}" - already exists.  -R replaces it')
        if os.path.isdir(dest):
            raise ShellError(f'"{p.get("TO")}" - that is a directory.  -DEV writes to a folder')
        new = dest + '.part'
        try:
            with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as raw:
                archive.save(raw, label, roots, skip=is_tape, **how)
                raw.flush()
                os.fsync(raw.fileno())
            os.replace(new, dest)
        except BaseException:
            if os.path.lexists(new):
                os.unlink(new)
            raise
        place = names.to_aegis(dest)
    if not p.has('NHI') and kind != 'part':
        for _, path in roots:
            if os.path.isdir(path):
                line = f'{time.strftime("%Y/%m/%d %H:%M:%S", time.gmtime(began))} UTC  {kind}  {_plain(place)}\n'
                with open(os.path.join(path, HISTORY), 'a', encoding='utf-8') as f:
                    f.write(line)
    return label


def _last_backup(path: str) -> float | None:
    """When a directory was last backed up, by its backup_history."""
    import calendar

    try:
        with open(os.path.join(path, HISTORY), encoding='utf-8', errors='replace') as f:
            last = f.read().strip().splitlines()[-1]
        return calendar.timegm(time.strptime(last[:19], '%Y/%m/%d %H:%M:%S'))
    except (OSError, ValueError, IndexError):
        return None


# ------------------------------------------------------------------ RBAK
@command('RBAK', 'READ_BACKUP', 'restore files from a backup, or list it')
def cmd_rbak(ctx: Ctx) -> int:
    options = {
        '-ALL': 'flag',
        '-DEV': 'value',
        '-FROM': 'value',
        '-STDIN': 'flag',
        '-F': 'value',
        '-FID': 'value',
        '-TID': 'value',
        '-BEF': 'value',
        '-INDEX': 'flag',
        '-INT': 'flag',
        '-CR': 'flag',
        '-R': 'flag',
        '-MS': 'flag',
        '-MD': 'flag',
        '-SACL': 'flag',
        '-DACL': 'flag',
        '-PDT': 'flag',
        '-SLA': 'flag',
        '-NSLA': 'flag',
    } | _LIST
    pairs, args, last = [], [], None  # -AS belongs to the last name before it
    it = iter(ctx.args)
    for a in it:
        if a.upper() == '-AS':
            to = next(it, None)
            if to is None or last is None:
                raise ShellError(
                    f'-AS goes after a name, with another one after it.  Usage: {_RBAK}'
                )
            pairs.append((last, to))
            continue
        args.append(a)
        if options.get(a.upper()) == 'value':
            args.extend(v for v in [next(it, None)] if v is not None)
        elif not a.startswith('-'):
            last = a
    ctx.args = args
    p = parse(ctx, options, _RBAK)
    where = _one_of(p, _RBAK, 'FROM', 'STDIN', 'DEV')
    mode = _one_of(p, _RBAK, 'CR', 'R', 'MS', 'MD').lower() or 'cr'
    targets = [(str(a), str(next((to for n, to in pairs if n is a), a))) for a in p.rest]
    if p.has('ALL') == bool(targets) and not (p.has('INDEX') and not targets):
        raise ShellError(f'name what to restore, or say -ALL.  Usage: {_RBAK}')
    if any(isinstance(a, Arg) and a.wild for a in p.rest):
        raise ShellError(
            'RBAK takes no wildcards: name the directory, or see what there is with -INDEX'
        )
    try:
        if where in ('FROM', 'STDIN'):
            if any(p.has(o) for o in ('F', 'FID', 'TID', 'BEF')):
                raise ShellError(
                    '-F, -FID and -BEF choose a backup on a tape, and this is a single one'
                )
            return _from_file(ctx, p, mode, targets)
        return _from_tape(ctx, p, mode, targets, _tape(ctx, p))
    except BackupError as exc:
        raise ShellError(str(exc)) from None


def _wanted_names(ctx: Ctx, typed: str) -> set[str]:
    """What the thing typed may be called in a backup."""
    found = (
        {os.path.normpath(typed)}
        if not typed.startswith(('~', '\\', '//'))
        else {typed.rstrip('/')}
    )
    try:
        found.add(names.to_aegis(ctx.path(typed)))
    except names.NameError_:
        pass  # its node is off, but the backup may still have it
    return found


def _match(ctx: Ctx, entries: list[dict], typed: str) -> str | None:
    """The name of what was typed, as these entries have it."""
    wanted = _wanted_names(ctx, typed)
    return next((e['n'] for e in entries if e['n'] in wanted), None)


def _choose(ctx: Ctx, p, tape: Tape) -> list[dict]:
    """The backups that the options allow, the ones to look in first at the front."""
    labels = tape.labels()[::-1]
    f, file_id, before = p.get('F'), p.get('FID') or p.get('TID'), p.get('BEF')
    if f is not None and f.upper() not in ('CUR', 'END'):
        labels = [lb for lb in labels if str(lb['no']) == f.lstrip('0')]
    if file_id:
        labels = [lb for lb in labels if lb['id'] == file_id]
    if before:
        limit = _date(before)
        labels = [lb for lb in labels if lb['date'] < limit]
    if not labels:
        raise BackupError(
            'there is no such backup on the tape' if f or file_id or before else 'the tape is empty'
        )
    if f is not None and f.upper() in ('CUR', 'END'):
        labels = labels[:1]
    # one that only has some files comes last
    return sorted(labels, key=lambda lb: lb['kind'] == 'part')


def _from_tape(ctx: Ctx, p, mode: str, targets: list, tape: Tape) -> int:
    labels = _choose(ctx, p, tape)
    if p.has('INDEX') and not (targets or p.has('ALL') or p.has('F')):
        return _list_tape(ctx, tape, labels)
    if not targets:  # -ALL
        label, entries = labels[0], list(tape.index(labels[0]['no']))
        return _go(
            ctx,
            p,
            mode,
            label,
            [(r['n'], r['n']) for r in label['roots']],
            entries,
            lambda chosen: from_tape(tape, chosen),
        )
    left, status = list(targets), OK
    for label in labels:
        entries = list(tape.index(label['no']))
        here = [(n, to) for typed, to in left if (n := _match(ctx, entries, typed)) is not None]
        left = [t for t in left if _match(ctx, entries, t[0]) is None]
        if here and p.has('INDEX') and not p.has('F'):
            for n, _ in list(here):
                if next(e for e in entries if e['n'] == n)['t'] == 'f':
                    _list_versions(ctx, tape, labels, n)
                    here = [h for h in here if h[0] != n]
        if here:
            status = max(
                status,
                _go(ctx, p, mode, label, here, entries, lambda chosen: from_tape(tape, chosen)),
            )
        if not left:
            return status
    for typed, _ in left:
        ctx.err(
            f'"{typed}" - not in '
            + ('that backup' if p.has('F') else 'any backup')
            + '.  RBAK -INDEX lists the backups'
        )
    return ERROR


def _from_file(ctx: Ctx, p, mode: str, targets: list) -> int:
    if p.has('STDIN'):
        raw = getattr(ctx.stdin, 'buffer', None)
        if raw is None or ctx.stdin.isatty():
            raise ShellError('a backup is not text: read it from a file or a pipe')
        stream = archive.Stream(raw)
        return _restore_stream(ctx, p, mode, targets, stream)
    with open(ctx.path(p.get('FROM')), 'rb') as raw:
        return _restore_stream(ctx, p, mode, targets, archive.Stream(raw))


def _restore_stream(ctx: Ctx, p, mode: str, targets: list, stream: archive.Stream) -> int:
    label = stream.label
    wanted = [(_wanted_names(ctx, typed), typed, to) for typed, to in targets]
    chosen: list[tuple[str, str]] = [] if targets else [(r['n'], r['n']) for r in label['roots']]

    def pick(_=None):
        for entry, data in stream:
            for w in wanted:
                if entry['n'] in w[0]:
                    chosen.append((entry['n'], w[2]))
            if any(part_of(entry, n) is not None for n, _ in chosen):
                yield entry, data

    status = _go(ctx, p, mode, label, chosen, None, pick)
    missing = [typed for w, typed, _ in wanted if not any(n in w for n, _ in chosen)]
    for typed in missing:
        ctx.err(f'"{typed}" - not in that backup')
    return ERROR if missing else status


def _go(ctx: Ctx, p, mode: str, label: dict, chosen: list, entries: list | None, read) -> int:
    """Restore or list the ``chosen`` pairs of a saved name and where it goes."""
    out, kinds = ctx.stdout.write, _listed(p)
    if not p.has('NSLA'):
        _show_label(ctx, label)
    if entries is not None:
        entries = [e for e in entries if any(part_of(e, n) is not None for n, _ in chosen)]
    if p.has('INDEX'):
        for e in entries if entries is not None else (e for e, _ in read()):
            if e['t'] in (kinds or 'fdl'):
                size = f'{e["s"]:>12}' if e['t'] == 'f' else ' ' * 12
                out(
                    f'{"(" + _KINDS[e["t"]] + ")":<6} {_when(e["m"] / 1e9)} {size}  {_plain(e["n"])}'
                    + (f' -> {_plain(e["l"])}' if e['t'] == 'l' else '')
                    + '\n'
                )
        return OK

    out('Starting restore:\n')
    ctx.stdout.flush()

    def done(entry: dict, dest: str) -> None:
        if entry['t'] in kinds:
            out(f'({_KINDS[entry["t"]]}) "{_plain(shown(dest))}" restored.\n')

    # -R restores beside what is there, and changes them over when all is well.
    beside: dict[str, str] = {}

    def shown(path: str) -> str:
        for dest, new in beside.items():
            if path == new or path.startswith(new + '/'):
                path = dest + path[len(new) :]
        return names.to_aegis(path)

    r = Restorer(
        'cr' if mode == 'r' else mode,
        p.has('PDT'),
        not p.has('DACL'),
        done,
        lambda why: ctx.err(_plain(why)),
        shown,
    )
    tops: dict[str, str] = {}
    for entry, data in read(entries):
        name, to = max(
            ((n, to) for n, to in chosen if part_of(entry, n) is not None), key=lambda c: len(c[0])
        )
        if name not in tops:
            dest = ctx.path(to).rstrip('/') or '/'
            if mode == 'r' and os.path.lexists(dest):
                if names.is_home(dest) or dest == '/' or os.path.ismount(dest):
                    raise ShellError(
                        f'"{to}" - a whole home is not replaced: -MS puts the saved files back and leaves '
                        'the others, -MD puts back only what is missing'
                    )
                beside[dest] = f'{os.path.dirname(dest)}/.rbak-{secrets.token_hex(4)}'
                dest = beside[dest]
            tops[name] = dest
        top = tops[name]
        r.put(entry, top + part_of(entry, name), top, data)
    r.finish()
    for dest, new in beside.items():
        if r.failed:
            if os.path.isdir(new) and not os.path.islink(new):
                shutil.rmtree(new)
            elif os.path.lexists(new):
                os.unlink(new)
        else:
            swap(new, dest)
    if beside and r.failed:
        raise ShellError('not all of it could be read, so nothing was replaced')
    out(
        f'Restore complete.  {_count(r.restored, "object")} restored'
        + (f', {r.kept} left as they were' if r.kept and mode == 'md' else '')
        + '.\n'
    )
    return ERROR if r.failed else OK


def _list_tape(ctx: Ctx, tape: Tape, labels: list[dict]) -> int:
    out = ctx.stdout.write
    out(f'{tape.shown}\n\n  No  Written           Kind         Files      Size  ID and names\n')
    for lb in sorted(labels, key=lambda lb: lb['no']):
        what = ' '.join(_plain(r['n']) for r in lb['roots'])
        out(
            f'{lb["no"]:>4}  {_when(lb["date"])}  {_kind(lb):<11} {lb["saved"]:>6}  {_size(lb["size"]):>8}  '
            f'{lb["id"] + "  " if lb["id"] else ""}{what}\n'
        )
    return OK


def _list_versions(ctx: Ctx, tape: Tape, labels: list[dict], name: str) -> None:
    """Every version of one file, the newest first."""
    out = ctx.stdout.write
    out(f'{_plain(name)}\n\n  No  Backup made       File changed              Size\n')
    rows: list[tuple[dict, dict]] = []
    for lb in labels:
        e = next((e for e in tape.index(lb['no']) if e['n'] == name and e['t'] == 'f'), None)
        if e is None:
            continue
        if rows and rows[-1][1]['b'] == e['b']:
            rows[-1] = lb, e  # the same copy: the backup that saved it is the one to name
        else:
            rows.append((lb, e))
    for lb, e in rows:
        out(f'{lb["no"]:>4}  {_when(lb["date"])}  {_when(e["m"] / 1e9)}  {e["s"]:>12}\n')
    out(
        f'\nRBAK {_plain(name)} -F {rows[0][0]["no"]} -AS another_name restores one beside the file you have.\n'
    )


# ------------------------------------------------------------------ BACKUP
@command('BACKUP', '', 'back up your home every night, by itself')
def cmd_backup(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {
            '-ON': 'flag',
            '-OFF': 'flag',
            '-NOW': 'flag',
            '-FULL': 'flag',
            '-TO': 'value',
            '-AT': 'value',
            '-DAY': 'value',
            '-KEEP': 'num',
            '-SKIP': 'flag',
            '-NSKIP': 'flag',
        },
        _BACKUP,
    )
    what = _one_of(p, _BACKUP, 'ON', 'OFF', 'NOW', 'SKIP', 'NSKIP')
    changes = any(p.has(o) for o in ('TO', 'AT', 'DAY', 'KEEP'))
    if (
        (changes and what != 'ON')
        or (p.has('FULL') and what != 'NOW')
        or (p.rest and what in ('', 'OFF', 'NOW'))
    ):
        raise ShellError(f"that needs -ON, or doesn't go there.  Usage: {_BACKUP}")
    s = nightly.settings()
    try:
        if what == 'ON':
            return _on(ctx, p, s)
        if what == 'OFF':
            nightly.set_up(s | {'on': False})
            ctx.stdout.write('The nightly backup is off.  What is on the tape stays there.\n')
            return OK
        if what in ('SKIP', 'NSKIP'):
            return _skip(ctx, p, s, what == 'SKIP')
        if what == 'NOW':
            return _now(ctx, s, p.has('FULL'))
        return _standing(ctx, s)
    except BackupError as exc:
        raise ShellError(str(exc)) from None


def _home() -> str:
    """The name of your home, if it is on this node."""
    path = names.account_home()
    if path.startswith(f'{names.NET_MOUNTS}/'):
        node = names.place(path).split('/')[2]
        raise ShellError(
            f'your home is on //{node}: type this there (CRP -ON {node}), or name a directory on this node'
        )
    return names.to_aegis(path)


def _tape_name(ctx: Ctx, to: str | None) -> str:
    """The tape's folder, from a node, a folder, or nothing if there is one other node."""
    nodes = peers.load()['nodes']
    if to is None:
        if len(nodes) != 1:
            raise ShellError(
                'say where the backups go: -TO and '
                + (
                    'one of ' + ', '.join(f'node_{n}' for n in sorted(nodes)) + ', or a folder'
                    if nodes
                    else 'a folder on another disk.  CTNODE adds a node'
                )
            )
        to = f'//node_{next(iter(nodes))}'
    bare = to.strip('/')
    if (
        to.startswith('//')
        and '/' not in bare
        or bare.lower().startswith('node_')
        and '/' not in bare
    ):
        node = find_node(bare)
        if node is None or node.id not in nodes:
            raise ShellError(f'"{to}" - no such node, or it is this one.  LCNODE lists them')
        return f'{node.path}/local_user/{nodes[node.id]["user"]}/backup/node_{local_node().id}'
    return names.place(ctx.path(to))


def _on(ctx: Ctx, p, s: dict) -> int:
    new = dict(s, on=True)
    if p.has('AT'):
        m = re.fullmatch(r'(\d\d?):(\d\d)', p.get('AT'))
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            raise ShellError(f'"{p.get("AT")}" is not a time: write it as 02:00 or 22:30')
        new['at'] = f'{int(m[1]):02}:{m[2]}'
    if p.has('DAY'):
        fits = [
            d for d in nightly.DAYS if len(p.get('DAY')) >= 2 and d.startswith(p.get('DAY').lower())
        ]
        if len(fits) != 1:
            raise ShellError(f'"{p.get("DAY")}" is not a day of the week')
        new['day'] = fits[0]
    if p.has('KEEP'):
        new['keep'] = p.int('KEEP')
        if new['keep'] < 1:
            raise ShellError('-KEEP needs 1 or more')
    if p.rest:
        new['trees'] = []
        for m, _ in expand_all(ctx, p.rest):
            if not os.path.isdir(m.path):
                raise ShellError(f'"{m.shown}" - no such directory')
            if m.path.startswith(f'{names.NET_MOUNTS}/'):
                raise ShellError(f'"{m.shown}" - that is on another node: set up its backup there')
            new['trees'].append(names.to_aegis(m.path))
    new['trees'] = new['trees'] or [_home()]
    if p.has('TO') or not s['to']:
        new['to'] = _tape_name(ctx, p.get('TO'))
    path = ctx.path(new['to'])
    Tape.make(path, new['to'])
    nightly.set_up(new)
    _standing(ctx, new)
    if os.stat(path).st_dev in {os.stat(ctx.path(t)).st_dev for t in new['trees']}:
        ctx.stdout.write(
            '\nThe tape is on the same disk as what it saves.  That helps after a mistake, but not when\n'
            'the disk fails or the node is lost.\n'
        )
    if nightly.TIMER.exists() and not nightly.state().get('last'):
        ctx.stdout.write(
            '\nThe first backup starts within a quarter of an hour.  BACKUP -NOW starts it at once.\n'
        )
    return OK


def _skip(ctx: Ctx, p, s: dict, add: bool) -> int:
    if not p.rest:
        raise ShellError(f'name a directory.  Usage: {_BACKUP}')
    given = [names.to_aegis(ctx.path(str(a))) for a in p.rest]
    if add:
        for name in given:
            if not os.path.isdir(ctx.path(name)):
                raise ShellError(f'"{name}" - no such directory')
        skip = s['skip'] + [n for n in given if n not in s['skip']]
    else:
        for name in given:
            if name not in s['skip']:
                raise ShellError(f'"{name}" - it was not skipped')
        skip = [n for n in s['skip'] if n not in given]
    nightly.set_up(s | {'skip': skip})
    ctx.stdout.write(f'Skipped: {", ".join(skip) or "nothing but caches"}\n')
    return OK


def _now(ctx: Ctx, s: dict, full: bool) -> int:
    if not s['to']:
        raise ShellError('the nightly backup is not set up yet: BACKUP -ON does that')
    kind = 'full' if full or nightly.due(s, nightly.state(), time.time()) == 'full' else 'incr'

    def start(label: dict) -> None:
        ctx.stdout.write(f'Making backup {label["no"]}, {_kind(label)}, on {s["to"]}\n')
        ctx.stdout.flush()

    label = nightly.run(
        kind, start=start, trouble=lambda name, why: ctx.err(f'"{_plain(name)}" - {why}')
    )
    ctx.stdout.write(f'Done.  {_count(label["saved"], "file")} saved, {_size(label["size"])}.\n')
    return WARNING if label['troubles'] else OK


def _standing(ctx: Ctx, s: dict) -> int:
    """How the nightly backup stands."""
    out, st, now = ctx.stdout.write, nightly.state(), time.time()
    if not s['to']:
        out('There is no nightly backup.  BACKUP -ON sets one up (HELP BACKUP).\n')
        return OK
    out(
        f'Nightly backup of {", ".join(s["trees"])}{"" if s["on"] else ", which is off"}\n'
        f'  To:      {s["to"]}\n'
        f'  When:    {s["at"]} each night, a full one on {s["day"].capitalize()}\n'
        f'  Kept:    {_count(s["keep"], "full backup")}, with the incremental ones after {"it" if s["keep"] == 1 else "each"}\n'
    )
    if s['skip']:
        out(f'  Skipped: {", ".join(s["skip"])}\n')
    label = st.get('label')
    if label:
        out(
            f'  Last:    {_when(label["date"])}, {_kind(label)}, {_count(label["saved"], "file")}, {_size(label["size"])}'
            + (f'; {label["troubles"]} could not be read' if label['troubles'] else '')
            + '\n'
        )
    else:
        out('  Last:    none yet\n')
    if nightly.running():
        out('  Now:     a backup is being made\n')
    elif s['on'] and not nightly.TIMER.exists():
        out(
            '  Next:    never, until you run install/install.sh again: it sets up the timer.  BACKUP -NOW works.\n'
        )
    elif s['on']:
        next_time = nightly.last_time(s['at'], now + 86400)
        out(
            '  Next:    '
            + (
                f'{_when(next_time)}\n'
                if not nightly.due(s, st, now)
                else 'due now; it starts when the tape can be reached\n'
            )
        )
    if st.get('error'):
        out(f'  Trouble: {st["error"]} ({_when(st["tried"])})\n')
    if st.get('away'):
        out(f'  Waiting: {st["away"]}\n')
    return OK
