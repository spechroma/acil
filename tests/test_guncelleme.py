import json
import subprocess
import tarfile
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from acil import guncelleme
from acil.app import create_app
from acil.config import Config
from acil.guncelleme import Installer, UpdateError, Updates, build, check_payload, read

NOTES = {"tr": "Kayıt formu hızlandı.", "en": "The register is faster."}


@pytest.fixture
def keys(tmp_path, monkeypatch):
    private, public = tmp_path / "ozel.pem", tmp_path / "acik.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", private], check=True, capture_output=True)
    subprocess.run(["openssl", "pkey", "-in", private, "-pubout", "-out", public], check=True, capture_output=True)
    monkeypatch.setattr(guncelleme, "KEY", public)
    return private, public


def tree(folder: Path, version: str, extra: str = "yeni") -> Path:
    """kur.sh --kok çıktısının küçük örneği."""
    files = {
        "opt/acil/SURUM": version,
        "opt/acil/acil/app.py": f"# {version}",
        f"opt/acil/acil/{extra}.py": "x = 1",
        "opt/acil/web/app.css": f"/* {version} */",
        "etc/systemd/system/acil-panel.service": f"[Service] # {version}",
        f"etc/apt/apt.conf.d/52{extra}": "//",
    }
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    (folder / "opt/acil/web/kisayol").symlink_to("app.css")
    return folder


def package(tmp_path, private, version="1.1", kind="pi", packages=(), name="kok") -> Path:
    return build(tree(tmp_path / f"{name}-{version}", version), tmp_path / f"cikti-{name}", kind, version, NOTES, private, packages)


@pytest.fixture
def device(tmp_path):
    """1.0 kurulu bir sistem kökü: yeni sürümde kalkan bir modül ve paket dışında kalan bir dosya var."""
    root = tmp_path / "sistem"
    tree(root, "1.0", extra="eski")
    (root / "opt/acil/kurulum").mkdir()
    (root / "opt/acil/kurulum/katalog.json").write_text("{}")
    return root


def installer(tmp_path, root, staged, **kwargs):
    calls = []
    kwargs.setdefault("installed", lambda _: True)
    made = Installer(root, root / "var/lib/acil-guncelleme", staged, root / "run/durum.json", kind="pi",
                     run=lambda *c: calls.append(c), **kwargs)
    return made, calls


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): (p.readlink() if p.is_symlink() else p.read_text()) for p in sorted(root.rglob("*"))
            if (p.is_file() or p.is_symlink()) and "var/lib" not in str(p) and "run/" not in str(p)}


def test_package_is_signed_and_checked(tmp_path, keys):
    private, _ = keys
    path = package(tmp_path, private)
    assert path.name == "acil-pi-1.1.guncelleme"
    found = read(path, kind="pi")
    assert found.info["surum"] == "1.1" and found.info["notlar"] == NOTES
    assert found.info["sahip"] == ["opt/acil/acil", "opt/acil/web"]
    check_payload(found)
    with pytest.raises(UpdateError, match="başka tür"):
        read(path, kind="zz")

    # Bilgi değiştirilirse imza tutmaz; başka anahtarla imzalanan paket de reddedilir.
    with tarfile.open(path) as tar:
        parts = {m.name: tar.extractfile(m).read() for m in tar.getmembers()}
    forged = tmp_path / "sahte.guncelleme"

    def write(members):
        with tarfile.open(forged, "w:") as tar:
            for name, data in members.items():
                item = tarfile.TarInfo(name)
                item.size = len(data)
                tar.addfile(item, __import__("io").BytesIO(data))

    write({**parts, "bilgi.json": parts["bilgi.json"].replace(b'"1.1"', b'"9.9"')})
    with pytest.raises(UpdateError, match="imzası geçersiz"):
        read(forged)
    other = tmp_path / "baska.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", other], check=True, capture_output=True)
    write({**parts, "bilgi.imza": guncelleme.sign(parts["bilgi.json"], other)})
    with pytest.raises(UpdateError, match="imzası geçersiz"):
        read(forged)
    # Yük değiştirilirse imza tutar ama özet tutmaz.
    write({**parts, "yuk.tar.xz": parts["yuk.tar.xz"][:-10] + b"0" * 10})
    with pytest.raises(UpdateError, match="bozuk"):
        check_payload(read(forged))
    write({"bilgi.json": b"{}"})
    with pytest.raises(UpdateError, match="güncellemesi değil"):
        read(forged)


