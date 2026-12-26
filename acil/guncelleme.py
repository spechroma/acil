"""A.C.İ.L.'in kendi güncellemesi: imzalı paket, internetten ya da USB bellekten; önceki sürüme dönüş.

Paket (acil-TÜR-SÜRÜM.guncelleme) sıkıştırılmamış bir tar dosyasıdır:
  bilgi.json   sürüm, notlar, gereken Debian paketleri, yükün SHA-256 özeti
  bilgi.imza   bilgi.json'un Ed25519 imzası
  yuk.tar.xz   kurulacak dosyalar, kök klasöre göre (opt/acil/..., etc/...)
İmzayı openssl doğrular (her cihazda kurulu). Paket nereden gelirse gelsin, yalnız bizim anahtarımızla
imzalıysa kabul edilir. Açık anahtar sistem/guncelleme-anahtari.pem; özel anahtar projenin dışında durur.

Panel paketi bulur, notlarını gösterir ve bekleme klasörüne koyar. Kurmayı root olarak çalışan ayrı servis
yapar (sistem/servis/acil-guncelle@.service) ve paketi kendi kopyasında yeniden doğrular.
Kurmadan önce değişecek dosyalar ayrı klasöre kopyalanır: "önceki sürüme dön" bunlardan geri yükler.
Kurulum yarıda kesilirse (güç gitti) açılışta önceki sürüm kendiliğinden geri gelir.
Dosyalar yerleşince pip ve konteyner araçları yeni katalogdaki sürümlerine geçer (acil/araclar.py, Setup.refresh).
Paketin opt/acil/tekerlek/ARAÇ klasörlerindeki pip dosyaları bunun için kullanılır, cihaza kopyalanmaz.
Kurulamayan araç eskisiyle çalışır; panel "Araçları güncelle" ile yeniden denetir (iş: araclar).
"""

import base64
import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT

log = logging.getLogger("acil")

KEY = ROOT / "sistem/guncelleme-anahtari.pem"
VERSION_FILE = "opt/acil/SURUM"
SUFFIX = ".guncelleme"
MEMBERS = ("bilgi.json", "bilgi.imza", "yuk.tar.xz")
MAX_INFO = 64_000
MAX_SIGNATURE = 1_000
MAX_PACKAGE = 1_000_000_000
VERSION = re.compile(r"\d{1,4}(\.\d{1,4}){0,3}")
OWNED_ROOT = "opt/acil/"
# Bu klasörler bütün olarak değiştirilir: yeni sürümde kalkan dosya cihazda da kalkar.
OWNED = ("opt/acil/acil", "opt/acil/web", "opt/acil/rehber",
         "opt/acil/sistem/araclar", "opt/acil/kiosk", "opt/acil/bin", "opt/acil/kurulum")
WHEELS = "opt/acil/tekerlek"  # pip araçlarının dosyaları: yalnız paketin içinde, cihaza yerleştirilmez
CHOICE = "srv/acil/icerik/kurulum.json"
ALWAYS_ENABLED = ("acil-guncelle@kurtar.service",)
RESTART = ("acil-panel.service", "acil-misafir.service")
AUTO_UPGRADES = "etc/apt/apt.conf.d/20auto-upgrades"


class UpdateError(Exception):
    """İletisi kullanıcıya gösterilir."""


def version_key(text: str) -> tuple[int, ...]:
    if not VERSION.fullmatch(text or ""):
        raise UpdateError("Paketin sürümü geçersiz")
    parts = [int(p) for p in text.split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def device_kind() -> str:
    """Güncelleme paketinin türü. Şimdilik tek tür: Raspberry Pi ve benzeri 64 bit ARM kartlar."""
    return "pi"


def installed_version(root: Path = Path("/")) -> str:
    for path in (root / VERSION_FILE, ROOT / "SURUM"):
        try:
            return path.read_text("utf-8").strip()
        except OSError:
            continue
    return "0"


def _openssl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["openssl", *args], capture_output=True, timeout=30)


def sign(data: bytes, private_key: Path) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        source, out = Path(folder, "veri"), Path(folder, "imza")
        source.write_bytes(data)
        done = _openssl("pkeyutl", "-sign", "-rawin", "-inkey", str(private_key), "-in", str(source), "-out", str(out))
        if done.returncode:
            raise RuntimeError("İmzalanamadı: " + done.stderr.decode(errors="replace"))
        return out.read_bytes()


