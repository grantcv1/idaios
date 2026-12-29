"""MAIL: write, read and send mail."""

from __future__ import annotations

import json

from ...mail import MailError, box, post
from .. import names
from ..opts import QUERY, parse
from ..shell import FALSE, OK, WARNING, Ctx, ShellError, command

_MAIL = (
    'MAIL [-ALL]  or  MAIL number  or  MAIL user [-S subject]  or  MAIL -REPLY number  or  '
    'MAIL -DL number ... [-NQ]  or  MAIL -DRAFT [number]  or  MAIL -WAITING  or  MAIL -MENU'
)


@command('MAIL', '', 'write mail, and read what has come')
def cmd_mail(ctx: Ctx) -> int:
    p = parse(
        ctx,
        {
            '-S': 'value',
            '-ALL': 'flag',
            '-REPLY': 'flag',
            '-DL': 'flag',
            '-DRAFT': 'flag',
            '-WAITING': 'flag',
            '-MENU': 'flag',
            '-HERE': 'flag',
        }
        | QUERY,
        _MAIL,
    )
    if len(p.flags & {'ALL', 'REPLY', 'DL', 'DRAFT', 'WAITING', 'MENU'}) > 1:
        raise ShellError(f'one thing at a time.  Usage: {_MAIL}')
    words = [str(a) for a in p.rest]
    try:
        if p.has('MENU'):
            return _menu(ctx, p.has('HERE'))
        if p.has('WAITING'):
            return _waiting(ctx)
        if p.has('DRAFT'):
            return _draft(ctx, _number(words) if words else None)
        if p.has('REPLY'):
            number = _number(words)
            to, subject, quoted = post.answer(number, _having(number))
            return _write(ctx, to, p.get('S') or subject, quoted)
        if p.has('DL'):
            return _delete(ctx, words, p.has('NQ'))
        if not words:
            if p.has('S'):
                raise ShellError(f'say who it is for.  Usage: {_MAIL}')
            return _list(ctx, p.has('ALL'))
        if all(w.isascii() and w.isdecimal() for w in words):
            return _read(ctx, words)
        if len(words) > 1:
            raise ShellError(
                f'mail goes to one user.  Quote a subject of several words.  Usage: {_MAIL}'
            )
        return _write(ctx, post.find(words[0]), p.get('S') or '', '')
    except MailError as exc:
        raise ShellError(str(exc)) from None
    except OSError as exc:
        if box.gone(exc):
            raise ShellError(box.gone(exc)) from None
        raise


def _mailbox() -> box.Box:
    try:
        return box.mine()
    except OSError:
        raise MailError(
            f'your mail is on //node_{box.home_node()}, which does not answer'
        ) from None


def _number(words: list[str]) -> int:
    if len(words) != 1 or not (words[0].isascii() and words[0].isdecimal()):
        raise ShellError(f'needs one number.  Usage: {_MAIL}')
    return int(words[0])


def _having(number: int) -> box.Box:
    mailbox = _mailbox()
    if number not in mailbox.numbers():
        raise MailError(f'there is no message {number}')
    return mailbox


def _on_pad(ctx: Ctx, *files) -> bool:
    """Is this typed in a shell pad, with nothing piped?"""
    try:
        return ctx.shell.under_dm and all(f.isatty() for f in files)
    except ValueError:
        return False


# --------------------------------------------------------------------------
def _menu(ctx: Ctx, here: bool) -> int:
    """-HERE is said by the DM, in the window it made for this."""
    if not _on_pad(ctx, ctx.stdin, ctx.stdout):
        raise ShellError('-MENU is an IdaiOS window: type it in a shell pad')
    if here:
        from ...mail.menu import Menu

        Menu(ctx).run()
    else:
        ctx.shell.dm_command('cp mail -menu')
    return OK


def _list(ctx: Ctx, every: bool) -> int:
    mailbox = _mailbox()
    new = mailbox.unread()
    shown = sorted(mailbox.numbers() if every else new, reverse=True)
    out = ctx.stdout.write
    if not shown:
        out('No mail.\n' if every else 'No new mail.\n')
        return OK
    rows = [mailbox.message(n) for n in shown]
    w = max(12, *(len(m.who) for m in rows))
    out(f'{"No":>4}  {"From":<{w}}  {"When":<12}  Subject\n')
    for m in rows:
        mark = '*' if every and m.number in new else ' '
        out(
            f'{mark}{m.number:>3}  {m.who:<{w}}  {box.short_date(m.when):<12}  {box.one_line(m.subject)}\n'
        )
    if every:
        out(f'{len(shown)} in all, {len(new)} new' + (' (*)' if new else '') + '.\n')
    else:
        out(f'{len(new)} new.  MAIL {shown[0]} reads one.\n')
    return OK


