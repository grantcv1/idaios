"""Commands that list, copy, move, create and delete objects."""

from __future__ import annotations

import grp
import os
import pwd
import shutil
import stat
import time
from collections.abc import Callable

from ... import volumes
from ...bak import deleted
from .. import archives, dirtypes, filetypes, names, versions, wild
from ..node import catalogue, local_node
from ..opts import QUERY, Parsed, parse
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
                # of gate.v/-1 the name is gate.v, and not -1
                named = m.path if versions.is_named(m.path) else m.shown
                shown = wild.derive(target.raw, named, m.tags)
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
            out.append((m, names.writable(tpath, shown), shown))
    return out


#: For the commands that delete or replace: don't keep it for RBAK.
GOOD = {'-NKEEP': 'flag'}


class Keeper:
    """Deletes and replaces objects for a command, and keeps them for RBAK if it can.  If it
    can't, it asks.  The answers are those of :func:`confirm`."""

    def __init__(self, ctx: Ctx, p: Parsed) -> None:
        self.ctx, self.by = ctx, ctx.name.upper()
        self.good = p.has('NKEEP')
        self.sure = p.query_mode() == 'NQ'
        self.store = deleted.Store(names.home_to_use()[0])
        self.kept = False

    def delete(self, path: str, shown: str) -> str:
        names.writable(path, shown)
        ans = self._delete(path, shown)
        if ans == 'y' and filetypes.set_in(path):
            _keep_type(self.ctx, '', path, shown, True)
        return ans

    def _delete(self, path: str, shown: str) -> str:
        if self.good or self.store.holds(path):
            deleted.remove(path)
            return 'y'
        try:
            self.store.take(path, self.by)
            self.kept = True
        except deleted.CannotKeep as exc:
            ans = self._for_good(shown, exc, 'Delete')
            if ans == 'y':
                deleted.remove(path)
            return ans
        return 'y'

    def replace(
        self,
        path: str,
        shown: str,
        do: Callable[[], object],
        new: str = '',
        *,
        over: bool = False,
        part: deleted.Part | None = None,
    ) -> str:
        """Do what puts ``new`` in the place of ``path``, if anything is there."""
        names.writable(path, shown)
        if self.good:
            do()
            return 'y'
        try:
            with self.store.replacing(path, self.by, new, over=over, part=part):
                do()
        except deleted.CannotKeep as exc:
            ans = self._for_good(shown, exc, 'Replace')
            if ans == 'y':
                do()
            return ans
        return 'y'

    def _for_good(self, shown: str, why: Exception, verb: str) -> str:
        if self.sure:
            self.ctx.err(f'"{shown}" - not kept for RBAK: {why}')
            return 'y'
        ans = self.ctx.query(f'"{shown}" can\'t be kept: {why}.  {verb} it for good ?')
        if ans == 'g':
            self.sure = True
            return 'y'
        return ans

    def say_if_full(self) -> None:
        """Somebody who deletes to make room has to know that it made none."""
        if self.kept and deleted.free(self.store.path) < deleted.room(self.store.path):
            self.ctx.err(
                'the disk is nearly full, and what you delete still takes room.  '
                'DLT ~/user_data/deleted frees it'
            )


def _marks_first(todo: list[tuple[wild.Match, str, str]]) -> list[tuple[wild.Match, str, str]]:
    """If an index.type goes along, it goes ahead of the files that have a line in it: they
    would make one where they go, and it would find its place taken."""
    return sorted(todo, key=lambda pair: os.path.basename(pair[0].path) != dirtypes.MARK)


def _keep_type(ctx: Ctx, said: str, target: str, shown: str, was_there: bool) -> None:
    """The type that was set for a file goes where the file went."""
    try:
        filetypes.carry(said, target, was_there)
    except OSError as exc:
        ctx.err(f'"{shown}" - its type is not kept: {exc.strerror.lower()}')


def _local_path(path: str, arg: str) -> str:
    if path == names.NET_ROOT:
        raise ShellError(f'"{arg}" - the network root is not a file')
    return path


# --------------------------------------------------------------------------
# LD


