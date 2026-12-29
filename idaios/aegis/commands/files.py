"""Commands that list, copy, move, create and delete objects."""

from __future__ import annotations

import grp
import os
import pwd
import shutil
import stat
import time

from .. import names, wild
from ..node import catalogue, local_node
from ..opts import QUERY, parse
from ..shell import ERROR, OK, WARNING, Arg, Ctx, ShellError, command

# --------------------------------------------------------------------------
# helpers shared by the commands in this file


def name_units(args: list[Arg]) -> list[list[Arg]]:
    """Group arguments: a ``(a b c)`` name group is one unit, anything else is one each."""
    units: list[list[Arg]] = []
    for a in args:
        if a.group is not None and units and units[-1][0].group == a.group:
            units[-1].append(a)
        else:
            units.append([a])
    return units


def expand_unit(ctx: Ctx, unit: list[Arg]) -> list[wild.Match]:
    out: list[wild.Match] = []
    for a in unit:
        if a.raw.startswith('*'):
            for n in ctx.names_from(a):
                out.extend(ctx.expand(n))
        else:
            out.extend(ctx.expand(a))
    return out


def expand_all(ctx: Ctx, args: list[Arg]) -> list[tuple[wild.Match, bool]]:
    """Expand every name.  Returns (match, came_from_wildcard) pairs."""
    out: list[tuple[wild.Match, bool]] = []
    for a in args:
        try:
            if a.raw.startswith('*'):
                for n in ctx.names_from(a):
                    out.extend((m, n.wild) for m in ctx.expand(n))
            else:
                out.extend((m, a.wild) for m in ctx.expand(a))
        except ShellError as exc:
            ctx.err(str(exc))
    return out


def confirm(ctx: Ctx, mode: str, from_wild: bool, what: str, state: dict) -> str:
    """Return 'y', 'n' or 'q' for one name, asking if the query mode says to."""
    if state.get('go') or mode == 'NQ':
        return 'y'
    if mode == 'QA' or (mode == 'QW' and from_wild):
        ans = ctx.query(f'{what} ?')
        if ans == 'g':
            state['go'] = True
            return 'y'
        return ans
    return 'y'


def pairs(ctx: Ctx, args: list[Arg]) -> list[tuple[wild.Match, str, str]]:
    """Turn ``source target [source target ...]`` into (source, target path, target shown).

    The target may be a derived name (``=`` or ``@1``), or a directory to put
    the source into.
    """
    units = name_units(args)
    if len(units) % 2:
        raise ShellError('names must come in pairs: source target')
    out = []
    for k in range(0, len(units), 2):
        sources = expand_unit(ctx, units[k])
        tunit = units[k + 1]
        if len(tunit) != 1:
            raise ShellError('the target cannot be a group of names')
        target = tunit[0]
        derived = wild.is_derived(target.raw)
        if not derived and target.wild:
            raise ShellError(f'"{target}" - a target name cannot hold wildcards')
        for m in sources:
            if derived:
                shown = wild.derive(target.raw, m.shown, m.tags)
                tpath = ctx.path(shown)
            else:
                shown = str(target)
                tpath = ctx.path(shown)
                if os.path.isdir(tpath) and not os.path.islink(tpath):
                    leaf = os.path.basename(m.path.rstrip('/'))
                    tpath = os.path.join(tpath, leaf)
                    shown = shown.rstrip('/') + '/' + leaf
                elif len(sources) > 1:
                    raise ShellError(
                        f'"{target}" - several names need a derived name (=) or a directory'
                    )
            out.append((m, tpath, shown))
    return out


def _local_path(path: str, arg: str) -> str:
    if path == names.NET_ROOT:
        raise ShellError(f'"{arg}" - the network root is not a file')
    return path


# --------------------------------------------------------------------------
# LD


def _sys_type(path: str, st: os.stat_result) -> str:
    if stat.S_ISDIR(st.st_mode):
        return 'dir'
    if stat.S_ISLNK(st.st_mode):
        return 'link'
    if not stat.S_ISREG(st.st_mode):
        return 'dev'
    try:
        with open(path, 'rb') as f:
            head = f.read(1024)
    except OSError:
        return 'file'  # a plain file we may not read, e.g. /swapfile
    if head.startswith(b'\x7fELF'):
        return 'elf'
    if b'\0' in head:
        return 'binary'
    return 'uasc'


def _rights(path: str, st: os.stat_result) -> str:
    owner = st.st_uid == os.getuid()
    parent = os.path.dirname(path.rstrip('/')) or '/'
    out = [
        'p' if owner else '-',
        'd' if os.access(parent, os.W_OK) else '-',
        'r' if os.access(path, os.R_OK) else '-',
        'w' if os.access(path, os.W_OK) else '-',
        'x' if os.access(path, os.X_OK) else '-',
    ]
    return ''.join(out)


