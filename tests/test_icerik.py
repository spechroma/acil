"""Panelden içerik yönetimi: yeni sürüm, içerik kipindeki kurulum ekranı, USB belleğe kopyalama, panel uçları."""

import errno
import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from acil import icerik, setup
from acil.app import create_app
from acil.config import Config
from acil.setup import KIWIX, Catalog, create_setup_app, versioned

ITEM = "wikipedia-tr-top-mini"  # katalogda 2026-10
OLD = "wikipedia_tr_top_mini_2026-10.zim"
SHA = "a" * 64
BODY = b"zim" * 1000
KOD = "123456"


def kiwix_server(asked=None):
    def answer(request):
        if asked is not None:
            asked.append((request.method, str(request.url)))
        path = request.url.path
        if path.endswith("/wikipedia/"):
            names = ["wikipedia_tr_top_mini_2026-10.zim", "wikipedia_tr_top_mini_2026-12a.zim", "wikipedia_tr_top_mini_2026-11.zim",
                     "wikipedia_tr_top_mini_ek_2027-01.zim"]  # başka arşiv: aynı önekle başlasa da sayılmaz
            return httpx.Response(200, text="".join(f'<a href="{n}">{n}</a>\n' for n in names))
        if path.endswith(".sha256"):
            return httpx.Response(200, text=f"{SHA.upper()}  wikipedia_tr_top_mini_2026-12a.zim\n")
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-length": "160000000"})
        return httpx.Response(404)
    return answer


def test_only_a_well_formed_version_of_the_same_archive_is_accepted():
    item = Catalog().items[ITEM]
    good = {"dosya": "wikipedia_tr_top_mini_2027-01.zim", "boyut": 10, "sha256": SHA}
    assert versioned(item, good) == {**item, **good, "surum": "2027-01", "url": f"{KIWIX}wikipedia/wikipedia_tr_top_mini_2027-01.zim"}
    for wrong in ({"dosya": "wikipedia_tr_top_maxi_2027-01.zim"}, {"dosya": "../wikipedia_tr_top_mini_2027-01.zim"},
                  {"boyut": 0}, {"boyut": "10"}, {"sha256": "kotu"}, {"url": "https://kotu/x.zim"}):
        bad = {**good, **wrong}
        found = versioned(item, bad)
        assert found is None or found["url"].startswith(KIWIX)  # adres kayıttan alınmaz
    assert versioned(Catalog().items["harita-temel"], good) is None
    assert Catalog(versions={ITEM: good}).items[ITEM]["dosya"] == good["dosya"]
    assert Catalog(versions={ITEM: {"dosya": "kotu"}}).items[ITEM]["dosya"] == OLD


def test_newer_version_is_found_waits_for_approval_and_replaces_the_catalog(tmp_path):
    data, content = tmp_path / "veri", tmp_path / "icerik"
    content.mkdir()
    (content / OLD).write_bytes(BODY)
    settings = {"icerik": [ITEM, "vikikitap"]}  # ikincisi diskte yok: denetlenmez
    asked = []
    found = icerik.check(data, content, settings, httpx.MockTransport(kiwix_server(asked)))
    assert [(f["id"], f["eski"], f["yeni"], f["boyut"]) for f in found] == [(ITEM, "2026-10", "2026-12a", 160000000)]
    assert sum(m == "GET" and u.endswith("/wikipedia/") for m, u in asked) == 1
    assert icerik.catalog(data).items[ITEM]["dosya"] == OLD  # onaylanmadan değişmez
    icerik.approve(data, [ITEM, "bilinmeyen"])
    item = icerik.catalog(data).items[ITEM]
    assert (item["dosya"], item["sha256"], item["surum"]) == ("wikipedia_tr_top_mini_2026-12a.zim", SHA, "2026-12a")
    assert set(json.loads(icerik.versions_file(data).read_text())) == {ITEM}
    installed = icerik.installed(content, settings, data)  # yenisi inene kadar eskisi kurulu görünür
    assert [(r["dosya"], r["surum"]) for r in installed] == [(OLD, "2026-10")]
    assert [f["yeni"] for f in icerik.shown(data, content, settings)] == ["2026-12a"]  # onaylandı, inmesi bekleniyor
    (content / "wikipedia_tr_top_mini_2026-12a.zim").write_bytes(BODY)
    (content / OLD).unlink()
    assert icerik.shown(data, content, settings) == []


def test_content_code_file_is_private(tmp_path):
    code = icerik.prepare(tmp_path, usb=True)
    path = icerik.env_file(tmp_path)
    assert path.stat().st_mode & 0o077 == 0 and path.read_text() == f"KURULUM_KODU={code}\nKURULUM_USB=1\n"
    assert len(code) == 6 and code.isdigit()


KITAP = b"k" * 5000
KITAP_DOSYA = "wikibooks_tr_all_maxi_2027-01.zim"


def content_screen(tmp_path, run, finish=None):
    """Vikikitap'ın onaylanmış yeni sürümü küçük bir dosyadır; USB bellekte bulunur."""
    versions = tmp_path / "surumler.json"
    versions.write_text(json.dumps({"vikikitap": {"dosya": KITAP_DOSYA, "boyut": len(KITAP), "sha256": hashlib.sha256(KITAP).hexdigest()}}))
    target, local = tmp_path / "icerik", tmp_path / "usb"
    target.mkdir(exist_ok=True)
    local.mkdir(exist_ok=True)
    (target / "kurulum.json").write_text(json.dumps({"cihaz": "pi3", "ekran": False, "moduller": ["pano"], "icerik": [ITEM]}))
    (target / OLD).write_bytes(BODY)
    (target / "wikipedia_tr_top_mini_2025-01.zim").write_bytes(BODY)  # aynı arşivin eski sürümü
    (target / "notlarim.txt").write_text("katalogda olmayan dosyaya dokunulmaz")
    app = create_setup_app(target, local, httpx.MockTransport(lambda r: httpx.Response(404)), run=run, code=KOD, mode="icerik",
                           device_data=tmp_path / "veri", versions=versions, finish=finish)
    return TestClient(app, base_url="http://10.42.0.1:8070", headers={"x-kurulum-kodu": KOD}), target, local


