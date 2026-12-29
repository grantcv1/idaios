"""``dm``: start the IdaiOS screen.

On a Linux console with no desktop (the normal case on a node), IdaiOS draws
straight to the display through SDL's kmsdrm driver and takes the whole
screen, and so it does in WSL, on a Windows PC.  In another desktop session it
opens a window instead, for development.
Quitting (SHUT) returns to the shell ``dm`` was started from.
"""

from __future__ import annotations

import argparse
import os
import re
import signal
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

from .. import DN_HOME, wsl
from . import displays, settings


def _on_console() -> bool:
    return not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))


#: The first SDL, of those IdaiOS meets, that says how a picture lies in memory.
SDL_SAYS_LAYOUT = (2, 32, 0)


def _nvidia() -> bool:
    return os.path.isdir('/sys/module/nvidia_drm') or os.path.exists('/etc/nv_tegra_release')


def _would_be_garbled(sdl: tuple) -> bool:
    """NVIDIA keeps a picture in tiles, not in rows, and has to be told so when it
    is shown.  Ubuntu 24.04's SDL 2.30.0 doesn't: the console screen then shows the
    tiles as rows, squashed strips on which nothing can be read."""
    return _nvidia() and tuple(sdl) < SDL_SAYS_LAYOUT


def _fbcon_rotation() -> int | None:
    """The console's own rotation from the kernel command line, in degrees
    clockwise (fbcon=rotate:1 is 90), or None if it isn't set."""
    try:
        cmdline = Path('/proc/cmdline').read_text()
    except OSError:
        return None
    m = re.search(r'\bfbcon=rotate:([0-3])\b', cmdline)
    return int(m.group(1)) * 90 if m else None


def choose_rotation(setting: str, size: tuple[int, int], full_screen: bool, output=None) -> int:
    """Degrees clockwise to turn the picture.  'auto' follows the console's
    fbcon rotation, else turns a portrait full screen to landscape; in a
    window, or on an external monitor, it never turns unless asked."""
    if setting != 'auto':
        return int(setting)
    if not full_screen:
        return 0
    if output is not None and not output.panel:
        return 0
    fb = _fbcon_rotation()
    if fb is not None:
        return fb
    w, h = size
    return 90 if h > w else 0


@dataclass
class Shown:
    """The display IdaiOS is on, and how the picture goes on it."""

    surface: object
    name: str = 'window'  # for remembered settings
    output: displays.Output | None = None
    rotation: int = 0
    panel: bool = False  # a machine's own full screen, not a monitor or a window
    dense: bool = False


def open_screen(ns, console: bool) -> Shown:
    """Take a whole display.  Also called to take it back from a program that
    borrowed it, when a monitor may have been plugged in or out meanwhile."""
    import pygame

    output = None
    try:
        sizes = list(pygame.display.get_desktop_sizes())
    except (AttributeError, pygame.error):
        sizes = []
    index, output, note = displays.choose(ns.display or displays.env_setting(), sizes)
    if note:
        sys.stderr.write(f'dm: {note}\n')
    screen_name = output.name if output else f'display{index}'
    screen = None
    if (
        not console
        and wsl.here()
        and index < len(sizes)
        and os.environ.get('IDAIOS_FULLSCREEN') != 'ask'
    ):
        # Asked for a full screen, WSL gave a window with a title bar, above the
        # taskbar.  Windows gives way to a bare window the size of the monitor.
        os.environ['SDL_VIDEO_CENTERED'] = '1'
        screen = pygame.display.set_mode(sizes[index], pygame.NOFRAME, display=index)
    if console:
        mode_setting = ns.mode or os.environ.get('IDAIOS_MODE') or 'auto'
        try:
            modes = pygame.display.list_modes(display=index)
        except (TypeError, pygame.error):
            modes = []
        modes = [tuple(m) for m in modes] if isinstance(modes, (list, tuple)) else []
        now = tuple(sizes[index]) if index < len(sizes) else (0, 0)
        mode = displays.best_mode(output, now, modes, mode_setting)
        if mode is None and displays.parse_mode(mode_setting) not in (None, now):
            sys.stderr.write(f'dm: {screen_name} has no {mode_setting} mode\n')
        if mode:
            try:
                screen = pygame.display.set_mode(mode, pygame.FULLSCREEN, display=index)
            except pygame.error as exc:
                sys.stderr.write(
                    f'dm: cannot switch {screen_name} to {mode[0]}x{mode[1]} ({exc})\n'
                )
    try:
        if screen is None:
            screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN, display=index)
    except pygame.error as exc:
        if index == 0:
            raise
        sys.stderr.write(f'dm: cannot use {screen_name} ({exc}); using the first display\n')
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        output, screen_name = None, 'display0'
    if output and not output.panel:
        # A size chosen for one resolution is wrong at another.
        screen_name = '{} {}x{}'.format(output.name, *screen.get_size())
    # Hidden, because IdaiOS draws its own.  Windows shows its pointer all the
    # same, so there it is the only one.
    pygame.mouse.set_visible(not console and wsl.here() and not ns.rotate)

    rotate = ns.rotate
    if rotate is None:
        # IDAIOS_ROTATE is for the built-in panel; a monitor is upright
        rotate = (
            os.environ.get('IDAIOS_ROTATE', 'auto') if output is None or output.panel else 'auto'
        )
        if rotate not in ('auto', '0', '90', '180', '270'):
            rotate = 'auto'
    rotation = choose_rotation(rotate, screen.get_size(), True, output)
    panel = output is None or output.panel
    if not console and wsl.here():
        # Windows says nothing of its screens through SDL, and they are upright.
        size = screen.get_size()
        name = 'windows {}x{}'.format(*size)
        sys.stderr.write(
            f'dm: {pygame.display.get_driver()}, SDL {pygame.get_sdl_version()}, '
            f'displays {sizes}, using {index}, got {size}\n'
        )
        dense = (
            len(sizes) == 1
            and 'scale' not in settings.load(name)
            and size[0] / ((wsl.screen_width_cm() or 999) / 2.54) >= displays.DENSE
        )
        return Shown(screen, name, None, rotation if ns.rotate else 0, False, dense)
    return Shown(
        screen, screen_name, output, rotation, panel, not panel and output.dense(screen.get_size())
    )