def _when(t: float) -> str:
    return time.strftime('%Y/%m/%d %H:%M', time.localtime(t))


def _columns(names_: list[str], width: int, vertical: bool) -> list[str]:
    if not names_:
        return []
    colw = max(len(n) for n in names_) + 2
    ncols = max(1, width // colw)
    nrows = (len(names_) + ncols - 1) // ncols
    lines = []
    for r in range(nrows):
        row = []
        for c in range(ncols):
            k = c * nrows + r if vertical else r * ncols + c
            if k < len(names_):
                row.append(names_[k].ljust(colw))
        lines.append(''.join(row).rstrip())
    return lines


_LD_SPEC = {
    '-A': 'flag',
    '-BL': 'flag',
    '-LEN': 'flag',
    '-R': 'flag',
    '-ST': 'flag',
    '-D': 'flag',
    '-DTC': 'flag',
    '-DTM': 'flag',
    '-DTU': 'flag',
    '-DI': 'flag',
    '-ENT': 'flag',
    '-LD': 'flag',
    '-LF': 'flag',
    '-LL': 'flag',
    '-LT': 'flag',
    '-SC': 'flag',
    '-SR': 'flag',
    '-W': 'num',
    '-C': 'flag',
    '-HD': 'flag',
    '-NHD': 'flag',
    '-SN': 'flag',
    '-NSN': 'flag',
    '-WARN': 'flag',
    '-NWARN': 'flag',
    '-ALL': 'flag',
}


@command('LD', 'LIST_DIRECTORY', 'list what is in a directory')
def cmd_ld(ctx: Ctx) -> int:
    p = parse(
        ctx,
        _LD_SPEC,
        'LD [pathname ...] [-A] [-DTM] [-LEN] [-BL] [-ST] [-R] [-LD|-LF|-LL] [-C] [-W n]',
    )
    show_all = p.has('A')
    cols = {
        'st': show_all or p.has('ST'),
        'bl': show_all or p.has('BL'),
        'len': show_all or p.has('LEN'),
        'r': show_all or p.has('R'),
        'dtc': p.has('D', 'DTC'),
        'dtm': show_all or p.has('D', 'DTM'),
        'dtu': p.has('D', 'DTU'),
        'lt': show_all or p.has('LT'),
    }
    long_form = any(cols.values())
    kinds = {k for k in ('LD', 'LF', 'LL') if p.has(k)} or {'LD', 'LF', 'LL'}
    header = not (p.has('NHD') or p.has('C'))
    width = p.int('W') or shutil.get_terminal_size().columns
    vertical = p.has('SC')
    sort = not p.has('NSN')

    groups: list[tuple[str | None, list[tuple[str, str]]]] = []  # (directory shown, [(name, path)])
    loose: list[tuple[str, str]] = []
    warn = not p.has('NWARN')
    st_out = OK
    if not p.rest:
        groups.append((ctx.shell.cwd, _dir_entries(ctx.shell.cwd, ctx.shell.ignore_case)))
    for a in p.rest:
        try:
            matches = ctx.expand(a, must_exist=False)
        except ShellError as exc:
            ctx.err(str(exc))
            st_out = ERROR
            continue
        if a.wild and not matches:
            if warn:
                ctx.err(f'"{a}" - no match')
            st_out = WARNING
            continue
        for m in matches:
            if m.path == names.NET_ROOT:
                _list_network(ctx, header)
                continue
            if not a.wild and not p.has('ENT'):
                m.path = names.follow(m.path)
            is_dir = os.path.isdir(m.path) and not (
                p.has('ENT') or (os.path.islink(m.path) and a.wild)
            )
            if (not a.wild or p.has('DI')) and is_dir and not p.has('ENT'):
                groups.append((m.path, _dir_entries(m.path, ctx.shell.ignore_case)))
            elif not os.path.lexists(m.path):
                ctx.err(f'"{m.shown}" - name not found')
                st_out = ERROR
            else:
                loose.append((m.shown, m.path))

    def keep(path: str) -> bool:
        if os.path.islink(path):
            return 'LL' in kinds
        if os.path.isdir(path):
            return 'LD' in kinds
        return 'LF' in kinds

    total_entries = 0
    if loose:
        groups.insert(0, (None, loose))
    for gi, (dirpath, entries) in enumerate(groups):
        entries = [e for e in entries if keep(e[1])]
        if sort:
            entries.sort(key=lambda e: e[0])
        total_entries += len(entries)
        if gi:
            ctx.stdout.write('\n')
        if header and dirpath is not None:
            ctx.stdout.write(f'Directory "{ctx.show(dirpath)}":\n\n')
        blocks = 0
        if long_form:
            # (heading, right-aligned?, value) per column; widths fit the
            # widest entry, so a huge file doesn't push its row out of line
            spec = [
                ('type', False, 'st'),
                ('blocks', True, 'bl'),
                ('length', True, 'len'),
                ('rights', False, 'r'),
                ('changed', False, 'dtc'),
                ('modified', False, 'dtm'),
                ('used', False, 'dtu'),
            ]
            spec = [c for c in spec if cols[c[2]]]
            rows = []
            for name, path in entries:
                try:
                    st = os.lstat(path)
                except OSError as exc:
                    ctx.err(f'"{name}" - {exc.strerror.lower()}')
                    continue
                b = (st.st_blocks * 512 + 1023) // 1024
                blocks += b
                vals = {
                    'st': _sys_type(path, st),
                    'bl': str(b),
                    'len': str(st.st_size),
                    'r': _rights(path, st),
                    'dtc': _when(st.st_ctime),
                    'dtm': _when(st.st_mtime),
                    'dtu': _when(st.st_atime),
                }
                shown = name
                if cols['lt'] and stat.S_ISLNK(st.st_mode):
                    try:
                        shown += ' -> ' + names.leads_to(path)
                    except OSError:
                        pass
                rows.append(([vals[c[2]] for c in spec], shown))
            widths = [
                max([len(h)] + [len(r[0][i]) for r in rows]) for i, (h, _, _) in enumerate(spec)
            ]

            def line(cells, last):
                out = [
                    c.rjust(w) if right else c.ljust(w)
                    for c, w, (_, right, _) in zip(cells, widths, spec)
                ]
                return '  '.join(out + [last])

            if header:
                ctx.stdout.write(line([h for h, _, _ in spec], 'name').rstrip() + '\n\n')
            for cells, shown in rows:
                ctx.stdout.write(line(cells, shown) + '\n')
        elif p.has('C'):
            for name, _ in entries:
                ctx.stdout.write(name + '\n')
        else:
            for line in _columns([e[0] for e in entries], width, vertical):
                ctx.stdout.write(line + '\n')
        if header:
            n = len(entries)
            if not n and not long_form:
                ctx.stdout.write(f'{n} entries.\n')
                continue
            word = 'entry' if n == 1 else 'entries'
            listed = ' listed' if dirpath is None else ''
            if cols['bl']:
                ctx.stdout.write(f'\n{n} {word}{listed}, {blocks} blocks used.\n')
            else:
                ctx.stdout.write(f'\n{n} {word}{listed}.\n')
    return st_out


def _dir_entries(path: str, ignore_case: bool) -> list[tuple[str, str]]:
    try:
        return [(e.name, e.path) for e in os.scandir(path) if not e.name.startswith('.')]
    except OSError as exc:
        raise ShellError(f'"{names.to_aegis(path)}" - {exc.strerror.lower()}') from None


def _list_network(ctx: Ctx, header: bool) -> None:
    """``LD //``: the catalogue, and the containers of the nodes that answer."""
    from ...net import info

    found = info.survey(4)
    me = local_node()
    rows = []
    for n in catalogue():
        note = (
            '(this node)'
            if n.id == me.id
            else ''
            if isinstance(found.get(n.id), dict)
            else '(no answer)'
        )
        rows.append((n.name, n.model, note))
    for c in info.containers_in(found):
        rows.append((c.name, f'{c.label} ({c.image})', f'on node_{c.node}'))
    if not header:
        for name, _, _ in rows:
            ctx.stdout.write(name + '\n')
        return
    ctx.stdout.write('Directory "//":\n\n')
    w0, w1 = max(len(r[0]) for r in rows), max(len(r[1]) for r in rows)
    for name, what, note in rows:
        ctx.stdout.write(f'{name:<{w0}}  {what:<{w1}}  {note}'.rstrip() + '\n')
    ctx.stdout.write(f'\n{len(rows)} {"entry" if len(rows) == 1 else "entries"}.\n')


# --------------------------------------------------------------------------
# CATF, FLEN


@command('CATF', 'CATENATE_FILE', 'write files to standard output')
def cmd_catf(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'CATF [pathname ...]')
    if not p.rest:
        shutil.copyfileobj(ctx.stdin, ctx.stdout)
        return OK
    st = OK
    for a in p.rest:
        if str(a) == '-':
            shutil.copyfileobj(ctx.stdin, ctx.stdout)
            continue
        for m, _ in expand_all(ctx, [a]):
            try:
                with open(_local_path(m.path, m.shown), encoding='utf-8', errors='replace') as f:
                    shutil.copyfileobj(f, ctx.stdout)
            except IsADirectoryError:
                ctx.err(f'"{m.shown}" - is a directory')
                st = ERROR
            except OSError as exc:
                ctx.err(f'"{m.shown}" - {exc.strerror.lower()}')
                st = ERROR
    return st


@command('FLEN', 'FILE_LENGTH', 'count lines, words and characters')
def cmd_flen(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'flag', '-W': 'flag', '-C': 'flag'}, 'FLEN [pathname ...] [-L] [-W] [-C]')
    want = [k for k in ('L', 'W', 'C') if p.has(k)] or ['L', 'W', 'C']

    def report(text: str, label: str) -> None:
        nums = {
            'L': text.count('\n') + (1 if text and not text.endswith('\n') else 0),
            'W': len(text.split()),
            'C': len(text),
        }
        ctx.stdout.write(
            ''.join(f'{nums[k]:>9}' for k in want) + (f'  {label}' if label else '') + '\n'
        )

    if not p.rest:
        report(ctx.stdin.read(), '')
        return OK
    for m, _ in expand_all(ctx, p.rest):
        with open(m.path, encoding='utf-8', errors='replace') as f:
            report(f.read(), m.shown)
    return OK


