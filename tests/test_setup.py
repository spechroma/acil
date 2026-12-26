import base64
import hashlib
import io
import json
import re
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from acil import licenses, setup
from acil.cihaz import classify
from acil.config import ROOT
from acil.places import Places
from acil.setup import Catalog, Choice, Installer, create_setup_app

BODY = bytes(range(256)) * 5000


def make(name="deneme", body=BODY, version="2026-10"):
    return {"id": name, "ad": name, "grup": name, "boyut": len(body), "sha256": hashlib.sha256(body).hexdigest(),
            "dosya": f"{name}_{version}.zim", "url": f"https://ornek/{name}_{version}.zim", "kaynak": {"tur": "kiwix", "on": name}}


class Server:
    def __init__(self, body=BODY, ranges=True):
        self.body, self.ranges, self.asked = body, ranges, []

    def __call__(self, request):
        wanted = request.headers.get("range")
        self.asked.append(wanted)
        if "yok" in request.url.path:
            return httpx.Response(404)
        if wanted and self.ranges:
            return httpx.Response(206, content=self.body[int(re.search(r"\d+", wanted)[0]):])
        return httpx.Response(200, content=self.body)


def run(tmp_path, items, server):
    i = Installer(tmp_path / "hedef", tmp_path / "yerel", httpx.MockTransport(server))
    i.start(items, {"il": "Ankara"})
    i.wait(20)
    return i


def test_download_is_verified_and_settings_saved(tmp_path):
    item, server = make(), Server()
    i = run(tmp_path, [item], server)
    assert i.state == "bitti" and (i.target / item["dosya"]).read_bytes() == BODY
    assert json.loads((i.target / "kurulum.json").read_text()) == {"il": "Ankara"}
    i.start([item], {})
    i.wait(20)
    assert len(server.asked) == 1 and i.state == "bitti"  # kurulu olan yeniden inmez


@pytest.mark.parametrize("ranges", [True, False])
def test_interrupted_download_resumes(tmp_path, ranges):
    item, server = make(), Server(ranges=ranges)
    i = Installer(tmp_path / "hedef", tmp_path / "yerel", httpx.MockTransport(server))
    i.target.mkdir()
    i._partial(item).write_bytes(BODY[:1000])
    assert i.missing_bytes([item]) == len(BODY) - 1000
    i.start([item], {})
    i.wait(20)
    assert server.asked == ["bytes=1000-"] and (i.target / item["dosya"]).read_bytes() == BODY


def test_corrupt_file_is_removed_and_others_continue(tmp_path):
    bad, missing, good = make("bozuk", b"x" * len(BODY)), make("yok"), make("iyi")
    i = run(tmp_path, [bad, missing, good], Server())
    assert i.state == "hata" and [r["durum"] for r in i.items] == ["hata", "hata", "tamam"]
    assert sorted(p.name for p in i.target.iterdir()) == [good["dosya"], "kurulum.json"]


def test_stop_keeps_the_partial_file(tmp_path):
    item = make()
    i = Installer(tmp_path / "hedef", tmp_path / "yerel", httpx.MockTransport(lambda r: (i.stop(), httpx.Response(200, content=BODY))[1]))
    i.start([item], {})
    i.wait(20)
    assert i.state == "durdu" and not (i.target / item["dosya"]).exists() and i._partial(item).exists()


def test_new_version_replaces_only_its_own_old_one(tmp_path):
    target = tmp_path / "hedef"
    target.mkdir()
    for name in ("deneme_2025-01.zim", "deneme_kisa_2025-01.zim", "baska_2025-01.zim"):
        (target / name).touch()
    run(tmp_path, [make()], Server())
    assert sorted(p.name for p in target.glob("*.zim")) == ["baska_2025-01.zim", "deneme_2026-10.zim", "deneme_kisa_2025-01.zim"]


def test_local_copy_is_used_and_full_card_is_refused(tmp_path, monkeypatch):
    item, server = make(), Server()
    (tmp_path / "yerel").mkdir()
    (tmp_path / "yerel" / item["dosya"]).write_bytes(BODY)
    i = run(tmp_path, [item], server)
    assert i.state == "bitti" and not server.asked
    monkeypatch.setattr(setup, "RESERVE", 10**18)
    with pytest.raises(OSError):
        i.start([make("yeni")], {})


