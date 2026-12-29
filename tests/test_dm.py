"""The DM screen, run headless with SDL's dummy video driver."""

import os
import time

import pytest

pygame = pytest.importorskip("pygame")
import pygame.freetype  # noqa: E402


@pytest.fixture
def dm(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("IDAIOS_NODE_ID", "4e0")
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager

    screen = pygame.display.set_mode((1280, 1024))
    d = DisplayManager(screen, require_login=False)
    yield d
    if d.session:
        d.session.close()
    pygame.quit()


def wait_for(dm, cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        dm.pump()
        if cond():
            return True
        time.sleep(0.02)
    return False


def type_line(dm, text):
    dm.on_text(text)
    dm.execute("en")


def test_shell_prompt_and_command(dm):
    assert wait_for(dm, lambda: dm.transcript.partial_text == "$ ")
    type_line(dm, "args 'hello from the pad'")
    assert wait_for(dm, lambda: "hello from the pad" in dm.transcript.lines)
    assert "$ args 'hello from the pad'" in dm.transcript.lines
    dm.draw()


def test_layout_uses_7x13_on_big_screens(dm):
    assert (dm.font.w, dm.font.h) == (7, 13)
    assert dm.cols > 150 and dm.rows > 60


def test_legend_shows_network_name(dm):
    assert wait_for(dm, lambda: dm.transcript.partial_text == "$ ")
    assert dm.session.cwd() == os.environ["HOME"]


def test_xdmc_reaches_the_dm(dm):
    assert wait_for(dm, lambda: dm.transcript.partial_text == "$ ")
    type_line(dm, "shut")
    assert wait_for(dm, lambda: dm.exit_action == "shut")


def test_lo_returns_to_login(dm):
    assert wait_for(dm, lambda: dm.transcript.partial_text == "$ ")
    dm.execute("lo")
    assert dm.state == "login" and dm.session is None and dm.dm_prompt == "Please log in: "


def test_login_refuses_other_users(dm):
    dm.execute("lo")
    dm.dm_line_entered("somebody_else")
    assert dm.dm_prompt == "Password: " and dm.mask_dm
    dm.dm_line_entered("secret")
    assert "only" in dm.dm_output and dm.state == "login"


def test_poweroff_asks_first(dm):
    dm.execute("shut -poweroff")
    assert dm.confirm == "poweroff" and dm.exit_action is None
    dm.dm_line_entered("n")
    assert dm.exit_action is None
    dm.execute("shut -poweroff")
    dm.dm_line_entered("y")
    assert dm.exit_action == "poweroff"


def test_unknown_dm_command(dm):
    dm.execute("frobnicate")
    assert "not a DM command" in dm.dm_output


def test_eof_ends_shell(dm):
    assert wait_for(dm, lambda: dm.transcript.partial_text == "$ ")
    dm.execute("wc -s")
    dm.session.eof()
    assert wait_for(dm, lambda: dm.session is None)
    assert "Shell ended" in dm.dm_output and len(dm.windows) == 1


def test_small_screen_uses_6x10(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager

    d = DisplayManager(pygame.display.set_mode((1280, 720)), require_login=True)
    assert (d.font.w, d.font.h) == (6, 10) and d.state == "login"
    d.draw()
    pygame.quit()


def test_choose_rotation(monkeypatch):
    from idaios.dm import main as dm_main

    monkeypatch.setattr(dm_main, "_fbcon_rotation", lambda: None)
    assert dm_main.choose_rotation("auto", (720, 1280), True) == 90     # uConsole panel
    assert dm_main.choose_rotation("auto", (1280, 1024), True) == 0
    assert dm_main.choose_rotation("auto", (720, 1280), False) == 0     # windows never turn by themselves
    assert dm_main.choose_rotation("270", (720, 1280), False) == 270
    monkeypatch.setattr(dm_main, "_fbcon_rotation", lambda: 270)
    assert dm_main.choose_rotation("auto", (720, 1280), True) == 270    # follow the console


def test_portrait_panel_is_drawn_landscape(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("IDAIOS_NODE_ID", "7ffa")
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager, present

    out = pygame.display.set_mode((720, 1280))
    d = DisplayManager(out, require_login=True, rotation=90)
    try:
        assert d.screen.get_size() == (1280, 720)
        assert d.font.w == 6                       # 720 high: the uConsole's 6x10 font
        d.screen.fill((0, 0, 0))
        d.screen.fill((255, 0, 0), pygame.Rect(0, 0, 10, 10))   # top-left of the picture
        present(d)
        # turned clockwise, the picture's top-left lands at the panel's top-right
        assert pygame.display.get_surface().get_at((715, 5))[:3] == (255, 0, 0)
    finally:
        pygame.quit()


def test_scale_doubles_pixels_and_sticks(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("IDAIOS_NODE_ID", "7ffa")
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm import settings
    from idaios.dm.screen import DisplayManager, present

    out = pygame.display.set_mode((720, 1280))
    d = DisplayManager(out, require_login=True, rotation=90, scale="auto", fullscreen=True)
    try:
        assert d.scale == 2 and d.screen.get_size() == (640, 360)   # uConsole: doubled
        assert d.font_name == "6x10" and d.cols >= 100 and d.rows >= 25
        d.screen.fill((0, 0, 0))
        d.screen.fill((255, 0, 0), pygame.Rect(0, 0, 1, 1))
        present(d)
        panel = pygame.display.get_surface()
        # one drawn pixel becomes a 2x2 block at the panel's top-right
        assert panel.get_at((719, 0))[:3] == (255, 0, 0)
        assert panel.get_at((718, 1))[:3] == (255, 0, 0)
        assert panel.get_at((717, 2))[:3] == (0, 0, 0)

        d.execute("scale 1")
        assert d.scale == 1 and d.screen.get_size() == (1280, 720)
        assert settings.load("window")["scale"] == "1"
        d.execute("font 7x13")
        assert d.font_name == "7x13" and settings.load("window") == {"scale": "1", "font": "7x13"}
        d.execute("scale")
        assert d.dm_output == "Size 1 of 3 (SCALE + is bigger)."
    finally:
        pygame.quit()


def test_ordinary_monitor_is_not_scaled(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager

    out = pygame.display.set_mode((1280, 1024))
    d = DisplayManager(out, require_login=True, scale="auto", fullscreen=True)
    try:
        assert d.scale == 1 and d.screen is pygame.display.get_surface()
    finally:
        pygame.quit()


def _fake_drm(root, outs):
    for name, status, mode, cid in outs:
        d = root / name
        d.mkdir(parents=True)
        (d / "status").write_text(status + "\n")
        (d / "modes").write_text(mode + "\n" if mode else "")
        if cid is not None:
            (d / "connector_id").write_text(f"{cid}\n")
    return root


def test_display_choice_prefers_a_plugged_in_monitor(tmp_path):
    from idaios.dm import displays

    root = _fake_drm(tmp_path, [("card0-Unknown-1", "disconnected", "", None),
                                ("card1-DSI-1", "connected", "720x1280", 33),
                                ("card1-HDMI-A-1", "connected", "1920x1080", 31),
                                ("card1-HDMI-A-2", "disconnected", "", 40)])
    outs = displays.outputs(root)
    sizes = [(1920, 1080), (720, 1280)]          # SDL: connector-id order
    i, o, note = displays.choose("auto", sizes, outs)
    assert (i, o.name, note) == (0, "HDMI-A-1", "")
    i, o, _ = displays.choose("panel", sizes, outs)
    assert (i, o.name) == (1, "DSI-1")
    i, o, note = displays.choose("7", sizes, outs)
    assert i == 0 and "no display 7" in note

    # monitor unplugged: the panel, with no complaint
    root2 = _fake_drm(tmp_path / "b", [("card1-DSI-1", "connected", "720x1280", None),
                                       ("card1-HDMI-A-1", "disconnected", "", None)])
    i, o, note = displays.choose("auto", [(720, 1280)], displays.outputs(root2))
    assert (i, o.name, note) == (0, "DSI-1", "")
    i, o, note = displays.choose("external", [(720, 1280)], displays.outputs(root2))
    assert i == 0 and "no external" in note


def test_display_match_by_size_without_connector_ids(tmp_path):
    from idaios.dm import displays

    root = _fake_drm(tmp_path, [("card1-DSI-1", "connected", "720x1280", None),
                                ("card1-HDMI-A-1", "connected", "1280x1024", None)])
    order = displays.sdl_order(displays.outputs(root), [(1280, 1024), (720, 1280)])
    assert [o.name for o in order] == ["HDMI-A-1", "DSI-1"]


def test_a_monitor_gets_its_own_best_mode():
    from idaios.dm.displays import Output, best_mode

    modes = [(3840, 2160), (2560, 1440), (1920, 1200), (1920, 1080), (1280, 720), (720, 576)]
    hdmi = Output("card1", "HDMI-A-1", True, (1920, 1080), 31)
    small = (720, 576)       # plugged in later: a console no wider than the uConsole's panel
    assert best_mode(hdmi, small, modes) == (1920, 1080)
    assert best_mode(hdmi, (1920, 1080), modes) is None
    assert best_mode(hdmi, small, modes, "current") is None
    assert best_mode(hdmi, small, modes, "1280x720") == (1280, 720)
    assert best_mode(hdmi, small, modes, "1111x777") is None
    assert best_mode(hdmi, small, [small]) is None          # SDL doesn't offer it
    assert best_mode(None, small, modes) is None
    assert best_mode(Output("card1", "DSI-1", True, (720, 1280), 33), small, modes) is None
    big = Output("card1", "HDMI-A-1", True, (3840, 2160), 31)
    assert best_mode(big, small, modes) == (1920, 1080)     # 4K: the same shape, drawn faster


@pytest.mark.parametrize("refuses", [False, True])
def test_dm_switches_the_monitor_on_the_console(tmp_path, monkeypatch, refuses):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    for k in ("IDAIOS_MODE", "IDAIOS_DISPLAY", "IDAIOS_SCALE", "IDAIOS_ROTATE"):
        monkeypatch.delenv(k, raising=False)
    from idaios.dm import displays, main as dm_main, screen as dm_screen

    hdmi = displays.Output("card1", "HDMI-A-1", True, (1920, 1080), 31, cm=(34, 19))
    monkeypatch.setattr(dm_main, "_on_console", lambda: True)
    monkeypatch.setattr(displays, "outputs", lambda *a: [hdmi])
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: [(720, 576)])
    monkeypatch.setattr(pygame.display, "list_modes", lambda **kw: [(1920, 1080), (720, 576)])
    real, asked, seen = pygame.display.set_mode, [], []

    def set_mode(size, flags=0, display=0):
        asked.append(size)
        if refuses and size == (1920, 1080):
            raise pygame.error("no")
        return real((720, 576) if size == (0, 0) else size)

    monkeypatch.setattr(pygame.display, "set_mode", set_mode)
    monkeypatch.setattr(dm_screen, "run", lambda dm, *a: seen.append((dm.out_size, dm.scale, dm.font_name, dm.screen_name)) or "shut")
    from idaios.dm import settings
    settings.save("HDMI-A-1", scale="1")       # chosen at a resolution nobody knows any more
    assert dm_main.main([]) == 0
    assert asked == ([(1920, 1080), (0, 0)] if refuses else [(1920, 1080)])
    assert seen == [((720, 576), 1, "6x10", "HDMI-A-1 720x576") if refuses else
                    ((1920, 1080), 2, "7x13", "HDMI-A-1 1920x1080")]
    settings.save("HDMI-A-1 1920x1080", scale="3")
    assert settings.load("HDMI-A-1 1920x1080") == {"scale": "3"}


def test_monitor_size_from_its_edid(tmp_path):
    from idaios.dm import displays

    root = _fake_drm(tmp_path, [("card1-HDMI-A-1", "connected", "1920x1080", 31)])
    for (w, h), cm, dense in (((34, 19), (34, 19), True), ((53, 30), (53, 30), False),
                              ((16, 9), None, False), ((0, 0), None, False)):
        edid = bytearray(128)
        edid[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
        edid[21], edid[22] = w, h
        (root / "card1-HDMI-A-1" / "edid").write_bytes(edid)
        out = displays.outputs(root)[0]
        assert out.cm == cm and out.dense((1920, 1080)) is dense


def test_monitor_is_upright_and_settings_are_per_screen(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from idaios.dm import displays, main as dm_main, settings

    monkeypatch.setattr(dm_main, "_fbcon_rotation", lambda: 90)
    hdmi = displays.Output("card1", "HDMI-A-1", True, (1920, 1080), 31)
    dsi = displays.Output("card1", "DSI-1", True, (720, 1280), 33)
    assert dm_main.choose_rotation("auto", (1920, 1080), True, hdmi) == 0
    assert dm_main.choose_rotation("auto", (720, 1280), True, dsi) == 90
    settings.save("DSI-1", scale="3")
    assert settings.load("DSI-1") == {"scale": "3"}
    assert settings.load("HDMI-A-1") == {}


def test_mouse_pointer_and_click(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import DisplayManager

    out = pygame.display.set_mode((720, 1280))
    d = DisplayManager(out, require_login=False, rotation=90, scale=2, fullscreen=True,
                       screen_name="DSI-1")
    try:
        W, H = d.screen.get_size()
        move = lambda dx, dy: d.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0), rel=(dx, dy), buttons=(0, 0, 0)))
        move(0, 0)
        assert d.pointer_shown and d.pointer == [W / 2, H / 2]
        move(40, 0)                                    # right on the mouse is right on screen
        assert d.pointer == [W / 2 + 20, H / 2]       # halved: the picture is doubled
        move(0, 10000)                                 # stays on screen
        assert d.pointer[1] == H - 1
        d.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(0, 0), button=1))
        assert d.focus == "dm"                         # bottom of the screen is the DM line
        move(0, -H)                                    # half way up the picture
        d.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(0, 0), button=1))
        assert d.focus == "pad"
        d.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a, mod=0, unicode="a", scancode=4))
        assert not d.pointer_shown                     # typing hides it
        d.draw()
    finally:
        if d.session:
            d.session.close()
        pygame.quit()


