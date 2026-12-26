import json

import httpx
import pytest
from fastapi.testclient import TestClient

from acil.app import create_app, create_guest_app
from acil.config import Config

KISI = {"ad": "Ayşe Yılmaz", "durum": "Yaralı", "yas": "yaklaşık 40", "konum": "Okul bahçesi", "aciklama": "Sol bacakta kırık", "iletisim": "", "bildiren": "Mehmet"}


@pytest.fixture
def config(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": ["kayit"]}))
    return config


@pytest.fixture
def device(config):
    app = create_app(config)
    with TestClient(app, base_url="http://127.0.0.1:8080") as c:
        c.app_object = app
        yield c


@pytest.fixture
def phone(config, device):
    """Wi-Fi'deki telefon: misafir paneli istekleri gerçek cihaz paneline iletir."""
    transport = httpx.ASGITransport(app=device.app_object)
    with TestClient(create_guest_app(config, panel_transport=transport), base_url="http://10.42.0.1") as c:
        yield c


def test_device_crud_and_validation(device):
    saved = device.post("/api/kayit", json=KISI).json()
    assert saved["ad"] == "Ayşe Yılmaz" and saved["olusturma"] == saved["guncelleme"]
    changed = device.put(f"/api/kayit/{saved['id']}", json={**KISI, "durum": "Güvende"}).json()
    assert changed["durum"] == "Güvende" and changed["olusturma"] == saved["olusturma"]
    data = device.get("/api/kayit").json()
    assert data["durumlar"] == ["Yaralı", "Kayıp", "Güvende", "Vefat"]
    assert [k["durum"] for k in data["kayitlar"]] == ["Güvende"]
    for bad in ({"ad": ""}, {"durum": "Bilinmiyor"}, {"aciklama": "x" * 2001}):
        assert device.post("/api/kayit", json={**KISI, **bad}).status_code == 422
    assert device.delete(f"/api/kayit/{saved['id']}").status_code == 204
    assert device.put(f"/api/kayit/{saved['id']}", json=KISI).status_code == 404


def test_delete_all_leaves_no_trace(device, config):
    for i in range(3):
        device.post("/api/kayit", json={**KISI, "ad": f"Gizli Kişi {i}"})
    assert device.delete("/api/kayit").json() == {"silinen": 3}
    assert device.get("/api/kayit").json()["kayitlar"] == []
    assert b"Gizli" not in (config.data_dir / "kayit.db").read_bytes()


def test_records_need_the_tool(config):
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": []}))
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        assert c.get("/api/kayit").status_code == 404
        assert c.get("/api/services").json()["kayit"] is None


def test_default_is_shared_with_password(device, phone, config):
    ayar = device.get("/api/kayit/ayar").json()
    assert ayar["paylasim"] == "parolali" and len(ayar["parola"]) == 8 and ayar["parola"].isdigit()
    assert (config.data_dir / "kayit.db").stat().st_mode & 0o777 == 0o600
    assert device.get("/api/services").json()["kayit"] == {"paylasim": "parolali", "giris": True}
    assert phone.get("/api/services").json()["kayit"] == {"paylasim": "parolali", "giris": False}
    assert phone.get("/api/kayit").status_code == 401
    assert phone.post("/api/kayit", json=KISI).status_code == 401


def test_phone_logs_in_adds_and_edits_but_cannot_delete(device, phone):
    parola = device.get("/api/kayit/ayar").json()["parola"]
    assert phone.post("/api/kayit/giris", json={"parola": "1234"}).status_code == 403
    assert phone.post("/api/kayit/giris", json={"parola": f"{parola[:4]} {parola[4:]}"}).json() == {"giris": True}
    assert phone.get("/api/services").json()["kayit"]["giris"] is True
    saved = phone.post("/api/kayit", json=KISI)
    assert saved.status_code == 201
    kisi = saved.json()["id"]
    assert phone.put(f"/api/kayit/{kisi}", json={**KISI, "durum": "Güvende"}).json()["durum"] == "Güvende"
    assert [k["durum"] for k in device.get("/api/kayit").json()["kayitlar"]] == ["Güvende"]
    assert phone.delete(f"/api/kayit/{kisi}").status_code in (404, 405)
    for path in ("/api/kayit/ayar", "/api/kayit/parola", "/api/kayit-ag/durum"):
        assert phone.get(path).status_code in (404, 405)
        assert phone.post(path, json={"paylasim": "acik"}).status_code in (404, 405)
    assert device.get("/api/kayit/ayar").json()["paylasim"] == "parolali"


def test_new_password_logs_phones_out(device, phone):
    parola = device.get("/api/kayit/ayar").json()["parola"]
    phone.post("/api/kayit/giris", json={"parola": parola})
    assert phone.get("/api/kayit").status_code == 200
    device.post("/api/kayit/parola")
    assert phone.get("/api/kayit").status_code == 401


def test_open_and_closed_sharing(device, phone):
    device.post("/api/kayit", json=KISI)
    device.post("/api/kayit/ayar", json={"paylasim": "acik"})
    assert phone.get("/api/services").json()["kayit"] == {"paylasim": "acik", "giris": True}
    assert len(phone.get("/api/kayit").json()["kayitlar"]) == 1
    assert phone.post("/api/kayit/giris", json={"parola": device.get("/api/kayit/ayar").json()["parola"]}).status_code == 403
    device.post("/api/kayit/ayar", json={"paylasim": "kapali"})
    assert phone.get("/api/services").json()["kayit"] is None
    assert phone.get("/api/kayit").status_code == 401
    assert device.post("/api/kayit/ayar", json={"paylasim": "herkes"}).status_code == 422


def test_wrong_passwords_are_slowed_down(device, phone):
    parola = device.get("/api/kayit/ayar").json()["parola"]
    codes = [phone.post("/api/kayit/giris", json={"parola": "1234"}).status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]
    assert phone.post("/api/kayit/giris", json={"parola": parola}).status_code == 429  # doğru parola da bekler


def test_other_pages_cannot_write_records(device, phone):
    device.post("/api/kayit/ayar", json={"paylasim": "acik"})
    # Kütüphane (8081) içindeki bir sayfa telefonun tarayıcısından kayıt ekleyemesin.
    assert phone.post("/api/kayit", json=KISI, headers={"origin": "http://10.42.0.1:8081"}).status_code == 403
    assert phone.post("/api/kayit", json=KISI, headers={"origin": "http://10.42.0.1"}).status_code == 201


def test_phone_without_panel_sees_no_records(config):
    def down(request):
        raise httpx.ConnectError("kapalı")
    with TestClient(create_guest_app(config, panel_transport=httpx.MockTransport(down)), base_url="http://10.42.0.1") as c:
        assert c.get("/api/services").json()["kayit"] is None
        assert c.get("/api/kayit").status_code == 502


def test_export_to_usb_for_officials(device, config):
    assert device.post("/api/kayit/aktar", json={}).status_code == 409  # boş liste aktarılmaz
    device.post("/api/kayit", json=KISI)
    device.post("/api/kayit", json={**KISI, "ad": "=HYPERLINK(\"http://x\")", "durum": "Kayıp", "aciklama": "-2+3"})
    done = device.post("/api/kayit/aktar", json={"dil": "tr"}).json()
    assert done["kisi"] == 2 and done["file"].startswith("acil-kayitlar-") and done["file"].endswith(".csv")
    data = (config.data_dir / "sahte-usb" / done["file"]).read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")  # Excel Türkçe harfleri doğru açsın
    import csv, io
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    assert rows[0][:2] == ["Ad soyad", "Durum"] and rows[1][:4] == ["Ayşe Yılmaz", "Yaralı", "yaklaşık 40", "Okul bahçesi"]
    assert rows[2][0] == "'=HYPERLINK(\"http://x\")" and rows[2][4] == "'-2+3"  # formül olarak çalışmaz
    english = device.post("/api/kayit/aktar", json={"dil": "en"}).json()
    assert english["file"] != done["file"]
    rows = list(csv.reader(io.StringIO((config.data_dir / "sahte-usb" / english["file"]).read_text("utf-8-sig"))))
    assert rows[0][0] == "Full name" and rows[1][1] == "Injured"
    assert not list((config.data_dir / "sahte-usb").glob("*.yarim"))


def test_phone_cannot_export(device, phone):
    device.post("/api/kayit/ayar", json={"paylasim": "acik"})
    assert phone.post("/api/kayit/aktar", json={}).status_code in (404, 405)
