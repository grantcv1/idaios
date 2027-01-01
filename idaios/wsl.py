"""Ubuntu inside Windows (WSL): what IdaiOS asks of the Windows around it.

An extension to Aegis.  Windows programs are found in the Start menu, through
PowerShell, which takes a second or two, so the list is kept in a file.
Nothing here changes anything in Windows, except that WIN -COPY puts files in the
Pictures folder there, and CPSCR a picture on the clipboard.
"""

from __future__ import annotations

import base64
import filecmp
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import wsl_front

OSRELEASE = Path('/proc/sys/kernel/osrelease')
WINDOWS = Path('/mnt/c/Windows')
OLD = 24 * 3600  # a name that isn't in a list older than this is looked up again

#: What people call programs whose Start menu name is another.
SHORT = {
    'chrome': ('Google Chrome',),
    'code': ('Visual Studio Code',),
    'edge': ('Microsoft Edge',),
    'gitkraken': ('GitKraken Desktop', 'GitKraken'),
}
#: Those that open an address or a file, by the name Windows runs them under.
TAKES_FILES = {'Google Chrome': 'chrome', 'Microsoft Edge': 'msedge'}


class WindowsError(Exception):
    """Something the person should be told."""


def here() -> bool:
    try:
        return 'microsoft' in OSRELEASE.read_text().lower()
    except OSError:
        return False


def hidden() -> bool:
    """Is this Ubuntu on a network that only this PC has, as it is at first?"""
    if not here():
        return False
    try:
        mode = subprocess.run(
            ['wslinfo', '--networking-mode'],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return True  # an older WSL has no other kind
    return mode.strip() != 'mirrored'


# ------------------------------------------------------------------ asking Windows
def _program(name: str, usual: str) -> str:
    """A Windows program's path; not every way into WSL has Windows on its PATH."""
    return shutil.which(name) or str(WINDOWS / usual)


def _run(argv: list[str], timeout: int = 30) -> str:
    try:
        r = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            # Windows can't start in a Linux folder
            cwd=WINDOWS if WINDOWS.is_dir() else None,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WindowsError(f'Windows does not answer ({exc})') from None
    if r.returncode:
        said = r.stderr.decode(errors='replace').strip().splitlines()
        raise WindowsError(said[0] if said else 'Windows could not do that')
    return r.stdout.decode(errors='replace')


def _powershell(script: str) -> list[str]:
    script = (
        "$ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; "
        '[Console]::OutputEncoding=[Text.Encoding]::UTF8; ' + script
    )
    return [
        _program('powershell.exe', 'System32/WindowsPowerShell/v1.0/powershell.exe'),
        '-NoProfile',
        '-NonInteractive',
        '-OutputFormat',
        'Text',
        '-EncodedCommand',
        base64.b64encode(script.encode('utf-16-le')).decode(),
    ]


def powershell(script: str) -> str:
    return _run(_powershell(script))


def _quoted(text: str) -> str:
    # PowerShell takes the curly quotes for quotes too
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r'\1\1', text) + "'"


def browser(switches: tuple[str, ...], address: str) -> list[str]:
    """A command that has Chrome or Edge write down a web page (see ``dm/browser.py``).
    Its profile is in Windows's folder for such things, and is taken away again."""
    given = ' '.join(_quoted(s) for s in (*switches, '--dump-dom', address))
    # Windows can't start in a Linux folder
    script = (
        "$exe = @('Google\\Chrome\\Application\\chrome.exe', "
        "'Microsoft\\Edge\\Application\\msedge.exe') | ForEach-Object { $name = $_; "
        '@($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA) | '
        'Where-Object { $_ } | ForEach-Object { Join-Path $_ $name } } | '
        'Where-Object { Test-Path $_ } | Select-Object -First 1; '
        "if (-not $exe) { [Console]::Error.WriteLine('no Chrome or Edge in Windows'); exit 3 }; "
        "$own = Join-Path $env:TEMP ('idaios-' + [guid]::NewGuid()); "
        # through a pipe, or PowerShell doesn't wait for a program with windows
        f"try {{ & $exe ('--user-data-dir=' + $own) {given} | "
        'ForEach-Object { $_ } } '
        'finally { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $own }'
    )
    return ['env', '-C', str(WINDOWS), *_powershell(script)]


def screen_width_cm() -> float | None:
    """How wide the picture is, if there is one screen and it says."""
    try:
        said = powershell(
            'Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBasicDisplayParams | '
            'Where-Object Active | ForEach-Object { $_.MaxHorizontalImageSize }'
        ).split()
    except WindowsError:
        return None
    return float(said[0]) if len(said) == 1 and said[0].isdigit() and said[0] != '0' else None


# ------------------------------------------------------------------ programs
def _list_file() -> Path:
    base = os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
    return Path(base) / 'idaios' / 'windows-programs.json'


def ask_programs() -> dict[str, str]:
    """The Start menu as it is now: ``{name: what Windows knows it by}``."""
    try:
        rows = json.loads(
            powershell('ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)')
            or '[]'
        )
        if isinstance(rows, dict):  # how Windows's own PowerShell sometimes wraps a list
            rows = rows['value']
        found = {r['Name'].strip(): r['AppID'] for r in rows}
    except (ValueError, TypeError, KeyError, AttributeError):
        raise WindowsError('Windows did not give its list of programs') from None
    try:
        f = _list_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(found))
    except OSError:
        pass  # only a copy, to be quicker next time
    return found


def _kept() -> tuple[dict[str, str] | None, float]:
    f = _list_file()
    try:
        found = json.loads(f.read_text())
        return (found, time.time() - f.stat().st_mtime) if isinstance(found, dict) else (None, 0)
    except (OSError, ValueError):
        return None, 0