# --------------------------------------------------------------------------
# create


@command('CRD', 'CREATE_DIRECTORY', 'make new directories')
def cmd_crd(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'CRD pathname ...')
    if not p.rest:
        raise ShellError('needs a directory name')
    st = OK
    for a in p.rest:
        path = ctx.path(a)
        try:
            os.mkdir(path)
        except FileExistsError:
            ctx.err(f'"{a}" - name already exists')
            st = ERROR
        except OSError as exc:
            ctx.err(f'"{a}" - {exc.strerror.lower()}')
            st = ERROR
    return st


@command('CRF', 'CREATE_FILE', 'make new empty files')
def cmd_crf(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'CRF pathname ...')
    if not p.rest:
        raise ShellError('needs a file name')
    st = OK
    for a in p.rest:
        try:
            fd = os.open(ctx.path(a), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
            os.close(fd)
        except FileExistsError:
            ctx.err(f'"{a}" - name already exists')
            st = ERROR
        except OSError as exc:
            ctx.err(f'"{a}" - {exc.strerror.lower()}')
            st = ERROR
    return st


@command('CRL', 'CREATE_LINK', 'make a link that points at another pathname')
def cmd_crl(ctx: Ctx) -> int:
    p = parse(ctx, {'-R': 'flag'}, 'CRL link_name resolution [link_name resolution ...] [-R]')
    if len(p.rest) < 2 or len(p.rest) % 2:
        raise ShellError('needs pairs of names: link_name resolution')
    st = OK
    for k in range(0, len(p.rest), 2):
        link, res = p.rest[k], p.rest[k + 1]
        lpath = ctx.path(link, new_link=True)
        target = str(res)
        if (
            target.startswith('//')
            or target.startswith('~')
            or target.startswith('/SYS')
            or names.is_user_name(target)
        ):
            typed, target = target, ctx.path(target)
            home = None if typed.startswith('//') else names.through_user(target)
            if home and not names.is_home(lpath):
                target = home  # /user/grant/work still leads there when the home moves
        if os.path.lexists(lpath):
            if not p.has('R'):
                ctx.err(f'"{link}" - name already exists (use -R to replace)')
                st = ERROR
                continue
            if os.path.isdir(lpath) and not os.path.islink(lpath):
                ctx.err(f'"{link}" - is a directory')
                st = ERROR
                continue
            os.unlink(lpath)
        os.symlink(target, lpath)
    return st


# --------------------------------------------------------------------------
# copy and move


def _check_target(ctx: Ctx, tpath: str, shown: str, replace: bool) -> bool:
    if os.path.lexists(tpath):
        if not replace:
            ctx.err(f'"{shown}" - name already exists (use -R to replace)')
            return False
    return True


@command('CPF', 'COPY_FILE', 'copy files')
def cmd_cpf(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-R': 'flag', '-PDT': 'flag', '-L': 'flag', '-C': 'flag'} | QUERY,
        'CPF source target [source target ...] [-R] [-PDT] [-L]',
    )
    if not p.rest:
        raise ShellError('needs a source and a target')
    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        if os.path.isdir(m.path):
            ctx.err(f'"{m.shown}" - is a directory (use CPT to copy a tree)')
            st = ERROR
            continue
        if not os.path.exists(m.path):
            ctx.err(f'"{m.shown}" - name not found')
            st = ERROR
            continue
        if os.path.abspath(m.path) == os.path.abspath(tpath):
            ctx.err(f'"{m.shown}" - source and target are the same')
            st = ERROR
            continue
        if not _check_target(ctx, tpath, shown, p.has('R', 'C')):
            st = ERROR
            continue
        if p.has('PDT'):
            shutil.copy2(m.path, tpath)
        else:
            shutil.copyfile(m.path, tpath)
            shutil.copymode(m.path, tpath)
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" copied to "{shown}".\n')
    return st


@command('CPT', 'COPY_TREE', 'copy a directory tree')
def cmd_cpt(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-R': 'flag', '-DU': 'flag', '-L': 'flag', '-LD': 'flag', '-LF': 'flag', '-MS': 'flag'}
        | QUERY,
        'CPT source target [-R] [-DU] [-L]',
    )
    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        if not os.path.isdir(m.path):
            ctx.err(f'"{m.shown}" - not a directory (use CPF for a file)')
            st = ERROR
            continue
        if tpath == m.path or tpath.startswith(m.path.rstrip('/') + '/'):
            ctx.err(f'"{shown}" - cannot copy a tree inside itself')
            st = ERROR
            continue
        if os.path.exists(tpath) and not (p.has('R') or p.has('DU')):
            ctx.err(f'"{shown}" - name already exists (use -R to replace or -DU to update)')
            st = ERROR
            continue
        listing = p.has('L', 'LD', 'LF')

        def copy_one(src: str, dst: str) -> str:
            if (
                p.has('DU')
                and os.path.exists(dst)
                and os.path.getmtime(dst) >= os.path.getmtime(src)
            ):
                return dst
            if listing and (p.has('L') or p.has('LF')):
                ctx.stdout.write(f'"{src}" copied.\n')
            return shutil.copy2(src, dst)

        shutil.copytree(m.path, tpath, symlinks=True, copy_function=copy_one, dirs_exist_ok=True)
        if listing:
            ctx.stdout.write(f'Tree "{m.shown}" copied to "{shown}".\n')
    return st


@command('MVF', 'MOVE_FILE', 'move files to another directory or volume')
def cmd_mvf(ctx: Ctx) -> int:
    p = parse(
        ctx, {'-R': 'flag', '-L': 'flag'} | QUERY, 'MVF source target [source target ...] [-R] [-L]'
    )
    if not p.rest:
        raise ShellError('needs a source and a target')
    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        if not os.path.lexists(m.path):
            ctx.err(f'"{m.shown}" - name not found')
            st = ERROR
            continue
        if not _check_target(ctx, tpath, shown, p.has('R')):
            st = ERROR
            continue
        if os.path.isdir(tpath) and not os.path.islink(tpath):
            ctx.err(f'"{shown}" - is a directory')
            st = ERROR
            continue
        shutil.move(m.path, tpath)
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" moved to "{shown}".\n')
    return st


@command('CHN', 'CHANGE_NAME', 'rename objects in place')
def cmd_chn(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-L': 'flag', '-Y': 'flag'} | QUERY,
        'CHN old_name new_name [old_name new_name ...] [-L]',
    )
    if not p.rest:
        raise ShellError('needs an old name and a new name')
    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        if not os.path.lexists(m.path):
            ctx.err(f'"{m.shown}" - name not found')
            st = ERROR
            continue
        if os.path.dirname(tpath) != os.path.dirname(m.path):
            # A bare new leaf name stays in the old name's directory.
            leaf = shown.rstrip('/')
            if '/' in leaf or leaf.startswith('~') or leaf.startswith('\\'):
                ctx.err(f'"{shown}" - CHN renames in place; use MVF to move')
                st = ERROR
                continue
            tpath = os.path.join(os.path.dirname(m.path), leaf)
        if os.path.lexists(tpath):
            ctx.err(f'"{shown}" - name already exists')
            st = ERROR
            continue
        os.rename(m.path, tpath)
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" renamed to "{shown}".\n')
    return st


@command('CPL', 'COPY_LINK', 'copy a link itself, not what it points to')
def cmd_cpl(ctx: Ctx) -> int:
    p = parse(ctx, {'-R': 'flag'}, 'CPL source_link target [-R]')
    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        if not os.path.islink(m.path):
            ctx.err(f'"{m.shown}" - not a link')
            st = ERROR
            continue
        if not _check_target(ctx, tpath, shown, p.has('R')):
            st = ERROR
            continue
        if os.path.lexists(tpath):
            os.unlink(tpath)
        os.symlink(os.readlink(m.path), tpath)
    return st


# --------------------------------------------------------------------------
# delete


@command('DLF', 'DELETE_FILE', 'delete files')
def cmd_dlf(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'flag'} | QUERY, 'DLF pathname ... [-NQ | -QA | -QW] [-L]')
    if not p.rest:
        raise ShellError('needs a file name')
    mode = p.query_mode('QW')
    state: dict = {}
    st = OK
    for m, from_wild in expand_all(ctx, p.rest):
        if os.path.isdir(m.path) and not os.path.islink(m.path):
            ctx.err(f'"{m.shown}" - is a directory (use DLT)')
            st = ERROR
            continue
        if not os.path.lexists(m.path):
            ctx.err(f'"{m.shown}" - name not found')
            st = ERROR
            continue
        ans = confirm(ctx, mode, from_wild, f'Delete "{m.shown}"', state)
        if ans == 'q':
            break
        if ans != 'y':
            continue
        os.unlink(m.path)
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" deleted.\n')
    return st


