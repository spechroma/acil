"""Ek araçlar: paket listesi, kurulan sistemin ayarlanması ve katalogla şablonların uyumu."""

import json
import re
import subprocess
import sys

import pytest

from acil import araclar
from acil.config import ROOT

DATA = araclar.load()
TOOLS = {m["id"]: m for m in DATA["moduller"]}


def cli(*args):
    out = subprocess.run([sys.executable, "-m", "acil.araclar", *args], capture_output=True, text=True, check=True, cwd=ROOT)
    return out.stdout.split()


def test_selected_tools_give_packages(tmp_path):
    path = tmp_path / "kurulum.json"
    assert cli("paketler", str(path)) == []
    path.write_text(json.dumps({"moduller": ["telsiz", "gps", "sohbet", "$(kotu)"]}))
    assert cli("paketler", str(path)) == ["direwolf", "gpsd"]  # henüz kurulamayan ve bilinmeyen araç yok sayılır
    out = cli("paketler", json.dumps({"moduller": ["ceviri"]}))
    assert "docker.io" in out and "docker-cli" in out
    assert araclar.packages(DATA, {"moduller": ["ofis"]}) == []  # masaüstü araçları katalogda yok


def test_catalog_tools_are_installable():
    kinds = {"paket", "konteyner", "pip", "yerel"}
    ports = []
    for m in DATA["moduller"]:
        assert m["kur"] in kinds
        # Yerel araçları biz yazıyoruz: hazır olan panelde kendi bölümünü açar, hazır olmayan "Yakında" görünür.
        assert m["kur"] != "yerel" or bool(m.get("yakinda")) != bool(m.get("panel")), m["id"]
        assert not m.get("panel") or m["kur"] == "yerel", m["id"]
        if m.get("yakinda"):
            continue
        assert m["mb"] > 0 and "bellek" in m, m["id"]
        template = ROOT / "sistem/araclar" / m["id"]
        if m["kur"] == "paket":
            assert m["paket"], m["id"]
        if m["kur"] == "konteyner":
            compose = (template / "compose.yaml").read_text("utf-8")
            # Konteynerler cihazın ağını kullanır: Docker'ın kendi ağı güvenlik duvarının yönlendirme kuralına takılır.
            assert compose.count("image:") == compose.count("network_mode: host"), m["id"]
        if m["kur"] == "pip":
            assert (template / "kur.sh").is_file()
        if m.get("adres"):
            ports.append(m["adres"]["port"])
            assert (m["adres"]["port"] in m.get("portlar", {}).get("tcp", [])) == m["adres"]["ag"], m["id"]
    # Araçların kendi sayfaları birbirine ve panele (8080), kütüphaneye (8081), misafir paneline (8090), kuruluma (8070) çakışmaz.
    assert len(ports) == len(set(ports)) and not set(ports) & {8070, 8080, 8081, 8082, 8090}
    assert set(p.name for p in (ROOT / "sistem/araclar").iterdir()) <= set(TOOLS)


def test_firewall_lists_only_chosen_ports():
    text = araclar.firewall(araclar.chosen(DATA, {"moduller": ["dosya-paylasimi", "okul", "gps"]}))
    assert "add element inet acil arac_tcp { 139, 445, 8280 }" in text
    assert "add element inet acil arac_udp { 137, 138 }" in text
    assert araclar.firewall([]).count("add element") == 0


def test_setup_writes_tools(tmp_path):
    root = tmp_path / "kok"
    kiosk = root / "opt/acil/kiosk"
    kiosk.mkdir(parents=True)
    (kiosk / "filtre.json").write_text((ROOT / "sistem/kiosk/filtre.json").read_text())
    calls = []
    problems = araclar.Setup(DATA, {"moduller": ["ceviri", "yazici", "okul"]}, root, run=lambda *c: calls.append(c)).apply()
    assert problems == []
    assert (root / "opt/acil/araclar/ceviri/compose.yaml").is_file()
    assert not (root / "opt/acil/araclar/yazici").exists()  # Debian paketi: yalnız ayar betiği çalışır
    assert ("sh", str(ROOT / "sistem/araclar/yazici/kur.sh"), str(root)) in calls
    assert json.loads((root / "etc/docker/daemon.json").read_text())["iptables"] is False
    assert any("acil-araclar.service" in c for c in calls)
    assert "5100" in (root / "etc/acil/araclar.nft").read_text()
    rules = [r["trigger"]["url-filter"] for r in json.loads((kiosk / "filtre.json").read_text())]
    assert "^http://127\\.0\\.0\\.1:8280/" in rules and "^http://127\\.0\\.0\\.1:5100/" in rules
    assert not (root / "usr/share/applications").exists()