def test_real_catalog_is_complete():
    catalog = Catalog()
    groups = {g["id"] for g in catalog.data["gruplar"]} | {"harita", "model"}
    names = [i["dosya"] for i in catalog.items.values() if "dosya" in i]
    places = [i for i in catalog.items if i.startswith("yer-")]
    assert len(catalog.items) == len(catalog.data["icerik"]) + len(catalog.countries) + 1 + len(places) and len(names) == len(set(names))
    for item in catalog.items.values():
        assert item["grup"] in groups and item["lisans"]
        if item["kaynak"] and item["kaynak"]["tur"] == "kesit":
            assert item["boyut"] > 0 and item["dosya"] == f"harita/{item['id'].split('-')[-1]}.pmtiles"
        elif item["kaynak"] and item["kaynak"]["tur"] == "geonames":
            assert item["boyut"] > 0 and item["ulke"]
        elif not item.get("yakinda"):
            assert item["boyut"] > 0 and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) and not item["dosya"].startswith(("/", "."))
            assert item["kaynak"]["tur"] == "kendi" or item["url"].startswith("https://")
    catalog.check(Choice(icerik=[i["id"] for i in catalog.items.values() if i.get("onerilen")]))


@pytest.mark.parametrize("ids", [["kumru-2b"], ["yok"], ["gemma-4-e2b", "qwen-3.5-2b"], ["wikipedia-tr-top-mini", "wikipedia-tr-all-maxi"]])
def test_invalid_choices_are_rejected(tmp_path, ids):
    c = TestClient(create_setup_app(tmp_path, tmp_path), base_url="http://127.0.0.1")
    assert c.post("/api/kur", json={"icerik": ids}).status_code == 422
    assert c.post("/api/kur", json={"icerik": []}, headers={"origin": "http://kotu"}).status_code == 403


def test_system_features_default_to_kept(tmp_path):
    app = create_setup_app(tmp_path / "hedef", tmp_path)
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.post("/api/kur", json={"icerik": [], "sistem": {"bluetooth": False}}).status_code == 202
    app.state.installer.wait(10)
    saved = c.get("/api/katalog").json()["secim"]
    assert [k for k, on in saved["sistem"].items() if not on] == ["bluetooth"] and saved["dagitim"] is True


def test_every_catalog_text_has_english():
    data = Catalog().data
    for section in ("yetenekler", "kategoriler", "gruplar", "icerik", "moduller", "cihazlar", "isletim", "sistem"):
        for row in data[section]:
            for field in ("ad", "aciklama", "donanim", "not"):
                if field in row and not (section == "isletim" and field == "ad"):
                    assert row.get(field + "_en"), (section, row["id"], field)


def test_catalog_references_exist():
    data = Catalog().data
    systems = {s["id"] for s in data["isletim"]}
    assert all(set(c["sistemler"]) <= systems for c in data["cihazlar"] + [s for s in data["sistem"] if "sistemler" in s])
    kinds = {c["id"] for c in data["cihazlar"]}
    assert {m["kategori"] for m in data["moduller"]} == {k["id"] for k in data["kategoriler"]}
    assert all(set(m.get("turler", [])) <= kinds and m["lisans"] for m in data["moduller"])
    assert all(m["tur"] in kinds and m["ram"] and m["cekirdek"] > 0 for m in data["modeller"])
    assert {m["tur"] for m in data["modeller"]} == kinds


@pytest.mark.parametrize("model, machine, flags, kind", [
    ("Raspberry Pi 5 Model B Rev 1.0", "aarch64", "", "pi5"), ("Raspberry Pi 4 Model B Rev 1.5", "aarch64", "", "pi4"),
    ("Raspberry Pi Compute Module 4 Rev 1.0", "aarch64", "", "pi4"), ("Raspberry Pi 500 Rev 1.0", "aarch64", "", "pi5"),
    ("Raspberry Pi Zero 2 W Rev 1.0", "aarch64", "", "pi3"), ("Raspberry Pi 3 Model B Plus Rev 1.3", "armv7l", "", "pi3"),
    ("Raspberry Pi Zero W Rev 1.1", "armv6l", "", None), ("Raspberry Pi 2 Model B Rev 1.1", "armv7l", "", None), ("Raspberry Pi 2 Model B Rev 1.2", "aarch64", "", "pi3"),
    ("Orange Pi 5", "aarch64", "", "sbc"), ("Intel N100", "x86_64", "fpu lm", None), ("", "AMD64", "", None),
    ("Intel Atom N270", "i686", "fpu sse2", None), ("", "riscv64", "", None),
])
def test_device_is_recognised(model, machine, flags, kind):
    assert classify(model, machine, flags) == kind