def _rights(path: str, st: os.stat_result) -> str:
    if archives.holds(path):
        return '--r-' + ('x' if st.st_mode & stat.S_IXUSR else '-')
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


def _blocks(path: str, st: os.stat_result) -> int:
    """The disk space of an object, in 1K blocks.  Of one in an archive: what it will take."""
    if archives.holds(path):
        return (st.st_size + 1023) // 1024 if stat.S_ISREG(st.st_mode) else 0
    return (st.st_blocks * 512 + 1023) // 1024


#: LD's columns, from the left: heading, whether it is set to the right, the options
#: that show it, and its value.
_LD_COLUMNS: list[tuple[str, bool, tuple[str, ...], Callable[[str, os.stat_result], str]]] = [
    ('type', False, ('A', 'ST'), filetypes.Look({}).word),  # LD puts in one with your types
    ('blocks', True, ('A', 'BL'), lambda path, st: str(_blocks(path, st))),
    ('length', True, ('A', 'LEN'), lambda path, st: str(st.st_size)),
    ('rights', False, ('A', 'R'), _rights),
    ('changed', False, ('D', 'DTC'), lambda path, st: _when(st.st_ctime)),
    ('modified', False, ('A', 'D', 'DTM'), lambda path, st: _when(st.st_mtime)),
    ('used', False, ('D', 'DTU'), lambda path, st: _when(st.st_atime)),
]

#: (name shown, path) of an object
_Entry = tuple[str, str]


@command('LD', 'LIST_DIRECTORY', 'list what is in a directory')
def cmd_ld(ctx: Ctx) -> int:
    p = parse(
        ctx,
        _LD_SPEC,
        'LD [pathname ...] [-A] [-DTM] [-LEN] [-BL] [-ST] [-R] [-LD|-LF|-LL] [-C] [-W n]',
    )
    header = not p.has('NHD', 'C')
    groups, status = _ld_groups(ctx, p, header)
    kinds = {k for k in ('LD', 'LF', 'LL') if p.has(k)} or {'LD', 'LF', 'LL'}
    for i, (directory, entries) in enumerate(groups):
        entries = [e for e in entries if _ld_kind(e[1]) in kinds]
        if not p.has('NSN'):
            entries.sort(key=lambda e: e[0])
        if i:
            ctx.stdout.write('\n')
        if header and directory is not None:
            ctx.stdout.write(f'Directory "{ctx.show(directory)}":\n\n')
        _ld_list(ctx, p, entries, header, directory)
    return status


def _ld_kind(path: str) -> str:
    """The option of LD that asks for this kind of object."""
    if os.path.islink(path):
        return 'LL'
    return 'LD' if os.path.isdir(path) else 'LF'


def _ld_groups(
    ctx: Ctx, p: Parsed, header: bool
) -> tuple[list[tuple[str | None, list[_Entry]]], int]:
    """What to list: each directory with its entries, after the objects that were
    named themselves (their directory is None).  Also the status."""
    ignore_case = ctx.shell.ignore_case
    if not p.rest:
        return [(ctx.shell.cwd, _dir_entries(ctx.shell.cwd, ignore_case))], OK
    groups: list[tuple[str | None, list[_Entry]]] = []
    named: list[_Entry] = []
    status = OK
    for a in p.rest:
        try:
            matches = ctx.expand(a, must_exist=False, read=False)
        except ShellError as exc:
            ctx.err(str(exc))
            status = ERROR
            continue
        if a.wild and not matches:
            if not p.has('NWARN'):
                ctx.err(f'"{a}" - no match')
            status = WARNING
            continue
        # -ENT lists a directory itself.  So does a wildcard, unless -DI is given.
        look_inside = not p.has('ENT') and (not a.wild or p.has('DI'))
        for m in matches:
            if m.path == names.NET_ROOT:
                _list_network(ctx, header)
                continue
            if not a.wild and not p.has('ENT'):
                m.path = names.follow(m.path)
            linked = a.wild and os.path.islink(m.path)
            place = m.path if a.wild or not look_inside else _unpacked(ctx, m.path)
            if look_inside and os.path.isdir(place) and not linked:
                groups.append((place, _dir_entries(place, ignore_case)))
            elif os.path.lexists(m.path):
                named.append((m.shown, m.path))
            else:
                ctx.err(f'"{m.shown}" - name not found')
                status = ERROR
    return ([(None, named)] if named else []) + groups, status


