from pathlib import Path

from fastapi.testclient import TestClient

from acil import disk
from acil.battery import LaptopMonitor
from acil.setup import create_setup_app

def test_ordinary_setup_cannot_restart_the_machine(tmp_path):
    client = TestClient(create_setup_app(tmp_path / "hedef", tmp_path), base_url="http://127.0.0.1")
    assert "diskler" not in client.get("/api/katalog").json() and client.post("/api/yeniden-baslat").status_code in (404, 405)


def battery(folder, **values):
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in {"type": "Battery", "capacity": 50, "status": "Discharging", "voltage_now": 12000000, "power_now": 10000000, "energy_now": 25000000, "energy_full": 50000000, **values}.items():
        (folder / name).write_text(str(value))


def test_laptop_battery(tmp_path):
    now, off = [0], []
    monitor = LaptopMonitor(lambda: off.append(1), tmp_path, lambda: now[0])
    battery(tmp_path / "fare", scope="Device")
    monitor.poll()
    assert monitor.status() == {"absent": True, "level": "none"}  # masaüstü: kablosuz farenin pili sayılmaz
    battery(tmp_path / "BAT0")
    monitor.poll()
    assert {k: monitor.status()[k] for k in ("percent", "plugged", "hours_left", "level")} == {"percent": 50, "plugged": False, "hours_left": 2.5, "level": "normal"}
    battery(tmp_path / "BAT0", energy_now=2000000)
    for _ in range(3):
        monitor.poll()
    assert monitor.status()["level"] == "critical" and not off
    battery(tmp_path / "BAT0", energy_now=2000000, status="Charging")
    monitor.poll()
    assert monitor.status()["level"] == "normal"
    battery(tmp_path / "BAT0", energy_now=2000000)
    for _ in range(3):
        monitor.poll()
    now[0] = 31
    monitor.poll()
    assert off == [1]


def test_remote_setup_needs_the_code_and_installs_here(tmp_path, monkeypatch):
    from acil import setup as kurulum

    ran = []
    monkeypatch.setattr(kurulum.diskler, "patient", lambda *c, **k: ran.append(c) or "")
    app = create_setup_app(tmp_path / "hedef", tmp_path, run=lambda *c: ran.append(c) or "", code="482913")
    client = TestClient(app, base_url="http://192.168.1.40:8070")  # ağdaki bilgisayardan, cihazın adresiyle
    assert client.get("/api/katalog").status_code == 401
    assert client.get("/api/katalog", headers={"x-kurulum-kodu": "000000"}).status_code == 401
    good = {"x-kurulum-kodu": "482913"}
    shown = client.get("/api/katalog", headers=good).json()
    assert shown["uzak"] and shown["disk_toplam"] > 0
    assert client.post("/api/yeniden-baslat", headers=good).status_code == 409
    assert client.post("/api/kur", headers=good, json={"icerik": [], "moduller": ["gps"]}).status_code == 202
    app.state.installer.wait(10)
    assert app.state.installer.state == "bitti"
    assert ran[-1][0] == "sh" and ran[-1][1].endswith("sistem/kur.sh")
    assert client.post("/api/yeniden-baslat", headers=good).status_code == 202 and ran[-1] == ("systemctl", "reboot")
    for _ in range(10):
        client.get("/api/durum", headers={"x-kurulum-kodu": "1"})
    assert client.get("/api/durum", headers=good).status_code == 429  # tahmin denemesi durdurulur


def test_local_setup_needs_no_code_and_refuses_other_hosts(tmp_path):
    client = TestClient(create_setup_app(tmp_path / "hedef", tmp_path, code=""), base_url="http://192.168.1.40:8070")
    assert client.get("/api/katalog").status_code == 400


def test_remote_setup_protects_the_content(tmp_path, monkeypatch):
    from acil import setup as kurulum

    ran = []
    monkeypatch.setattr(kurulum.diskler, "patient", lambda *c, **k: ran.append(c) or "")
    app = create_setup_app(tmp_path / "srv/icerik", tmp_path, run=lambda *c: ran.append(c) or "", code="1")
    client = TestClient(app, base_url="http://acil.local:8070")
    assert client.post("/api/kur", headers={"x-kurulum-kodu": "1"}, json={"icerik": []}).status_code == 202
    app.state.installer.wait(10)
    made = [c[0] for c in ran if c[0] in ("fallocate", "mkfs.ext4", "mount")]
    assert made == ["fallocate", "mkfs.ext4", "mount"]
    assert ran[0][-1] == str(tmp_path / "srv/icerik.img") and ran[2][-2:] == (str(tmp_path / "srv/icerik.img"), str(tmp_path / "srv/icerik"))