@command('DLL', 'DELETE_LINK', 'delete links (never what they point to)')
def cmd_dll(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'flag'} | QUERY, 'DLL link_name ... [-L]')
    if not p.rest:
        raise ShellError('needs a link name')
    mode = p.query_mode('QW')
    state: dict = {}
    st = OK
    for m, from_wild in expand_all(ctx, p.rest):
        if not os.path.islink(m.path):
            ctx.err(f'"{m.shown}" - not a link')
            st = ERROR
            continue
        ans = confirm(ctx, mode, from_wild, f'Delete link "{m.shown}"', state)
        if ans == 'q':
            break
        if ans == 'y':
            os.unlink(m.path)
            if p.has('L'):
                ctx.stdout.write(f'"{m.shown}" deleted.\n')
    return st


@command('DLT', 'DELETE_TREE', 'delete a directory and everything in it')
def cmd_dlt(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-L': 'flag', '-LD': 'flag', '-LF': 'flag', '-F': 'flag'} | QUERY,
        'DLT pathname ... [-L] [-NQ | -QA | -QW]',
    )
    if not p.rest:
        raise ShellError('needs a directory name')
    mode = p.query_mode('QW')
    state: dict = {}
    st = OK
    for m, from_wild in expand_all(ctx, p.rest):
        if not os.path.lexists(m.path):
            ctx.err(f'"{m.shown}" - name not found')
            st = ERROR
            continue
        if (
            m.path in ('/', str(names.NET_MOUNTS))
            or m.path == ctx.shell.cwd
            or names.is_home(m.path)
            or os.path.dirname(m.path) == str(names.NET_MOUNTS)
        ):  # a whole other node
            ctx.err(f'"{m.shown}" - refusing to delete this directory')
            st = ERROR
            continue
        ans = confirm(ctx, mode, from_wild, f'Delete tree "{m.shown}"', state)
        if ans == 'q':
            break
        if ans != 'y':
            continue
        if os.path.isdir(m.path) and not os.path.islink(m.path):
            if p.has('L', 'LF', 'LD'):
                for root, dirs, files_ in os.walk(m.path, topdown=False):
                    if p.has('L', 'LF'):
                        for f in files_:
                            ctx.stdout.write(f'"{os.path.join(root, f)}" deleted.\n')
                    if p.has('L', 'LD'):
                        ctx.stdout.write(f'"{root}" deleted.\n')
            shutil.rmtree(m.path)
        else:
            os.unlink(m.path)
    return st