def _unpacked(ctx: Ctx, path: str) -> str:
    """The directory in an archive.  If that can't be read, the file is there all the same."""
    try:
        return names.inside(path)
    except names.NameError_ as exc:
        ctx.err(str(exc))
        return path


def _say_left_out(ctx: Ctx, directory: str | None) -> None:
    n = archives.left_out(directory) if directory else 0
    if n:
        what = '1 name is' if n == 1 else f'{n} names are'
        ctx.err(f'"{ctx.show(directory)}" - {what} left out: a device, or what leads elsewhere')


def _ld_list(
    ctx: Ctx, p: Parsed, entries: list[_Entry], header: bool, directory: str | None
) -> None:
    """One directory's entries, in the form the options ask for, and how many there are."""
    columns = [c for c in _LD_COLUMNS if p.has(*c[2])]
    if p.has('A', 'ST'):
        look = filetypes.Look(dirtypes.types_in(names.home_to_use()[0]))
        columns[0] = (*columns[0][:3], look.word)
    links = p.has('A', 'LT')
    blocks = 0
    if columns or links:
        blocks = _ld_table(ctx, entries, columns, links, header)
    elif p.has('C'):
        ctx.stdout.write(''.join(f'{name}\n' for name, _ in entries))
    else:
        width = p.int('W') or shutil.get_terminal_size().columns
        for line in _columns([name for name, _ in entries], width, p.has('SC')):
            ctx.stdout.write(line + '\n')
    if not header:
        return
    n = len(entries)
    if not n and not (columns or links):
        _say_left_out(ctx, directory)
        ctx.stdout.write('0 entries.\n')
        return
    _say_left_out(ctx, directory)
    total = f'{n} {"entry" if n == 1 else "entries"}{" listed" if directory is None else ""}'
    used = f', {blocks} blocks used' if p.has('A', 'BL') else ''
    ctx.stdout.write(f'\n{total}{used}.\n')


def _ld_table(ctx: Ctx, entries: list[_Entry], columns: list, links: bool, header: bool) -> int:
    """A line for each entry.  Returns the blocks they use."""
    rows, blocks = [], 0
    for name, path in entries:
        try:
            st = os.lstat(path)
        except OSError as exc:
            ctx.err(f'"{name}" - {exc.strerror.lower()}')
            continue
        blocks += _blocks(path, st)
        if links and stat.S_ISLNK(st.st_mode):
            try:
                name += ' -> ' + names.leads_to(path)
            except OSError:
                pass  # gone this moment: the name alone will do
        rows.append(([value(path, st) for *_, value in columns], name))
    # As wide as the widest entry, so that a huge file doesn't push its row out of line.
    widths = [
        max(len(c[0]), *(len(cells[i]) for cells, _ in rows), 0) for i, c in enumerate(columns)
    ]

    def line(cells: list[str], name: str) -> str:
        set_out = [
            cell.rjust(w) if to_right else cell.ljust(w)
            for cell, w, (_, to_right, *_) in zip(cells, widths, columns)
        ]
        return '  '.join([*set_out, name])

    if header:
        ctx.stdout.write(line([c[0] for c in columns], 'name').rstrip() + '\n\n')
    for cells, name in rows:
        ctx.stdout.write(line(cells, name) + '\n')
    return blocks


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
                ctx.err(f'"{m.shown}" - {names.why_not(m.path, exc.strerror.lower())}')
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
    p = parse(ctx, {'-TYPE': 'value'}, 'CRD pathname ... [-TYPE type_name]')
    if not p.rest:
        raise ShellError('needs a directory name')
    kind, st = p.get('TYPE'), OK
    if kind is not None:
        home, off = names.home_to_use()
        if kind not in dirtypes.types_in(home):
            raise ShellError(f'"{kind}" - no such type{off and f": {off}"}.  LTY lists them')
    for a in p.rest:
        path = ctx.target(a)
        try:
            os.mkdir(path)
            if kind is not None:
                with open(os.path.join(path, dirtypes.MARK), 'w', encoding='utf-8') as f:
                    f.write(f'{kind}\n')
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
        path = ctx.target(a)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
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
    p = parse(
        ctx,
        {'-R': 'flag'} | GOOD,
        'CRL link_name resolution [link_name resolution ...] [-R] [-NKEEP]',
    )
    keeper = Keeper(ctx, p)
    if len(p.rest) < 2 or len(p.rest) % 2:
        raise ShellError('needs pairs of names: link_name resolution')
    st = OK
    for k in range(0, len(p.rest), 2):
        link, res = p.rest[k], p.rest[k + 1]
        if names.web_address(link):
            ctx.err(f'"{link}" - the name of the link comes first, and then the address')
            st = ERROR
            continue
        lpath = ctx.target(link, new_link=True)
        target = names.drive_path(names.file_name(str(res)) or str(res))
        if target.startswith(('//', '~', '/SYS')) or names.is_user_name(target):
            typed, target = target, archives.outer(ctx.path(target))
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

        def make(lpath: str = lpath, target: str = target) -> None:
            _unlink_if_there(lpath)
            os.symlink(target, lpath)

        ans = keeper.replace(lpath, link, make)
        if ans == 'q':
            break
    return st


