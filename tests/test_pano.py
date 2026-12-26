import json

import httpx
import pytest
from fastapi.testclient import TestClient

from acil.app import create_app, create_guest_app
from acil.config import Config


@pytest.fixture
def config(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": ["pano"]}))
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


def test_everyone_reads_and_writes_with_a_nickname(device, phone):
    assert phone.get("/api/services").json()["pano"] is True
    sent = phone.post("/api/pano", json={"ad": "  Elif ", "metin": "Su dağıtımı okulda, saat 14'te."})
    assert sent.status_code == 201 and sent.json()["ad"] == "Elif" and sent.json()["cihaz"] is False
    device.post("/api/pano", json={"ad": "Koordinasyon", "metin": "Gece 22'den sonra jeneratör kapanır."})
    messages = phone.get("/api/pano").json()
    assert [(m["ad"], m["cihaz"]) for m in messages] == [("Koordinasyon", True), ("Elif", False)]  # en yeni üstte


def test_phone_cannot_pose_as_the_device_or_delete(device, phone):
    phone.post("/api/pano", json={"ad": "Koordinasyon", "metin": "sahte duyuru", "cihaz": True})
    message = device.get("/api/pano").json()[0]
    assert message["cihaz"] is False
    assert phone.delete(f"/api/pano/{message['id']}").status_code in (404, 405)
    assert phone.delete("/api/pano").status_code in (404, 405)
    assert device.delete(f"/api/pano/{message['id']}").status_code == 204
    assert device.delete(f"/api/pano/{message['id']}").status_code == 404


def test_empty_and_long_messages_are_refused(phone):
    for bad in ({"ad": "   ", "metin": "x"}, {"ad": "a", "metin": "  \n "}, {"ad": "a" * 41, "metin": "x"}, {"ad": "a", "metin": "x" * 1001}):
        assert phone.post("/api/pano", json=bad).status_code == 422


def test_phones_cannot_flood_the_board(device, phone):
    codes = [phone.post("/api/pano", json={"ad": "a", "metin": str(i)}).status_code for i in range(6)]
    assert codes == [201] * 5 + [429]
    assert device.post("/api/pano", json={"ad": "Cihaz", "metin": "cihaz sınırsız"}).status_code == 201


def test_device_clears_the_board(device):
    for i in range(3):
        device.post("/api/pano", json={"ad": "a", "metin": str(i)})
    assert device.delete("/api/pano").json() == {"silinen": 3}
    assert device.get("/api/pano").json() == []


def test_board_needs_the_tool(config):
    (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": []}))
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        assert c.get("/api/pano").status_code == 404
        assert c.get("/api/services").json()["pano"] is False


def test_other_pages_cannot_post(phone):
    assert phone.post("/api/pano", json={"ad": "a", "metin": "x"}, headers={"origin": "http://10.42.0.1:8081"}).status_code == 403
