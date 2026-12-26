import pytest

from acil.battery import (
    CELLS, MockBattery, PowerMonitor, Reading, ocv_from_percent, percent_from_ocv,
)


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Fixed:
    def __init__(self, percent=50, plugged=False, current=0.0):
        self.percent, self.plugged, self.current, self.fail = percent, plugged, current, False

    def read(self):
        if self.fail:
            raise OSError("i2c")
        return Reading(ocv_from_percent(self.percent) * CELLS, self.current, self.plugged)


def make(**kw):
    clock, fired, battery = Clock(), [], Fixed(**kw)
    return battery, PowerMonitor(battery, lambda: fired.append(1), clock), clock, fired


@pytest.mark.parametrize("p", [0, 3, 10, 47, 90, 100])
def test_curve_round_trip(p):
    assert percent_from_ocv(ocv_from_percent(p)) == pytest.approx(p)


def test_curve_clamps():
    assert percent_from_ocv(2.5) == 0
    assert percent_from_ocv(4.4) == 100


def test_load_sag_is_compensated():
    clock = Clock()
    battery = MockBattery(percent=50, load_w=10, clock=clock)
    monitor = PowerMonitor(battery, lambda: None, clock)
    monitor.poll()
    assert monitor.status()["percent"] == 50


def test_single_low_reading_does_not_start_countdown():
    battery, monitor, _, fired = make(percent=50)
    for _ in range(4):
        monitor.poll()
    battery.percent = 2
    monitor.poll()
    battery.percent = 50
    for _ in range(5):
        monitor.poll()
    assert monitor.status()["countdown"] is None and not fired


def test_confirmed_low_shuts_down_once_after_countdown():
    _, monitor, clock, fired = make(percent=8)
    for _ in range(3):
        monitor.poll()
    assert monitor.status()["countdown"] == 30
    clock.now = 29
    monitor.poll()
    assert not fired
    for clock.now in (30, 32, 34):
        monitor.poll()
    assert fired == [1]


def test_plugging_in_cancels():
    battery, monitor, clock, fired = make(percent=8)
    for _ in range(3):
        monitor.poll()
    battery.plugged = True
    monitor.poll()
    clock.now = 60
    monitor.poll()
    assert monitor.status()["countdown"] is None and not fired


def test_undervoltage_triggers_even_if_percent_looks_fine():
    # Ağır yükte düzeltilmiş yüzde yüksek çıksa da hücre 3,0 V altına inmemeli.
    battery, monitor, _, _ = make()
    battery.read = lambda: Reading(2.95 * CELLS, -20.0, False)
    for _ in range(3):
        monitor.poll()
    assert monitor.percent > 10
    assert monitor.status()["level"] == "critical"


def test_read_error_is_not_low_battery_but_keeps_countdown():
    battery, monitor, clock, fired = make(percent=50)
    battery.fail = True
    for _ in range(5):
        monitor.poll()
    assert monitor.status() == {"available": False, "level": "unknown"} and not fired

    battery.fail, battery.percent = False, 5
    for _ in range(3):
        monitor.poll()
    battery.fail, clock.now = True, 31
    monitor.poll()
    assert fired == [1]


def test_warning_level():
    _, monitor, _, _ = make(percent=14)
    monitor.poll()
    assert monitor.status()["level"] == "warning"