def verify(data: bytes, signature: bytes, key: Path) -> dict:
    """İmza doğruysa bilgi.json'u döndürür."""
    with tempfile.TemporaryDirectory() as folder:
        source, sig = Path(folder, "veri"), Path(folder, "imza")
        source.write_bytes(data)
        sig.write_bytes(signature)
        try:
            done = _openssl("pkeyutl", "-verify", "-pubin", "-inkey", str(key), "-rawin", "-in", str(source), "-sigfile", str(sig))
        except (OSError, subprocess.TimeoutExpired) as error:
            raise UpdateError("İmza denetlenemedi") from error
    if done.returncode:
        raise UpdateError("Paketin imzası geçersiz. Bu paket A.C.İ.L.'den gelmiyor ya da bozulmuş")
    try:
        info = json.loads(data)
    except ValueError as error:
        raise UpdateError("Paketin imzası geçersiz. Bu paket A.C.İ.L.'den gelmiyor ya da bozulmuş") from error
    check_info(info)
    return info


def check_info(info: dict) -> None:
    try:
        version_key(info["surum"])
        assert info["bicim"] == 1 and re.fullmatch(r"[a-z0-9]{1,10}", info["tur"])
        assert re.fullmatch(r"[0-9a-f]{64}", info["yuk"]["sha256"]) and 0 < int(info["yuk"]["boyut"]) <= MAX_PACKAGE
        assert all(isinstance(info["notlar"].get(lang, ""), str) for lang in ("tr", "en"))
        assert all(re.fullmatch(r"[a-z0-9][a-z0-9+.:-]{0,80}", p) for p in info["paketler"])
        assert all(re.fullmatch(r"[a-z0-9@.-]{1,80}\.service", u) for u in info["etkin"])
        assert all(d.startswith(OWNED_ROOT) and ".." not in d.split("/") for d in info["sahip"])
    except (KeyError, TypeError, AssertionError, ValueError, AttributeError) as error:
        raise UpdateError("Paketin bilgisi eksik ya da bozuk") from error


def package_name(info: dict) -> str:
    return f"acil-{info['tur']}-{info['surum']}{SUFFIX}"


@dataclass
class Package:
    path: Path
    info: dict
    raw: bytes
    signature: bytes


def read(path: Path, key: Path | None = None, kind: str | None = None) -> Package:
    """Paketin bilgisini okur ve imzasını doğrular. Yükü açmaz (bkz. check_payload)."""
    try:
        if path.stat().st_size > MAX_PACKAGE + MAX_INFO:
            raise UpdateError("Paket çok büyük")
        with tarfile.open(path, "r:") as tar:
            members = tar.getmembers()
            if [m.name for m in members] != list(MEMBERS) or not all(m.isfile() for m in members):
                raise UpdateError("Bu dosya bir A.C.İ.L. güncellemesi değil")
            if members[0].size > MAX_INFO or members[1].size > MAX_SIGNATURE:
                raise UpdateError("Bu dosya bir A.C.İ.L. güncellemesi değil")
            raw, signature = (tar.extractfile(m).read() for m in members[:2])
    except (OSError, tarfile.TarError) as error:
        raise UpdateError("Bu dosya bir A.C.İ.L. güncellemesi değil") from error
    info = verify(raw, signature, key or KEY)
    if kind and info["tur"] != kind:
        raise UpdateError("Bu güncelleme başka tür bir cihaz için")
    return Package(path, info, raw, signature)


def check_payload(package: Package) -> None:
    digest, size = hashlib.sha256(), 0
    try:
        with tarfile.open(package.path, "r:") as tar:
            payload = tar.extractfile(MEMBERS[2])
            while chunk := payload.read(1 << 20):
                digest.update(chunk)
                size += len(chunk)
    except (OSError, tarfile.TarError) as error:
        raise UpdateError("Paket okunamadı") from error
    if digest.hexdigest() != package.info["yuk"]["sha256"] or size != package.info["yuk"]["boyut"]:
        raise UpdateError("Paket eksik ya da bozuk. Yeniden indir ya da kopyala")