def test_setup_without_containers_leaves_docker_alone(tmp_path):
    calls = []
    araclar.Setup(DATA, {"moduller": ["gps"]}, tmp_path, run=lambda *c: calls.append(c)).apply()
    assert calls == [] and not (tmp_path / "etc/docker").exists()


def test_failed_hook_does_not_stop_the_others(tmp_path):
    def run(*command):
        if "kamera" in " ".join(command):
            raise subprocess.CalledProcessError(1, command)
    problems = araclar.Setup(DATA, {"moduller": ["kamera", "yazici"]}, tmp_path, run=run).apply()
    assert len(problems) == 1 and problems[0].startswith("kamera")


def test_hooks_are_plain_sh():
    hooks = [p for p in (ROOT / "sistem/araclar").glob("*/kur.sh")]
    assert hooks and all(re.match(r"#!/bin/sh\n", p.read_text()) for p in hooks)


# --- Sabit sürümler ve güncelleme ---
CHOICE = {"moduller": ["okul", "ceviri"]}


def catalog(**specs):
    """Katalog kopyası; araç kimliği → yeni sabit sürüm."""
    data = json.loads(json.dumps(DATA))
    for m in data["moduller"]:
        if m["id"] in specs:
            m["pip" if m["kur"] == "pip" else "imaj"] = specs[m["id"]]
    return data


def device_run(calls, fail=()):
    """Komutları kaydeder; sanal ortam klasörünü gerçekten açar; FAIL'deki sözcükleri içeren komut başarısız olur."""
    def run(*command):
        calls.append(command)
        if any(word in " ".join(command) for word in fail):
            raise subprocess.CalledProcessError(1, command)
        if command[:3] == ("python3", "-m", "venv"):
            (araclar.Path(command[3]) / "bin").mkdir(parents=True)
            (araclar.Path(command[3]) / "bin/python").write_text("")
    return run


def test_catalog_pins_pip_and_container_versions():
    for m in DATA["moduller"]:
        if m["kur"] == "pip":
            assert re.fullmatch(r"[a-z0-9-]+==[0-9][0-9.]*", m["pip"]) and re.fullmatch(r"[a-z]+", m["yer"]), m["id"]
            assert "pip install" not in (ROOT / "sistem/araclar" / m["id"] / "kur.sh").read_text(), m["id"]
        if m["kur"] == "konteyner":
            assert re.fullmatch(r"[a-z0-9./-]+:[\w.-]+@sha256:[0-9a-f]{64}", m["imaj"]), m["id"]
            compose = (ROOT / "sistem/araclar" / m["id"] / "compose.yaml").read_text()
            assert "image: ${IMAJ" in compose and ":latest" not in compose
    assert araclar.label("kolibri==0.19.5") == "0.19.5"
    assert araclar.label("docker.io/a/b:v1.11.0@sha256:" + "0" * 64) == "v1.11.0"


def test_pip_tool_switches_versions_and_goes_back_without_internet(tmp_path):
    calls = []
    assert araclar.Setup(DATA, {"moduller": ["okul"]}, tmp_path, run=device_run(calls)).apply() == []
    base, link = tmp_path / "opt/acil-araclar", tmp_path / "opt/acil-araclar/kolibri"
    assert link.readlink() == araclar.Path("kolibri-0.19.5")
    pip = [c for c in calls if "install" in c]
    assert len(pip) == 1 and pip[0][-1] == "kolibri==0.19.5" and "--no-index" not in pip[0]
    assert araclar.read_versions(tmp_path) == {"okul": {"surum": "kolibri==0.19.5"}}
    assert araclar.pending(DATA, {"moduller": ["okul"]}, tmp_path) == []

    newer = catalog(okul="kolibri==0.20.0")
    assert araclar.pending(newer, {"moduller": ["okul"]}, tmp_path) == [
        {"id": "okul", "ad": "Çevrimdışı okul", "ad_en": "Offline school", "simdi": "0.19.5", "yeni": "0.20.0"}]
    calls.clear()
    assert araclar.Setup(newer, {"moduller": ["okul"]}, tmp_path, run=device_run(calls)).refresh() == []
    assert link.readlink() == araclar.Path("kolibri-0.20.0")
    assert ("systemctl", "try-restart", "acil-kolibri.service") in calls
    assert araclar.read_versions(tmp_path)["okul"] == {"surum": "kolibri==0.20.0", "onceki": "kolibri==0.19.5"}

    # Önceki A.C.İ.L. sürümüne dönüş: eski klasör duruyor, hiçbir şey inmez.
    calls.clear()
    assert araclar.Setup(DATA, {"moduller": ["okul"]}, tmp_path, run=device_run(calls)).refresh() == []
    assert link.readlink() == araclar.Path("kolibri-0.19.5")
    assert not any("install" in c for c in calls)

    # Yalnız şimdiki ve önceki sürüm kalır.
    araclar.Setup(catalog(okul="kolibri==0.21.0"), {"moduller": ["okul"]}, tmp_path, run=device_run([])).refresh()
    assert sorted(p.name for p in base.iterdir()) == ["kolibri", "kolibri-0.19.5", "kolibri-0.21.0"]


