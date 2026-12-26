import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from acil.app import create_guest_app
from acil.config import Config
from acil.places import SCHEMA, Places, index_text
from araclar.kurulum import choose, install

ROWS = [
    ("Iğdır", "Şehir", "", 0), ("Kadıköy", "İlçe", "İstanbul", 3),
    ("Cumhuriyet Caddesi", "Sokak", "Kadıköy, İstanbul", 8),
    ("Cumhuriyet Caddesi", "Sokak", "Iğdır", 8), ("Cumhuriyet", "Mahalle", "Şişli, İstanbul", 6),
    ("Bağdat Caddesi", "Sokak", "Kadıköy, İstanbul", 8),
    ("Acıbadem Bağdat Caddesi Tıp Merkezi", "Sağlık merkezi", "Kadıköy, İstanbul", 6),
]


@pytest.fixture
def content(tmp_path):
    (tmp_path / "harita").mkdir()
    db = sqlite3.connect(tmp_path / "harita/yerler.db")
    db.executescript(SCHEMA)
    for i, (name, kind, area, rank) in enumerate(ROWS, 1):
        db.execute("INSERT INTO places VALUES (?,?,?,?,40,30,?)", (i, name, kind, area, rank))
        db.execute("INSERT INTO places_fts(rowid,name,area) VALUES (?,?,?)", (i, index_text(name), index_text(area)))
    db.execute("INSERT INTO assembly VALUES (1,'Park','Kadıköy, İstanbul','İstanbul',40,30,'Belediye',1)")
    db.execute("INSERT INTO assembly VALUES (2,'Okul','Iğdır','Iğdır',39,44,'Derleme',0)")
    db.execute("INSERT INTO provinces VALUES ('Iğdır',43,39,45,40), ('İstanbul',28,40,30,42)")
    db.execute("INSERT INTO meta VALUES('date','2026-12-18')")
    db.commit()
    db.close()
    return tmp_path


@pytest.mark.parametrize("q", ["Iğdır", "IĞDIR", "iğdır", "igdir", "İĞDİR", "ığd"])
def test_turkish_letters(content, q):
    assert Places(content / "harita").search(q)[0]["name"] == "Iğdır"


def test_name_prefix_comes_first(content):
    assert Places(content / "harita").search("bağdat cd")[0]["kind"] == "Sokak"


def test_area_narrows_and_rank_orders(content):
    places = Places(content / "harita")
    assert places.search("cumhuriyet")[0]["kind"] == "Mahalle"
    assert [p["area"] for p in places.search("cumhuriyet cad kadıköy")] == ["Kadıköy, İstanbul"]


@pytest.mark.parametrize("q", ["cad", "cd.", "Cad.", "cadde", "caddesi", "caddes"])
def test_street_abbreviations(content, q):
    found = Places(content / "harita").search(f"cumhuriyet {q} kadıköy")
    assert [p["kind"] for p in found] == ["Sokak"]


@pytest.mark.parametrize("q", ["", "  ", '"', "* OR (", "a:b NEAR", "' --"])
def test_odd_queries_do_not_fail(content, q):
    assert isinstance(Places(content / "harita").search(q), list)


def test_map_api(content):
    c = TestClient(create_guest_app(Config(device="mock", content_dir=content, kiwix_port=1)))
    assert c.get("/api/places", params={"q": "kadikoy"}).json()[0]["kind"] == "İlçe"
    assert c.get("/api/assembly").json()["features"][0]["geometry"]["coordinates"] == [30, 40]
    assert c.get("/api/services").json()["map"] == {"available": False, "date": None, "bounds": None, "region": None, "places": True}


def test_missing_map(tmp_path):
    c = TestClient(create_guest_app(Config(device="mock", content_dir=tmp_path, kiwix_port=1)))
    assert c.get("/harita/0/0/0").status_code == 404
    assert c.get("/api/places", params={"q": "x"}).json() == []
    assert c.get("/api/services").json()["map"]["available"] is False


def test_install_province_is_preferred(content):
    path = content / "harita"
    best = lambda province: Places(path, province).search("cumhuriyet cad")[0]["area"]
    assert best("Iğdır") == "Iğdır"
    assert best("İstanbul") == "Kadıköy, İstanbul"
    # Öncelik, açıkça başka yer yazılınca sonucu değiştirmez.
    assert Places(path, "Iğdır").search("cumhuriyet cad kadıköy")[0]["area"] == "Kadıköy, İstanbul"


def test_install_writes_setting_used_by_panel(content):
    install(content, content, "Iğdır", False)
    c = TestClient(create_guest_app(Config(device="mock", content_dir=content, kiwix_port=1)))
    assert c.get("/api/services").json()["map"]["region"] == {"name": "Iğdır", "bounds": [[43, 39], [45, 40]], "assembly": 1}


def test_copy_keeps_every_assembly_area(content, tmp_path_factory):
    target = tmp_path_factory.mktemp("kart")
    assert install(content, target, "İstanbul", True)["toplam"] == 2
    assert len(Places(target / "harita").assembly()["features"]) == 2


def test_chosen_model_is_copied(content, tmp_path_factory):
    (content / "modeller").mkdir()
    (content / "modeller/a.gguf").write_bytes(b"model")
    target = tmp_path_factory.mktemp("kart")
    install(content, target, "İstanbul", True, "a.gguf")
    assert (target / "modeller/a.gguf").read_bytes() == b"model"
    assert '"a.gguf"' in (target / "kurulum.json").read_text()
    with pytest.raises(SystemExit):
        install(content, target, "İstanbul", True, "yok.gguf")


def test_province_names_are_matched_loosely():
    assert choose(["Ankara", "İstanbul"], "istanbul") == "İstanbul"
    with pytest.raises(SystemExit):
        choose(["Ankara"], "Atlantis")


def test_broken_install_file_falls_back(content):
    (content / "kurulum.json").write_text("{bozuk")
    c = TestClient(create_guest_app(Config(device="mock", content_dir=content, kiwix_port=1)))
    assert c.get("/api/services").json()["map"]["region"] is None


def test_province_without_assembly_areas_is_reported(content):
    with closing(sqlite3.connect(content / "harita" / "yerler.db")) as db, db:
        db.execute("DELETE FROM assembly WHERE province = 'Iğdır'")
    assert Places(content / "harita", "Iğdır").region()["assembly"] == 0  # panel "veri eksik olabilir" der
    assert Places(content / "harita", "İstanbul").region()["assembly"] == 1
