import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from acil.app import create_guest_app
from acil.config import Config
from acil.licenses import SOFTWARE, TEXTS, content, listing

WEB = Path(__file__).resolve().parent.parent / "web/lisans"


def test_every_license_text_is_on_the_device():
    for name in [*TEXTS.values(), *(text for *_, text in SOFTWARE if text)]:
        assert (WEB / name).stat().st_size > 500


def test_every_item_shows_its_source_and_unknown_ones_say_so(tmp_path):
    for name in ("wikipedia_tr.zim", "ifixit_en.zim", "bilinmeyen.zim"):
        (tmp_path / name).touch()
    (tmp_path / "modeller").mkdir()
    (tmp_path / "modeller/gemma-4-E2B.gguf").touch()
    (tmp_path / "harita").mkdir()
    with closing(sqlite3.connect(tmp_path / "harita/yerler.db")) as db, db:
        db.execute("CREATE TABLE assembly (source, open_license)")
        db.executemany("INSERT INTO assembly VALUES (?, ?)", [("Konya Büyükşehir Belediyesi", 1), ("AFAD kayıtları (afet.live derlemesi)", 0), ("Yeni kaynak", 1)])
    licenses = {i["owner"]: i["license"] for i in content(tmp_path)}
    assert [o for o, l in licenses.items() if l == "Lisansı bilinmiyor"] == ["Bilinmiyor", "Yeni kaynak"]
    assert any(o.startswith("AFAD") and "afet.live" in o and "Açık lisansı yok" in l for o, l in licenses.items())
    shown = TestClient(create_guest_app(Config(content_dir=tmp_path, kiwix_port=1))).get("/api/licenses").json()
    assert shown == listing(tmp_path) and len(shown["content"]) == 7