def test_system_follows_the_device_unless_chosen():
    c, pc = Catalog(), {"tur": "sbc"}
    assert c.machine(Choice(icerik=[]), pc) == ("sbc", "armbian")
    assert c.machine(Choice(icerik=[], isletim="debian"), pc) == ("sbc", "debian")
    assert c.machine(Choice(icerik=[], cihaz="pi4"), pc) == ("pi4", "pios")
    assert c.machine(Choice(icerik=[]), {"tur": None}) == (None, None)
    for wrong in ({"cihaz": "pi3", "isletim": "ubuntu"}, {"cihaz": "yok"}, {"cihaz": "pc"}):
        with pytest.raises(ValueError):
            c.machine(Choice(icerik=[], **wrong), pc)


def test_whole_world_replaces_countries_and_others_bring_the_base():
    c = Catalog()
    assert [i["id"] for i in c.check(Choice(icerik=["ulke-TR", "ulke-GR"]))] == ["harita-temel", "ulke-TR", "ulke-GR"]
    assert [i["id"] for i in c.check(Choice(icerik=["ulke-TR", "ulke-dunya", "vikikitap"]))] == ["ulke-dunya", "vikikitap"]
    assert c.check(Choice(icerik=[], moduller=["hava", "sarsinti"])) == []  # sensör araçları artık kurulabiliyor
    with pytest.raises(ValueError):
        c.check(Choice(icerik=[], moduller=["ofis"]))  # masaüstü uygulaması katalogda yok
    assert c.check(Choice(icerik=[], moduller=["mesh"])) == []


def test_map_is_cut_resumed_and_kept(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    from test_harita import DATA, serve

    from acil import dunya

    day = [{"key": "20261214.pmtiles", "size": len(DATA), "md5sum": base64.b64encode(hashlib.md5(DATA).digest()).decode()},
           {"key": "20261219.pmtiles", "size": 1, "md5sum": ""}]
    asked = []

    def server(request):
        asked.append(str(request.url))
        if request.url.path.endswith("builds.json"):
            return httpx.Response(200, json=day)
        return serve(request) if "range" in request.headers else httpx.Response(200, content=DATA)

    monkeypatch.setattr(dunya, "CELL_ZOOM", 4)
    monkeypatch.setattr(dunya, "MAX_ZOOM", 6)
    country = {"id": "ulke-AA", "kod": "AA", "ad": "A", "boyut": 5000, "dosya": "harita/AA.pmtiles", "kaynak": {"tur": "kesit"}, "alan": [5, 3], "sinir": [1, 2, 3, 4]}
    i = Installer(tmp_path / "hedef", tmp_path / "yerel", httpx.MockTransport(server))
    old = i.target / "harita/AA.pmtiles.2026-01-05.part"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"x" * 100)
    assert i.missing_bytes([country]) == 4900
    i.start([country, {**country, "id": "ulke-dunya", "kod": "dunya", "dosya": "harita/dunya.pmtiles"}], {})
    i.wait(20)
    assert i.state == "bitti", i.items
    assert sorted(p.name for p in old.parent.iterdir()) == ["AA.pmtiles", "dunya.pmtiles"]
    assert i.installed(country) and (old.parent / "dunya.pmtiles").read_bytes() == DATA and not any("20261219" in a for a in asked)
    asked.clear()
    j = Installer(tmp_path / "ikinci", i.target, httpx.MockTransport(server))
    j.start([country], {})
    j.wait(20)
    assert j.state == "bitti" and j.installed(country) and not asked  # bu bilgisayardaki dosya kopyalanır


def test_settings_record_every_choice(tmp_path):
    app = create_setup_app(tmp_path / "hedef", tmp_path)
    c = TestClient(app, base_url="http://127.0.0.1")
    body = {"dil": "en", "icerik": [], "moduller": ["gps"], "cihaz": "pi5", "model": "pi5b", "donanim": {"cekirdek": 4}, "ram": 8, "isletim": "ubuntu"}
    assert c.post("/api/kur", json=body).status_code == 202
    app.state.installer.wait(10)
    saved = c.get("/api/katalog").json()["secim"]
    assert {k: saved[{"model": "model_cihaz"}.get(k, k)] for k in body} == body
    assert c.post("/api/kur", json={**body, "cihaz": "pc"}).status_code == 422


