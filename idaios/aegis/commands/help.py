"""HELP: show help pages.

Help pages are plain text files named ``NAME.HLP``.  IdaiOS's own pages are
in ``/SYS/HELP``; you can add your own there, or in ``~/user_data/help``,
which is searched first so a page of yours can replace one of ours.

Topics ignore case (``help ld`` finds ``LD.HLP``); file names themselves
stay case-sensitive on disk.  A command's full name works too:
``help list_directory`` shows ``LD.HLP``.

When there is no page, HELP falls back to the Linux manual: ``help docker``
shows ``man docker`` as plain text (no pager, no bold or underline codes).

``help -search words`` finds pages by what they say (an extension).

In a shell pad the page opens in the DM's help window; the DM's own HELP
command (``wm.py``) uses the same functions.
"""

from __future__ import annotations

import base64
import math
import os
import re
import shutil
import subprocess
import tempfile
import textwrap

from ... import SYS_DIR
from .. import dmnames, names
from ..shell import COMMANDS, FALSE, OK, Ctx, ShellError, command


def help_dirs() -> list[str]:
    home = os.path.expanduser('~')
    return [os.path.join(home, 'user_data', 'help'), str(SYS_DIR / 'HELP')]


def topics() -> dict[str, str]:
    """Map each topic (upper case) to its file; earlier directories win."""
    found: dict[str, str] = {}
    for d in help_dirs():
        try:
            entries = sorted(os.listdir(d))
        except OSError:
            continue
        for e in entries:
            stem, dot, ext = e.rpartition('.')
            if dot and ext.upper() == 'HLP':
                found.setdefault(stem.upper(), os.path.join(d, e))
    return found


def find_page(topic: str) -> str | None:
    t = topic.upper()
    pages = topics()
    if t in pages:
        return pages[t]
    info = COMMANDS.get(t)
    if info is not None and info.name in pages:
        return pages[info.name]
    if dmnames.moved(t) in pages:
        return pages[dmnames.moved(t)]
    if t.endswith('OFF') and t[:-3] + 'ON' in pages:  # EOFF -> EON.HLP
        return pages[t[:-3] + 'ON']
    return None


def dm_entries() -> dict[str, str]:
    """What DM_COMMANDS.HLP says about each DM command."""
    path = topics().get('DM_COMMANDS')
    if path is None:
        return {}
    found: dict[str, str] = {}
    name = ''
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'  (?:\[point\] )?(=|[A-Z]+)(?=[/ \n])', line)
            if m and (line[2:3] != '[' or m[1] == 'DR'):
                name = m[1]
                found[name] = line
            elif name and line.startswith('      '):
                found[name] += line
            elif not line.strip() or not line.startswith(' '):
                name = ''
    return found


def dm_page(topic: str) -> str | None:
    """A page for one DM command, for those that have none of their own."""
    entry = dm_entries().get(topic.upper())
    if entry is None:
        return None
    head = f'{topic.upper()} (a DM command)'
    text = f'{head}{"IdaiOS help":>{71 - len(head)}}\n\n{entry}\n'
    if shutil.which(topic.lower()):
        text += f'Linux has a program of this name too: man {topic.lower()}\n\n'
    return text + 'Type DM commands on the DM line (CMD, F1).\n\nSee also: DM_COMMANDS, DM_KEYS\n'


def legend(topic: str) -> str:
    """What the help window is called: its page's file, as on the Apollo."""
    page = find_page(topic) or (
        topics().get('DM_COMMANDS') if topic.upper() in dm_entries() else None
    )
    if page is None:
        return f'Help: {topic}'  # several pages, a search or a Linux manual page
    if os.path.dirname(page) == str(SYS_DIR / 'HELP'):
        return f'/sys/help/{os.path.basename(page).lower()}'
    return names.to_aegis(page)


def page_text(topic: str) -> str | None:
    page = find_page(topic)
    if page is None:
        return dm_page(topic)
    with open(page, encoding='utf-8', errors='replace') as f:
        return f.read().rstrip('\n') + '\n'


_OVERSTRIKE = re.compile(r'.\x08')
_SGR = re.compile(r'\x1b\[[0-9;]*m')


def plain_text(text: str) -> str:
    """Strip man's bold/underline overstrikes and colour codes."""
    return _SGR.sub('', _OVERSTRIKE.sub('', text))


