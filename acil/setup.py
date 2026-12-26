"""Arayüzlü kurulum: içerik seçimi, yer hesabı, indirme ve doğrulama.

  .venv/bin/python -m uvicorn --factory acil.setup:create_setup_app --port 8070

Ortam: KURULUM_HEDEF içeriğin yazılacağı klasör. Aynı dosya bu projedeki icerik/ altında varsa indirilmez, kopyalanır.
KURULUM_KODU verilirse uzaktan kurulumdur (sistem/uzak-kur başlatır): ekran ağdaki bir bilgisayardan açılır, her istek
bu kodu ister. Seçimler indirildikten sonra sistem/kur.sh bu cihaza uygulanır.
"""

from __future__ import annotations

import base64
import hmac
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import sqlite3
import struct
import threading
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import araclar
from . import disk as diskler
from . import yerler_indir
from . import yonetici as yonetim
from .cihaz import detect
from .config import ROOT
from .karo import MapFile
from .places import fold
from .system import run_command

log = logging.getLogger("acil")
RESERVE = 500_000_000  # kart tıka basa dolmasın
BLOCK = 1 << 20
KNOWN = ("A.C.İ.L. kurulamadı. İnternet bağlantısını kontrol edip yeniden dene.",)
KIWIX = "https://download.kiwix.org/zim/"
SYSTEM_SPARE = 1_000_000_000  # içerik dosyası büyürken sistem bölümünde bırakılan yer
# İçerik kipinde içerik bölümünü kullanan servisler: bölüm yazmaya açılırken durur, bitince yeniden başlar.
CONTENT_USERS = ("acil-kiwix", "acil-panel", "acil-misafir")
CODE_TRIES = 10  # uzaktan kurulumda yanlış kod sınırı: sonra kurulum programı yeniden başlatılmalı


class Cancelled(Exception):
    pass


class Choice(BaseModel):
    dil: Literal["tr", "en"] = "tr"
    icerik: list[str] = Field(max_length=700)
    moduller: list[str] = Field(default_factory=list, max_length=50)
    cihaz: str | None = Field(default=None, max_length=20)  # boşsa kendiliğinden tanınır
    model: str | None = Field(default=None, max_length=20)  # katalogdaki cihaz modeli
    donanim: dict[str, str | int | None] = Field(default_factory=dict, max_length=10)  # elle düzeltilen işlemci, çekirdek ve grafik
    ram: float | None = Field(default=None, gt=0, le=4096)  # GB
    isletim: str | None = Field(default=None, max_length=20)  # boşsa cihazın varsayılanı
    il: str | None = Field(default=None, max_length=50)
    sistem: dict[str, bool] = Field(default_factory=dict)
    ekran: bool = True  # ekransız cihaz yalnız telefondan kullanılır
    yonetici: str | None = Field(default=None, min_length=yonetim.MIN_LENGTH, max_length=100)  # telefondan yönetim parolası


def versioned(item: dict, found: dict) -> dict | None:
    """Kurulu bir Kiwix arşivinin yeni sürümü (panel bulur, kullanıcı onaylar; acil/icerik.py). Adı aynı arşive ait
    olmayan, boyutu ya da sağlama toplamı bozuk kayıt kabul edilmez; adres her zaman Kiwix'in kendi sunucusudur."""
    source = item.get("kaynak") or {}
    if source.get("tur") != "kiwix" or not isinstance(found, dict):
        return None
    name, size, sha = found.get("dosya"), found.get("boyut"), found.get("sha256")
    match = re.fullmatch(re.escape(source["on"]) + r"_(\d{4}-\d\d[a-z]?)\.zim", name if isinstance(name, str) else "")
    if not match or type(size) is not int or size <= 0 or not re.fullmatch(r"[0-9a-f]{64}", sha if isinstance(sha, str) else ""):
        return None
    return {**item, "dosya": name, "surum": match[1], "boyut": size, "sha256": sha, "url": f"{KIWIX}{source['klasor']}/{name}"}