# --------------------------------------------------------------------------
# copy and move


def _unlink_if_there(path: str) -> None:
    if os.path.lexists(path):
        os.unlink(path)


def _check_target(ctx: Ctx, tpath: str, shown: str, replace: bool) -> bool:
    if os.path.lexists(tpath) and not replace:
        ctx.err(f'"{shown}" - name already exists (use -R to replace)')
        return False
    return True


@command('CPF', 'COPY_FILE', 'copy files')
def cmd_cpf(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-R': 'flag', '-PDT': 'flag', '-L': 'flag', '-C': 'flag'} | QUERY | GOOD,
        'CPF source target [source target ...] [-R] [-PDT] [-L] [-NKEEP]',
    )
    keeper = Keeper(ctx, p)
    if not p.rest:
        raise ShellError('needs a source and a target')
    st = OK
    for m, tpath, shown in _marks_first(pairs(ctx, p.rest)):
        if os.path.isdir(m.path):
            ctx.err(f'"{m.shown}" - is a directory (use CPT to copy a tree)')
            st = ERROR
            continue
        if not os.path.exists(m.path):
            web = 'is a link to a web page (use CPL to copy the link)'
            ctx.err(f'"{m.shown}" - {web if names.web_link(m.path) else "name not found"}')
            st = ERROR
            continue
        if os.path.abspath(m.path) == os.path.abspath(tpath):
            ctx.err(f'"{m.shown}" - source and target are the same')
            st = ERROR
            continue
        if not _check_target(ctx, tpath, shown, p.has('R', 'C')):
            st = ERROR
            continue

        def copy(source: str = m.path, tpath: str = tpath) -> None:
            if p.has('PDT'):
                shutil.copy2(source, tpath)
            else:
                shutil.copyfile(source, tpath)
                shutil.copymode(source, tpath)
            archives.copied(source, tpath)

        said, was_there = filetypes.set_in(m.path), os.path.lexists(tpath)
        ans = keeper.replace(tpath, shown, copy, m.path, over=True)
        if ans == 'q':
            break
        if ans != 'y':
            continue
        _keep_type(ctx, said, tpath, shown, was_there)
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" copied to "{shown}".\n')
    return st


def copy_tree(ctx: Ctx, p: Parsed, keeper: Keeper, source: str, target: str) -> None:
    """For CPT and UNCOMPRESS, also over a directory that is there."""
    part = keeper.store.part(target, keeper.by)

    def copy_one(src: str, dst: str) -> str:
        newer = os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src)
        if p.has('DU') and newer:
            return dst
        ans = keeper.replace(
            dst, ctx.show(dst), lambda: copy_file(src, dst), src, over=True, part=part
        )
        if ans == 'q':
            raise ShellError(f'stopped at "{ctx.show(dst)}"')
        if ans == 'y' and p.has('L', 'LF'):
            ctx.stdout.write(f'"{archives.outer(src)}" copied.\n')
        return dst

    def copy_file(src: str, dst: str) -> None:
        shutil.copy2(src, dst)
        archives.copied(src, dst)

    names.unpack([source], deep=True)
    shutil.copytree(source, target, symlinks=True, copy_function=copy_one, dirs_exist_ok=True)
    archives.copied(source, target)
    _say_left_out(ctx, source)


