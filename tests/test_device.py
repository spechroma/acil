"""Gerçek cihaz katmanı, sahte I2C hattı ve sahte komutlarla."""

import pytest
from fastapi.testclient import TestClient

from acil import app as app_module
from acil.battery import CONFIRM_READS, COUNTDOWN_SECONDS, PowerMonitor
from acil.config import Config
from acil.system import HOTSPOT, PiSystem
from acil.ups import ADDRESS, UpsHat


class Bus:
    """UPS HAT (E) yazmaçları; 16 bitlik değerlerde düşük bayt önce gelir."""

    def __init__(self, vbus=0, pack=15000, current=-400, cells=(3750, 3750, 3750, 3750), identity=0x0A):
        self.memory = {0x00: identity}
        self.words = {0x10: vbus, 0x20: pack, 0x22: current & 0xFFFF, **{0x30 + 2 * i: c for i, c in enumerate(cells)}}

    def read_i2c_block_data(self, address, register, length):
        assert address == ADDRESS
        for at, value in self.words.items():
            self.memory[at], self.memory[at + 1] = value & 0xFF, value >> 8
        return [self.memory[register + i] for i in range(length)]


def test_ups_values():
    r = UpsHat(Bus(current=-1)).read()
    assert (r.voltage, r.current, r.plugged, r.lowest) == (15.0, -0.001, False, 3.75)  # üretici örneği -1'i 0 okur
    assert UpsHat(Bus(vbus=12000, current=1500)).read().plugged
    assert UpsHat(Bus(vbus=12000, current=0)).read().plugged  # pil dolu
    assert not UpsHat(Bus(vbus=5000, current=-900)).read().plugged  # telefonu besliyor


@pytest.mark.parametrize("bus", [Bus(identity=0xFF), Bus(pack=0), Bus(cells=(3750, 0, 3750, 3750)), Bus(pack=0xFFFF)])
def test_ups_bad_data_is_not_an_empty_battery(bus):
    fired = []
    monitor = PowerMonitor(UpsHat(bus), lambda: fired.append(1), clock=lambda: 0)
    for _ in range(5):
        monitor.poll()
    assert not fired and monitor.status()["available"] is False


def test_one_weak_cell_shuts_down_although_pack_looks_fine():
    now, fired = [0], []
    monitor = PowerMonitor(UpsHat(Bus(pack=14350, cells=(3750, 3750, 3750, 3100))), lambda: fired.append(1), clock=lambda: now[0])
    for _ in range(CONFIRM_READS):
        monitor.poll()
    assert monitor.status()["level"] == "critical" and monitor.status()["uneven"]
    now[0] = COUNTDOWN_SECONDS
    monitor.poll()
    assert fired


class Commands:
    def __init__(self):
        self.calls, self.active, self.broken = [], False, False

    def __call__(self, *command):
        if self.broken:
            raise OSError("olmadı")
        self.calls.append(" ".join(command))
        if command[:3] == ("nmcli", "connection", "up"):
            self.active = True
        if command[:3] == ("nmcli", "connection", "down"):
            self.active = False
        return f"{HOTSPOT}\n" if self.active else ""


def test_hotspot_commands_and_status_cache(tmp_path):
    now, run = [0], Commands()
    system = PiSystem(run, tmp_path, lambda: now[0])
    for _ in range(5):
        assert system.hotspot is False
    assert len(run.calls) == 1
    system.set_hotspot(True)
    assert system.hotspot is True
    run.active = False  # başka bir nedenle kapandı
    now[0] = 31
    assert system.hotspot is False
    system.set_hotspot(False)
    assert run.calls[-2] == "nmcli radio wifi off" or run.calls[-1] == "nmcli radio wifi off"


def test_brightness_never_goes_dark(tmp_path):
    system = PiSystem(Commands(), tmp_path)
    assert system.brightness is None
    (tmp_path / "ekran").mkdir()
    (tmp_path / "ekran/max_brightness").write_text("31")
    (tmp_path / "ekran/brightness").write_text("31")
    system.set_brightness(0)
    assert (tmp_path / "ekran/brightness").read_text() == "3" and system.brightness == 10


def test_real_device_app(tmp_path, monkeypatch):
    run = Commands()
    monkeypatch.setattr(app_module, "PiSystem", lambda: PiSystem(run, tmp_path))
    monkeypatch.setattr(app_module, "UpsHat", lambda: UpsHat(Bus()))
    (tmp_path / "d").mkdir()
    (tmp_path / "d/wifi.json").write_text('{"ad": "acil-1", "parola": "deneme123"}')
    app = app_module.create_app(Config(device="pi", data_dir=tmp_path / "d", content_dir=tmp_path, kiwix_port=1))
    with TestClient(app, base_url="http://127.0.0.1") as c:
        assert c.post("/api/dev/battery", json={"percent": 1}).status_code in (404, 405)
        status = c.get("/api/status").json()
        assert status["simulated"] is False and status["network"] is None and status["brightness"] is None
        c.post("/api/hotspot", json={"enabled": True})
        assert c.get("/api/status").json()["network"]["ad"] == "acil-1"
        assert c.post("/api/brightness", json={"percent": 50}).status_code == 502
        run.broken = True
        assert c.post("/api/poweroff").status_code == 502
        run.broken = False
        assert c.post("/api/poweroff").status_code == 200 and run.calls[-1] == "systemctl poweroff"


def test_unreadable_settings_hide_the_unapproved_guide(tmp_path):
    (tmp_path / "kurulum.json").write_text("bozuk")
    text = Config().guide_file.read_text("utf-8")
    for approval, shown in (("onay:", False), ("onay: Ad Soyad, 2027-01-15", False), ("onay: kaynaklara dayalı, 2026-12-25", True)):
        guide = tmp_path / "rehber.md"
        guide.write_text(approval + text[text.index("\n"):], "utf-8")
        c = TestClient(app_module.create_guest_app(Config(content_dir=tmp_path, kiwix_port=1, guide_file=guide)))
        assert c.get("/api/services").json()["guide"] is shown