def test_build_does_not_carry_build_machine_modes(tmp_path, keys):
    source = tree(tmp_path / "kok", "1.1")
    (source / "opt/acil/web/app.css").chmod(0o664)
    path = build(source, tmp_path / "cikti", "pi", "1.1", NOTES, keys[0])
    with tarfile.open(path) as outer, tarfile.open(fileobj=outer.extractfile("yuk.tar.xz"), mode="r:xz") as tar:
        modes = {m.name: m.mode for m in tar.getmembers()}
        assert all(m.uid == 0 and m.uname == "root" for m in tar.getmembers())
    assert modes["opt/acil/web/app.css"] == 0o644 and modes["opt/acil/web"] == 0o755


def test_install_and_roll_back(tmp_path, keys, device):
    before = snapshot(device)
    made, calls = installer(tmp_path, device, package(tmp_path, keys[0]))
    assert made.install() == "1.1"
    after = snapshot(device)
    assert after["opt/acil/SURUM"] == "1.1" and after["opt/acil/acil/yeni.py"] == "x = 1"
    assert "opt/acil/acil/eski.py" not in after  # sahip klasörde kalkan dosya cihazdan da kalkar
    assert after["etc/apt/apt.conf.d/52eski"] == "//"  # sahip olunmayan yerde paket dışındaki dosyaya dokunulmaz
    assert after["opt/acil/kurulum/katalog.json"] == "{}"
    assert str(after["opt/acil/web/kisayol"]) == "app.css"
    state = json.loads((device / "run/durum.json").read_text())
    assert state["durum"] == "bitti" and state["surum"] == "1.1"
    assert (device / "var/lib/acil-guncelleme/paket/acil-pi-1.1.guncelleme").is_file()
    assert not (device / "var/lib/acil-guncelleme/yarim").exists()
    assert ("systemctl", "enable", "acil-guncelle@kurtar.service") in calls
    assert ("systemctl", "restart", "--no-block", "acil-panel.service", "acil-misafir.service") in calls

    assert made.roll_back() == "1.0"
    assert snapshot(device) == before
    assert not (device / "var/lib/acil-guncelleme/onceki").exists()
    assert not (device / "var/lib/acil-guncelleme/paket").exists()
    with pytest.raises(UpdateError, match="önceki sürüm yok"):
        made.roll_back()


def test_refuses_same_or_older_version(tmp_path, keys, device):
    made, _ = installer(tmp_path, device, package(tmp_path, keys[0], version="1.0"))
    with pytest.raises(UpdateError, match="yeni değil"):
        made.install()
    assert snapshot(device)["opt/acil/SURUM"] == "1.0"


def test_missing_packages_need_internet(tmp_path, keys, device):
    before = snapshot(device)

    def offline(*command):
        raise subprocess.CalledProcessError(100, command)

    made = Installer(device, device / "var/lib/acil-guncelleme", package(tmp_path, keys[0], packages=["yeni-paket"]),
                     device / "run/durum.json", kind="pi", run=offline, installed=lambda _: False)
    with pytest.raises(UpdateError, match="internet gerekiyor"):
        made.install()
    assert snapshot(device) == before


def test_failure_while_placing_restores_previous(tmp_path, keys, device, monkeypatch):
    before = snapshot(device)
    made, _ = installer(tmp_path, device, package(tmp_path, keys[0]))
    real_place = made._place
    count = {"n": 0}

    def broken(source, owned, files):
        count["n"] += 1
        if count["n"] == 1:  # ilk yerleştirme yarıda kesilir; geri yükleme çalışır
            real_place(source, owned[:1], [])
            raise OSError("disk dolu")
        real_place(source, owned, files)

    monkeypatch.setattr(made, "_place", broken)
    with pytest.raises(UpdateError, match="Önceki sürüm geri yüklendi"):
        made.install()
    assert snapshot(device) == before


def test_power_cut_is_recovered_at_boot(tmp_path, keys, device, monkeypatch):
    before = snapshot(device)
    made, _ = installer(tmp_path, device, package(tmp_path, keys[0]))
    real_place = made._place

    def power_cut(source, owned, files):
        real_place(source, owned, files[:2])
        raise SystemExit  # süreç ölür: geri yükleme yapılmaz, işaret kalır

    monkeypatch.setattr(made, "_place", power_cut)
    with pytest.raises(SystemExit):
        made.install()
    assert (device / "var/lib/acil-guncelleme/yarim").exists() and snapshot(device) != before
    boot, _ = installer(tmp_path, device, tmp_path / "yok")
    assert boot.recover() is True
    assert snapshot(device) == before
    assert boot.recover() is False


def test_security_switch(tmp_path, device):
    made, _ = installer(tmp_path, device, tmp_path / "yok")
    assert not guncelleme.security_enabled(device)
    made.security(True)
    assert guncelleme.security_enabled(device)
    assert 'APT::Periodic::Update-Package-Lists "1";' in (device / guncelleme.AUTO_UPGRADES).read_text()
    made.security(False)
    assert not guncelleme.security_enabled(device)