@command('CPT', 'COPY_TREE', 'copy a directory tree')
def cmd_cpt(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-R': 'flag', '-DU': 'flag', '-L': 'flag', '-LD': 'flag', '-LF': 'flag', '-MS': 'flag'}
        | QUERY
        | GOOD,
        'CPT source target [-R] [-DU] [-L] [-NKEEP]',
    )
    keeper = Keeper(ctx, p)

    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        m.path = names.inside(m.path)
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
        copy_tree(ctx, p, keeper, m.path, tpath)
        if p.has('L', 'LD', 'LF'):
            ctx.stdout.write(f'Tree "{m.shown}" copied to "{shown}".\n')
    return st


@command('MVF', 'MOVE_FILE', 'move files to another directory or volume')
def cmd_mvf(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-R': 'flag', '-L': 'flag'} | QUERY | GOOD,
        'MVF source target [source target ...] [-R] [-L] [-NKEEP]',
    )
    keeper = Keeper(ctx, p)
    if not p.rest:
        raise ShellError('needs a source and a target')
    st = OK
    for m, tpath, shown in _marks_first(pairs(ctx, p.rest)):
        if not os.path.lexists(m.path):
            ctx.err(f'"{m.shown}" - name not found')
            st = ERROR
            continue
        names.writable(m.path, m.shown)
        if not _check_target(ctx, tpath, shown, p.has('R')):
            st = ERROR
            continue
        if os.path.isdir(tpath) and not os.path.islink(tpath):
            ctx.err(f'"{shown}" - is a directory')
            st = ERROR
            continue
        renaming = versions.Renaming(m.path)
        said, was_there = filetypes.set_in(m.path), os.path.lexists(tpath)
        ans = keeper.replace(
            tpath,
            shown,
            lambda source=m.path, target=tpath: shutil.move(source, target),
            m.path,
        )
        if ans == 'q':
            break
        if ans != 'y':
            continue
        _keep_type(ctx, said, tpath, shown, was_there)
        if said and not os.path.lexists(m.path):
            _keep_type(ctx, '', m.path, m.shown, True)
        if problem := renaming.done(tpath):
            ctx.err(f'"{shown}" - {problem}')
            st = ERROR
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
        names.writable(m.path, m.shown)
        if os.path.dirname(tpath) != os.path.dirname(m.path):
            # A bare new leaf name stays in the old name's directory.
            leaf = shown.rstrip('/')
            if '/' in leaf or leaf.startswith(('~', '\\')):
                ctx.err(f'"{shown}" - CHN renames in place; use MVF to move')
                st = ERROR
                continue
            tpath = os.path.join(os.path.dirname(m.path), leaf)
        if os.path.lexists(tpath):
            ctx.err(f'"{shown}" - name already exists')
            st = ERROR
            continue
        renaming = versions.Renaming(m.path)
        said = filetypes.set_in(m.path)
        os.rename(m.path, tpath)
        if said:
            _keep_type(ctx, said, tpath, shown, False)
            _keep_type(ctx, '', m.path, m.shown, True)
        if problem := renaming.done(tpath):
            ctx.err(f'"{shown}" - {problem}')
            st = ERROR
        if p.has('L'):
            ctx.stdout.write(f'"{m.shown}" renamed to "{shown}".\n')
    return st