def read_versions(path: Path | None) -> dict:
    try:
        found = json.loads(path.read_text("utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


class Catalog:
    def __init__(self, folder: Path = ROOT / "kurulum", versions: dict | None = None):
        self.data = json.loads((folder / "katalog.json").read_text("utf-8"))
        self.support = json.loads((folder / "destek.json").read_text("utf-8"))
        self.items = {i["id"]: i for i in self.data["icerik"]}
        world = json.loads((folder / "ulkeler.json").read_text("utf-8"))
        self.countries = world["ulkeler"]
        everything = {"kod": "dunya", "ad": "Bütün dünya", "ad_en": "The whole world", "boyut": world["dunya"]}
        for country in [everything, *self.countries]:
            code = country["kod"]
            self.items[f"ulke-{code}"] = {**country, "id": f"ulke-{code}", "grup": "harita", "lisans": "ODbL 1.0",
                                          "kaynak": {"tur": "kesit"}, "dosya": f"harita/{code}.pmtiles"}
            if place := country.get("yer"):
                found = self.items.setdefault(f"yer-{place['kod']}", {
                    "id": f"yer-{place['kod']}", "grup": "harita", "ad": f"Yer arama: {country['ad']}", "ad_en": f"Place search: {country['ad_en']}",
                    "lisans": "CC BY 4.0, ODbL 1.0", "kaynak": {"tur": "geonames", "kod": place["kod"], "ad": country["ad"], "ad_en": country["ad_en"]},
                    "dosya": f"harita/yerler-{place['kod']}.db", "boyut": place["boyut"], "ulke": []})
                found["ulke"].append(code)
                if len(found["ulke"]) > 1:  # aynı dosya birden çok ülkeyi kapsar (Kıbrıs gibi): hepsinin adı yazılır
                    names = [c for c in self.countries if c["kod"] in found["ulke"]]
                    found["ad"] = "Yer arama: " + ", ".join(c["ad"] for c in names)
                    found["ad_en"] = "Place search: " + ", ".join(c["ad_en"] for c in names)
        self._single = {g["id"] for g in self.data["gruplar"] if g.get("tek")} | {"model"}
        for id_, found in (versions or {}).items():  # onaylanan yeni sürümler
            if id_ in self.items and (newer := versioned(self.items[id_], found)):
                self.items[id_] = newer

    def check(self, choice: Choice) -> list[dict]:
        """Seçilen kayıtları döndürür; seçim geçersizse ValueError verir."""
        chosen, groups = [], set()
        for id_ in dict.fromkeys(choice.icerik):
            item = self.items.get(id_)
            if item is None:
                raise ValueError(f"Bilinmeyen içerik: {id_}")
            if item.get("yakinda"):
                raise ValueError(f"{item['ad']} henüz kurulamıyor")
            if item.get("gizli"):
                continue
            if item["grup"] in self._single and item["grup"] in groups:
                raise ValueError("Bu gruptan yalnız biri seçilebilir: " + item["ad"])
            groups.add(item["grup"])
            chosen.append(item)
        if any(i["id"] == "ulke-dunya" for i in chosen):  # dünya dosyası ülkeleri ve kaba haritayı içerir
            chosen = [i for i in chosen if i["id"] == "ulke-dunya" or not i["id"].startswith("ulke-")]
        elif any(i["id"].startswith("ulke-") for i in chosen):
            chosen.insert(0, self.items["harita-temel"])
        if unknown := set(choice.sistem) - {s["id"] for s in self.data["sistem"]}:
            raise ValueError(f"Bilinmeyen sistem özelliği: {', '.join(sorted(unknown))}")
        if choice.model and choice.model not in {m["id"] for m in self.data["modeller"]}:
            raise ValueError("Bilinmeyen cihaz")
        if set(choice.moduller) - {m["id"] for m in self.data["moduller"] if not m.get("yakinda")}:
            raise ValueError("Bilinmeyen ya da henüz kurulamayan modül")
        return chosen

    def machine(self, choice: Choice, found: dict) -> tuple[str | None, str | None]:
        """Kurulacak cihaz ve işletim sistemi. Seçilmeyen kısım tanınan cihazdan gelir."""
        kinds = {c["id"]: c["sistemler"] for c in self.data["cihazlar"]}
        kind = choice.cihaz or found["tur"]
        if choice.cihaz and kind not in kinds:
            raise ValueError("Bilinmeyen cihaz")
        systems = kinds.get(kind, [])
        if choice.isletim and choice.isletim not in systems:
            raise ValueError("Bu işletim sistemi seçilen cihaza kurulamaz")
        return kind, choice.isletim or next(iter(systems), None)


def digest(path: Path, stopped, algorithm: str = "sha256") -> str:
    total = hashlib.new(algorithm)
    with path.open("rb") as f:
        while block := f.read(BLOCK):
            if stopped():
                raise Cancelled
            total.update(block)
    return total.hexdigest()


class Installer:
    """Tek bir kurulumu arka planda yürütür. Yarıda kalan dosya .part olarak durur ve kaldığı yerden sürer."""

    def __init__(self, target: Path, local: Path, transport: httpx.BaseTransport | None = None):
        self.target, self.local, self._transport = target, local, transport
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._regions: str | None = None  # GeoNames bölge adları, kurulum boyunca bir kez iner
        self.items: list[dict] = []
        self.state = "bos"  # bos, suruyor, duruyor, durdu, hata, bitti

    # --- Hedefteki durum ---
    def installed(self, item: dict) -> bool:
        return self._complete(self.target, item)

    @staticmethod
    def _complete(folder: Path, item: dict) -> bool:
        path = folder / item["dosya"]
        if item["kaynak"]["tur"] == "geonames":  # kurulum sırasında üretilir, boyutu yaklaşıktır
            return path.is_file()
        if item["kaynak"]["tur"] != "kesit":
            return path.is_file() and path.stat().st_size == item["boyut"]
        try:  # kesilen haritanın kesin boyutu önceden bilinmez, dosyanın kendisine bakılır
            MapFile(path)
        except (OSError, ValueError, struct.error):
            return False
        return True

    def _partial(self, item: dict) -> Path:
        # Sağlama toplamı adın içinde: yeni sürüm çıkınca eski yarım dosyaya eklenmez.
        path = self.target / item["dosya"]
        return path.with_name(f"{path.name}.{item['sha256'][:12]}.part")

    def missing_bytes(self, items: list[dict]) -> int:
        total = 0
        for item in items:
            if not self.installed(item):
                if item["kaynak"]["tur"] == "geonames":
                    have = 0
                elif item["kaynak"]["tur"] == "kesit":
                    have = sum(p.stat().st_size for p in self._map_parts(item))
                else:
                    part = self._partial(item)
                    have = part.stat().st_size if part.is_file() else 0
                total += max(0, item["boyut"] - have)
        return total

    def free_bytes(self) -> int:
        folder = self.target
        while not folder.exists():
            folder = folder.parent
        return shutil.disk_usage(folder).free

    # --- Çalıştırma ---
    def start(self, items: list[dict], settings: dict, system: dict | None = None) -> None:
        """system: uzaktan kurulumda içerikten önce ve sonra çalışan adımlar (boyut, once, sonra) ve içeriğe kalan yer."""
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise RuntimeError("Kurulum zaten sürüyor")
            if self.missing_bytes(items) + RESERVE > (system["yer"] if system else self.free_bytes()):
                raise OSError("Seçilenler için yeterli yer yok")
            self.target.mkdir(parents=True, exist_ok=True)
            self._stop.clear()
            self.items = [{"id": i["id"], "ad": i["ad"], "boyut": i["boyut"], "inen": 0, "durum": "bekliyor", "hata": None} for i in items]
            if system:
                self.items.insert(0, {"id": "sistem", "ad": "A.C.İ.L.", "boyut": system["boyut"], "inen": 0, "durum": "bekliyor", "hata": None})
            self.state = "suruyor"
            self._thread = threading.Thread(target=self._run, args=(items, settings, system), daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            if self.state == "suruyor":
                self.state = "duruyor"
                self._stop.set()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def status(self) -> dict:
        return {"durum": self.state, "icerik": [dict(i) for i in self.items]}

    def _run(self, items: list[dict], settings: dict, system: dict | None = None) -> None:
        try:
            rows = self.items[1:] if system else self.items
            if system and not self._system(system["once"], "kopyalaniyor", self.items[0]):
                return  # sistem yazılamadıysa içerik de indirilmez
            with httpx.Client(follow_redirects=True, timeout=30, transport=self._transport) as web:
                for item, row in zip(items, rows):
                    try:
                        if self._stop.is_set():
                            raise Cancelled
                        self._install(web, item, row)
                        row.update(durum="tamam", inen=row["boyut"])
                    except Cancelled:
                        row["durum"] = "bekliyor"
                        self.state = "durdu"
                        return
                    except (httpx.HTTPError, OSError, ValueError, ImportError, zipfile.BadZipFile, sqlite3.Error) as error:
                        if self._stop.is_set():  # yarıda kesilen okuma da hata verebilir: kullanıcı durdurdu
                            row["durum"] = "bekliyor"
                            self.state = "durdu"
                            return
                        log.error("%s kurulamadı: %r", item["id"], error)
                        row.update(durum="hata", hata=self._explain(error))
            self._write_settings(settings)
            if system and not self._system(system["sonra"], "hazirlaniyor", self.items[0]):
                return
            self.state = "hata" if any(r["durum"] == "hata" for r in self.items) else "bitti"
        except Exception:
            log.exception("Kurulum durdu")
            self.state = "hata"
        finally:
            if system and system.get("her_durumda"):  # durdurulsa da hata verse de çalışır (içerik kipi: bölüm kapanır)
                try:
                    system["her_durumda"]()
                except (OSError, ValueError) as error:
                    log.error("Kurulum sonrası adım başarısız: %s", error)

    def _system(self, step, state: str, row: dict) -> bool:
        row["durum"] = state
        try:
            step(row, self._stop.is_set)
        except Cancelled:
            row["durum"], self.state = "bekliyor", "durdu"
            return False
        except (OSError, ValueError) as error:
            log.error("Sistem kurulamadı: %s", error)
            row.update(durum="hata", hata=str(error) if str(error) in KNOWN else "Sistem diske yazılamadı.")
            self.state = "hata"
            return False
        row.update(durum="tamam", inen=row["boyut"])
        return True

    @staticmethod
    def _explain(error: Exception) -> str:
        if isinstance(error, httpx.HTTPStatusError):
            return f"Sunucu dosyayı vermedi ({error.response.status_code})."
        if isinstance(error, httpx.HTTPError):
            return "İnternet bağlantısı kesildi. Yeniden denersen kaldığı yerden sürer."
        return str(error) if isinstance(error, ValueError) else "Dosya yazılamadı. Kartı ve boş yeri kontrol et."

    def _install(self, web: httpx.Client, item: dict, row: dict) -> None:
        final = self.target / item["dosya"]
        if self.installed(item):
            return
        final.parent.mkdir(parents=True, exist_ok=True)
        if item["kaynak"]["tur"] == "kesit":
            self._install_map(web, item, row, final)
            return
        if item["kaynak"]["tur"] == "geonames":
            self._install_places(web, item, row, final)
            return
        part = self._partial(item)
        source = self._local_copy(item)
        if source:
            row["durum"] = "kopyalaniyor"
            self._copy(source, part, row)
        elif item.get("url"):
            row["durum"] = "iniyor"
            self._download(web, item, part, row)
        else:
            raise ValueError("Bu dosyanın yayın adresi henüz yok.")
        row["durum"] = "dogrulaniyor"
        if digest(part, self._stop.is_set) != item["sha256"]:
            part.unlink()
            raise ValueError("Dosya bozuk indi, silindi. Yeniden dene.")
        os.replace(part, final)
        self._remove_old(item, final)

    def _local_copy(self, item: dict) -> Path | None:
        same = self.local.resolve() == self.target.resolve()
        return self.local / item["dosya"] if not same and self._complete(self.local, item) else None

    # --- Yer arama ---
    def _install_places(self, web: httpx.Client, item: dict, row: dict, final: Path) -> None:
        part, source = final.with_name(final.name + ".part"), item["kaynak"]
        if copy := self._local_copy(item):
            row.update(durum="kopyalaniyor", boyut=copy.stat().st_size)
            self._copy(copy, part, row)
        else:
            row["durum"] = "iniyor"
            if self._regions is None:
                self._regions = yerler_indir.fetch_regions(web)
            dump = yerler_indir.fetch(web, source["kod"], lambda n: row.update(inen=min(n, row["boyut"])), self._stop.is_set)
            if dump is None:
                raise Cancelled
            row["durum"] = "hazirlaniyor"
            points = (ROOT / "kurulum/toplanma.tsv").read_text("utf-8")
            yerler_indir.build(part, source["kod"], dump, self._regions, points, {"ad": source["ad"], "ad_en": source["ad_en"]})
            row["boyut"] = part.stat().st_size
        os.replace(part, final)

    # --- Harita ---
    def _map_parts(self, item: dict) -> list[Path]:
        path = self.target / item["dosya"]
        return sorted(path.parent.glob(f"{path.name}.*.part"))

    def _install_map(self, web: httpx.Client, item: dict, row: dict, final: Path) -> None:
        if source := self._local_copy(item):
            row.update(durum="kopyalaniyor", boyut=source.stat().st_size)
            part = final.with_name(final.name + ".yerel.part")
            self._copy(source, part, row)
            os.replace(part, final)
            return
        from . import dunya  # numpy yalnız burada gerekir

        row["durum"] = "hazirlaniyor"
        build = dunya.latest_build(web)
        part = final.with_name(f"{final.name}.{build['tarih']}.part")
        for old in self._map_parts(item):
            if old != part:  # eski günün yarım dosyası yenisine eklenemez
                old.unlink()
        if item["id"] == "ulke-dunya":
            row.update(durum="iniyor", boyut=build["boyut"])
            self._download(web, {**item, **build}, part, row)
            row["durum"] = "dogrulaniyor"
            if digest(part, self._stop.is_set, "md5") != base64.b64decode(build["md5"]).hex():
                part.unlink()
                raise ValueError("Dosya bozuk indi, silindi. Yeniden dene.")
        else:
            source = dunya.Source(web, build["url"])
            plan = dunya.make_plan(source, dunya.country_ranges(item.get("alan")), self._stop.is_set, item.get("sinir", (-180, -85, 180, 85)))
            if self._stop.is_set():
                raise Cancelled
            row.update(durum="iniyor", boyut=plan.size)
            if not dunya.extract(source, plan, part, self._stop.is_set, lambda n: row.update(inen=n)):
                raise Cancelled
        os.replace(part, final)

    def _copy(self, source: Path, part: Path, row: dict) -> None:
        with source.open("rb") as src, part.open("wb") as dst:
            while block := src.read(BLOCK):
                if self._stop.is_set():
                    raise Cancelled
                dst.write(block)
                row["inen"] = dst.tell()
            os.fsync(dst.fileno())

    def _download(self, web: httpx.Client, item: dict, part: Path, row: dict) -> None:
        have = part.stat().st_size if part.is_file() else 0
        if have >= item["boyut"]:  # tam inmiş, doğrulanmadan kesilmiş
            return
        with web.stream("GET", item["url"], headers={"Range": f"bytes={have}-"} if have else {}) as answer:
            answer.raise_for_status()
            resumed = answer.status_code == 206
            with part.open("ab" if resumed else "wb") as dst:
                row["inen"] = dst.tell()
                for block in answer.iter_bytes():  # gelen parça kadar: yavaş ağda da hemen durur
                    if self._stop.is_set():
                        raise Cancelled
                    dst.write(block)
                    row["inen"] = dst.tell()
                    if row["inen"] > item["boyut"]:
                        break  # sağlama toplamı tutmayacak, kartı doldurma
                dst.flush()
                os.fsync(dst.fileno())

    def _remove_old(self, item: dict, final: Path) -> None:
        """Yeni sürüm doğrulandıktan sonra aynı arşivin eski tarihli sürümünü siler."""
        source = item["kaynak"]
        if source["tur"] != "kiwix":
            return
        old = re.compile(re.escape(source["on"]) + r"_\d{4}-\d\d[a-z]?\.zim")
        for path in final.parent.iterdir():
            if path != final and old.fullmatch(path.name):
                path.unlink()

    def _write_settings(self, settings: dict) -> None:
        path = self.target / "kurulum.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", "utf-8")
        os.replace(temporary, path)


def provinces(database: Path) -> list[str]:
    if not database.is_file():
        return []
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return sorted((r[0] for r in db.execute("SELECT name FROM provinces")), key=fold)


def create_setup_app(target: Path | None = None, local: Path | None = None, transport=None, run=run_command,
                     code: str | None = None, device_data: Path | None = None, mode: str | None = None,
                     versions: Path | None = None, finish=None) -> FastAPI:
    """mode "icerik": kurulu cihazda panelden açılır (acil/icerik.py). Yalnız içerik değişir: cihaz, araçlar ve
    sistem aynı kalır, seçilmeyen içerik silinir. İçerik bölümü iş süresince yazmaya açılır."""
    code = code if code is not None else os.environ.get("KURULUM_KODU") or None  # uzaktan kurulum (SSH ile başlatılan Pi)
    remote = bool(code)
    content_only = (mode if mode is not None else os.environ.get("KURULUM_KIP", "")) == "icerik"
    if content_only and not remote:
        raise RuntimeError("İçerik kipi kod ister")
    versions = versions or (Path(os.environ["KURULUM_SURUMLER"]) if os.environ.get("KURULUM_SURUMLER") else None)
    tries = {"yanlis": 0}
    target = target or Path(os.environ.get("KURULUM_HEDEF", ROOT / "var/kurulum"))
    # Panelin veri klasörü: yönetici parolasının özeti ve telefon ağı (sistem/wifi-kur) burada durur, içerikte değil.
    device_data = device_data or Path(os.environ.get("KURULUM_VERI", "/var/lib/acil"))
    local = local or (Path(os.environ["KURULUM_YEREL"]) if os.environ.get("KURULUM_YEREL") else ROOT / "icerik")
    catalog = Catalog(versions=read_versions(versions))
    installer = Installer(target, local, transport)

    def unreachable(item: dict) -> bool:
        """Yayın adresi olmayan, bizim ürettiğimiz dosya (Kumru gibi) ne kurulu ne de proje klasöründe ya da USB'de."""
        return (item.get("kaynak") or {}).get("tur") == "kendi" and not item.get("url") and not installer.installed(item) \
            and installer._local_copy(item) is None

    def reachable(items: list[dict]) -> list[dict]:
        if missing := [i["ad"] for i in items if unreachable(i)]:
            raise ValueError(f"{', '.join(missing)} yalnız USB bellekten kurulur; bu cihazda kopyası yok")
        return items
    cities = provinces(local / "harita/yerler.db") or provinces(target / "harita/yerler.db")
    app = FastAPI(title="A.C.İ.L. kurulumu", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.installer = installer

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Kaynak reddedildi"}, status_code=403)
        if remote and request.url.path.startswith("/api/"):
            # Ekran ağdan açılır: SSH'de yazan kod olmadan hiçbir bilgi verilmez, hiçbir şey kurulmaz.
            if tries["yanlis"] >= CODE_TRIES:
                return JSONResponse({"detail": "Çok fazla yanlış kod. Kurulumu SSH'den yeniden başlat."}, status_code=429)
            if not hmac.compare_digest(request.headers.get("x-kurulum-kodu", "").encode(), code.encode()):
                tries["yanlis"] += bool(request.headers.get("x-kurulum-kodu"))
                return JSONResponse({"detail": "Kurulum kodu gerekli"}, status_code=401)
        return await call_next(request)

    # Uzaktan kurulumda cihaz IP adresiyle ya da adıyla açılır; erişimi kod denetler.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"] if remote else ["127.0.0.1", "localhost"])

    @app.get("/api/katalog")
    def show():
        try:
            saved = json.loads((target / "kurulum.json").read_text("utf-8"))
        except (OSError, ValueError):
            saved = None
        hidden = ("kaynak", "sha256", "url", "alan", "sinir", "yer")
        stick = content_only and local.resolve() != target.resolve()  # USB bellekten eklerken bellekteki dosyalar kopyalanır
        public = [{"adim": "harita"} | {k: v for k, v in i.items() if k not in hidden} | {"kurulu": "dosya" in i and installer.installed(i)}
                  | ({"elde_yok": True} if unreachable(i) else {})
                  | ({"bellekte": "dosya" in i and installer._local_copy(i) is not None} if stick else {})
                  for i in catalog.items.values()]
        free = content_room(set()) if content_only else installer.free_bytes()
        return {**catalog.data, "icerik": public, "iller": cities, "bulunan": detect(), "destek": catalog.support, "secim": saved,
                "bos": max(0, free - RESERVE), "uzak": remote, "disk_toplam": own_disk(), "kip": "icerik" if content_only else "kurulum",
                "usb": stick}

    # --- İçerik kipi ---
    image = target.parent / "icerik.img"

    def content_files(keep: set[str]) -> list[Path]:
        """Seçilmeyen içeriğin dosyaları: yalnız katalogdaki yollar ve aynı Kiwix arşivinin başka tarihli sürümleri."""
        found = []
        for item in catalog.items.values():
            if "dosya" not in item or item["dosya"] in keep:
                continue
            path = target / item["dosya"]
            if path.is_file():
                found.append(path)
            source = item.get("kaynak") or {}
            if source.get("tur") == "kiwix":
                old = re.compile(re.escape(source["on"]) + r"_\d{4}-\d\d[a-z]?\.zim")
                found += [p for p in target.glob(source["on"] + "_*.zim") if old.fullmatch(p.name) and p.name not in keep]
        return sorted(set(found))

    def content_room(keep: set[str]) -> int:
        """İçeriğe yazılabilecek yer: boş yer, silinecek içerik ve (içerik dosyadaysa) sistem bölümünden büyütme payı."""
        room = installer.free_bytes() + sum(p.stat().st_size for p in content_files(keep))
        if image.is_file():
            room += max(0, shutil.disk_usage(image.parent).free - SYSTEM_SPARE)
        return room

    opened = {"yazilir": False}

    def open_content(size: int, keep: set[str]) -> None:
        opened["yazilir"] = True  # yarıda kalsa da kapatılsın
        run("systemctl", "stop", *CONTENT_USERS)
        if image.is_file():
            diskler.content_image(target, size, run)  # küçükse büyütür
            run("umount", str(target))  # salt okunur bağlı dosya yazmaya ancak yeniden bağlanınca açılır
            run("mount", "-o", "loop,noatime", str(image), str(target))
        elif os.path.ismount(target):
            run("mount", "-o", "remount,rw", str(target))
        for path in content_files(keep):
            path.unlink()  # yer açılsın: önce silinir, sonra iner

    def close_content() -> None:
        if not opened["yazilir"]:
            return
        opened["yazilir"] = False
        os.sync()
        if os.path.ismount(target):
            run("mount", "-o", "remount,ro", str(target))
        run("systemctl", "restart", *CONTENT_USERS)

    def own_disk() -> int:
        """Uzaktan kurulumda içerik ve araçlar cihazın kendi diskine yazılır."""
        folder = target
        while not folder.exists():
            folder = folder.parent
        return shutil.disk_usage(folder).total

    @app.post("/api/kur", status_code=202)
    def begin(choice: Choice):
        if content_only:
            return begin_content(choice)
        try:
            items = reachable(catalog.check(choice))
            if choice.il and choice.il not in cities:
                raise ValueError(f"Bilinmeyen il: {choice.il}")
            kind, system_name = catalog.machine(choice, detect())
            if not choice.ekran and not choice.yonetici:
                raise ValueError("Ekransız cihaz için yönetici parolası gerekir")
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        model = next((i["dosya"].removeprefix("modeller/") for i in items if i["grup"] == "model"), None)
        system = {s["id"]: choice.sistem.get(s["id"], s["acik"]) for s in catalog.data["sistem"]}
        # dagitim: uzman onayı olmayan ilk yardım rehberi gösterilmez.
        settings = {"dil": choice.dil, "il": choice.il, "dagitim": True, "model": model,
                    "icerik": [i["id"] for i in items if not i.get("gizli")], "moduller": choice.moduller,
                    "cihaz": kind, "model_cihaz": choice.model, "donanim": choice.donanim, "ram": choice.ram, "isletim": system_name, "sistem": system,
                    "ekran": choice.ekran}
        system = None
        if remote:
            # İçerik indikten sonra sistem bu cihaza kurulur (paketler, araçlar, ekran). İçerik korunur: ayrı bir dosya
            # sistemine yazılır, kurulumdan sonra salt okunur bağlanır; ani güç kesilmesinde bozulmaz.
            extra = diskler.extra_system(araclar.extra_bytes(catalog.data, settings))
            if image.is_file() and os.path.ismount(target):
                # Yarıda kalmış kurulum yeniden deneniyor: içerik dosyası açık; büyütülürse sistem bölümünden yer alır.
                room = shutil.disk_usage(image.parent).free + image.stat().st_size - extra
            else:
                room = installer.free_bytes() - extra
            size = installer.missing_bytes(items) + sum(i["boyut"] for i in items if installer.installed(i)) + 2 * RESERVE + 2_000_000_000
            if size + RESERVE > room:
                raise HTTPException(507, "Seçilenler için yeterli yer yok")
            system = {"boyut": 1, "yer": room, "once": lambda row, stopped: diskler.content_image(target, size, run),
                      "sonra": lambda row, stopped: apply_here()}
        if remote and choice.yonetici:
            yonetim.write(device_data / "yonetici.json", choice.yonetici)  # kur.sh sahibini panel kullanıcısı yapar
        try:
            installer.start(items, settings, system)
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        except OSError as error:
            raise HTTPException(507, str(error)) from error
        return installer.status()

    def begin_content(choice: Choice):
        try:
            saved = json.loads((target / "kurulum.json").read_text("utf-8"))
        except (OSError, ValueError):
            saved = {}
        # Araçlar, cihaz, ekran ve sistem özellikleri burada değişmez.
        choice = choice.model_copy(update={"moduller": saved.get("moduller", []), "sistem": {}, "model": None, "cihaz": None, "yonetici": None})
        try:
            items = reachable(catalog.check(choice))
            if choice.il and choice.il not in cities:
                raise ValueError(f"Bilinmeyen il: {choice.il}")
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        model = next((i["dosya"].removeprefix("modeller/") for i in items if i["grup"] == "model"), None)
        settings = {**saved, "dil": choice.dil, "il": choice.il, "model": model, "icerik": [i["id"] for i in items if not i.get("gizli")]}
        keep = {i["dosya"] for i in items}
        size = sum(i["boyut"] for i in items) + 2 * RESERVE + 1_000_000_000
        room = content_room(keep)
        if installer.missing_bytes(items) + RESERVE > room:
            raise HTTPException(507, "Seçilenler için yeterli yer yok")
        system = {"boyut": 1, "yer": room, "once": lambda row, stopped: open_content(size, keep), "sonra": lambda row, stopped: close_content(),
                  "her_durumda": close_content}
        try:
            installer.start(items, settings, system)
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        except OSError as error:
            raise HTTPException(507, str(error)) from error
        return installer.status()

    if content_only:
        @app.post("/api/bitir", status_code=202)
        def leave():
            """Panele dönülür: servis kapanır, sistem bölümü salt okunur bağlanır ve panel yeniden açılır."""
            if installer.state in ("suruyor", "duruyor"):
                raise HTTPException(409, "İçerik değişirken çıkılamaz. Önce durdur.")
            close_content()  # iş başlamadıysa bir şey yapmaz
            threading.Timer(0.5, finish or (lambda: os.kill(os.getpid(), signal.SIGTERM))).start()
            return {"ok": True}

    @app.get("/api/durum")
    def status():
        done = installer.status()
        if remote and installer.state == "bitti":
            # Kurulum sonunda telefon ağı gösterilir (etiket olarak yazdırılabilir). Yalnız kodu bilen görür.
            try:
                name, password = (lambda w: (w["ad"], w["parola"]))(json.loads((device_data / "wifi.json").read_text("utf-8")))
                done["wifi"] = {"ad": name, "parola": password}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return done

    @app.post("/api/durdur", status_code=202)
    def halt():
        installer.stop()
        return installer.status()

    def apply_here() -> None:
        """sistem/kur.sh kurulum.json'daki seçimleri bu cihaza uygular. Paketler indiği için uzun sürer."""
        try:
            diskler.patient("sh", str(ROOT / "sistem/kur.sh"))
        except OSError as error:
            log.error("kur.sh: %s", error)
            raise OSError(KNOWN[0]) from error

    if remote and not content_only:
        @app.post("/api/yeniden-baslat", status_code=202)
        def restart_here():
            if installer.state != "bitti":
                raise HTTPException(409, "Kurulum bitmeden yeniden başlatılamaz.")
            try:
                run("systemctl", "reboot")
            except OSError as error:
                raise HTTPException(502, "İşlem yapılamadı.") from error
            return {"ok": True}

    app.mount("/", StaticFiles(directory=ROOT / "kurulum/web", html=True))
    return app