def test_failed_remote_setup_can_be_tried_again(tmp_path, monkeypatch):
    from acil import setup as kurulum

    monkeypatch.setattr(kurulum.diskler, "patient", lambda *c, **k: "")
    target = tmp_path / "srv/icerik"
    target.mkdir(parents=True)
    with open(tmp_path / "srv/icerik.img", "wb") as f:
        f.truncate(3 * 1024**3)  # ilk denemede açılan içerik dosyası
    monkeypatch.setattr(kurulum.os.path, "ismount", lambda p: Path(p) == target)
    app = create_setup_app(target, tmp_path, run=lambda *c: "", code="1")
    app.state.installer.free_bytes = lambda: 100 * 1024**2  # içerik dosyasının içi: yer az görünür
    client = TestClient(app, base_url="http://acil.local:8070")
    assert client.post("/api/kur", headers={"x-kurulum-kodu": "1"}, json={"icerik": []}).status_code == 202
    app.state.installer.wait(10)


def test_small_content_image_is_grown(tmp_path, monkeypatch):


    image, target, ran = tmp_path / "icerik.img", tmp_path / "icerik", []
    image.write_bytes(b"x" * 1024)
    target.mkdir()
    monkeypatch.setattr(disk.os.path, "ismount", lambda p: True)
    disk.content_image(target, 1024**2, lambda *c: ran.append(c[0]))
    assert ran == ["umount", "truncate", "e2fsck", "resize2fs", "mount"]
    ran.clear()
    image.write_bytes(b"x" * 1024**2)
    disk.content_image(target, 512, lambda *c: ran.append(c[0]))  # yeterince büyük: dokunulmaz
    assert ran == []


def test_headless_setup_needs_an_admin_password_kept_outside_the_content(tmp_path, monkeypatch):
    import json

    from acil import setup as kurulum
    from acil import yonetici

    ran = []
    monkeypatch.setattr(kurulum.diskler, "patient", lambda *c, **k: ran.append(c) or "")
    data = tmp_path / "var/lib/acil"
    app = create_setup_app(tmp_path / "srv/icerik", tmp_path, run=lambda *c: ran.append(c) or "", code="1", device_data=data)
    client = TestClient(app, base_url="http://acil.local:8070")
    code = {"x-kurulum-kodu": "1"}
    answer = client.post("/api/kur", headers=code, json={"icerik": [], "ekran": False})
    assert answer.status_code == 422 and "yönetici parolası" in answer.json()["detail"]
    assert client.post("/api/kur", headers=code, json={"icerik": [], "ekran": False, "yonetici": "kisa"}).status_code == 422
    assert client.post("/api/kur", headers=code, json={"icerik": [], "ekran": False, "yonetici": "deprem-cantasi"}).status_code == 202
    app.state.installer.wait(10)
    saved = (tmp_path / "srv/icerik/kurulum.json").read_text()
    assert json.loads(saved)["ekran"] is False and "deprem" not in saved and "yonetici" not in saved
    assert yonetici.Yonetici(data / "yonetici.json").login("deprem-cantasi", "x")
    assert "wifi" not in client.get("/api/durum", headers=code).json()  # kur.sh ağı üretmeden gösterilecek bir şey yok
    (data / "wifi.json").write_text(json.dumps({"ad": "ACIL-abcd", "parola": "x2y3z4w5v6"}))
    assert client.get("/api/durum", headers=code).json()["wifi"] == {"ad": "ACIL-abcd", "parola": "x2y3z4w5v6"}


def test_screen_is_detected(tmp_path):
    from acil.cihaz import screen

    port = tmp_path / "card1-HDMI-A-1"
    port.mkdir()
    (port / "status").write_text("disconnected\n")
    assert not screen(tmp_path)
    (tmp_path / "card1-DSI-1").mkdir()
    (tmp_path / "card1-DSI-1/status").write_text("connected\n")
    assert screen(tmp_path)