def updates(tmp_path, device, url="", transport=None, started=None):
    return Updates(tmp_path / "panel", device / "var/lib/acil-guncelleme", device / "run/durum.json", device, url,
                   (started if started is not None else []).append, kind="pi", transport=transport)


def test_stick_picks_newest_package_for_this_device(tmp_path, keys, device):
    stick = tmp_path / "usb"
    stick.mkdir()
    for version, kind in (("1.1", "pi"), ("1.2", "pi"), ("1.5", "zz"), ("0.9", "pi")):
        source = package(tmp_path, keys[0], version=version, kind=kind, name=f"{kind}{version}")
        (stick / source.name).write_bytes(source.read_bytes())
    (stick / "acil-pi-2.0.guncelleme").write_bytes(b"bozuk")
    started = []
    panel = updates(tmp_path, device, started=started)
    state = panel.from_stick(stick)
    assert state["bulunan"]["surum"] == "1.2" and state["bulunan"]["notlar"] == NOTES and state["bulunan"]["kaynak"] == "hazir"
    assert state["surum"] == "1.0" and state["kopya"] is None and not state["internet"]
    panel.install()
    assert started == ["uygula"]

    made, _ = installer(tmp_path, device, panel.staged)
    made.install()
    state = panel.state()
    assert state["surum"] == "1.2" and state["onceki"] == "1.0" and state["bulunan"] is None  # kurulan bekleyen silinir
    assert state["kopya"] == "acil-pi-1.2.guncelleme"
    other = tmp_path / "usb2"
    other.mkdir()
    assert panel.to_stick(other) == "acil-pi-1.2.guncelleme"
    assert read(other / "acil-pi-1.2.guncelleme").info["surum"] == "1.2"
    with pytest.raises(UpdateError, match="uygun yeni"):
        panel.from_stick(stick)


def test_internet_check_and_download(tmp_path, keys, device):
    path = package(tmp_path, keys[0], version="1.3")
    served = {"/g/acil-pi.json": json.dumps(guncelleme.index(read(path))).encode(), f"/g/{path.name}": path.read_bytes()}
    transport = httpx.MockTransport(lambda r: httpx.Response(200, content=served[r.url.path]) if r.url.path in served else httpx.Response(404))
    panel = updates(tmp_path, device, url="http://sunucu/g/", transport=transport)
    import asyncio
    state = asyncio.run(panel.check())
    assert not state["guncel"] and state["bulunan"]["kaynak"] == "internet" and state["bulunan"]["surum"] == "1.3"
    asyncio.run(panel.download())
    assert panel.download_error is None and panel.state()["bulunan"]["kaynak"] == "hazir"

    # Sunucu başka paket verirse (dizinle uyuşmayan) kabul edilmez.
    panel.discard()
    asyncio.run(panel.check())
    served[f"/g/{path.name}"] = package(tmp_path, keys[0], version="1.3", name="baska").read_bytes()
    asyncio.run(panel.download())
    assert panel.download_error == "İndirilen paket duyurulanla aynı değil" and panel.state()["bulunan"]["kaynak"] == "internet"

    with pytest.raises(UpdateError, match="adresi ayarlanmamış"):
        asyncio.run(updates(tmp_path, device).check())


def test_panel_flow_in_development(tmp_path, keys):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    stick = config.data_dir / "sahte-usb"
    stick.mkdir(parents=True)
    source = package(tmp_path, keys[0], version="9.0")
    (stick / source.name).write_bytes(source.read_bytes())
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as client:
        first = client.get("/api/guncelleme").json()
        assert first["bulunan"] is None and first["onceki"] is None
        assert client.post("/api/guncelleme/kur").json()["detail"] == "Önce güncellemeyi bul"
        assert client.post("/api/guncelleme/usb").json()["bulunan"]["surum"] == "9.0"
        assert client.post("/api/guncelleme/kur").status_code == 202
        for _ in range(100):
            state = client.get("/api/guncelleme").json()
            if state["is"] and state["is"]["durum"] != "suruyor":
                break
            time.sleep(0.05)
        assert state["is"]["durum"] == "bitti" and state["surum"] == "9.0" and state["onceki"] == first["surum"]
        assert client.get("/api/status").json()["surum"] == "9.0"
        assert client.post("/api/guncelleme/usb-kopyala").json()["dosya"] == "acil-pi-9.0.guncelleme"
        assert client.post("/api/guncelleme/guvenlik", json={"acik": True}).status_code == 202
        assert client.post("/api/guncelleme/denetle").json()["detail"] == "Güncelleme adresi ayarlanmamış"
        assert client.post("/api/guncelleme/indir").json()["detail"] == "Önce güncellemeyi denetle"
        assert client.post("/api/guncelleme/geri").status_code == 202
        for _ in range(100):
            if client.get("/api/status").json()["surum"] != "9.0":
                break
            time.sleep(0.05)
        assert client.get("/api/status").json()["surum"] == first["surum"]
        # Ekran güncellemeden sonra eski dosyaları önbellekten göstermesin.
        assert client.get("/app.css").headers["cache-control"] == "no-cache"
        # Araç güncellemesi: bekleyen yoksa düğme işe yaramaz; kurulu sürümü bilinmeyen araç bekleyen sayılır.
        assert client.get("/api/guncelleme").json()["araclar"] == []
        assert client.post("/api/guncelleme/araclar").json()["detail"] == "Bütün araçlar güncel"
        (config.content_dir / "kurulum.json").write_text(json.dumps({"moduller": ["okul", "gps"]}))
        assert client.get("/api/guncelleme").json()["araclar"] == [
            {"id": "okul", "ad": "Çevrimdışı okul", "ad_en": "Offline school", "simdi": None, "yeni": "0.19.5"}]
        assert client.post("/api/guncelleme/araclar").status_code == 202