# --------------------------------------------------------------------------
# ACL (display), LVOLFS


def _acl_rights(bits: int, is_dir: bool) -> str:
    r = 'r' if bits & 4 else '-'
    w = 'w' if bits & 2 else '-'
    x = 'x' if bits & 1 else '-'
    return f'{r}{w}{x}'


@command('ACL', 'ACCESS_CONTROL_LIST', 'show who may do what to an object')
def cmd_acl(ctx: Ctx) -> int:
    p = parse(ctx, {'-ALL': 'flag', '-BR': 'flag', '-L': 'flag'}, 'ACL [pathname ...]')
    targets = expand_all(ctx, p.rest) if p.rest else [(wild.Match('.', ctx.shell.cwd), False)]
    for m, _ in targets:
        _show_acl(ctx, m.path)
    return OK


def _owners(st: os.stat_result) -> tuple[str, str]:
    try:
        user = pwd.getpwuid(st.st_uid).pw_name
    except KeyError:
        user = str(st.st_uid)
    try:
        group = grp.getgrgid(st.st_gid).gr_name
    except KeyError:
        group = str(st.st_gid)
    return user, group


def _show_acl(ctx: Ctx, path: str) -> None:
    st = os.stat(path)
    user, group = _owners(st)
    isdir, mode = stat.S_ISDIR(st.st_mode), st.st_mode
    ctx.stdout.write(f'Acl for "{ctx.show(path)}":\n')
    ctx.stdout.write(f'  {user + ".%.%":<24}p{_acl_rights(mode >> 6, isdir)}\n')
    ctx.stdout.write(f'  {"%." + group + ".%":<24} {_acl_rights(mode >> 3, isdir)}\n')
    ctx.stdout.write(f'  {"%.%.%":<24} {_acl_rights(mode, isdir)}\n')