def man_page(topic: str, width: int = 80) -> str | None:
    """The Linux manual page for ``topic`` as plain text, or None."""
    man = shutil.which('man')
    if man is None:
        return None
    env = os.environ.copy()
    env.update(
        {
            'MANPAGER': 'cat',
            'PAGER': 'cat',
            'MANWIDTH': str(max(40, min(width, 200))),
            'GROFF_NO_SGR': '1',
        }
    )
    env.pop('MAN_KEEP_FORMATTING', None)
    names_ = [topic, topic.lower()] if topic != topic.lower() else [topic]
    for name in names_:
        try:
            r = subprocess.run(
                [man, name], env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        out = r.stdout.decode('utf-8', 'replace')
        if 'system has been minimized' in out:  # Ubuntu's stand-in for man
            return None
        if r.returncode == 0 and out.strip():
            return plain_text(out)
    return None


def is_extension(topic: str) -> bool:
    """Is this whole command IdaiOS's own?  Its page says so on the first line."""
    text = page_text(topic) or ''
    return text.partition('\n')[0].endswith('Aegis extension')


def commands_text() -> str:
    seen = set()
    rows = []
    for key in sorted(COMMANDS):
        info = COMMANDS[key]
        if info.name in seen or not info.summary:
            continue
        seen.add(info.name)
        long = f'({info.long})' if info.long != info.name else ''
        mark = '[ext] ' if is_extension(info.name) else ''
        rows.append(f'  {info.name:<9}{long:<26}{mark}{info.summary}')
    return (
        'IdaiOS Aegis commands.  Type HELP name for more on any of them.\n'
        '[ext] marks commands that Aegis did not have (HELP EXTENSIONS).\n\n'
        + '\n'.join(rows)
        + '\n'
        "\nHELP DM_COMMANDS lists the Display Manager's commands, such as CV and CE.\n"
        'They are for the DM line (CMD, F1).  At the $ prompt put XDMC in front: xdmc cv name\n'
        '\nAnything else you type is looked up on the command search rules (CSR)\n'
        'and run as a Linux program.\n'
    )


def topics_text() -> str:
    names_ = sorted(topics())
    width = max(map(len, names_)) + 2 if names_ else 10
    per = max(1, 72 // width)
    rows = [
        '  ' + ''.join(n.lower().ljust(width) for n in names_[i : i + per]).rstrip()
        for i in range(0, len(names_), per)
    ]
    return 'Help topics:\n\n' + '\n'.join(rows) + '\n'


def help_text(wanted: list[str], width: int = 80) -> tuple[str, list[str]]:
    """The pages for these topics, one after another, and the topics that have none."""
    pages, missing = [], []
    for t in wanted:
        up = t.upper()
        text = (
            commands_text()
            if up == 'COMMANDS'
            else topics_text()
            if up == 'TOPICS'
            else page_text(t) or man_page(t, width)
        )
        if text is None:
            missing.append(t)
        else:
            pages.append(text.rstrip('\n') + '\n')
    return ('\n' + '-' * 72 + '\n\n').join(pages), missing


# --------------------------------------------------------------- searching
_WORD = re.compile(r'[a-z0-9_]+')
#: Words that say nothing about what is wanted.
_SMALL = set(
    'a all an and any are as at be by can do does for from get how i if in into is it its me my of on or '
    'over so that the their them then there this to up use used want what when where which who why will '
    'with you your'.split()
)


def _stem(word: str) -> str:
    """rename, renames, renaming and renamed are one word to a search."""
    for end in ('ing', 'ies', 'ied', 'es', 'ed', 's', 'e', 'y'):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith('ss'):
            word = word[: -len(end)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] else word


def _stems(text: str) -> list[str]:
    return [_stem(w) for w in _WORD.findall(text.lower())]


def search(words: str, most: int = 6) -> list[tuple[str, str, str]]:
    """The pages that best fit some words: (topic, summary, a line that fits)."""
    wanted = list(dict.fromkeys(_stem(w) for w in _WORD.findall(words.lower()) if w not in _SMALL))
    if not wanted:
        return []
    found = []
    for topic, path in topics().items():
        if topic == 'EXTENSIONS' and 'extension' not in wanted:
            continue  # it names every page, so it would always fit
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        info = COMMANDS.get(topic)
        body = [ln for ln in lines[1:] if ln.strip()]
        about = (
            info.summary
            if info and info.name == topic and info.summary
            else (body[0].strip() if body else '')
        )
        head = _stems(
            re.sub(r'\s{3,}.*', '', lines[0] if lines else '').replace('_', ' ')
        ) + _stems(topic)
        found.append(
            (
                topic,
                about,
                body,
                head,
                _stems(about) + _stems(body[0] if body else ''),
                _stems(' '.join(body)),
            )
        )
    rare = {
        w: math.log(1 + len(found) / (1 + sum(w in f[5] or w in f[3] for f in found))) ** 2
        for w in wanted
    }
    ranked = []
    for topic, about, body, head, first, text in found:
        score = sum(
            rare[w] * (6 * (w in head) + 4 * (w in first) + min(3, text.count(w))) for w in wanted
        )
        # A page with all of the words beats one that goes on about one of them.
        share = sum(w in head or w in text for w in wanted) / len(wanted)
        if score:
            line = max(
                body[1:],
                key=lambda ln: sum(rare[w] for w in set(_stems(ln)) & set(wanted)),
                default='',
            )
            line = (
                ''
                if not set(_stems(line)) & set(wanted)
                else textwrap.shorten(line, 64, placeholder=' ...')
            )
            ranked.append((score * share, topic, about, line))
    ranked.sort(key=lambda r: (-r[0], r[1]))
    return [r[1:] for r in ranked[:most] if r[0] >= ranked[0][0] / 8]


def search_text(words: str) -> str:
    hits = search(words)
    if not hits:
        return f'No help page has "{words}".\n'
    rows = []
    for topic, about, line in hits:
        rows.append(f'  {topic:<12}{about}')
        if line:
            rows.append(f'  {"":<14}{line}')
    return '\n'.join(rows) + '\n\nHELP and a name shows that page.\n'


# --------------------------------------------------------------- the help window
def _handover_dir() -> str:
    run = os.environ.get('XDG_RUNTIME_DIR', '')
    return run if os.path.isdir(run) and os.access(run, os.W_OK) else tempfile.gettempdir()


def is_handover(path: str) -> bool:
    """Is this a file that :func:`show` made for the DM to read and remove?"""
    return (
        os.path.basename(path).startswith('idaios-help-')
        and not os.path.islink(path)
        and os.path.dirname(path) in (_handover_dir(), tempfile.gettempdir())
    )


def write_handover(text: str) -> str:
    fd, path = tempfile.mkstemp(prefix='idaios-help-', dir=_handover_dir())
    with os.fdopen(fd, 'w', encoding='utf-8', errors='replace') as f:
        f.write(text)
    return path


def show(ctx: Ctx, text: str, title: str) -> None:
    """In a shell pad, open the help window.  Anywhere else, and when the
    output is redirected or piped, write the text."""
    try:
        screen = ctx.shell.under_dm and ctx.stdout.isatty()
    except ValueError:
        screen = False
    if screen and ctx.shell.remote:  # the DM is on another node: send it the page
        page = base64.b64encode(text.encode()).decode()
        ctx.shell.dm_note('help', re.sub(r'[^\w .+-]', '', title) + ';' + page)
        return
    if screen:
        try:
            path = write_handover(text)
        except OSError:
            pass  # no window for it then: print the page here
        else:
            safe = re.sub(r'[^\w .+-]', '', title)
            if ctx.shell.dm_command(f"help -file '{path}' '{safe}'"):
                return
    ctx.stdout.write(text)


def show_help(ctx: Ctx, topic: str) -> bool:
    text = page_text(topic)
    if text is None:
        return False
    show(ctx, text, topic.upper())
    return True


@command('HELP', 'HELP', 'show help for a command or topic')
def cmd_help(ctx: Ctx) -> int:
    args = [str(a) for a in ctx.args if a.upper() != '-HELP'] or ['HELP']
    if args[0].upper() in ('-SEARCH', '-S'):
        if len(args) == 1:
            raise ShellError('say what to look for: HELP -SEARCH rename files')
        ctx.stdout.write(search_text(' '.join(args[1:])))
        return OK if search(' '.join(args[1:])) else FALSE
    width = shutil.get_terminal_size().columns
    if ctx.shell.under_dm:
        width = min(width, 80)  # the help window is not the shell's own
    text, missing = help_text(args, width)
    if text:
        show(ctx, text, ' '.join(a.upper() for a in args if a not in missing))
    for a in missing:
        ctx.err(
            f'no help for "{a}" (no {a.upper()}.HLP and no Linux manual page).  '
            f'HELP -SEARCH {a} looks inside the pages; HELP COMMANDS and HELP TOPICS list them.'
        )
    return FALSE if missing else OK
