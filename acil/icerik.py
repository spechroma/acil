"""Panelden içerik yönetimi: ekleme ve çıkarma, yeni sürümler, USB bellekle taşıma.

İçerik bölümü salt okunurdur ve panel onu yazamaz. Ekleme ve çıkarma işini kurulum ekranı "içerik kipinde" yapar:
panel kod üretir ve kök servisini başlatır (acil-icerik-kurulum.service, `python3 -m acil.icerik`); ekran 8070'te
açılır, bölümü iş süresince yazmaya açar, bitince yeniden salt okunur bağlar ve paneli yeniden başlatır
(acil/setup.py, içerik kipi). USB bellekten eklerken bellek salt okunur bağlanır; bellekte bulunan dosyalar
indirilmez, kopyalanır.

Yeni sürüm: panel Kiwix sunucusunda kurulu arşivlerin daha yeni tarihlisini arar (internet gerekir), kullanıcı
onaylayınca bilgisi surumler.json'a yazılır; kurulum ekranı bu sürümleri katalogdakinin yerine kullanır. Eski
sürüm, yenisi inip doğrulanmadan silinmez.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import secrets
import shutil
import threading
from pathlib import Path

import httpx

from .config import ROOT
from .setup import KIWIX, Catalog, read_versions, versioned

log = logging.getLogger("acil")

SERVICE = "acil-icerik-kurulum.service"
PORT = 8070
STICK_FOLDER = "acil-icerik"  # USB bellekte içeriğin durduğu klasör
STICK_MOUNT = Path("/run/acil-usb")
FAT32_LIMIT = 4 * 1024**3 - 1
BLOCK = 1 << 20


def env_file(data_dir: Path) -> Path:
    return data_dir / "icerik-kurulum.env"


def versions_file(data_dir: Path) -> Path:
    return data_dir / "icerik" / "surumler.json"


def found_file(data_dir: Path) -> Path:
    return data_dir / "icerik" / "yeni.json"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def prepare(data_dir: Path, usb: bool) -> str:
    """İçerik ekranının kodunu üretir; kök servisi ortam dosyasından okur. Dosyayı yalnız panel kullanıcısı okur."""
    code = f"{secrets.randbelow(10**6):06d}"
    path = env_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path.with_suffix(".tmp"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f"KURULUM_KODU={code}\nKURULUM_USB={'1' if usb else '0'}\n")
    os.replace(path.with_suffix(".tmp"), path)
    return code


def catalog(data_dir: Path) -> Catalog:
    return Catalog(ROOT / "kurulum", read_versions(versions_file(data_dir)))


def _names(found: Catalog, item: dict) -> dict:
    """Tek seçimlik grupta ("Türkçe Wikipedia") içeriğin adı tek başına bir şey söylemez: grup adı önüne eklenir."""
    group = next((g for g in found.data.get("gruplar", []) if g["id"] == item.get("grup") and g.get("tek")), None)
    if not group:
        return {"ad": item["ad"], "ad_en": item.get("ad_en")}
    return {"ad": f"{group['ad']}: {item['ad']}", "ad_en": f"{group.get('ad_en', group['ad'])}: {item.get('ad_en', item['ad'])}"}


def installed(content_dir: Path, settings: dict, data_dir: Path) -> list[dict]:
    """Kurulumda seçilen ve diskte bulunan içerik."""
    found_catalog = catalog(data_dir)
    known = found_catalog.items
    ids = list(settings.get("icerik", []))
    if any(i.startswith("ulke-") and i != "ulke-dunya" for i in ids):
        ids.insert(0, "harita-temel")
    rows = []
    for id_ in dict.fromkeys(ids):
        item = known.get(id_)
        if not item or "dosya" not in item:
            continue
        found = _on_disk(content_dir, item)
        if found:
            path, version = found
            rows.append({"id": id_, **_names(found_catalog, item), "grup": item["grup"], "dosya": path.name if version else item["dosya"],
                         "boyut": path.stat().st_size, "surum": version})
    return rows


def _on_disk(content_dir: Path, item: dict) -> tuple[Path, str | None] | None:
    """Diskte duran dosya. Kiwix arşivinde onaylanan yeni sürüm henüz inmemiş olabilir: en yeni tarihli olan alınır."""
    path = content_dir / item["dosya"]
    if path.is_file():
        return path, item.get("surum")
    source = item.get("kaynak") or {}
    if source.get("tur") != "kiwix":
        return None
    pattern = re.compile(re.escape(source["on"]) + r"_(\d{4}-\d\d[a-z]?)\.zim")
    dated = [(m[1], p) for p in content_dir.glob(source["on"] + "_*.zim") if (m := pattern.fullmatch(p.name)) and p.is_file()]
    if not dated:
        return None
    version, path = max(dated)
    return path, version


# --- Yeni sürüm ---
def _listing(web: httpx.Client, folder: str) -> str:
    answer = web.get(f"{KIWIX}{folder}/")
    answer.raise_for_status()
    return answer.text


def newer(web: httpx.Client, items: list[dict]) -> dict[str, dict]:
    """Kurulu Kiwix arşivlerinin daha yeni tarihli sürümleri: {id: {dosya, boyut, sha256}}."""
    pages: dict[str, str] = {}
    found = {}
    for item in items:
        source = item.get("kaynak") or {}
        if source.get("tur") != "kiwix" or not item.get("surum"):
            continue
        if source["klasor"] not in pages:
            pages[source["klasor"]] = _listing(web, source["klasor"])
        dated = re.findall(r'href="(' + re.escape(source["on"]) + r'_(\d{4}-\d\d[a-z]?)\.zim)"', pages[source["klasor"]])
        if not dated:
            continue
        name, date = max(dated, key=lambda d: d[1])
        if date <= item["surum"]:
            continue
        url = f"{KIWIX}{source['klasor']}/{name}"
        sha = web.get(url + ".sha256")
        sha.raise_for_status()
        head = web.head(url)
        head.raise_for_status()
        candidate = {"dosya": name, "boyut": int(head.headers.get("content-length", 0)), "sha256": sha.text.split()[0].lower()}
        if versioned(item, candidate):
            found[item["id"]] = {**candidate, "surum": date}
    return found


def check(data_dir: Path, content_dir: Path, settings: dict, transport=None) -> list[dict]:
    """Panelin "Yeni sürümleri denetle" düğmesi. Bulunanlar onaylanana kadar yeni.json'da bekler."""
    known = catalog(data_dir).items
    items = [known[r["id"]] for r in installed(content_dir, settings, data_dir)]
    with httpx.Client(follow_redirects=True, timeout=30, transport=transport) as web:
        found = newer(web, items)
    _write_json(found_file(data_dir), found)
    return shown(data_dir, content_dir, settings)