def _read(ctx: Ctx, words: list[str]) -> int:
    pad = _on_pad(ctx, ctx.stdout)
    for w in words:
        n = int(w)
        mailbox = _having(n)
        if pad:
            ctx.shell.dm_command(f"cv '{names.for_other_nodes(str(mailbox.path / str(n)))}'")
        else:
            ctx.stdout.write(mailbox.text(n))
        mailbox.seen(n)
    return OK


def _write(ctx: Ctx, to: str, subject: str, quoted: str) -> int:
    if _on_pad(ctx, ctx.stdin, ctx.stdout):
        # Named from the // down: the DM may be on another node.
        ctx.shell.dm_note(
            'mail',
            json.dumps(
                {
                    'folder': names.for_other_nodes(str(box.desk().path)),
                    'to': to,
                    'subject': subject,
                    'quoted': quoted,
                }
            ),
        )
        return OK
    try:
        typed = ctx.stdin.isatty()
    except ValueError:
        typed = False
    if typed:  # a terminal with no DM: no pad to write in
        if not subject:
            ctx.stdout.write('Subject: ')
            ctx.stdout.flush()
            subject = ctx.stdin.readline().strip()
        ctx.stdout.write(
            "Write the message.  Ctrl+D on a line of its own sends it, Ctrl+C doesn't.\n"
        )
        ctx.stdout.flush()
    body = ctx.stdin.read(box.LONGEST + 1)
    if not body.strip() and not subject:
        raise MailError('nothing to send: pipe it something, or give -S and a subject')
    ctx.stdout.write(post.send(to, subject, body) + '\n')
    return OK


def _delete(ctx: Ctx, words: list[str], sure: bool) -> int:
    if not words:
        raise ShellError(f'needs a number.  Usage: {_MAIL}')
    for w in words:
        n = _number([w])
        mailbox = _having(n)
        if not sure:
            answer = ctx.query(
                f'Delete message {n}, "{box.one_line(mailbox.message(n).subject)}" ?'
            )
            if answer == 'q':
                return WARNING
            if answer == 'n':
                continue
            sure = answer == 'g'
        mailbox.delete(n)
    return OK


def _draft(ctx: Ctx, number: int | None) -> int:
    try:
        folders = [box.mine(), box.local()]
    except OSError:
        folders = [box.local()]
    found = {d.resolve(): d for b in folders for d in b.drafts()}
    drafts = list(found.values())
    if number is not None:
        drafts = [d for d in drafts if d.name == f'draft{number if number > 1 else ""}']
    if not drafts:
        ctx.stdout.write('No drafts.\n' if number is None else f'There is no draft {number}.\n')
        return FALSE
    if len(drafts) > 1 and number is None:
        ctx.stdout.write('  No  To            Subject\n')
        for d in drafts:
            head, _ = box.parse(d.read_text(encoding='utf-8', errors='replace'))
            ctx.stdout.write(
                f'{d.name[5:] or 1:>4}  {head.get("to", ""):<12}  {box.one_line(head.get("subject", ""))}\n'
            )
        ctx.stdout.write('MAIL -DRAFT and a number opens one.\n')
        return OK
    for d in drafts:
        if _on_pad(ctx, ctx.stdout):
            ctx.shell.dm_note('mail', json.dumps({'draft': names.for_other_nodes(str(d))}))
        else:
            ctx.stdout.write(d.read_text(encoding='utf-8', errors='replace'))
    return OK


def _waiting(ctx: Ctx) -> int:
    had = post.waiting()
    items = post.push() if had else []
    out = ctx.stdout.write
    if not items:
        out('It has all gone now.\n' if had else 'No mail is waiting on this node.\n')
        return OK
    out(f'{"To":<12}  {"When":<12}  Subject\n')
    for i in items:
        out(f'{i["to"]:<12}  {box.short_date(i["date"]):<12}  {i["subject"]}\n')
    for why in dict.fromkeys(i.get('why') or 'Not tried yet' for i in items):
        out(f'{why}.\n')
    out('It goes by itself: this node tries every few minutes.\n')
    post.keep_trying()
    return OK