def test_update_moves_tools_to_the_new_catalog(tmp_path, keys, device):
    from acil import araclar
    data = araclar.load()
    (device / "opt/acil/kurulum/katalog.json").write_text(json.dumps(data))
    (device / "srv/acil/icerik").mkdir(parents=True)
    (device / "srv/acil/icerik/kurulum.json").write_text(json.dumps({"moduller": ["okul"]}))
    (device / "var/lib/acil").mkdir(parents=True)
    (device / "var/lib/acil/araclar-surum.json").write_text(json.dumps({"okul": {"surum": "kolibri==0.19.5"}}))
    # Yeni sürüm yeni katalog ve pip dosyalarını getirir.
    source = tree(tmp_path / "kok", "1.1")
    newer = json.loads(json.dumps(data))
    next(m for m in newer["moduller"] if m["id"] == "okul")["pip"] = "kolibri==0.20.0"
    (source / "opt/acil/kurulum").mkdir(parents=True)
    (source / "opt/acil/kurulum/katalog.json").write_text(json.dumps(newer))
    (source / "opt/acil/tekerlek/okul").mkdir(parents=True)
    (source / "opt/acil/tekerlek/okul/kolibri-0.20.0-py3-none-any.whl").write_text("whl")
    path = build(source, tmp_path / "cikti", "pi", "1.1", NOTES, keys[0])

    calls, offline = [], {"on": True}

    def run(*command):
        calls.append(command)
        if offline["on"] and "install" in command and "--no-index" not in command:
            raise subprocess.CalledProcessError(1, command)

    made = Installer(device, device / "var/lib/acil-guncelleme", path, device / "run/durum.json", kind="pi",
                     run=run, installed=lambda _: True)
    assert made.install() == "1.1"
    pip = [c for c in calls if "install" in c]
    assert pip[0][-3:-1] == ("--find-links", str(device / "var/lib/acil-guncelleme/yeni/opt/acil/tekerlek/okul"))
    assert pip[0][-1] == "kolibri==0.20.0" and len(pip) == 1  # paketteki dosyayla, internetsiz
    assert not (device / "opt/acil/tekerlek").exists()  # pip dosyaları cihaza yerleşmez
    assert (device / "opt/acil-araclar/kolibri").readlink() == Path("kolibri-0.20.0")
    state = json.loads((device / "run/durum.json").read_text())
    assert state["durum"] == "bitti" and state["araclar_sorun"] == []

    # Önceki sürüme dönünce araç da eski klasörüne döner (o klasör hiç yoktu: internetten kurulmalı, olmuyor).
    calls.clear()
    assert made.roll_back() == "1.0"
    state = json.loads((device / "run/durum.json").read_text())
    assert state["durum"] == "bitti" and state["araclar_sorun"] == ["Çevrimdışı okul"]
    assert (device / "opt/acil-araclar/kolibri").readlink() == Path("kolibri-0.20.0")  # çalışan sürüm bozulmadı

    # Panelden "Araçları güncelle": cihazdaki paket kopyası yoksa internetten; internet gelince olur.
    with pytest.raises(UpdateError, match="Bazı araçlar güncellenemedi"):
        made.tools()
    offline["on"] = False
    made.tools()
    assert (device / "opt/acil-araclar/kolibri").readlink() == Path("kolibri-0.19.5")
    assert json.loads((device / "run/durum.json").read_text())["ileti"] == "Araçlar güncellendi"
    assert not (device / "var/lib/acil-guncelleme/tekerlek").exists()