def test_the_look_follows_the_apollo(tmp_path, monkeypatch):
    """Names, legends, the DM's three windows, and what you see after logging in."""
    from idaios.dm import login
    from test_pads import make

    monkeypatch.setattr(login, "check_password", lambda user, word: (True, ""))
    d = make(tmp_path, monkeypatch, require_login=True) if "require_login" in make.__code__.co_varnames else None
    if d is None:
        d = make(tmp_path, monkeypatch)
        d.dm.end_session()
        d.dm.shells = 0
        d.dm.begin_login()
    dm = d.dm
    try:
        d.type("grant\nsecret\n")
        first = dm.cur
        assert first.title() == "pad0000" and any("Version" in s for s in first.transcript.lines)
        assert d.prompt()
        d.cmd("cp")
        assert dm.cur.title() == "pad0001"
        d.cmd("cv /etc/hosts")
        assert dm.cur.title() == "/etc/hosts" and dm.cur.answers_to("//node_4e0/etc/hosts")
        for w in dm.windows:
            assert dm.win.contains(w.rect)
        cmd, alarm, out = dm.strip_cells()
        assert alarm.w < min(out.w, cmd.w) and cmd.w + alarm.w + out.w == dm.screen.get_width()
        dm.dm_output = "x" * 90                               # a long message takes room from the DM line
        assert (dm.strip_cells()[2].w - 6) // dm.font.w >= 90
        dm.draw()
    finally:
        dm.end_session()
        pygame.quit()