@command('CPL', 'COPY_LINK', 'copy a link itself, not what it points to')
def cmd_cpl(ctx: Ctx) -> int:
    p = parse(ctx, {'-R': 'flag'} | GOOD, 'CPL source_link target [-R] [-NKEEP]')
    keeper = Keeper(ctx, p)
    st = OK
    for m, tpath, shown in pairs(ctx, p.rest):
        if not os.path.islink(m.path):
            ctx.err(f'"{m.shown}" - not a link')
            st = ERROR
            continue
        if not _check_target(ctx, tpath, shown, p.has('R')):
            st = ERROR
            continue

        def copy(source: str = m.path, tpath: str = tpath) -> None:
            _unlink_if_there(tpath)
            os.symlink(os.readlink(source), tpath)

        if keeper.replace(tpath, shown, copy) == 'q':
            break
    return st


# --------------------------------------------------------------------------
# delete


@command('DLF', 'DELETE_FILE', 'delete files')
def cmd_dlf(ctx: Ctx) -> int:
    p = parse(
        ctx, {'-L': 'flag'} | QUERY | GOOD, 'DLF pathname ... [-NQ | -QA | -QW] [-L] [-NKEEP]'
    )
    if not p.rest:
        raise ShellError('needs a file name')
    mode = p.query_mode('QW')
    keeper = Keeper(ctx, p)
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
        if ans == 'y':
            ans = keeper.delete(m.path, m.shown)
        if ans == 'q':
            break
        if ans == 'y' and p.has('L'):
            ctx.stdout.write(f'"{m.shown}" deleted.\n')
    keeper.say_if_full()
    return st


@command('DLL', 'DELETE_LINK', 'delete links (never what they point to)')
def cmd_dll(ctx: Ctx) -> int:
    p = parse(ctx, {'-L': 'flag'} | QUERY | GOOD, 'DLL link_name ... [-L] [-NKEEP]')
    if not p.rest:
        raise ShellError('needs a link name')
    mode = p.query_mode('QW')
    keeper = Keeper(ctx, p)
    state: dict = {}
    st = OK
    for m, from_wild in expand_all(ctx, p.rest):
        if not os.path.islink(m.path):
            ctx.err(f'"{m.shown}" - not a link')
            st = ERROR
            continue
        ans = confirm(ctx, mode, from_wild, f'Delete link "{m.shown}"', state)
        if ans == 'y':
            ans = keeper.delete(m.path, m.shown)
        if ans == 'q':
            break
        if ans == 'y' and p.has('L'):
            ctx.stdout.write(f'"{m.shown}" deleted.\n')
    return st


@command('DLT', 'DELETE_TREE', 'delete a directory and everything in it')
def cmd_dlt(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {'-L': 'flag', '-LD': 'flag', '-LF': 'flag', '-F': 'flag'} | QUERY | GOOD,
        'DLT pathname ... [-L] [-NQ | -QA | -QW] [-NKEEP]',
    )
    if not p.rest:
        raise ShellError('needs a directory name')
    mode = p.query_mode('QW')
    keeper = Keeper(ctx, p)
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
        volume = volumes.holds(m.path)
        if volume:
            ctx.err(
                f'"{m.shown}" - a volume is mounted as "{ctx.show(volume)}": DMTVOL dismounts it'
            )
            st = ERROR
            continue
        ans = confirm(ctx, mode, from_wild, f'Delete tree "{m.shown}"', state)
        gone = _tree_lines(p, m.path) if ans == 'y' else []
        if ans == 'y':
            ans = keeper.delete(m.path, m.shown)
        if ans == 'q':
            break
        if ans == 'y':
            ctx.stdout.write(''.join(gone))
    keeper.say_if_full()
    return st


def _tree_lines(p: Parsed, top: str) -> list[str]:
    """What DLT -L, -LF and -LD list: the objects in a tree, each before its directory."""
    if not p.has('L', 'LF', 'LD') or os.path.islink(top) or not os.path.isdir(top):
        return []
    lines = []
    for root, _, files in os.walk(top, topdown=False):
        if p.has('L', 'LF'):
            lines += [f'"{os.path.join(root, f)}" deleted.\n' for f in files]
        if p.has('L', 'LD'):
            lines.append(f'"{root}" deleted.\n')
    return lines


# --------------------------------------------------------------------------
# ACL (display), LVOLFS


