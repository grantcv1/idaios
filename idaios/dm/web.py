"""Fetching a web page, or a picture in one.

An extension.  Whoever wrote a page is a stranger, so what comes from the web is only
ever read: nothing in it is run, no cookies are kept, and nothing is sent but the address
that is asked for.  A page from outside can't send IdaiOS to a machine on the network at
home either, by a picture's address or by passing it on.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import ssl
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

SILENCE = 20  # seconds without a byte
PATIENCE = 120  # seconds for all of it
MOST_PAGE = 4 << 20  # bytes of text
MOST_FILE = 64 << 20  # and of a PDF or a picture

# Some sites turn away what doesn't begin with Mozilla, as every browser's name does.
WHO = 'Mozilla/5.0 (compatible; text browser)'

_ADDRESS = re.compile(r'https?://[^\s<>"`|\\^{}]+', re.I)
_ADDRESS_OR_FILE = re.compile(r'\b(?:https?://|file:/)[^\s<>"`|\\^{}]+', re.I)
_CHARSET = re.compile(rb'<meta[^>]{0,200}?charset\s*=\s*["\']?\s*([\w.:-]+)', re.I)
#: Python knows more names than these, but some aren't of letters: "idna", for one.
_LETTERS = re.compile(
    r'(us-)?ascii|utf-?8|utf-?16|latin|iso|windows|cp\d|koi8|shift|euc|gb|big5', re.I
)

ANSWERS = {
    401: 'asks for a password',
    403: 'is refused to us',
    404: 'is not there',
    410: 'is not there any more',
    429: 'is refused for now: too many requests',
}


class WebError(Exception):
    """What to say after the address."""


class Refused(WebError):
    """The server turned us away, or did not answer.  Perhaps it would answer a browser."""


# ------------------------------------------------------------------ addresses
def is_address(name: str) -> bool:
    return _ADDRESS.match(name) is not None


def address_at(line: str, col: int) -> str:
    """The address, of a web page or a file, that the line has at this column, or ''."""
    for m in _ADDRESS_OR_FILE.finditer(line):
        found = m[0].rstrip(".,;:!?'*_")  # the end of a sentence
        while found.endswith((')', ']')) and found.count(found[-1]) > found.count(
            '(' if found[-1] == ')' else '['
        ):
            found = found[:-1].rstrip(".,;:!?'")
        if m.start() <= col < m.start() + len(found):
            return found
    return ''


def joined(base: str, link: str) -> str:
    """Where a link in the page at ``base`` leads: a web address, one of another kind
    such as mailto:, or '' if there is no sense in it."""
    try:
        # browsers drop these too, so that an address can be broken over lines
        return urljoin(base, re.sub(r'[\t\r\n]', '', link.strip()))
    except ValueError:
        return ''


def as_sent(address: str) -> str:
    """The address in the letters that HTTP can send."""
    try:
        parts = urlsplit(address.strip())
        host, port = parts.hostname, parts.port
        if not host:
            raise WebError('is not a web address')
        if parts.username is not None:
            raise WebError('has a name or a password in it, and is not opened')
        if not host.isascii():
            host = host.encode('idna').decode('ascii')
    except ValueError:
        raise WebError('is not a web address') from None
    if ':' in host:
        host = f'[{host}]'
    safe = "%/:=&?~#+!$,;'@()*[]"
    path = quote(parts.path or '/', safe=safe)
    return urlunsplit(
        (
            parts.scheme.lower(),
            host + (f':{port}' if port else ''),
            path,
            quote(parts.query, safe),
            '',
        )
    )


# ------------------------------------------------------------------ fetching
@dataclass
class Reply:
    address: str  # where it came from in the end
    kind: str  # such as text/html
    charset: str
    data: bytes
    inside: bool  # from a machine on the network at home

    def text(self) -> str:
        """By what the server says, then the page itself, then the bytes."""
        data = self.data
        if data.startswith((b'\xff\xfe', b'\xfe\xff')):
            return data.decode('utf-16', 'replace')
        said = _CHARSET.search(data[:4096])
        for name in (self.charset, said[1].decode('ascii') if said else ''):
            if not _LETTERS.match(name):
                continue
            if re.match(r'(us-)?ascii|latin-?1$|iso-?8859-?1$', name, re.I):
                name = 'cp1252'  # as browsers do: it has more letters in the same places
            try:
                return data.decode(name, 'replace').removeprefix('\ufeff')
            except LookupError:
                pass  # no such name: go by the bytes
        try:
            return data.decode('utf-8-sig')
        except UnicodeDecodeError:
            return data.decode('cp1252', 'replace')


class _Ways(urllib.request.HTTPHandler, urllib.request.HTTPSHandler):
    """HTTP and HTTPS, with a look at who is at the other end before anything is asked."""

    handler_order = 400  # before urllib's own

    def __init__(self, inside: bool) -> None:
        super().__init__()
        self.may_be_inside = inside
        self.inside = False
        self.context = ssl.create_default_context()

    def http_open(self, req):
        return self.do_open(partial(self._line, http.client.HTTPConnection, req), req)

    def https_open(self, req):
        kind = partial(http.client.HTTPSConnection, context=self.context)
        return self.do_open(partial(self._line, kind, req), req)

    def _line(self, kind, req, host, **options):
        line = kind(host, **options)
        connect = line.connect
        # a proxy finds the other end by itself, and there is nothing to see here
        proxied = req.host != urlsplit(req.full_url).netloc or req._tunnel_host

        def look() -> None:
            connect()
            if proxied:
                self.may_be_inside = False
                return
            peer = ipaddress.ip_address(line.sock.getpeername()[0].split('%')[0])
            peer = getattr(peer, 'ipv4_mapped', None) or peer
            self.inside = not peer.is_global
            if self.inside and not self.may_be_inside:
                line.close()
                raise WebError('leads from the web to your own network, and is not opened')
            self.may_be_inside = self.inside

        line.connect = look
        return line


class _PassedOn(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()  # or urllib reads all of it, however long it is
        if not is_address(newurl):
            raise WebError('leads to something that is not a web page')
        return super().redirect_request(req, fp, code, msg, headers, as_sent(newurl))


def fetch(
    address: str,
    stopped: Callable[[], bool] = lambda: False,
    most: int = MOST_FILE,
    inside: bool = True,
) -> Reply:
    """What is at the address.  ``stopped`` is asked now and then whether it is still
    wanted.  Without ``inside`` it may not come from a machine at home."""
    ways = _Ways(inside)
    opener = urllib.request.OpenerDirector()  # build_opener's would open files and FTP too
    for handler in (
        urllib.request.ProxyHandler(),
        ways,
        _PassedOn(),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.HTTPDefaultErrorHandler(),
    ):
        opener.add_handler(handler)
    opener.addheaders = [
        ('User-Agent', WHO),
        ('Accept', 'text/html, application/xhtml+xml, text/plain;q=0.9, */*;q=0.5'),
        ('Accept-Encoding', 'gzip'),
    ]
    try:
        with opener.open(as_sent(address), timeout=SILENCE) as answer:
            kind = answer.headers.get_content_type() if answer.headers['Content-Type'] else ''
            if kind.startswith('text/') or 'html' in kind:
                most = min(most, MOST_PAGE)
            data = _read(answer, stopped, most)
            charset = answer.headers.get_content_charset() or ''
            return Reply(answer.geturl(), kind, charset, data, ways.inside)
    except urllib.error.HTTPError as exc:
        exc.close()
        said = ANSWERS.get(exc.code) or 'cannot be had'
        kind = Refused if exc.code == 403 else WebError
        raise kind(f'{said} (the server says {exc.code})') from None
    except (OSError, http.client.HTTPException, ValueError, zlib.error) as exc:
        why = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        silent = isinstance(why, (TimeoutError, ConnectionResetError))
        raise (Refused if silent else WebError)(_why(why)) from None


def _read(answer, stopped: Callable[[], bool], most: int) -> bytes:
    packed = answer.headers.get('Content-Encoding', '').lower() in ('gzip', 'x-gzip')
    unpack = zlib.decompressobj(31) if packed else None
    out, size, until = [], 0, time.monotonic() + PATIENCE
    while part := answer.read1(1 << 16):
        if unpack:  # never more than is wanted: a small file can unpack to an endless one
            part = unpack.decompress(part, most + 1 - size)
        out.append(part)
        size += len(part)
        if size > most:
            raise WebError(f'is too large to show (more than {most >> 20} MB)')
        if stopped():
            raise WebError('was closed')
        if time.monotonic() > until:
            raise WebError(f'took more than {PATIENCE} seconds, and was stopped')
    return b''.join(out)


def _why(exc: object) -> str:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return f"can't be trusted: {exc.verify_message}"
    if isinstance(exc, TimeoutError):
        return 'does not answer'
    if isinstance(exc, ConnectionRefusedError):
        return 'has no web server'
    if isinstance(exc, OSError) and type(exc).__name__ == 'gaierror':
        return "can't be found: no such name, or no network"
    said = getattr(exc, 'strerror', None) or str(exc) or type(exc).__name__
    return f'cannot be read: {said}'