# --------------------------------------------------------------------------
# EDACL

#: What each letter is in Linux terms.  The rest (p, g, n, and d on a file)
#: go with owning the object or its directory, and can't be given away.
_FILE_BITS = {'r': 4, 'w': 2, 'x': 1, 'p': 0, 'g': 0, 'n': 0, 'd': 0}
_DIR_BITS = {
    'r': 4,
    'l': 4,
    'w': 2,
    'a': 2,
    'c': 2,
    'd': 2,
    'x': 1,
    's': 1,
    'e': 1,
    'p': 0,
    'g': 0,
    'n': 0,
}
_FILE_SETS = {'-OWNER': 7, '-USER': 7, '-READ': 4, '-EXEC': 5, '-NONE': 0}
_DIR_SETS = {'-OWNER': 7, '-USER': 7, '-LDIR': 5, '-ADIR': 7, '-NONE': 0}
#: The commands, and how many words follow each.
_EDACL = {'-L': 0, '-A': 2, '-AF': 2, '-AR': 2, '-C': 2, '-CF': 2, '-D': 1, '-DR': 2, '-DF': 2}


def _bits(rights: str, isdir: bool) -> int | None:
    """The Linux permissions for some Aegis rights; None if this kind of
    object doesn't have them."""
    if rights.startswith('-'):
        return (_DIR_SETS if isdir else _FILE_SETS).get(rights.upper())
    table = _DIR_BITS if isdir else _FILE_BITS
    if not rights or any(c not in table for c in rights.lower()):
        return None
    bits = 0
    for c in rights.lower():
        bits |= table[c]
    return bits


