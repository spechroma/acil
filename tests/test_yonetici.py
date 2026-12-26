"""Telefondan yönetim: yönetici parolası, oturum ve misafir panelinin isteği cihaz paneline iletmesi."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from acil import yonetici
from acil.app import create_app, create_guest_app
from acil.config import Config

PAROLA = "deprem-cantasi"


@pytest.fixture
def config(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": ["pano"], "ekran": False}))
    return config


@pytest.fixture
def device(config):
    app = create_app(config)
    with TestClient(app, base_url="http://127.0.0.1:8080") as c:
        c.app_object = app
        yield c


@pytest.fixture
def phone(config, device):
    transport = httpx.ASGITransport(app=device.app_object)
    with TestClient(create_guest_app(config, panel_transport=transport), base_url="http://10.42.0.1") as c:
        yield c


def test_hash_is_salted_and_checked():
    first, second = yonetici.make_hash(PAROLA), yonetici.make_hash(PAROLA)
    assert first != second and PAROLA not in first
    assert yonetici.check_hash(PAROLA, first) and not yonetici.check_hash("yanlis-parola", first)
    assert not yonetici.check_hash(PAROLA, "bozuk") and not yonetici.check_hash(PAROLA, "md5$1$2$3$x$y")
    with pytest.raises(ValueError):
        yonetici.make_hash("kisa")


def test_file_is_private_and_sessions_end(tmp_path):
    path = tmp_path / "yonetici.json"
    now = [1000.0]
    admins = yonetici.Yonetici(path, clock=lambda: now[0])
    assert not admins.active and admins.login(PAROLA, "a") is None
    yonetici.write(path, PAROLA)
    assert path.stat().st_mode & 0o077 == 0 and PAROLA not in path.read_text()
    token = admins.login(PAROLA, "a")
    assert admins.allowed(token) and not admins.allowed("baska") and not admins.allowed(None)
    now[0] += yonetici.SESSION_SECONDS + 1
    assert not admins.allowed(token)
    token = admins.login(PAROLA, "a")
    admins.change("yeni-parola-123")
    assert not admins.allowed(token) and admins.login(PAROLA, "a") is None


def test_wrong_passwords_lock_for_a_minute(tmp_path):
    now = [0.0]
    yonetici.write(tmp_path / "y.json", PAROLA)
    admins = yonetici.Yonetici(tmp_path / "y.json", clock=lambda: now[0])
    for _ in range(yonetici.FAILS_PER_CLIENT):
        assert admins.login("yanlis", "telefon") is None
    with pytest.raises(yonetici.Locked):
        admins.login(PAROLA, "telefon")  # doğru parola da beklemeli
    assert admins.login(PAROLA, "baska-telefon")
    now[0] += yonetici.WAIT_SECONDS + 1
    assert admins.login(PAROLA, "telefon")


def test_phone_without_password_stays_a_guest(phone, device):
    assert phone.get("/api/yonetici/durum").json() == {"acik": False, "giris": False}
    assert phone.post("/api/yonetici/giris", json={"parola": PAROLA}).status_code == 404
    assert phone.get("/api/notes").status_code in (404, 405)
    assert device.get("/api/yonetici").json() == {"acik": False, "ekran": False}


def test_admin_phone_gets_the_device_panel(phone, device):
    assert device.post("/api/yonetici/parola", json={"parola": "kisa"}).status_code == 422
    assert device.post("/api/yonetici/parola", json={"parola": PAROLA}).json() == {"acik": True}
    assert phone.get("/api/yonetici/durum").json() == {"acik": True, "giris": False}
    assert phone.post("/api/yonetici/giris", json={"parola": "yanlis"}).status_code == 403
    assert phone.post("/api/yonetici/giris", json={"parola": PAROLA}).json() == {"giris": True}
    assert phone.get("/api/yonetici/durum").json()["giris"]

    services = phone.get("/api/services").json()
    assert services["guest"] is False and services["uzak"] and services["yonetici"]
    assert phone.post("/api/notes", json={"body": "Su deposu dolu"}).status_code == 201
    assert [n["body"] for n in device.get("/api/notes").json()] == ["Su deposu dolu"]
    phone.post("/api/pano", json={"ad": "Muhtar", "metin": "Dağıtım saat 3'te"})
    mesaj = device.get("/api/pano").json()[0]
    assert mesaj["cihaz"] is True  # yönetici cihaz adına yazar
    assert phone.delete(f"/api/pano/{mesaj['id']}").status_code == 204  # telefon misafiri silemez, yönetici siler
    assert phone.get("/api/status").json()["surum"]

    # Kütüphane sayfasındaki betik yönetici çerezini kullanamaz.
    assert phone.post("/api/poweroff", headers={"origin": "http://10.42.0.1:8081"}).status_code == 403

    phone.post("/api/yonetici/cikis")
    assert phone.get("/api/services").json()["guest"] is True
    assert phone.get("/api/notes").status_code in (404, 405)


def test_forged_cookie_is_ignored(phone, device):
    device.post("/api/yonetici/parola", json={"parola": PAROLA})
    phone.cookies.set("yonetici", "uydurma")
    assert phone.get("/api/services").json()["guest"] is True
    assert phone.post("/api/poweroff").status_code in (404, 405)