def build(tree: Path, out_dir: Path, kind: str, version: str, notes: dict, private_key: Path,
          packages: list[str] = (), enabled: list[str] = ()) -> Path:
    """kur.sh --kok ile hazırlanan klasörden imzalı paket üretir (yayin/guncelleme-yap)."""
    version_key(version)
    payload = io.BytesIO()

    def owned_by_root(item: tarfile.TarInfo) -> tarfile.TarInfo:
        item.uid = item.gid = 0
        item.uname = item.gname = "root"
        item.mtime = int(time.time()) if item.mtime < 1 else item.mtime
        if item.isdir() or item.isfile():  # yapan makinenin umask'ı cihaza taşınmasın
            item.mode = 0o755 if item.isdir() or item.mode & 0o111 else 0o644
        return item

    with tarfile.open(fileobj=payload, mode="w:xz") as tar:
        for path in sorted(tree.rglob("*")):
            if "__pycache__" in path.parts:
                continue
            tar.add(path, arcname=str(path.relative_to(tree)), recursive=False, filter=owned_by_root)
    data = payload.getvalue()
    info = {"bicim": 1, "tur": kind, "surum": version, "tarih": time.strftime("%Y-%m-%d"),
            "notlar": {"tr": notes.get("tr", ""), "en": notes.get("en", "")},
            "paketler": list(packages), "etkin": sorted({*ALWAYS_ENABLED, *enabled}),
            "sahip": [d for d in OWNED if (tree / d).is_dir()],
            "yuk": {"sha256": hashlib.sha256(data).hexdigest(), "boyut": len(data)}}
    check_info(info)
    raw = json.dumps(info, ensure_ascii=False, indent=1).encode()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / package_name(info)
    with tarfile.open(out.with_suffix(".yarim"), "w:", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in zip(MEMBERS, (raw, sign(raw, private_key), data)):
            item = owned_by_root(tarfile.TarInfo(name))
            item.size, item.mode = len(content), 0o644
            tar.addfile(item, io.BytesIO(content))
    os.replace(out.with_suffix(".yarim"), out)
    return out


def index(package: Package) -> dict:
    """İnternetten güncellemede sunucudaki acil-TÜR.json: paket indirilmeden notlar doğrulanıp gösterilir."""
    return {"bilgi": package.raw.decode(), "imza": base64.b64encode(package.signature).decode(), "dosya": package.path.name}


def read_index(data: dict, key: Path | None = None, kind: str | None = None) -> tuple[dict, bytes, str]:
    try:
        raw, signature, name = data["bilgi"].encode(), base64.b64decode(data["imza"], validate=True), data["dosya"]
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise UpdateError("Güncelleme sunucusunun yanıtı anlaşılamadı") from error
    info = verify(raw, signature, key or KEY)
    if kind and info["tur"] != kind:
        raise UpdateError("Bu güncelleme başka tür bir cihaz için")
    if name != package_name(info):
        raise UpdateError("Güncelleme sunucusunun yanıtı anlaşılamadı")
    return info, raw, name


# --- Root tarafı: kurma, geri dönme, yarıda kalanı kurtarma ---

def write_json(path: Path, data: dict, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".yeni")
    temporary.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    temporary.chmod(mode)
    os.replace(temporary, path)


def run_command(*command: str) -> None:
    subprocess.run(command, check=True, capture_output=True, timeout=1800)


def run_tool(*command: str) -> None:
    """Araç güncellemesi: konteyner imajı birkaç GB olabilir, yavaş bağlantıda saatler sürer."""
    subprocess.run(command, check=True, capture_output=True, timeout=4 * 3600)


class Installer:
    """Root olarak çalışır. Panelin koyduğu paketi kendi klasörüne kopyalayıp yeniden doğrular."""

    def __init__(self, root: Path = Path("/"), place: Path = Path("/var/lib/acil-guncelleme"),
                 incoming: Path = Path("/var/lib/acil/guncelleme/bekleyen.guncelleme"),
                 status: Path = Path("/run/acil-guncelleme/durum.json"), key: Path | None = None,
                 kind: str | None = None, run=run_command, installed=None, tool_run=None):
        self.root, self.place, self.incoming, self.status_file, self.key = root, place, incoming, status, key
        self.kind = kind or device_kind()
        self._run = run
        self._tool_run = tool_run or (run_tool if run is run_command else run)
        # Gereken Debian paketi kurulu mu: dpkg-query (denemede sahte).
        self._installed = installed or (lambda name: subprocess.run(
            ["dpkg-query", "-W", "-f", "${Status}", name], capture_output=True, text=True).stdout.endswith(" installed"))
        self.marker = place / "yarim"
        self.previous = place / "onceki"

    def status(self, job: str, state: str, text: str, **extra) -> None:
        write_json(self.status_file, {"is": job, "durum": state, "ileti": text, "zaman": time.time(), **extra})

    def _copy_in(self) -> Path:
        """Paneli izleyen biri dosyayı başka bir yere bağlayamasın: bağlantı izlenmez, kopya root'un klasöründedir."""
        own = self.place / "gelen" / "paket.guncelleme"
        own.parent.mkdir(parents=True, exist_ok=True)
        try:
            source = os.open(self.incoming, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as error:
            raise UpdateError("Kurulacak güncelleme bulunamadı") from error
        with os.fdopen(source, "rb") as reader, open(own, "wb") as writer:
            copied = 0
            while chunk := reader.read(1 << 20):
                copied += len(chunk)
                if copied > MAX_PACKAGE + MAX_INFO:
                    raise UpdateError("Paket çok büyük")
                writer.write(chunk)
            writer.flush()
            os.fsync(writer.fileno())
        return own

    def install(self) -> str:
        job = "uygula"
        self.status(job, "suruyor", "Paket denetleniyor")
        package = read(self._copy_in(), self.key, self.kind)
        check_payload(package)
        info, current = package.info, installed_version(self.root)
        if version_key(info["surum"]) <= version_key(current):
            raise UpdateError("Bu sürüm kurulu sürümden yeni değil")
        missing = [p for p in info["paketler"] if not self._installed(p)]
        if missing:
            self.status(job, "suruyor", "Gereken paketler kuruluyor")
            try:
                self._run("apt-get", "update")
                self._run("apt-get", "install", "-y", "--no-install-recommends", *missing)
            except (OSError, subprocess.SubprocessError) as error:
                raise UpdateError("Bu güncelleme için internet gerekiyor (yeni sistem paketleri). Cihazı internete bağlayıp yeniden dene") from error
        self.status(job, "suruyor", "Dosyalar açılıyor")
        new = self.place / "yeni"
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True)
        try:
            with tarfile.open(package.path, "r:") as outer, tarfile.open(fileobj=outer.extractfile(MEMBERS[2]), mode="r:xz") as tar:
                tar.extractall(new, filter="data")  # mutlak yol, "..", aygıt dosyası ve dışarı gösteren bağlantı reddedilir
        except (OSError, tarfile.TarError) as error:
            raise UpdateError("Paket açılamadı") from error
        owned = info["sahip"]
        files = sorted(str(p.relative_to(new)) for p in new.rglob("*")
                       if not p.is_dir() or p.is_symlink()
                       if not any(str(p.relative_to(new)).startswith(d + "/") for d in (*owned, WHEELS)))
        self.status(job, "suruyor", "Önceki sürüm saklanıyor")
        self._save_previous(current, owned, files)
        self.marker.write_text(job)
        os.sync()
        try:
            self.status(job, "suruyor", "Yeni sürüm yerleştiriliyor")
            self._place(new, owned, files)
            kept = self.place / "paket"
            shutil.rmtree(kept, ignore_errors=True)
            kept.mkdir()
            os.replace(package.path, kept / package_name(info))
            (kept / package_name(info)).chmod(0o644)
            os.sync()
            self.marker.unlink()
        except Exception:
            log.exception("Güncelleme yerleştirilemedi, önceki sürüme dönülüyor")
            self._restore()
            self._after(info["etkin"])
            raise UpdateError("Güncelleme kurulamadı. Önceki sürüm geri yüklendi")
        self._after(info["etkin"])
        problems = self._tools(job, new / WHEELS)
        shutil.rmtree(new, ignore_errors=True)
        self._finished(job, "Güncellendi", problems, surum=info["surum"])
        return info["surum"]

    def _tools(self, job: str, wheels: Path | None) -> list[str]:
        """Araçları yeni katalogdaki sürümlerine geçirir; kurulamayanların adlarını döndürür."""
        if self.root != Path("/") and self._run is run_command:
            return []
        from . import araclar  # yalnız standart kitaplık: root servisinde de çalışır
        try:
            data = araclar.load(self.root / "opt/acil/kurulum/katalog.json")
            choice = araclar.read_choice(str(self.root / CHOICE))
            if "moduller" not in data:
                return []
        except (OSError, ValueError):
            return []
        setup = araclar.Setup(data, choice, self.root, self.root / "opt/acil/sistem/araclar", run=self._tool_run,
                              wheels=wheels if wheels and wheels.is_dir() else None)
        problems = setup.refresh(lambda _name: self.status(job, "suruyor", "Araçlar güncelleniyor"))
        for problem in setup.problems:
            log.error("Araç güncellenemedi: %s", problem)
        return problems

    def _finished(self, job: str, text: str, problems: list[str], **extra) -> None:
        """Güncellenemeyen araçları panel bekleyenler listesinde gösterir (Updates.state()["araclar"])."""
        self.status(job, "bitti", text, araclar_sorun=problems, **extra)

    def tools(self) -> None:
        """Panelden "Araçları güncelle": araçlar katalogdaki sürümlere geçer. Cihazdaki paket kopyası
        pip dosyalarını içeriyorsa onlar kullanılır, yoksa internetten iner."""
        job = "araclar"
        self.status(job, "suruyor", "Araçlar denetleniyor")
        wheels = self.place / "tekerlek"
        shutil.rmtree(wheels, ignore_errors=True)
        kept = next(iter(sorted((self.place / "paket").glob("*" + SUFFIX))), None)
        try:
            if kept:
                try:
                    with tarfile.open(kept, "r:") as outer, tarfile.open(fileobj=outer.extractfile(MEMBERS[2]), mode="r:xz") as tar:
                        members = [m for m in tar.getmembers() if m.name.startswith(WHEELS + "/")]
                        tar.extractall(wheels, members=members, filter="data")
                except (OSError, tarfile.TarError, KeyError):
                    log.warning("Paket kopyasındaki araç dosyaları okunamadı; internetten inecek")
            problems = self._tools(job, wheels / WHEELS)
        finally:
            shutil.rmtree(wheels, ignore_errors=True)
        if problems:
            raise UpdateError("Bazı araçlar güncellenemedi. İnternet bağlantısını denetleyip yeniden dene")
        self.status(job, "bitti", "Araçlar güncellendi")

    def _save_previous(self, current: str, owned: list[str], files: list[str]) -> None:
        building = self.place / "onceki.yeni"
        shutil.rmtree(building, ignore_errors=True)
        tree = building / "agac"
        tree.mkdir(parents=True)
        listing = {"surum": current, "sahip": [], "sahip_yoktu": [], "dosyalar": [], "yoktu": []}
        for folder in owned:
            if (self.root / folder).is_dir():
                shutil.copytree(self.root / folder, tree / folder, symlinks=True)
                listing["sahip"].append(folder)
            else:
                listing["sahip_yoktu"].append(folder)
        for name in files:
            source = self.root / name
            if source.is_symlink() or source.exists():
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, tree / name, follow_symlinks=False)
                listing["dosyalar"].append(name)
            else:
                listing["yoktu"].append(name)
        write_json(building / "liste.json", listing)
        os.sync()
        shutil.rmtree(self.previous, ignore_errors=True)
        os.replace(building, self.previous)

    def _place(self, source: Path, owned: list[str], files: list[str]) -> None:
        for folder in owned:
            target = self.root / folder
            fresh, stale = target.with_name(target.name + ".yeni"), target.with_name(target.name + ".eski")
            shutil.rmtree(fresh, ignore_errors=True)
            shutil.rmtree(stale, ignore_errors=True)
            if (source / folder).is_dir():
                shutil.copytree(source / folder, fresh, symlinks=True)
            if target.exists():
                os.replace(target, stale)
            if fresh.exists():
                os.replace(fresh, target)
            shutil.rmtree(stale, ignore_errors=True)
        for name in files:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(".yeni-" + target.name)
            if temporary.is_symlink() or temporary.exists():
                temporary.unlink()
            shutil.copy2(source / name, temporary, follow_symlinks=False)
            os.replace(temporary, target)

    def _restore(self) -> str:
        listing = json.loads((self.previous / "liste.json").read_text("utf-8"))
        self.marker.write_text("geri")
        os.sync()
        tree = self.previous / "agac"
        self._place(tree, listing["sahip"], listing["dosyalar"])
        for folder in listing["sahip_yoktu"]:
            shutil.rmtree(self.root / folder, ignore_errors=True)
        for name in listing["yoktu"]:
            with_name = self.root / name
            if with_name.is_symlink() or with_name.exists():
                with_name.unlink()
        os.sync()
        self.marker.unlink(missing_ok=True)
        shutil.rmtree(self.place / "paket", ignore_errors=True)  # dönülen sürüm başka cihaza aktarılmasın
        shutil.rmtree(self.previous, ignore_errors=True)
        return listing["surum"]

    def roll_back(self) -> str:
        job = "geri"
        if not (self.previous / "liste.json").is_file():
            raise UpdateError("Dönülecek önceki sürüm yok")
        self.status(job, "suruyor", "Önceki sürüm geri yükleniyor")
        version = self._restore()
        self._after(ALWAYS_ENABLED)
        self._finished(job, "Önceki sürüme dönüldü", self._tools(job, None), surum=version)
        return version

    def recover(self) -> bool:
        """Açılışta: kurulum ya da geri dönüş yarıda kaldıysa önceki sürüm geri yüklenir."""
        if not self.marker.exists():
            return False
        if not (self.previous / "liste.json").is_file():
            self.marker.unlink()
            return False
        log.warning("Güncelleme yarıda kalmış, önceki sürüm geri yükleniyor")
        version = self._restore()
        self._after(ALWAYS_ENABLED, restart=False)  # açılışta servisler zaten bundan sonra başlar
        self.status("kurtar", "bitti", "Güncelleme yarıda kalmıştı. Önceki sürüm geri yüklendi", surum=version)
        return True

    def security(self, enabled: bool) -> None:
        flag = "1" if enabled else "0"
        target = self.root / AUTO_UPGRADES
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(".yeni-" + target.name)
        temporary.write_text(f'APT::Periodic::Update-Package-Lists "{flag}";\nAPT::Periodic::Unattended-Upgrade "{flag}";\n')
        temporary.chmod(0o644)
        os.replace(temporary, target)
        self.status("guvenlik", "bitti", "Güvenlik güncellemeleri açıldı" if enabled else "Güvenlik güncellemeleri kapatıldı")

    def _after(self, enabled, restart: bool = True) -> None:
        if self.root != Path("/") and self._run is run_command:
            return
        steps = [("systemctl", "daemon-reload"), *(("systemctl", "enable", unit) for unit in enabled),
                 ("glib-compile-schemas", "/usr/share/glib-2.0/schemas"), ("udevadm", "control", "--reload")]
        if restart:
            # --no-block: bu servis bitmeden panel yeniden başlamaz (sıra), beklemek kilitlenme olurdu.
            steps += [("systemctl", "reload-or-restart", "--no-block", "nftables.service"),
                      ("systemctl", "restart", "--no-block", *RESTART)]
        for step in steps:
            try:
                self._run(*step)
            except (OSError, subprocess.SubprocessError) as error:
                log.error("%s: %s", " ".join(step), error)


