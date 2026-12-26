import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from acil.app import create_app, create_guest_app
from acil.config import Config


@pytest.fixture
def config(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": ["sohbet"]}))
    return config


@pytest.fixture
def device(config):
    app = create_app(config)
    with TestClient(app, base_url="http://127.0.0.1:8080") as c:
        c.app_object = app
        yield c


def phone_for(config, device):
    transport = httpx.ASGITransport(app=device.app_object)
    return TestClient(create_guest_app(config, panel_transport=transport), base_url="http://10.42.0.1")


@pytest.fixture
def phones(config, device):
    with phone_for(config, device) as a, phone_for(config, device) as b, phone_for(config, device) as c:
        yield a, b, c


def join(phone, name):
    res = phone.post("/api/sohbet/katil", json={"ad": name})
    assert res.status_code == 200, res.text
    assert "anahtar" not in res.json()  # anahtar yalnız çerezde durur
    return res.json()["id"]


def news(client, after=0):
    return client.get("/api/sohbet/yeni", params={"sonra": after}).json()


def test_public_room_and_private_messages(device, phones):
    elif_, murat, ali = phones
    elif_id, murat_id = join(elif_, "Elif"), join(murat, "Murat")
    join(ali, "Ali")
    assert elif_.post("/api/sohbet", json={"metin": "Herkese merhaba"}).status_code == 201
    assert elif_.post("/api/sohbet", json={"metin": "Murat, ilacın bende", "alici": murat_id}).status_code == 201
    assert [m["metin"] for m in news(murat)["mesajlar"]] == ["Herkese merhaba", "Murat, ilacın bende"]
    assert [m["metin"] for m in news(ali)["mesajlar"]] == ["Herkese merhaba"]  # başkasının özel mesajı görünmez
    assert [m["metin"] for m in news(device)["mesajlar"]] == ["Herkese merhaba"]  # cihaz ekranı da görmez
    private = news(elif_)["mesajlar"][1]
    assert (private["gonderen_ad"], private["alici"], private["alici_ad"]) == ("Elif", murat_id, "Murat")
    murat.post("/api/sohbet", json={"metin": "Sağ ol", "alici": elif_id})
    assert [m["metin"] for m in news(elif_)["mesajlar"]][-1] == "Sağ ol"


def test_same_nickname_is_not_the_same_person(device, phones):
    real, fake, _ = phones
    real_id = join(real, "Elif")
    friend = phones[2]
    join(friend, "Zeynep")
    friend.post("/api/sohbet", json={"metin": "gizli", "alici": real_id})
    fake_id = join(fake, "Elif")
    assert fake_id != real_id
    assert [m["metin"] for m in news(fake)["mesajlar"]] == []
    assert [m["metin"] for m in news(real)["mesajlar"]] == ["gizli"]


def test_rejoining_keeps_identity_and_renames(device, phones):
    phone = phones[0]
    first = join(phone, "Elif")
    assert join(phone, "Elif (okul)") == first
    assert phone.get("/api/sohbet/ben").json()["ad"] == "Elif (okul)"


def test_phone_must_join_first(phones):
    phone = phones[0]
    assert phone.get("/api/services").json()["sohbet"] is True
    assert phone.get("/api/sohbet/ben").status_code == 401
    assert phone.get("/api/sohbet/yeni").status_code == 401
    assert phone.post("/api/sohbet", json={"metin": "x"}).status_code == 401


def test_device_takes_part_and_cannot_be_imitated(device, phones):
    assert device.get("/api/sohbet/ben").json() == {"id": None}
    assert device.post("/api/sohbet", json={"metin": "x"}).status_code == 409
    assert device.post("/api/sohbet/katil", json={"ad": "Koordinasyon"}).json() == {"id": 1, "ad": "Koordinasyon", "cihaz": True}
    device.post("/api/sohbet", json={"metin": "Su dağıtımı 14'te"})
    phone = phones[0]
    join(phone, "Koordinasyon")
    phone.post("/api/sohbet", json={"metin": "sahte", "cihaz": True})
    assert [(m["gonderen_ad"], m["cihaz"]) for m in news(phone)["mesajlar"]] == [("Koordinasyon", True), ("Koordinasyon", False)]
    people = news(phone)["kisiler"]
    assert [(p["ad"], p["cihaz"]) for p in people] == [("Koordinasyon", True)]
    phone.post("/api/sohbet", json={"metin": "Cihaza özel", "alici": 1})
    assert news(device)["mesajlar"][-1]["metin"] == "Cihaza özel"


def test_message_arrives_while_waiting(device, phones):
    waiting, sender, _ = phones
    join(waiting, "Bekleyen")
    join(sender, "Yazan")
    start = news(waiting)
    result = {}

    def wait():
        began = time.monotonic()
        result["data"] = waiting.get("/api/sohbet/yeni", params={"sonra": start["son"], "donem": start["donem"], "bekle": True}).json()
        result["seconds"] = time.monotonic() - began

    thread = threading.Thread(target=wait)
    thread.start()
    time.sleep(0.5)
    sender.post("/api/sohbet", json={"metin": "anlık"})
    thread.join(10)
    assert [m["metin"] for m in result["data"]["mesajlar"]] == ["anlık"]
    assert result["seconds"] < 3  # 25 saniyelik süre dolmadan geldi


def test_device_deletes_public_messages_and_clients_reload(device, phones):
    phone, friend, _ = phones
    friend_id = join(friend, "Arkadaş")
    join(phone, "Elif")
    bad = phone.post("/api/sohbet", json={"metin": "kötü söz"}).json()
    private = phone.post("/api/sohbet", json={"metin": "özel", "alici": friend_id}).json()
    before = news(phone)
    assert device.delete(f"/api/sohbet/{private['id']}").status_code == 404  # özel mesaja dokunmaz
    assert phone.delete(f"/api/sohbet/{bad['id']}").status_code in (404, 405)
    assert device.delete(f"/api/sohbet/{bad['id']}").status_code == 204
    after = phone.get("/api/sohbet/yeni", params={"sonra": before["son"], "donem": before["donem"], "bekle": True}).json()
    assert after["donem"] != before["donem"]  # istemci listeyi baştan yükler
    assert [m["metin"] for m in news(phone)["mesajlar"]] == ["özel"]
    assert device.delete("/api/sohbet").json() == {"silinen": 1}


def test_clear_all_leaves_no_trace(device, phones, config):
    phone, friend, _ = phones
    friend_id = join(friend, "Arkadaş")
    join(phone, "Elif")
    phone.post("/api/sohbet", json={"metin": "çokgizlimesaj", "alici": friend_id})
    device.delete("/api/sohbet")
    assert "çokgizlimesaj".encode() not in (config.data_dir / "sohbet.db").read_bytes()
    assert (config.data_dir / "sohbet.db").stat().st_mode & 0o777 == 0o600


def test_limits(device, phones):
    phone, other, _ = phones
    join(phone, "Hızlı")
    assert phone.post("/api/sohbet", json={"metin": "   "}).status_code == 422
    assert phone.post("/api/sohbet", json={"metin": "x", "alici": 999}).status_code == 404
    me = phone.get("/api/sohbet/ben").json()["id"]
    assert phone.post("/api/sohbet", json={"metin": "x", "alici": me}).status_code == 404  # kendine yazılmaz
    codes = [phone.post("/api/sohbet", json={"metin": str(i)}).status_code for i in range(19)]
    assert codes == [201] * 18 + [429]  # yukarıdaki iki deneme de sayıldı: dakikada 20


def test_new_identities_are_limited(config, device):
    for i in range(5):
        with phone_for(config, device) as p:
            join(p, f"ad{i}")
    with phone_for(config, device) as p:
        assert p.post("/api/sohbet/katil", json={"ad": "altıncı"}).status_code == 429


def test_chat_needs_the_tool(config):
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": []}))
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        assert c.get("/api/sohbet/yeni").status_code == 404
        assert c.get("/api/services").json()["sohbet"] is False