def test_page_texts_have_english():
    web = ROOT / "kurulum/web"
    keys = set(re.findall(r'"((?:[^"\\]|\\.)+)": "', (web / "metin.js").read_text("utf-8")))
    used = set(re.findall(r'\bt\("([^"]+)"', (web / "kurulum.js").read_text("utf-8")))
    server = set(re.findall(r'(?:raise (?:ValueError|RuntimeError|OSError)\(|return )"([^"]+)"', (ROOT / "acil/setup.py").read_text("utf-8")))
    assert used <= keys and len(used) > 80
    assert server - keys <= {"Bu gruptan yalnız biri seçilebilir: ", "Bilinmeyen cihaz", "Bilinmeyen ya da henüz kurulamayan modül"}  # ekrandan oluşmaz


def test_other_countries_get_place_search(tmp_path):
    row = "{}\tKöln\tKoeln\tCologne,Kolonya\t50.93\t6.95\tP\t{}\tDE\t\t07\t\t\t\t{}\t\t\t\t"
    dump = "\n".join([row.format(1, "PPLA2", 1000000), row.format(2, "PPLX", 0).replace("Köln", "Deutz"), row.format(3, "YOK", 0)])
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("DE.txt", dump)
    answers = {"/export/dump/DE.zip": packed.getvalue(), "/export/dump/admin1CodesASCII.txt": b"DE.07\tNordrhein-Westfalen\tx\t1\n"}
    catalog = Catalog()
    item = catalog.check(Choice(icerik=["yer-DE"]))[0]
    i = run(tmp_path, [item], lambda request: httpx.Response(200, content=answers[request.url.path]))
    assert i.state == "bitti" and i.installed(item) and i.missing_bytes([item]) == 0
    places = Places(i.target / "harita")
    found = places.search("kolonya")
    assert [(p["name"], p["kind"], p["area"], p["country_en"]) for p in found[:1]] == [("Köln", "Şehir", "Nordrhein-Westfalen", "Germany")]
    assert len(places.assembly()["features"]) > 4000 and places.region() is None
    assert [r["license"] for r in licenses.content(i.target)] == ["CC BY 4.0", "ODbL 1.0"]
    (i.target / "harita/yerler-FR.db").write_bytes(b"bozuk" * 2000)  # bozuk ülke diğerini durdurmaz
    assert places.search("köln")
    broken = run(tmp_path / "iki", [item], lambda request: httpx.Response(200, content=b"zip degil"))
    assert broken.state == "hata" and not broken.installed(item)


def test_own_model_without_address_needs_a_local_copy(tmp_path):
    """Kumru'nun yayın adresi yok: proje klasöründe ya da USB'de kopyası yoksa seçilemez."""
    local = tmp_path / "yerel"
    c = TestClient(create_setup_app(tmp_path / "hedef", local), base_url="http://127.0.0.1")
    kumru = lambda: next(i for i in c.get("/api/katalog").json()["icerik"] if i["id"] == "kumru-2b")
    assert kumru()["elde_yok"] and not kumru().get("yakinda")
    answer = c.post("/api/kur", json={"icerik": ["kumru-2b"]})
    assert answer.status_code == 422 and "USB" in answer.json()["detail"]
    copy = local / kumru()["dosya"]
    copy.parent.mkdir(parents=True)
    with open(copy, "wb") as f:  # seyrek dosya: yalnız boyutu doğru
        f.truncate(Catalog().items["kumru-2b"]["boyut"])
    assert "elde_yok" not in kumru()


def test_bitcoin_qr_matches_the_donation_address():
    # Adres değişince QR da yeniden üretilmeli (segno ile; başlığa "bitcoin:ADRES" yazılır).
    address = json.loads((ROOT / "kurulum/destek.json").read_text("utf-8"))["bitcoin"]
    assert re.fullmatch(r"bc1[02-9ac-hj-np-z]{11,71}", address)
    assert f"<title>bitcoin:{address}</title>" in (ROOT / "kurulum/web/bitcoin.svg").read_text("utf-8")