def security_enabled(root: Path = Path("/")) -> bool:
    try:
        return 'Unattended-Upgrade "1"' in (root / AUTO_UPGRADES).read_text()
    except OSError:
        return False


def missing_packages(info: dict) -> list[str]:
    """Kurulu olmayan gerekli Debian paketleri: varsa güncelleme internet ister."""
    def installed(name: str) -> bool:
        try:
            return subprocess.run(["dpkg-query", "-W", "-f", "${Status}", name], capture_output=True, text=True,
                                  timeout=10).stdout.endswith(" installed")
        except (OSError, subprocess.SubprocessError):
            return True  # dpkg yoksa (geliştirme) sorulmaz
    return [p for p in info["paketler"] if not installed(p)]


def shown(info: dict, source: str) -> dict:
    return {"surum": info["surum"], "tarih": info.get("tarih"), "notlar": info["notlar"], "boyut": info["yuk"]["boyut"],
            "eksik_paket": missing_packages(info), "kaynak": source}


class Updates:
    """Panel tarafı: paketi bulur, doğrular, bekleme klasörüne koyar. Kurmayı root servisine bırakır (start)."""

    def __init__(self, folder: Path, place: Path, status: Path, root: Path, url: str, start,
                 key: Path | None = None, kind: str | None = None, transport=None, tools=lambda: []):
        self.folder, self.place, self.status_file, self.root, self.key = folder, place, status, root, key
        self._tools = tools  # sürümü katalogdakinden farklı araçlar (acil.araclar.pending)
        self.url = url.rstrip("/")
        self.kind = kind or device_kind()
        self._start = start
        self._transport = transport
        self.staged = folder / "bekleyen.guncelleme"
        self._cache: tuple | None = None
        self.remote: tuple[dict, str] | None = None  # internette bulunan, henüz indirilmemiş
        self.progress: dict | None = None
        self.download_error: str | None = None

    @property
    def version(self) -> str:
        return installed_version(self.root)

    def _staged_info(self) -> dict | None:
        try:
            stat = self.staged.stat()
        except OSError:
            return None
        if self._cache and self._cache[0] == (stat.st_mtime_ns, stat.st_size):
            info = self._cache[1]
        else:
            try:
                info = read(self.staged, self.key, self.kind).info
            except UpdateError:
                info = None
            self._cache = ((stat.st_mtime_ns, stat.st_size), info)
        if info is None or version_key(info["surum"]) <= version_key(self.version):
            self.staged.unlink(missing_ok=True)  # kuruldu ya da bozuk
            self._cache = None
            return None
        return info

    def state(self) -> dict:
        try:
            job = json.loads(self.status_file.read_text("utf-8"))
        except (OSError, ValueError):
            job = None
        try:
            previous = json.loads((self.place / "onceki/liste.json").read_text("utf-8"))["surum"]
        except (OSError, ValueError, KeyError):
            previous = None
        kept = next(iter(sorted((self.place / "paket").glob("*" + SUFFIX))), None)
        staged = self._staged_info()
        found = shown(staged, "hazir") if staged else shown(self.remote[0], "internet") if self.remote else None
        if self.remote and staged and staged["surum"] == self.remote[0]["surum"]:
            self.remote = None
        return {"surum": self.version, "tur": self.kind, "bulunan": found, "onceki": previous, "kopya": kept.name if kept else None,
                "is": job, "guvenlik": security_enabled(self.root), "yeniden_baslat": (self.root / "run/reboot-required").exists(),
                "internet": bool(self.url), "indirme": self.progress, "indirme_hatasi": self.download_error,
                "araclar": self._tools()}

    def _stage(self, source: Path) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / "gelen.yarim"
        with open(source, "rb") as reader, open(temporary, "wb") as writer:
            shutil.copyfileobj(reader, writer, 1 << 20)
            writer.flush()
            os.fsync(writer.fileno())
        self._finish(temporary)

    def _finish(self, temporary: Path) -> Package:
        try:
            package = read(temporary, self.key, self.kind)
            check_payload(package)
        except UpdateError:
            temporary.unlink(missing_ok=True)
            raise
        os.replace(temporary, self.staged)
        self._cache = None
        return package

    def from_stick(self, folder: Path) -> dict:
        best = None
        for path in sorted(folder.glob("acil-*" + SUFFIX)):
            if not path.is_file():
                continue
            try:
                package = read(path, self.key, self.kind)
            except UpdateError:
                continue
            if version_key(package.info["surum"]) > version_key(self.version) and (
                    best is None or version_key(package.info["surum"]) > version_key(best.info["surum"])):
                best = package
        if best is None:
            raise UpdateError("Bellekte bu cihaza uygun yeni bir güncelleme yok")
        self._stage(best.path)
        return self.state()

    def to_stick(self, folder: Path) -> str:
        kept = next(iter(sorted((self.place / "paket").glob("*" + SUFFIX))), None)
        if kept is None:
            raise UpdateError("Cihazda aktarılacak güncelleme yok")
        temporary = folder / (kept.name + ".yarim")
        with open(kept, "rb") as reader, open(temporary, "wb") as writer:
            shutil.copyfileobj(reader, writer, 1 << 20)
            writer.flush()
            os.fsync(writer.fileno())
        if temporary.stat().st_size != kept.stat().st_size:
            raise OSError("USB belleğe eksik yazıldı")
        os.replace(temporary, folder / kept.name)
        return kept.name

    def _client(self, timeout: float):
        import httpx  # yalnız panelde gerekir; root servisi httpx olmadan da çalışır
        return httpx.AsyncClient(timeout=timeout, transport=self._transport, follow_redirects=True)

    async def check(self) -> dict:
        import httpx
        if not self.url:
            raise UpdateError("Güncelleme adresi ayarlanmamış")
        try:
            async with self._client(20) as client:
                reply = await client.get(f"{self.url}/acil-{self.kind}.json")
                reply.raise_for_status()
                data = reply.json()
        except (httpx.HTTPError, ValueError) as error:
            raise UpdateError("Güncelleme sunucusuna ulaşılamadı. İnternet bağlantısını denetle") from error
        info, _raw, name = read_index(data, self.key, self.kind)
        newer = version_key(info["surum"]) > version_key(self.version)
        self.remote = (info, name) if newer else None
        return {**self.state(), "guncel": not newer}

    async def download(self) -> None:
        """Arka planda çalışır; ilerleme state()["indirme"] ile izlenir."""
        import httpx
        if not self.remote:
            self.progress = None
            raise UpdateError("Önce güncellemeyi denetle")
        info, name = self.remote
        limit = info["yuk"]["boyut"] + MAX_INFO
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / "indirilen.yarim"
        self.download_error, self.progress = None, {"inen": 0, "boyut": info["yuk"]["boyut"]}
        try:
            async with self._client(60) as client, client.stream("GET", f"{self.url}/{name}") as reply:
                reply.raise_for_status()
                with open(temporary, "wb") as writer:
                    async for chunk in reply.aiter_bytes(1 << 20):
                        self.progress["inen"] += len(chunk)
                        if self.progress["inen"] > limit:
                            raise UpdateError("Paket beklenenden büyük")
                        writer.write(chunk)
                    writer.flush()
                    os.fsync(writer.fileno())
            if self._finish(temporary).info != info:
                self.staged.unlink(missing_ok=True)
                raise UpdateError("İndirilen paket duyurulanla aynı değil")
            self.remote = None
        except httpx.HTTPError:
            self.download_error = "İndirme yarıda kaldı. İnternet bağlantısını denetleyip yeniden dene"
        except UpdateError as error:
            self.download_error = str(error)
        finally:
            temporary.unlink(missing_ok=True)
            self.progress = None

    def install(self) -> None:
        if self._staged_info() is None:
            raise UpdateError("Önce güncellemeyi bul")
        self._start("uygula")

    def roll_back(self) -> None:
        if not (self.place / "onceki/liste.json").is_file():
            raise UpdateError("Dönülecek önceki sürüm yok")
        self._start("geri")

    def security(self, enabled: bool) -> None:
        self._start("guvenlik-ac" if enabled else "guvenlik-kapat")

    def refresh_tools(self) -> None:
        if not self._tools():
            raise UpdateError("Bütün araçlar güncel")
        self._start("araclar")

    def discard(self) -> None:
        self.staged.unlink(missing_ok=True)
        self._cache = self.remote = None


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    action = argv[0] if argv else ""
    if action == "paketle":  # yayin/guncelleme-yap: paketle KÖK ÇIKTI TÜR ÖZEL_ANAHTAR
        tree, out, kind, private_key = Path(argv[1]), Path(argv[2]), argv[3], Path(argv[4])
        version = (ROOT / "SURUM").read_text().strip()
        notes = json.loads((ROOT / "yayin/surum-notlari.json").read_text("utf-8")).get(version)
        if notes is None:
            print(f"yayin/surum-notlari.json içinde {version} için not yok", file=sys.stderr)
            return 1
        path = build(tree, out, kind, version, notes, private_key, notes.get("paketler", []), notes.get("etkin", []))
        package = read(path, KEY, kind)
        check_payload(package)
        write_json(out / f"acil-{kind}.json", index(package))
        print(path)
        return 0
    installer = Installer()
    try:
        if action == "uygula":
            installer.install()
        elif action == "geri":
            installer.roll_back()
        elif action == "kurtar":
            installer.recover()
        elif action == "araclar":
            installer.tools()
        elif action in ("guvenlik-ac", "guvenlik-kapat"):
            installer.security(action == "guvenlik-ac")
        else:
            print("kullanım: guncelleme uygula|geri|kurtar|araclar|guvenlik-ac|guvenlik-kapat", file=sys.stderr)
            return 2
    except UpdateError as error:
        log.error("%s", error)
        installer.status(action, "hata", str(error))
        return 1
    except Exception:  # durum dosyasına yazılmazsa panel sonsuza dek "sürüyor" gösterir
        log.exception("Beklenmeyen hata")
        installer.status(action, "hata", "Güncelleme yapılamadı")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
