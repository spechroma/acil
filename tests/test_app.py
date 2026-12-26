import json
import pytest
from fastapi.testclient import TestClient

from acil.app import create_app, create_guest_app
from acil.config import Config


@pytest.fixture
def config(tmp_path):
    return Config(device="mock", data_dir=tmp_path, kiwix_port=1)


@pytest.fixture
def client(config):
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        yield c


def test_notes_crud(client):
    note = client.post("/api/notes", json={"body": "su: 20 L"}).json()
    client.put(f"/api/notes/{note['id']}", json={"body": "su: 15 L"})
    assert [n["body"] for n in client.get("/api/notes").json()] == ["su: 15 L"]
    assert client.delete(f"/api/notes/{note['id']}").status_code == 204
    assert client.put(f"/api/notes/{note['id']}", json={"body": "x"}).status_code == 404


def test_notes_survive_restart(config):
    for expected in (0, 1):
        with TestClient(create_app(config), base_url="http://127.0.0.1") as c:
            assert len(c.get("/api/notes").json()) == expected
            c.post("/api/notes", json={"body": "kalıcı"})


def test_hotspot_is_off_by_default_and_toggles(client):
    assert client.get("/api/status").json()["hotspot"] is False
    client.post("/api/hotspot", json={"enabled": True})
    assert client.get("/api/status").json()["hotspot"] is True


def test_other_origins_and_hosts_are_rejected(client):
    # ZIM içeriği 8081 portundan komut gönderememeli.
    bad = {"origin": "http://127.0.0.1:8081"}
    assert client.post("/api/poweroff", headers=bad).status_code == 403
    assert client.get("/api/status").json()["powered_off"] is False
    good = {"origin": "http://127.0.0.1:8080"}
    assert client.post("/api/poweroff", headers=good).status_code == 200
    assert client.get("/api/notes", headers={"host": "kotu.example"}).status_code == 400


def test_guest_has_no_private_endpoints(config):
    c = TestClient(create_guest_app(config))
    assert c.get("/api/services").json()["guest"] is True
    for path in ("/api/notes", "/api/status", "/api/points"):
        assert c.get(path).status_code == 404
    for path in ("/api/poweroff", "/api/hotspot", "/api/points", "/api/notes", "/api/dev/battery"):
        assert c.post(path, json={}).status_code in (404, 405)


def test_panel_is_served(client):
    assert "A.C.İ.L." in client.get("/").text
    assert client.get("/api/services").json()["kiwix"]["running"] is False


def test_points_crud_and_validation(client):
    point = {"name": "Park girişi", "kind": "Buluşma yeri", "lat": 39.92, "lon": 32.85}
    saved = client.post("/api/points", json=point).json()
    assert client.put(f"/api/points/{saved['id']}", json={**point, "name": "Okul"}).json()["name"] == "Okul"
    assert [p["name"] for p in client.get("/api/points").json()["points"]] == ["Okul"]
    for bad in ({"name": ""}, {"kind": "x"}, {"lat": 91}):
        assert client.post("/api/points", json={**point, **bad}).status_code == 422
    assert client.delete(f"/api/points/{saved['id']}").status_code == 204
    assert client.get("/api/points").json()["points"] == []


def installed(config, settings):
    config.content_dir.mkdir(parents=True, exist_ok=True)
    (config.content_dir / "kurulum.json").write_text(json.dumps(settings))


def test_tools_are_listed_and_phones_see_only_network_ones(config, tmp_path):
    config.content_dir = tmp_path / "icerik"
    installed(config, {"moduller": ["kamera", "okul", "gps", "medya"]})  # medya artık katalogda yok
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        tools = c.get("/api/services").json()["araclar"]
    assert [(t["id"], t["port"], t["calisiyor"]) for t in tools] == [("kamera", 8765, False), ("okul", 8280, False)]
    with TestClient(create_guest_app(config), base_url="http://127.0.0.1:8090") as c:
        assert [t["id"] for t in c.get("/api/services").json()["araclar"]] == ["okul"]

