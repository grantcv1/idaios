"""The indicators at the lower right: what Linux says, and when they show."""

import time

import pytest

pygame = pytest.importorskip('pygame')

from test_pads import SHIFT, F, d, make  # noqa: E402,F401
from test_windows import UCONSOLE  # noqa: E402

from idaios.dm import status  # noqa: E402
from idaios.dm.status import Readings  # noqa: E402

ALL = Readings(wifi=70, bluetooth=2, battery=81)


@pytest.fixture
def linux(tmp_path):
    """Write files as /sys and /proc have them."""

    def put(**files):
        for name, text in files.items():
            p = tmp_path / name.replace('__', '/').replace('_c_', ':')
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f'{text}\n')
        return tmp_path

    return put


def wireless(level):
    return (
        'Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n'
        ' face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n'
        f' wlan0: 0000   45.  {level}.  -256        0      0      0      0     18        0'
    )


def test_wifi(linux):
    root = linux(
        sys__class__net__wlan0__operstate='up',
        sys__class__net__wlan0__phy80211__index='0',
        proc__net__wireless=wireless(-65),
    )
    read = lambda: status.wifi(root / 'sys', root / 'proc', ask=lambda: 33)  # noqa: E731
    assert read() == 70
    linux(proc__net__wireless='nothing here')  # a kernel without that file
    assert read() == 33
    linux(sys__class__net__wlan0__operstate='down')
    assert read() == 0
    linux(sys__class__net__docker0__operstate='up')  # not a cable
    assert read() == 0
    linux(sys__class__net__eth0__operstate='up', sys__class__net__eth0__device__vendor='x')
    assert read() is None
    linux(
        sys__class__net__wlan0__operstate='up', sys__class__net__wlan0__phy80211__rfkill0__state='0'
    )
    assert read() is None
    assert status.wifi(root / 'no', root / 'no') is None


def test_bars_change_where_nmclis_do():
    assert [status.bars(n) for n in (0, 6, 31, 56, 81, 100)] == [0, 1, 2, 3, 4, 4]


def test_bluetooth(linux):
    root = linux(sys__class__bluetooth__hci0__rfkill1__state='1') / 'sys'
    assert status.bluetooth(root, lambda: {'hci0'}) == 0
    assert status.bluetooth(root, lambda: set()) is None  # BLUETOOTH -OFF
    linux(
        sys__class__bluetooth__hci0_c_64__type='ACL', sys__class__bluetooth__hci0_c_65__type='ACL'
    )
    assert status.bluetooth(root, lambda: {'hci0'}) == status.bluetooth(root, lambda: None) == 2
    linux(sys__class__bluetooth__hci0__rfkill1__state='0')
    assert status.bluetooth(root, lambda: None) is None
    assert status.bluetooth(root / 'no') is None


def test_battery_is_the_nodes_not_the_keyboards(linux):
    root = (
        linux(
            sys__class__power_supply__hid__type='Battery',
            sys__class__power_supply__hid__scope='Device',
            sys__class__power_supply__hid__capacity='50',
            sys__class__power_supply__ac__type='Mains',
        )
        / 'sys'
    )
    assert status.battery(root) == (None, False, False)
    linux(
        sys__class__power_supply__axp__type='Battery',
        sys__class__power_supply__axp__capacity='81',
        sys__class__power_supply__axp__status='Charging',
    )
    assert status.battery(root) == (81, True, True)
    linux(sys__class__power_supply__axp__present='0')
    assert status.battery(root) == (None, False, False)


def test_on_power_without_charging(linux):
    root = (
        linux(
            sys__class__power_supply__BAT1__type='Battery',
            sys__class__power_supply__BAT1__capacity='80',
            sys__class__power_supply__BAT1__status='Not charging',
            sys__class__power_supply__AC1__type='Mains',
            sys__class__power_supply__AC1__online='1',
        )
        / 'sys'
    )
    assert status.battery(root) == (80, False, True)
    linux(
        sys__class__power_supply__AC1__online='0',
        sys__class__power_supply__BAT1__status='Discharging',
    )
    assert status.battery(root) == (80, False, False)