def shown(data_dir: Path, content_dir: Path, settings: dict) -> list[dict]:
    try:
        found = json.loads(found_file(data_dir).read_text("utf-8"))
    except (OSError, ValueError):
        return []
    have = {r["id"]: r for r in installed(content_dir, settings, data_dir)}
    # Onaylanıp henüz inmemiş sürüm de listede kalır: "Güncelle" ekranı yeniden açar.
    return [{"id": id_, "ad": have[id_]["ad"], "ad_en": have[id_]["ad_en"], "eski": have[id_]["surum"], "yeni": f["surum"],
             "boyut": f["boyut"]} for id_, f in found.items() if id_ in have and f.get("surum", "") > (have[id_]["surum"] or "")]


def approve(data_dir: Path, ids: list[str]) -> None:
    """Onaylanan yeni sürümler katalogdakinin yerine geçer; kurulum ekranı onları indirir."""
    try:
        found = json.loads(found_file(data_dir).read_text("utf-8"))
    except (OSError, ValueError):
        found = {}
    chosen = read_versions(versions_file(data_dir))
    chosen.update({i: found[i] for i in ids if i in found})
    _write_json(versions_file(data_dir), chosen)


# --- USB belleğe kopyalama (panel kullanıcısıyla: içerik okunur, bellek yazılır) ---
class StickCopy:
    def __init__(self):
        self.state = {"durum": "bos", "inen": 0, "boyut": 0, "hata": None}
        self._lock = threading.Lock()

    def busy(self) -> bool:
        return self.state["durum"] == "suruyor"

    def run(self, folder: Path, content_dir: Path, rows: list[dict]) -> None:
        """Bellekte acil-icerik/ altına aynı yollarla yazar; başka bir cihaz oradan ekler. Aynı boyutta olan atlanır."""
        target = folder / STICK_FOLDER
        todo = [(content_dir / r["dosya"], target / r["dosya"]) for r in rows]
        todo = [(src, dst) for src, dst in todo if not (dst.is_file() and dst.stat().st_size == src.stat().st_size)]
        total = sum(src.stat().st_size for src, _ in todo)
        self.state = {"durum": "suruyor", "inen": 0, "boyut": total, "hata": None}
        try:
            if total + 50_000_000 > shutil.disk_usage(folder).free:
                raise OSError(errno.ENOSPC, "yer yok")
            done = 0
            for src, dst in todo:
                dst.parent.mkdir(parents=True, exist_ok=True)
                part = dst.with_name(dst.name + ".part")
                with src.open("rb") as r, part.open("wb") as w:
                    while block := r.read(BLOCK):
                        w.write(block)
                        done += len(block)
                        self.state["inen"] = done
                    w.flush()
                    os.fsync(w.fileno())
                os.replace(part, dst)
            self.state["durum"] = "bitti"
        except OSError as error:
            log.error("İçerik USB belleğe kopyalanamadı: %s", error)
            reason = {errno.ENOSPC: "USB bellekte yer yok", errno.EFBIG: "USB bellek FAT32 biçimli: 4 GB'tan büyük dosya sığmaz. exFAT biçimli bellek kullan",
                      errno.EROFS: "USB bellek yazmaya karşı korumalı"}.get(error.errno, "USB bellek kullanılamadı. Çıkarıp yeniden tak")
            self.state.update(durum="hata", hata=reason)


def serve() -> None:
    """Kök servisi (acil-icerik-kurulum.service): kurulum ekranını içerik kipinde açar."""
    import uvicorn

    from .setup import create_setup_app
    from .system import run_command
    from .usb import UsbDisk, UsbError

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    mounted = False
    if os.environ.get("KURULUM_USB") == "1":
        try:
            device = UsbDisk(run_command).find()
            STICK_MOUNT.mkdir(parents=True, exist_ok=True)
            run_command("mount", "-o", "ro,nosuid,nodev,noexec", device, str(STICK_MOUNT))
            mounted = True
            folder = STICK_MOUNT / STICK_FOLDER
            os.environ["KURULUM_YEREL"] = str(folder if folder.is_dir() else STICK_MOUNT)
        except (UsbError, OSError) as error:
            log.error("USB bellek bağlanamadı, içerik internetten iner: %s", error)
    try:
        uvicorn.run(create_setup_app(mode="icerik"), host="0.0.0.0", port=PORT, log_level="warning")
    finally:
        if mounted:
            try:
                run_command("umount", str(STICK_MOUNT))
            except OSError as error:
                log.error("USB bellek ayrılamadı: %s", error)


if __name__ == "__main__":
    serve()