def test_pip_tool_uses_bundled_files_and_a_failed_install_keeps_the_old_one(tmp_path):
    wheels = tmp_path / "paket"
    (wheels / "okul").mkdir(parents=True)
    calls = []
    araclar.Setup(DATA, {"moduller": ["okul"]}, tmp_path / "kok", run=device_run(calls), wheels=wheels).apply()
    pip = [c for c in calls if "install" in c]
    assert len(pip) == 1 and pip[0][-4:] == ("--no-index", "--find-links", str(wheels / "okul"), "kolibri==0.19.5")

    # Paketteki dosyalar uymazsa internetten denenir; o da olmazsa araç eskisiyle kalır.
    calls.clear()
    setup = araclar.Setup(catalog(okul="kolibri==0.20.0"), {"moduller": ["okul"]}, tmp_path / "kok",
                          run=device_run(calls, fail=("install",)), wheels=wheels)
    assert setup.refresh() == ["Çevrimdışı okul"] and setup.problems
    assert len([c for c in calls if "install" in c]) == 2
    assert (tmp_path / "kok/opt/acil-araclar/kolibri").readlink() == araclar.Path("kolibri-0.19.5")
    assert not (tmp_path / "kok/opt/acil-araclar/kolibri-0.20.0").exists()
    assert araclar.read_versions(tmp_path / "kok") == {"okul": {"surum": "kolibri==0.19.5"}}


def test_container_tool_pulls_first_and_keeps_the_previous_image(tmp_path):
    first = DATA["moduller"][[m["id"] for m in DATA["moduller"]].index("ceviri")]["imaj"]
    araclar.Setup(DATA, {"moduller": ["ceviri"]}, tmp_path, run=device_run([])).apply()
    env = tmp_path / "opt/acil/araclar/ceviri/.env"
    assert env.read_text() == f"IMAJ={first}\n"

    second, third = "docker.io/libretranslate/libretranslate:v2@sha256:" + "2" * 64, "x/y:v3@sha256:" + "3" * 64
    calls = []
    offline = araclar.Setup(catalog(ceviri=second), {"moduller": ["ceviri"]}, tmp_path, run=device_run(calls, fail=("pull",)))
    assert offline.refresh() == ["Çevrimdışı çeviri"]
    assert env.read_text() == f"IMAJ={first}\n" and len(calls) == 1  # inmeyen imaj için hiçbir şey değişmez

    calls.clear()
    assert araclar.Setup(catalog(ceviri=second), {"moduller": ["ceviri"]}, tmp_path, run=device_run(calls)).refresh() == []
    compose = str(tmp_path / "opt/acil/araclar/ceviri/compose.yaml")
    assert calls == [("docker", "pull", "--quiet", second),
                     ("docker", "compose", "-p", "acil-ceviri", "-f", compose, "up", "-d", "--remove-orphans")]
    assert env.read_text() == f"IMAJ={second}\n"

    calls.clear()
    araclar.Setup(catalog(ceviri=third), {"moduller": ["ceviri"]}, tmp_path, run=device_run(calls)).refresh()
    assert calls[-1] == ("docker", "image", "rm", first)  # ikinci sürüm önceki olarak kalır


def test_wheels_are_downloaded_for_arm(tmp_path):
    calls = []
    folders = araclar.download_wheels(DATA, tmp_path, "python3", run=lambda *c: calls.append(c))
    assert sorted(f.name for f in folders) == ["okul", "sesli-okuma"]
    command = calls[0]
    assert command[:4] == ("python3", "-m", "pip", "download") and "--only-binary=:all:" in command
    assert command[command.index("--python-version") + 1] == "3.13" and "manylinux_2_28_aarch64" in command


def test_assembly_report_lists_empty_provinces_and_changes():
    from collections import Counter
    from araclar.toplanma import report
    table = report(Counter({"Ankara": 5, "Bolu": 2}), Counter({"Ankara": 7, "İzmir": 1}), ["Ankara", "Bolu", "İzmir", "Sinop"])
    assert [r["il"] for r in table] == ["Bolu", "Sinop", "İzmir", "Ankara"]
    assert table[0] == {"il": "Bolu", "kayit": 0, "onceki": 2, "degisim": -2}
    assert table[1] == {"il": "Sinop", "kayit": 0, "onceki": 0, "degisim": 0}