def _entry(sid: str, st: os.stat_result) -> int:
    """Which of Linux's three sets of permissions a SID means, as a shift."""
    user, group = _owners(st)
    parts = [x or '%' for x in sid.split('.')] + ['%'] * 4
    if len(sid.split('.')) <= 4 and parts[2:4] == ['%', '%']:
        if parts[:2] == ['%', '%']:
            return 0
        if parts[:2] == ['%', group]:
            return 3
        if parts[0] == user and parts[1] in ('%', group):
            return 6
    raise ShellError(f'"{sid}" - Linux has entries here only for {user}.%.%, %.{group}.% and %.%.%')


@command('EDACL', 'EDIT_ACCESS_CONTROL_LIST', 'change who may do what to an object')
def cmd_edacl(ctx: Ctx) -> int:
    usage = 'EDACL [-L] [-A | -AR | -C | -DR sid rights] [-D sid] [-DIR | -FILE] pathname ...'
    todo: list[tuple[str, list[str]]] = []
    left: list[Arg] = []
    i = 0
    while i < len(ctx.args):
        op = ctx.args[i].upper()
        if op in _EDACL:
            words = [str(a) for a in ctx.args[i + 1 : i + 1 + _EDACL[op]]]
            if len(words) < _EDACL[op]:
                raise ShellError(
                    f'{op} needs {"a sid and rights" if _EDACL[op] == 2 else "a sid"}.  Usage: {usage}'
                )
            todo.append((op, words))
            i += _EDACL[op]
        else:
            left.append(ctx.args[i])
        i += 1
    ctx.args = left
    p = parse(ctx, {'-DIR': 'flag', '-FILE': 'flag', **QUERY}, usage)
    if not p.rest:
        raise ShellError(f'needs a pathname.  Usage: {usage}')
    todo = todo or [('-L', [])]
    for op, words in todo:
        if len(words) == 2 and _bits(words[1], True) is None and _bits(words[1], False) is None:
            raise ShellError(f'"{words[1]}" - not rights.  HELP EDACL lists them')
    changes = any(op != '-L' for op, _ in todo)
    state: dict = {}
    result = OK
    for m, from_wild in expand_all(ctx, p.rest):
        try:
            st = os.stat(m.path)
            isdir = stat.S_ISDIR(st.st_mode)
            if (p.has('DIR') and not isdir) or (p.has('FILE') and isdir):
                continue
            if changes:
                ans = confirm(
                    ctx, p.query_mode(), from_wild, f'Change the acl of "{m.shown}"', state
                )
                if ans == 'q':
                    break
                if ans == 'n':
                    continue
            mode = stat.S_IMODE(st.st_mode)
            show = False
            for op, words in todo:  # all of them, or none
                if op == '-L':
                    show = True
                    continue
                at = _entry(words[0], st)
                now = mode >> at & 7
                bits = _bits(words[1], isdir) if len(words) == 2 else 0
                if bits is None:
                    raise ShellError(
                        f'"{words[1]}" - not rights for a {"directory" if isdir else "file"}'
                    )
                if op == '-A' and now:
                    raise ShellError(
                        f'"{words[0]}" has an entry already.  -C changes it, -AR adds to it'
                    )
                if op == '-C' and not now:
                    raise ShellError(f'"{words[0]}" has no entry.  -A adds one')
                new = now | bits if op == '-AR' else now & ~bits if op in ('-DR', '-DF') else bits
                mode = mode & ~(7 << at) | new << at
            if mode != stat.S_IMODE(st.st_mode):
                os.chmod(m.path, mode)
            if show:
                _show_acl(ctx, m.path)
        except ShellError as exc:
            ctx.err(f'{m.shown}: {exc}')
            result = ERROR
        except OSError as exc:
            ctx.err(f'"{m.shown}" - {(exc.strerror or "").lower()}')
            result = ERROR
    return result