def _keep_messages() -> None:
    """Started from the Start menu there is nowhere for messages to go, so they
    go to a file: a DM that doesn't come up can then be asked why."""
    log = settings.path().with_name('messages')
    log.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.dup2(fd, 2)
    os.close(fd)


#: Ctrl+C in the terminal dm was started from, kill, and that terminal closing.
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def _stop(signum, frame) -> None:
    raise SystemExit(128 + signum)


def _go_on(signum, frame) -> None:
    """Ctrl+Z in that terminal.  Paused, the DM would leave a dead picture on the
    whole screen, which takes the mouse and the keys and answers neither."""
    os.write(
        2,
        b'\ndm: IdaiOS is still running; Ctrl+Z does not pause it.\n'
        b'    To leave, type SHUT in it, or press Ctrl+C here.\n',
    )


def _size(text: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in text.lower().split('x'))
    except ValueError:
        raise argparse.ArgumentTypeError('must look like 1280x1024') from None
    return w, h


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog='dm', description='IdaiOS Display Manager')
    ap.add_argument(
        '--window', action='store_true', help='open a window even on a console, or in WSL'
    )
    ap.add_argument(
        '--fullscreen', action='store_true', help='take the whole screen even in a desktop session'
    )
    ap.add_argument(
        '--size', type=_size, default=None, help='window size, e.g. 1280x1024 (default) or 1024x800'
    )
    ap.add_argument(
        '--font',
        default=None,
        choices=['auto', '7x13', '6x10'],
        help='7x13 or 6x10 (default auto: 6x10 on small screens; also IDAIOS_FONT)',
    )
    ap.add_argument(
        '--scale',
        default=None,
        choices=['auto', '1', '2', '3', '4'],
        help='blow the picture up by whole pixels (default auto: 2 on a small full screen '
        "like the uConsole's; also IDAIOS_SCALE; the DM's SCALE command remembers one)",
    )
    ap.add_argument('--mono', action='store_true', help='black-and-white look')
    ap.add_argument('--no-login', action='store_true', help='skip the Please log in: prompt')
    ap.add_argument(
        '--rotate',
        default=None,
        choices=['auto', '0', '90', '180', '270'],
        help='turn the picture clockwise for a sideways panel (default auto; also IDAIOS_ROTATE)',
    )
    ap.add_argument(
        '--display',
        default=None,
        help='which screen: auto (a plugged-in monitor, else the built-in panel), '
        'panel, external or a number (also IDAIOS_DISPLAY)',
    )
    ap.add_argument(
        '--mode',
        default=None,
        help="resolution on the console: auto (a monitor's own best), current (leave it as "
        'Linux has it) or a size such as 1280x720 (also IDAIOS_MODE)',
    )
    ap.add_argument(
        '--run',
        action='append',
        default=[],
        help='type this command in the shell at start (repeatable)',
    )
    ap.add_argument('--screenshot', help=argparse.SUPPRESS)
    ap.add_argument('--screenshot-after', type=float, default=2.0, help=argparse.SUPPRESS)
    return ap.parse_args(argv)