def test_content_mode_deletes_what_is_unselected_and_closes_the_partition(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "RESERVE", 0)
    commands, finished = [], []
    c, target, local = content_screen(tmp_path, lambda *a: commands.append(a) or "", lambda: finished.append(True))
    assert c.get("/api/katalog", headers={"x-kurulum-kodu": ""}).status_code == 401
    shown = c.get("/api/katalog").json()
    assert shown["kip"] == "icerik"
    (local / KITAP_DOSYA).write_bytes(KITAP)  # USB bellekte: indirilmez, kopyalanır
    answer = c.post("/api/kur", json={"icerik": ["vikikitap"], "ekran": True})
    assert answer.status_code == 202, answer.text
    c.app.state.installer.wait(20)
    assert c.get("/api/durum").json()["durum"] == "bitti"
    assert not (target / OLD).exists() and not (target / "wikipedia_tr_top_mini_2025-01.zim").exists()
    assert (target / KITAP_DOSYA).read_bytes() == KITAP and (target / "notlarim.txt").exists()
    saved = json.loads((target / "kurulum.json").read_text())
    assert saved["icerik"] == ["vikikitap"] and saved["cihaz"] == "pi3" and saved["ekran"] is False  # cihaz ayarı korunur
    assert commands[0][:2] == ("systemctl", "stop") and commands[-1] == ("systemctl", "restart", *setup.CONTENT_USERS)
    assert sum(a[:2] == ("systemctl", "restart") for a in commands) == 1
    assert c.post("/api/bitir").status_code == 202
    assert sum(a[:2] == ("systemctl", "restart") for a in commands) == 1  # ikinci kez kapatılmaz
    assert c.post("/api/yeniden-baslat").status_code in (404, 405)


def test_content_mode_closes_the_partition_when_it_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "RESERVE", 0)
    commands = []
    c, target, _ = content_screen(tmp_path, lambda *a: commands.append(a) or "")
    assert c.post("/api/kur", json={"icerik": [ITEM, "vikikitap"]}).status_code == 202  # vikikitap inemez: 404
    c.app.state.installer.wait(20)
    assert c.get("/api/durum").json()["durum"] == "hata"
    assert commands[-1] == ("systemctl", "restart", *setup.CONTENT_USERS) and (target / OLD).exists()


def test_content_mode_needs_room(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "RESERVE", 10**18)
    c, _, _ = content_screen(tmp_path, lambda *a: "")
    assert c.post("/api/kur", json={"icerik": ["vikikitap"]}).status_code == 507


def rows(content, *names):
    for name in names:
        (content / name).write_bytes(BODY)
    return [{"dosya": n} for n in names]


def test_stick_copy_skips_what_is_there_and_explains_errors(tmp_path, monkeypatch):
    content, stick = tmp_path / "icerik", tmp_path / "usb"
    content.mkdir()
    stick.mkdir()
    (content / "harita").mkdir()
    todo = rows(content, "a.zim", "harita/b.pmtiles")
    copy = icerik.StickCopy()
    copy.run(stick, content, todo)
    assert copy.state == {"durum": "bitti", "inen": 2 * len(BODY), "boyut": 2 * len(BODY), "hata": None}
    assert (stick / "acil-icerik/harita/b.pmtiles").read_bytes() == BODY and not list(stick.rglob("*.part"))
    copy.run(stick, content, todo)
    assert copy.state["boyut"] == 0  # aynı boyutta olan atlanır

    def too_big(*_):
        raise OSError(errno.EFBIG, "çok büyük")
    (stick / "acil-icerik/a.zim").unlink()
    monkeypatch.setattr(icerik.os, "replace", too_big)
    copy.run(stick, content, todo)
    assert copy.state["durum"] == "hata" and "FAT32" in copy.state["hata"]


@pytest.fixture
def panel(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({"icerik": [ITEM, "vikikitap"]}))
    (config.content_dir / OLD).write_bytes(BODY)
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        c.config = config
        yield c


def test_panel_shows_content_and_copies_it_to_a_stick(panel):
    s = panel.get("/api/icerik").json()
    assert [(r["id"], r["boyut"]) for r in s["kurulu"]] == [(ITEM, len(BODY))]
    assert s["boyut"] == len(BODY) and s["yeni"] == [] and s["kopya"]["durum"] == "bos" and s["acik"] is False
    assert panel.post("/api/icerik/usb-kopyala").status_code == 202
    for _ in range(200):
        state = panel.get("/api/icerik").json()["kopya"]
        if state["durum"] != "suruyor":
            break
    assert state["durum"] == "bitti"
    assert (panel.config.data_dir / "sahte-usb/acil-icerik" / OLD).read_bytes() == BODY


def test_panel_reports_an_unreachable_kiwix_server(panel, monkeypatch):
    def offline(*_):
        raise httpx.ConnectError("yok")
    monkeypatch.setattr(icerik, "newer", offline)
    answer = panel.post("/api/icerik/denetle")
    assert answer.status_code == 502 and "İnternet" in answer.json()["detail"]
    assert panel.post("/api/icerik/guncelle", json={"ids": []}).status_code == 422
