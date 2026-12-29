"""STCODE: what a hexadecimal status code means.

An Aegis status code has the part of the system it comes from in its upper half,
and which of that part's errors it is in the lower one: 80001 is error 1 of part
8, the disk manager.  The numbers are from Apollo's manuals.  The words are ours,
and only for the codes that a user was likely to meet; there were far more.
"""

from __future__ import annotations

import errno
import os

from ..opts import parse
from ..shell import FALSE, OK, Ctx, ShellError, command

PARTS = {
    0x01: 'free disk blocks',
    0x02: 'volume table of contents',
    0x03: 'active segments',
    0x04: 'mapped memory',
    0x05: 'page map',
    0x06: 'memory map',
    0x07: 'memory management unit',
    0x08: 'disk manager',
    0x09: 'event counts',
    0x0A: 'level 1 processes',
    0x0B: 'terminal manager',
    0x0C: 'output buffers',
    0x0D: 'time manager',
    0x0E: 'naming server',
    0x0F: 'file server',
    0x10: 'I/O manager',
    0x11: 'network',
    0x12: 'fault handler',
    0x13: 'display driver',
    0x14: 'volume manager',
    0x15: 'calendar',
    0x16: 'debugging another process',
    0x17: 'deferred execution',
    0x18: 'level 2 event counts',
    0x19: 'level 2 processes',
    0x1A: 'import and export of volumes',
    0x1B: 'startup and shutdown',
    0x1C: 'text formatting',
    0x1D: 'circular buffers',
    0x1E: 'peripheral bus units',
    0x1F: 'line printer',
    0x20: 'system information',
    0x21: 'bad spots on disks',
    0x22: 'magnetic tape',
    0x23: 'access control lists',
    0x24: 'floating point board',
    0x25: 'network log',
    0x26: 'color display',
    0x27: 'VME bus',
    0x28: 'cartridge tape',
    0x29: 'messages',
    0x2A: 'symbolic links',
    0x2B: 'routing between networks',
    0x2C: 'internet controller',
    0x2D: 'graphics processor',
    0x2E: 'direct memory access',
    0x2F: 'Ethernet',
    0x30: 'audit trail',
}

CODES = {
    0x040004: 'an address that is not allowed',
    0x080001: 'disk not ready',
    0x080002: 'disk controller busy',
    0x080007: 'disk is write protected',
    0x080009: 'disk data are damaged',
    0x08000B: 'volume in use',
    0x08000D: 'volume not mounted properly',
    0x0B0002: 'end of file from the keyboard',
    0x0E0002: 'directory is full',
    0x0E0003: 'name already exists',
    0x0E0004: 'not a valid pathname',
    0x0E0005: 'not a valid link',
    0x0E0006: 'not a link',
    0x0E0007: 'name not found',
    0x0E000C: 'the node cannot be reached',
    0x0E000F: 'directory is not empty',
    0x0E0010: 'not the name of a file',
    0x0E0013: 'no rights',
    0x0E0014: 'not enough rights',
    0x0E0016: 'directory is in use',
    0x0E0020: 'a directory in the pathname was not found',
    0x0F0001: 'object not found',
    0x0F0002: 'object is on another node',
    0x0F0004: 'trouble reaching the other node',
    0x0F0005: 'this process has no lock on the object',
    0x0F0006: 'object is in use',
    0x0F0010: 'no rights',
    0x0F0011: 'not enough rights',
    0x110007: 'the other node did not answer',
    0x120001: 'odd address',
    0x120002: 'not an instruction',
    0x120003: 'integer divided by zero',
    0x120005: 'arithmetic overflow',
    0x120010: 'process quit',
    0x120011: 'access violation',
    0x120018: 'process stopped',
    0x120019: 'process blasted',
    0x120023: 'floating point number divided by zero',
    0x120024: 'floating point underflow',
    0x120026: 'floating point overflow',
    0x130002: 'font not loaded',
    0x140003: 'volume is not mounted',
    0x150001: 'not a date or time',
    0x190001: 'process not found',
    0x220008: 'tape unit is not ready',
    0x280010: 'no cartridge in the drive',
    0x280012: 'tape is write protected',
    0x280013: 'end of tape',
}


def meaning(code: int) -> tuple[str, bool]:
    """What the code says, and whether we know the error itself."""
    if code == 0:
        return 'no error', True
    part = PARTS.get(code >> 16)
    if part is None:
        return f'unknown status code {code:08X}', False
    said = CODES.get(code)
    if said is None:
        return f'error {code & 0xFFFF:X}, which STCODE has no words for (OS/{part})', False
    return f'{said} (OS/{part})', True


@command('STCODE', 'STATUS_CODE', 'what a hexadecimal status code means')
def cmd_stcode(ctx: Ctx) -> int:
    usage = 'STCODE hex_code | -LINUX number'
    p = parse(ctx, {'-LINUX': 'value'}, usage)
    linux = p.get('LINUX')
    if len(p.rest) != (0 if linux else 1):
        raise ShellError(f'needs a code.  Usage: {usage}')
    if linux:
        n = p.int('LINUX')
        known = n in errno.errorcode
        said = f'{os.strerror(n)} ({errno.errorcode[n]})' if known else f'unknown error {n}'
    else:
        typed = str(p.rest[0])
        try:
            code = int(typed.removeprefix('16#'), 16)
        except ValueError:
            code = -1
        if not 0 <= code <= 0xFFFFFFFF:
            raise ShellError(f'"{typed}" - not a hexadecimal status code')
        said, known = meaning(code)
    ctx.stdout.write(said + '\n')
    return OK if known else FALSE