def _acl_rights(bits: int) -> str:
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
    mode = st.st_mode
    ctx.stdout.write(f'Acl for "{ctx.show(path)}":\n')
    ctx.stdout.write(f'  {user + ".%.%":<24}p{_acl_rights(mode >> 6)}\n')
    ctx.stdout.write(f'  {"%." + group + ".%":<24} {_acl_rights(mode >> 3)}\n')
    ctx.stdout.write(f'  {"%.%.%":<24} {_acl_rights(mode)}\n')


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


_EDACL_USAGE = 'EDACL [-L] [-A | -AR | -C | -DR sid rights] [-D sid] [-DIR | -FILE] pathname ...'


def _edacl_commands(args: list[Arg]) -> tuple[list[tuple[str, list[str]]], list[Arg]]:
    """EDACL's commands, each with its sid and rights, and the other arguments."""
    todo: list[tuple[str, list[str]]] = []
    left: list[Arg] = []
    i = 0
    while i < len(args):
        op = args[i].upper()
        count = _EDACL.get(op)
        if count is None:
            left.append(args[i])
            i += 1
            continue
        words = [str(a) for a in args[i + 1 : i + 1 + count]]
        if len(words) < count:
            wanted = 'a sid and rights' if count == 2 else 'a sid'
            raise ShellError(f'{op} needs {wanted}.  Usage: {_EDACL_USAGE}')
        todo.append((op, words))
        i += 1 + count
    return todo or [('-L', [])], left


def _edited(st: os.stat_result, todo: list[tuple[str, list[str]]]) -> int:
    """An object's permissions after all of EDACL's commands."""
    isdir = stat.S_ISDIR(st.st_mode)
    mode = stat.S_IMODE(st.st_mode)
    for op, words in todo:
        if op == '-L':
            continue
        at = _entry(words[0], st)
        now = mode >> at & 7
        bits = _bits(words[1], isdir) if len(words) == 2 else 0
        if bits is None:
            raise ShellError(f'"{words[1]}" - not rights for a {"directory" if isdir else "file"}')
        if op == '-A' and now:
            raise ShellError(f'"{words[0]}" has an entry already.  -C changes it, -AR adds to it')
        if op == '-C' and not now:
            raise ShellError(f'"{words[0]}" has no entry.  -A adds one')
        if op == '-AR':
            bits |= now
        elif op in ('-DR', '-DF'):
            bits = now & ~bits
        mode = mode & ~(7 << at) | bits << at
    return mode


@command('EDACL', 'EDIT_ACCESS_CONTROL_LIST', 'change who may do what to an object')
def cmd_edacl(ctx: Ctx) -> int:
    todo, ctx.args = _edacl_commands(ctx.args)
    p = parse(ctx, {'-DIR': 'flag', '-FILE': 'flag', **QUERY}, _EDACL_USAGE)
    if not p.rest:
        raise ShellError(f'needs a pathname.  Usage: {_EDACL_USAGE}')
    for _, words in todo:
        if len(words) == 2 and _bits(words[1], True) is None and _bits(words[1], False) is None:
            raise ShellError(f'"{words[1]}" - not rights.  HELP EDACL lists them')
    show = any(op == '-L' for op, _ in todo)
    changes = any(op != '-L' for op, _ in todo)
    state: dict = {}
    result = OK
    for m, from_wild in expand_all(ctx, p.rest):
        if changes:
            names.writable(m.path, m.shown)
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
                mode = _edited(st, todo)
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
    for mnt, m in volumes.mounts().items():
        if m.kind not in _REAL_FS and not m.drive and not p.has('A'):
            continue
        try:
            sv = os.statvfs(names.reach(mnt))
        except names.NameError_ as exc:
            ctx.err(str(exc))
            continue
        except OSError:
            continue
        key = (sv.f_blocks, sv.f_bfree, m.source)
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
            f'{ctx.show(mnt) if mnt.startswith(f"{names.NET_MOUNTS}/") else names.drive_name(mnt)}\n'
        )
    return OK


def _size(n: int) -> str:
    for unit in ('B', 'K', 'M', 'G', 'T'):
        if n < 1024 or unit == 'T':
            return f'{n:.0f}{unit}' if unit == 'B' else f'{n:.1f}{unit}'
        n /= 1024  # type: ignore[assignment]
    return str(n)  # pragma: no cover