def _font_and_scale(ns: argparse.Namespace, saved: dict) -> tuple[str, str]:
    """What the command line asks for, else the environment, else what was saved."""
    font = ns.font or os.environ.get('IDAIOS_FONT') or saved.get('font')
    scale = ns.scale or os.environ.get('IDAIOS_SCALE') or saved.get('scale')
    return (
        font if font in ('7x13', '6x10') else 'auto',
        scale if scale in ('1', '2', '3', '4') else 'auto',
    )


def main(argv: list[str] | None = None) -> int:
    ns = _arguments(argv)
    for sig in STOPS:
        signal.signal(sig, _stop)
    # a handler, not SIG_IGN: that would be passed on to every program in the shells
    signal.signal(signal.SIGTSTP, _go_on)

    if wsl.here() and not sys.stderr.isatty():
        _keep_messages()
    console = _on_console() and not ns.window and not ns.screenshot
    ours = console and 'SDL_VIDEODRIVER' not in os.environ  # set by hand, it is used as it is
    if ours:
        os.environ['SDL_VIDEODRIVER'] = 'kmsdrm'
    os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
    os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

    # Ubuntu's pygame complains at each start that it wasn't built for newer PC processors.
    warnings.filterwarnings('ignore', '.*avx2 capable', RuntimeWarning)
    try:
        import pygame
    except ImportError:
        sys.stderr.write(
            'dm: pygame is not installed.  Run install/install.sh, or: pip install pygame-ce\n'
        )
        return 1
    if ours and _would_be_garbled(pygame.get_sdl_version()):
        sys.stderr.write(
            'dm: on NVIDIA graphics the screen would be garbled with SDL {}.{}.{}.\n'
            '    To fetch a newer one, run {}/install/install.sh\n'.format(
                *pygame.get_sdl_version(), DN_HOME
            )
        )
        return 1
    from . import dark, tryout
    from .screen import DisplayManager, go_to_desktop, power_off, run

    try:
        pygame.display.init()
        pygame.freetype.init()
    except pygame.error as exc:
        sys.stderr.write(f'dm: cannot open the display: {exc}\n')
        if console:
            sys.stderr.write(
                "dm: on a console IdaiOS needs SDL's kmsdrm driver and membership of the video,\n"
                '    input and render groups (install/install.sh sets this up).\n'
            )
        return 1

    if not console:
        pygame.display.set_icon(pygame.image.load(str(DN_HOME / 'install' / 'idaios.png')))
    # On a Windows PC the DM has the screen, as on any node, unless told otherwise.
    whole = ns.fullscreen or (wsl.here() and not (ns.window or ns.size or ns.screenshot))
    if console or whole:
        shown = open_screen(ns, console)
    else:
        w, h = ns.size or (1280, 1024)
        if not ns.size and not ns.screenshot:
            info = pygame.display.Info()
            if info.current_h and info.current_h < 1100:
                w, h = 1024, 800
        flags = 0 if ns.screenshot else pygame.RESIZABLE
        shown = Shown(pygame.display.set_mode((w, h), flags))
    pygame.display.set_caption('IdaiOS')

    font, scale = _font_and_scale(ns, settings.load(shown.name))
    dm = DisplayManager(
        shown.surface,
        font_name=font,
        mono=ns.mono,
        require_login=not ns.no_login and not ns.screenshot,
        startup=ns.run,
        rotation=shown.rotation,
        scale=scale if scale == 'auto' else int(scale),
        fullscreen=shown.panel,
        screen_name=shown.name,
        dense=shown.dense,
    )
    dm.shown = shown
    if console:
        dark.lights(True)  # a DM that was killed may have left it dark
        dm.reopen = lambda: open_screen(ns, console)
        dm.fits = lambda: not tryout.low(dm.out_size) or tryout.fits(ns)
    try:
        action = run(dm, ns.screenshot, ns.screenshot_after)
    except BaseException as exc:
        for sig in STOPS:  # a second Ctrl+C must not cut this short
            signal.signal(sig, signal.SIG_IGN)
        kept = dm.rescue()
        if isinstance(exc, SystemExit):  # we were told to stop: end the shells as SHUT does
            dm.end_session()
        pygame.quit()
        for path in kept:
            sys.stderr.write(f'dm: unsaved changes are in {path}\n')
        raise
    pygame.quit()
    if action == 'poweroff':
        power_off()
    elif action == 'desktop':
        return go_to_desktop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
