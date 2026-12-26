"""Hava ve sarsıntı: sensör sürücüleri (sahte I2C ile), düzeltme formülleri, algılayıcı, kayıtlar, panel uçları."""

import json
import math
import struct
import time

import pytest
from fastapi.testclient import TestClient

from acil import olcum, sensor
from acil.app import create_app
from acil.config import Config
from acil.olcum import Detector, Hava, Sarsinti, intensity, quality
from acil.sensor import MockAccelerometer, Weather, _crc8, compensate, find, pms_frame


def test_bmp280_datasheet_example():
    """Bosch BMP280 belgesi, bölüm 3.12'deki hesap örneği: 25,08 °C ve 100653,27 Pa."""
    w = compensate((27504, 26435, -1000), (36477, -10685, 3024, 2855, 140, -7, 15500, -14600, 6000), None, 519888, 415148, 0)
    assert w.sicaklik == pytest.approx(25.08, abs=0.01) and w.basinc == pytest.approx(1006.53, abs=0.01) and w.nem is None


def test_sensirion_crc_and_pms_frame():
    assert _crc8(b"\xbe\xef") == 0x92  # Sensirion belgesindeki örnek
    data = [0, 0, 0, 5, 12, 20] + [0] * 7
    body = b"\x42\x4d" + struct.pack(">H", 28) + struct.pack(">13H", *data)
    frame = body + struct.pack(">H", sum(body) & 0xFFFF)
    assert pms_frame(b"\x00\x13" + frame) == Weather(pm1=5.0, pm25=12.0, pm10=20.0)
    assert pms_frame(frame[:-1] + b"\x00") is None


class FakeBus:
    """Yalnız kimlik yazmaçlarını ve veri bloklarını yanıtlayan sahte I2C veriyolu."""

    def __init__(self, devices):
        self.devices, self.writes = devices, []

    def read_byte_data(self, address, register):
        try:
            return self.devices[address][register]
        except KeyError:
            raise OSError(121, "yanıt yok") from None

    def read_i2c_block_data(self, address, register, length):
        regs = self.devices[address]
        return [regs.get(register + i, 0) for i in range(length)]

    def write_byte_data(self, address, register, value):
        self.writes.append((address, register, value))

    def i2c_rdwr(self, *msgs):
        raise OSError(121, "yanıt yok")


def test_sensors_are_told_apart_by_their_identity():
    raw = 256000 // 2  # ADXL355: 0,5 g, 20 bit
    adxl355 = {0x00: 0xAD, 0x02: 0xED, 0x08: raw >> 12, 0x09: (raw >> 4) & 0xFF, 0x0A: (raw & 0xF) << 4}
    found = find(FakeBus({0x1D: adxl355}), toz_port="/yok")
    assert found["ivme"].name == "ADXL355" and found["hava"] is None and found["toz"] is None
    assert found["ivme"].read()[0] == pytest.approx(0.5)
    found = find(FakeBus({0x53: {0x00: 0xE5, 0x32: 0x00, 0x33: 0x01}, 0x69: {0x75: 0x68}}), toz_port="/yok")
    assert found["ivme"].name == "ADXL345" and found["ivme"].read()[0] == pytest.approx(256 * 0.0039)
    found = find(FakeBus({0x68: {0x75: 0x70, 0x3B: 0x40, 0x3C: 0x00}}), toz_port="/yok")
    assert found["ivme"].name == "MPU6500" and found["ivme"].read()[0] == pytest.approx(1.0)


def test_detector_ignores_knocks_and_records_shaking():
    acc, det, events, t = MockAccelerometer(), Detector(), [], [0.0]

    def run(n, source=None):
        for i in range(n):
            t[0] += 0.01
            e = det.feed(t[0], source(i) if source else acc.read())
            if e:
                events.append(e)
    run(6000)
    assert events == []  # sessizlikte yanlış alarm yok
    run(15, lambda i: (0.3 * math.sin(i), 0.0, 1.0))  # kapı çarpması
    run(1500)
    assert events == []
    acc.shake(6)
    run(3000)
    assert len(events) == 1 and 5 <= events[0]["sure"] <= 7 and events[0]["siddet"] >= 5
    assert len(events[0]["dalga"]) > 50 * 6 and events[0]["once"] == pytest.approx(5, abs=0.1)


def test_intensity_and_air_quality_bands():
    assert [intensity(p) for p in (0.02, 0.1, 0.5, 1, 3, 8)] == [2, 3, 5, 6, 8, 9]
    assert quality(None, None) is None and quality(8, 20) == "İyi" and quality(40, 20) == "Hassas kişiler için sağlıksız"
    assert quality(10, 200) == "Hassas kişiler için sağlıksız" and quality(300, None) == "Tehlikeli"


def test_weather_log_averages_and_warns_on_falling_pressure(tmp_path):
    log, now = Hava(tmp_path / "hava.db"), 1_000_000.0
    for k in range(48, -1, -1):  # 4 saat, 5 dakikada bir; basınç saatte 1,2 hPa düşüyor
        when = now - k * 300
        log.add(when, [Weather(sicaklik=20.0, basinc=1010 - (48 - k) * 0.1), Weather(sicaklik=22.0, nem=None)])
    s = log.summary(now)
    assert s["son"]["sicaklik"] == 21.0 and s["son"]["nem"] is None
    assert s["basinc_3s"] == pytest.approx(-3.6, abs=0.3) and s["uyari"] == "dusus"
    log.add(now + 300, [Weather()])  # boş okuma yazılmaz
    assert len(log.series(0)) == 49


def test_shake_log(tmp_path):
    log = Sarsinti(tmp_path / "s.db")
    log.add({"baslangic": 5.0, "sure": 3.0, "tepe": 0.4, "siddet": 5, "dalga": [0.1, 0.4], "aralik": 0.02, "once": 5.0}, "ADXL345")
    row = log.list()[0]
    assert row["sensor"] == "ADXL345" and log.get(row["id"])["dalga"]["deger"] == [0.1, 0.4]
    log.clear()
    assert log.list() == [] and log.get(row["id"]) is None


def panel(tmp_path, tools):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": tools}))
    return TestClient(create_app(config), base_url="http://127.0.0.1:8080")


def test_panel_hides_tools_that_are_not_installed(tmp_path):
    with panel(tmp_path, []) as c:
        assert c.get("/api/hava").status_code == 404 and c.get("/api/sarsinti").status_code == 404
        s = c.get("/api/services").json()
        assert s["hava"] is False and s["sarsinti"] is False


def test_panel_shows_mock_weather_and_records_a_fake_shake(tmp_path, monkeypatch):
    with panel(tmp_path, ["hava", "sarsinti"]) as c:
        s = c.get("/api/hava?gun=7").json()
        assert len(s["seri"]) > 800 and s["son"]["sicaklik"] is not None and s["sensor"]["hava"].startswith("Sahte")
        assert c.get("/api/services").json()["sarsinti"] is True
        for _ in range(100):  # algılayıcının 30 saniyelik ısınması
            if c.get("/api/sarsinti").json()["sensor"]:
                break
            time.sleep(0.05)
        assert c.get("/api/sarsinti").json()["deneme"] is True
        assert c.post("/api/sarsinti/deneme").status_code == 202
        assert c.get("/api/sarsinti/999").status_code == 404
        assert c.delete("/api/sarsinti").status_code == 204