def _plain(name: str) -> str:
    return re.sub(r'[\W_]+', '', name).lower()


def match(typed: str, programs: dict[str, str]) -> str | None:
    """The program that a name typed at the $ prompt means.  Only a whole name
    or one from SHORT: a mistyped command must not start something."""
    for want in (typed, *SHORT.get(typed.lower(), ())):
        for name in programs:
            if _plain(want) and _plain(name) == _plain(want):
                return name
    return None


def like(typed: str, programs: dict[str, str]) -> list[str]:
    """Programs with the typed text in their name, for WIN."""
    return sorted((n for n in programs if typed.lower() in n.lower()), key=str.lower)


def find(typed: str) -> tuple[str, str] | None:
    """``(name, id)`` of the Windows program with this name, or None."""
    programs, age = _kept()
    name = match(typed, programs) if programs else None
    if name is None and (programs is None or age > OLD):
        programs = ask_programs()
        name = match(typed, programs)
    return (name, programs[name]) if name and programs else None


def start(name: str, app_id: str, args: list[str], cwd: str) -> None:
    """Start a program, or bring it up if it runs and does that by itself."""
    if not args:
        # Explorer ends with 1 even when all is well.
        try:
            subprocess.Popen(
                [_program('explorer.exe', 'explorer.exe'), f'shell:AppsFolder\\{app_id}'],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=WINDOWS if WINDOWS.is_dir() else None,
                start_new_session=True,
            )
        except OSError as exc:
            raise WindowsError(f'Windows does not answer ({exc})') from None
        _keep_in_front(name)
        return
    exe = TAKES_FILES.get(name)
    if exe is None:
        raise WindowsError(f'{name} can only be opened by itself from here, without arguments')
    words = ' '.join(f'"{w}"' for w in (_for_windows(a, cwd) for a in args))
    powershell(f'Start-Process -FilePath {_quoted(exe)} -ArgumentList {_quoted(words)}')
    _keep_in_front(name)


def copy_to_pictures(paths: list[str]) -> list[str]:
    """Copy files into a folder of ours among the pictures in Windows, and show the
    last one there.  Returns their names in Windows."""
    said = powershell("[Environment]::GetFolderPath('MyPictures')").strip()
    if not said:
        raise WindowsError('Windows did not say where its Pictures folder is')
    folder = Path(_run(['wslpath', '-u', said]).strip()) / 'IdaiOS'
    done = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for path in paths:
            to = _free_name(folder, Path(path))
            if not to.exists():
                shutil.copyfile(path, to)
            done.append(f'{said}\\IdaiOS\\{to.name}')
    except OSError as exc:
        raise WindowsError(f'"{exc.filename}" - {exc.strerror.lower()}') from None
    subprocess.Popen(
        [_program('explorer.exe', 'explorer.exe'), f'/select,{done[-1]}'],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=WINDOWS if WINDOWS.is_dir() else None,
        start_new_session=True,
    )
    _keep_in_front('Pictures')
    return done


def picture_file(png: bytes) -> Path:
    """A picture for :func:`copy_picture`, in a file that only its owner can read."""
    folder = seen_file().parent
    folder.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp('.png', 'clipboard_', folder)
    with open(fd, 'wb') as f:
        f.write(png)
    return Path(name)


def copy_picture(file: Path) -> None:
    """Put a PNG file on the clipboard of Windows, unless the file is gone by the time
    that Windows is ready for it.

    It goes there twice: as the bitmap that every program takes, and as the PNG that
    browsers and Office look for first."""
    powershell(
        'Add-Type -AssemblyName System.Windows.Forms, System.Drawing; '
        f'$file = {_quoted(windows_name(str(file)))}; '
        '$png = [IO.File]::ReadAllBytes($file); '
        '$data = New-Object Windows.Forms.DataObject; '
        "$data.SetData('PNG', $false, (New-Object IO.MemoryStream (, $png))); "
        '$data.SetImage([Drawing.Image]::FromStream((New-Object IO.MemoryStream (, $png)))); '
        # It has to stay when PowerShell ends, and another program may just be using the clipboard
        'if (Test-Path -LiteralPath $file) '
        '{ [Windows.Forms.Clipboard]::SetDataObject($data, $true, 10, 100) }'
    )


def _free_name(folder: Path, path: Path) -> Path:
    """Where the file goes: over nothing else, and not a second time."""
    n = 1
    to = folder / path.name
    while to.exists() and not filecmp.cmp(path, to, shallow=False):
        n += 1
        to = folder / f'{path.stem}_{n}{path.suffix}'
    return to


def seen_file() -> Path:
    return Path(os.path.expanduser('~/user_data/dm/windows'))


def _keep_in_front(name: str) -> None:
    """See :mod:`.wsl_front`.  The program has started, so no trouble here is worth a message."""
    try:
        f = seen_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, 'a' if f.exists() and f.stat().st_size < 50_000 else 'w') as out:
            out.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")}  {name}\n')
            out.flush()
            subprocess.Popen(
                _powershell(wsl_front.script()),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=out,
                cwd=WINDOWS if WINDOWS.is_dir() else None,
                start_new_session=True,
            )
    except OSError:
        pass


def _for_windows(arg: str, cwd: str) -> str:
    """A file by the name Windows knows it by; anything else as typed."""
    if '"' in arg:
        raise WindowsError('a name or address with " in it can\'t be passed to Windows')
    path = os.path.join(cwd, arg)
    if arg.startswith('-') or not os.path.exists(path):
        return arg
    return windows_name(path)


def windows_name(path: str) -> str:
    """What Windows calls a file."""
    # /windows is a link, and Windows has its own name only for where that leads
    return _run(['wslpath', '-w', os.path.realpath(path)]).strip()