def test_assembly_candidate_names_are_matched_strictly():
    from araclar.toplanma_aday import same_name, same_quarter, words
    drop = words("Bolu") | words("Seben") | words("Kültür Mahallesi")
    assert same_name("KUBA CAMİ BAHÇESİ", "Kuba Camii")
    assert same_name("Yeni Şehir Parkı Amfi Alanı", "YENİŞEHİR PARKI AMFİ")
    assert same_name("Atatürk Parkı ve Seben Ortaokulu", "Atatürk Parkı", drop)
    assert not same_name("Atatürk İlkokulu Bahçesi", "Atatürk Parkı")  # tür farklı
    assert not same_name("Atatürk Stadyumu", "Atatürk Caddesi")  # tek ortak sözcük, adlar farklı
    assert not same_name("Seben Pazar Yeri", "Seben Belediyesi Çok Amaçlı Salon", drop)  # yalnızca yer adı ortak
    assert not same_name("AFET VE ACİL DURUM TOPLANMA ALANI 12", "AFET VE ACİL DURUM TOPLANMA ALANI 13")
    assert not same_name("Sema Doğan Parkı", "Sema Doğan Sinema Salonu")
    assert same_quarter("Gazi Osman Paşa Mahallesi", "Gaziosmanpaşa") and same_quarter("", "Dere Mahallesi")
    assert not same_quarter("Cumhuriyet Mahallesi", "Atatürk Mahallesi")


def test_assembly_candidates_are_verified_or_kept_apart():
    from shapely.geometry import box
    from araclar.toplanma_aday import verify, words
    shapes = {"4": [("Bolu", box(31, 40, 32, 41))], "6": [("Bolu Merkez", box(31, 40, 32, 41))]}

    def candidate(name, lat, lon, quarter="Kültür Mahallesi"):
        return {"il": "Bolu", "ilce_adi": "Bolu Merkez", "ad": name, "mahalle": quarter, "enlem": lat, "boylam": lon}

    found = [
        candidate("Masal Parkı", 40.5001, 31.5001),  # listede
        candidate("Kemal Sunal Parkı", 40.6001, 31.6001),  # 10 m ötede aynı adlı OSM nesnesi
        candidate("TOPLANMA ALANI 22", 40.7001, 31.7001),  # genel ad
        candidate("Masal Parkı", 40.5001, 31.5001),  # aynı kayıt ikinci kez
        candidate("Dış Park", 39.5001, 31.5001),  # il dışı
        candidate("Tren Garı Bahçesi", 40.8, 31.0),  # yuvarlanmış koordinat
        candidate("Eski Pazar", 40.9001, 31.9001),  # veritabanında var
        candidate("Karabağ Parkı", 40.4001, 31.4001, "Borazanlar Mahallesi"),  # listede başka mahallede
    ]
    lists = {"Bolu": [{"ad": "Masal Parkı", "mahalle": "", "kod": "", "yayimlayan": "Liste", "tarih": "2025-06-16", "adres": "x"},
                      {"ad": "Karabağ Parkı", "mahalle": "Tabaklar Mahallesi", "kod": "", "yayimlayan": "Liste",
                       "tarih": "2025-06-16", "adres": "x"}]}
    osm = [(words("Kemal Sunal Parkı"), 40.6002, 31.6001, "Kemal Sunal Parkı")]
    existing = [("Eski Pazar", 40.9002, 31.9001, "OpenStreetMap", "Bolu")]
    verify(found, lists, osm, existing, shapes)
    assert [c["durum"] for c in found] == ["dogrulandi", "dogrulandi", "bekliyor", "mukerrer", "reddedildi",
                                           "reddedildi", "mukerrer", "bekliyor"]
    assert "Liste, 2025-06-16" in found[0]["kanit"] and "OpenStreetMap" in found[1]["kanit"]
    assert found[2]["gerekce"] == "genel ad, eşleştirilemez" and "mahalle farklı" in found[7]["gerekce"]


def test_verified_assembly_rows_keep_their_source(tmp_path, monkeypatch):
    import csv
    from araclar import toplanma
    path = tmp_path / "dogrulanan.csv"
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ["ad", "enlem", "boylam", "kaynak"])
        writer.writeheader()
        writer.writerow({"ad": "Atapark", "enlem": "41.181774", "boylam": "41.820987", "kaynak": "Afet Koordinasyon (afetkoordinasyon.com)"})
    monkeypatch.setattr(toplanma, "VERIFIED", path)
    assert list(toplanma.read_verified()) == [("Atapark", 41.181774, 41.820987, "Afet Koordinasyon (afetkoordinasyon.com)", False)]