def test_charging_plugged_in_and_neither_look_different(d):  # noqa: F811
    looks, said = set(), []
    for charging, plugged in ((True, True), (False, True), (False, False)):
        d.dm.status.now = Readings(battery=80, charging=charging, plugged=plugged)
        d.dm.dm_output = ''
        d.dm.draw()
        looks.add(pygame.image.tobytes(d.dm.screen.subsurface(d.dm.out_rect), 'RGB'))
        said.append(d.dm.status.text())
    assert len(looks) == 3 and said == ['Bat 80%+', 'Bat 80% AC', 'Bat 80%']


def test_clock(monkeypatch):
    for hour, twelve, day in (
        (0, '12:04 AM', '00:04'),
        (12, '12:04 PM', '12:04'),
        (21, '9:04 PM', '21:04'),
    ):
        now = time.struct_time((2026, 12, 26, hour, 4, 0, 5, 360, 0))
        monkeypatch.setattr(status.time, 'localtime', lambda *a, now=now: now)
        assert (status.clock(), status.clock(24)) == (twelve, day)


# ------------------------------------------------------------------ on the screen
def ink(dm):
    """How many dots of text are in the output window."""
    dm.draw()
    r = dm.strip_cells()[2].inflate(-4, -4)
    return sum(
        dm.screen.get_at((x, y))[:3] == dm.pal.text
        for x in range(r.x, r.right)
        for y in range(r.y, r.bottom)
    )


def later(dm, seconds=status.EVERY + 6):
    dm.said_at -= seconds
    dm.dirty = False
    dm.pump()


def test_a_message_takes_their_place_and_goes(d):  # noqa: F811
    dm = d.dm
    dm.status.now = ALL
    dm.dm_output = 'x'
    alone = ink(dm)
    later(dm, 5)
    assert dm.dm_output == 'x'
    later(dm)
    assert dm.dm_output == '' and dm.dirty
    assert ink(dm) > alone
    d.cmd("msg 'hello there'")
    assert dm.dm_output == 'hello there'
    d.key(F[4], SHIFT)  # what to do, in the middle of a move
    assert dm.band and dm.dm_output
    later(dm)
    assert dm.dm_output
    d.key(pygame.K_ESCAPE)
    later(dm)
    assert dm.dm_output == ''


def test_new_readings_are_drawn(d):  # noqa: F811
    dm = d.dm
    dm.pump()
    dm.dirty = False
    dm.pump()
    assert not dm.dirty
    dm.status.now = ALL
    dm.pump()
    assert dm.dirty


def test_the_status_command(d):  # noqa: F811
    dm = d.dm
    dm.status.now = ALL
    d.cmd('status')
    assert dm.dm_output == 'WiFi 70%  BT 2  Bat 81%'
    d.cmd('status -off')
    assert ink(dm) == 0
    d.cmd('msg stays')
    later(dm, 1000)
    assert dm.dm_output == 'stays'
    d.cmd('status -on -24')
    assert dm.dm_output == '' and ink(dm) > 0 and dm.status.hours == 24
    d.cmd('status -on -off')
    assert dm.dm_output.startswith('?(dm)') and dm.status.on
    d.cmd('status -off')
    dm.begin_session()  # the next log-in
    assert not dm.status.on and dm.status.hours == 24


def test_from_the_shell(d):  # noqa: F811
    assert d.prompt()
    d.type('status -24\n')
    assert d.wait(lambda: d.dm.status.hours == 24)


@pytest.mark.parametrize('scale', [1, 2, 3])
def test_they_stay_inside_their_window(tmp_path, monkeypatch, scale):
    dm = make(tmp_path, monkeypatch, **UCONSOLE).dm
    dm.set_scale(scale)
    dm.status.now = Readings(100, 3, 9, True)
    area = dm.strip_cells()[2]
    used = status.draw(dm.screen, area, dm.font, dm.pal.text, dm.status)
    assert area.contains(used) and used.w > 90
    narrow = pygame.Rect(area.right - 60, area.y, 60, area.h)  # room for the time only
    assert status.draw(dm.screen, narrow, dm.font, dm.pal.text, dm.status).w <= 60
    dm.end_session()
    pygame.quit()