def test_the_pointer_is_a_clean_arrow(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("HOME", str(tmp_path))
    pygame.display.init()
    pygame.freetype.init()
    from idaios.dm.screen import ARROW, DisplayManager

    out = pygame.display.set_mode((1920, 1080))
    d = DisplayManager(out, require_login=True, scale=2, screen_name="HDMI-A-1 1920x1080")
    try:
        d.pointer, d.pointer_shown = [100.0, 100.0], True
        d.screen.fill((9, 9, 9))
        d.draw_pointer()
        look = {(0, 0, 0): "#", (255, 255, 255): "o", (9, 9, 9): "."}
        w = len(ARROW[0])
        seen = tuple("".join(look[tuple(d.screen.get_at((101 - w + x, 100 + y))[:3])] for x in range(w))
                     for y in range(len(ARROW)))
        assert seen == ARROW and ARROW[0].endswith("#")      # the tip is the point itself
        for spot in ((0.0, 0.0), (959.0, 539.0)):            # half off the screen is fine
            d.pointer = list(spot)
            d.draw_pointer()
    finally:
        d.end_session()
        pygame.quit()


def test_nvidia_needs_an_sdl_that_says_the_layout(monkeypatch, capsys):
    """Ubuntu 24.04's SDL shows garbage on NVIDIA graphics: say so, don't show it."""
    from idaios.dm import main as m

    monkeypatch.setattr(m, "_nvidia", lambda: True)
    assert m._would_be_garbled((2, 30, 0))
    assert not m._would_be_garbled((2, 32, 10))
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "SDL_VIDEODRIVER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(m.wsl, "here", lambda: False)
    monkeypatch.setattr(m.signal, "signal", lambda *a: None)
    monkeypatch.setattr(m, "_would_be_garbled", lambda sdl: True)
    monkeypatch.setattr(pygame.display, "init", lambda: pytest.fail("took the screen"))
    assert m.main([]) == 1
    assert "install.sh" in capsys.readouterr().err
    monkeypatch.undo()
    monkeypatch.setattr(m, "_nvidia", lambda: False)
    assert not m._would_be_garbled((2, 30, 0))