@command('UMASK', 'UMASK', 'show or set the rights new files are made without')
def cmd_umask(ctx: Ctx) -> int:
    p = parse(ctx, {}, 'UMASK [nnn]')
    if not p.rest:
        now = os.umask(0o077)
        os.umask(now)
        ctx.stdout.write(f'{now:03o}\n')
        return OK
    if len(p.rest) > 1 or not (
        1 <= len(p.rest[0]) <= 3 and all(c in '01234567' for c in p.rest[0])
    ):
        raise ShellError('takes three digits from 0 to 7, such as 022')
    os.umask(int(p.rest[0], 8))
    return OK


_REAL_FS = {
    'ext2',
    'ext3',
    'ext4',
    'btrfs',
    'xfs',
    'vfat',
    'exfat',
    'f2fs',
    'nfs',
    'nfs4',
    'cifs',
    'fuse.sshfs',
    'zfs',
    'ntfs',
    'ntfs3',
    'overlay',
}


@command('LVOLFS', 'LIST_VOLUME_FREE_SPACE', 'show free space on mounted volumes')
def cmd_lvolfs(ctx: Ctx) -> int:
    p = parse(ctx, {'-A': 'flag'}, 'LVOLFS [-A]')
    rows = []
    seen = set()
    try:
        mounts = open('/proc/mounts').read().splitlines()
    except OSError:
        mounts = ['/ / ext4 rw 0 0']
    for line in mounts:
        parts = line.split()
        if len(parts) < 3:
            continue
        dev, mnt, fstype = parts[0], parts[1].replace('\\040', ' '), parts[2]
        if fstype not in _REAL_FS and not p.has('A'):
            continue
        try:
            sv = os.statvfs(mnt)
        except OSError:
            continue
        key = (sv.f_blocks, sv.f_bfree, dev)
        if key in seen or sv.f_blocks == 0:
            continue
        seen.add(key)
        total = sv.f_blocks * sv.f_frsize
        free = sv.f_bavail * sv.f_frsize
        used_pct = 100 * (total - sv.f_bfree * sv.f_frsize) // total if total else 0
        rows.append((free, total, used_pct, mnt))
    ctx.stdout.write(f'{"Free":>9} {"Total":>9} {"Used":>5}  Volume\n')
    for free, total, pct, mnt in rows:
        ctx.stdout.write(
            f'{_size(free):>9} {_size(total):>9} {pct:>4}%  '
            f'{ctx.show(mnt) if mnt.startswith(f"{names.NET_MOUNTS}/") else mnt}\n'
        )
    return OK


def _size(n: int) -> str:
    for unit in ('B', 'K', 'M', 'G', 'T'):
        if n < 1024 or unit == 'T':
            return f'{n:.0f}{unit}' if unit == 'B' else f'{n:.1f}{unit}'
        n /= 1024  # type: ignore[assignment]
    return str(n)  # pragma: no cover
