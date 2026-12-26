"""Kurulumda seçilen ek araçlar: hangi paketlerin kurulacağı ve kurulan sistemin ayarlanması.

  python3 -m acil.araclar paketler KURULUM.json      Debian paketlerini yazar (apt-get install için)
  python3 -m acil.araclar kur KURULUM.json           paketler kurulduktan sonra, kurulan sistemin içinde çalışır
  python3 -m acil.araclar tekerlek KLASÖR [PYTHON]   pip araçlarının ARM64 dosyalarını indirir (yayin/guncelleme-yap)

KURULUM.json yerine doğrudan JSON metni de verilebilir. Yalnız standart kitaplık kullanılır: kurulan sistemde de çalışır.
Araç türleri (katalogdaki "kur"): paket (Debian), konteyner (Docker; imaj ilk açılışta iner), pip (kendi sanal ortamında).

Pip ve konteyner araçlarının sürümü katalogda sabittir ("pip": "ad==sürüm", "imaj": "ad:etiket@sha256:..."). A.C.İ.L.
güncellemesi yeni katalog getirince Setup.refresh değişen araçları kurar (acil/guncelleme.py çağırır):
- pip: her sürüm kendi klasörüne kurulur (/opt/acil-araclar/AD-SÜRÜM), /opt/acil-araclar/AD yeni klasörü gösterir.
  Önceki sürümün klasörü kalır: önceki A.C.İ.L. sürümüne dönünce araç da internetsiz döner.
- konteyner: yeni imaj indirilir, sonra araç onunla yeniden başlatılır; önceki imaj silinmez.
Kurulamayan araç eski sürümüyle çalışmaya devam eder. Kurulu sürümler /var/lib/acil/araclar-surum.json'dadır.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "kurulum/katalog.json"
TEMPLATES = ROOT / "sistem/araclar"
DOCKER = ["docker.io", "docker-cli", "docker-compose"]  # trixie: docker komutu ayrı pakette
SHARED = Path("srv/acil-paylasim")  # ortak klasör: dosya paylaşımı
VERSIONS = Path("var/lib/acil/araclar-surum.json")
VENVS = Path("opt/acil-araclar")
CONTAINERS = Path("opt/acil/araclar")
# Güncelleme paketindeki pip dosyaları: Debian 13'ün Python'u, 64 bit ARM.
WHEEL_PYTHON = "3.13"
WHEEL_PLATFORMS = ("manylinux_2_28_aarch64", "manylinux_2_17_aarch64", "manylinux2014_aarch64")


def load(catalog: Path = CATALOG) -> dict:
    return json.loads(catalog.read_text("utf-8"))


def read_choice(value: str) -> dict:
    if value.lstrip().startswith("{"):
        return json.loads(value)
    try:
        return json.loads(Path(value).read_text("utf-8"))
    except FileNotFoundError:  # seçim yapılmamış
        return {}


def chosen(data: dict, choice: dict) -> list[dict]:
    """Seçilen ve kurulabilen araçlar; bilinmeyenler yok sayılır."""
    wanted = set(choice.get("moduller") or [])
    return [m for m in data["moduller"] if m["id"] in wanted and not m.get("yakinda")]


def packages(data: dict, choice: dict) -> list[str]:
    tools = chosen(data, choice)
    found = {p for m in tools for p in m.get("paket", [])}
    if any(m["kur"] == "konteyner" for m in tools):
        found.update(DOCKER)
    return sorted(found)


def extra_bytes(data: dict, choice: dict) -> int:
    """Seçilen araçların sistem bölümünde kaplayacağı yer (konteyner imajları dahil)."""
    return sum(m.get("mb", 0) for m in chosen(data, choice)) * 1_000_000


def wanted(tool: dict) -> str | None:
    """Aracın katalogdaki sabit sürümü; Debian paketleri ve kendi araçlarımız için yok."""
    return tool.get("pip") or tool.get("imaj")


def label(spec: str | None) -> str | None:
    """Ekranda gösterilen sürüm: "kolibri==0.19.5" → "0.19.5", "ad:v1.11.0@sha256:..." → "v1.11.0"."""
    if not spec:
        return None
    if "==" in spec:
        return spec.split("==", 1)[1]
    return spec.split("@", 1)[0].rsplit(":", 1)[-1]


def read_versions(root: Path) -> dict:
    try:
        found = json.loads((root / VERSIONS).read_text("utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def pending(data: dict, choice: dict, root: Path) -> list[dict]:
    """Kurulu sürümü katalogdakinden farklı araçlar: panel "Araçları güncelle" düğmesini bunlar için gösterir."""
    have = read_versions(root)
    return [{"id": m["id"], "ad": m["ad"], "ad_en": m["ad_en"], "simdi": label(have.get(m["id"], {}).get("surum")),
             "yeni": label(wanted(m))}
            for m in chosen(data, choice) if wanted(m) and have.get(m["id"], {}).get("surum") != wanted(m)]


def download_wheels(data: dict, out: Path, python: str = sys.executable, run=None) -> list[Path]:
    """Katalogdaki her pip aracının sabit sürümünü ve bağımlılıklarını OUT/ARAÇ altına indirir."""
    run = run or (lambda *c: subprocess.run(c, check=True))
    folders = []
    for tool in data["moduller"]:
        if tool.get("pip") and not tool.get("yakinda"):
            folder = out / tool["id"]
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            run(python, "-m", "pip", "download", "--quiet", "--disable-pip-version-check", "--only-binary=:all:",
                "--implementation", "cp", "--python-version", WHEEL_PYTHON,
                *(arg for platform in WHEEL_PLATFORMS for arg in ("--platform", platform)), "-d", str(folder), tool["pip"])
            folders.append(folder)
    return folders


def links(data: dict, choice: dict) -> list[dict]:
    """Panelden açılan araçlar: ad ve adres."""
    return [{"id": m["id"], "ad": m["ad"], "ad_en": m["ad_en"], **m["adres"]} for m in chosen(data, choice) if m.get("adres")]


# --- Kurulan sistemin ayarlanması ---
def firewall(tools: list[dict]) -> str:
    """Araçların ağa açılan bağlantı noktaları. Ana kural dosyası (sistem/guvenlik-duvari.nft) bunu içeri alır."""
    lines = ["# Kurulumda seçilen araçlar için açılan bağlantı noktaları (acil/araclar.py yazar)."]
    for kind in ("tcp", "udp"):
        ports = sorted({p for m in tools for p in m.get("portlar", {}).get(kind, [])})
        if ports:
            lines.append(f"add element inet acil arac_{kind} {{ {', '.join(map(str, ports))} }}")
    return "\n".join(lines) + "\n"


def kiosk_filter(rules: list[dict], tools: list[dict]) -> list[dict]:
    """Panel penceresinde yalnız panel, kütüphane ve kurulan araçların kendi sayfaları açılır."""
    have = {r["trigger"]["url-filter"] for r in rules}
    for m in tools:
        if m.get("adres"):
            pattern = f"^http://127\\.0\\.0\\.1:{m['adres']['port']}/"
            if pattern not in have:
                rules.append({"trigger": {"url-filter": pattern}, "action": {"type": "ignore-previous-rules"}})
                have.add(pattern)
    return rules


class Setup:
    """Paketler kurulduktan sonra kurulan sistemi ayarlar. root: sistemin kökü (denemede geçici klasör)."""

    def __init__(self, data: dict, choice: dict, root: Path = Path("/"), templates: Path = TEMPLATES, run=None,
                 wheels: Path | None = None):
        self.data, self.choice, self.root, self.templates = data, choice, root, templates
        self.tools = chosen(data, choice)
        self._run = run or (lambda *c: subprocess.run(c, check=True))
        self.wheels = wheels  # güncelleme paketindeki pip dosyaları (TEKERLEK/ARAÇ/*.whl): varsa internet gerekmez
        self.problems: list[str] = []

    def path(self, place: str | Path) -> Path:
        return self.root / str(place).lstrip("/")

    def write(self, place: str, text: str, mode: int = 0o644) -> None:
        target = self.path(place)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, "utf-8")
        target.chmod(mode)

    def apply(self) -> list[str]:
        if self.tools:
            shared = self.path(SHARED)
            for folder in ("", "Belgeler"):
                (shared / folder).mkdir(parents=True, exist_ok=True)
                (shared / folder).chmod(0o2777)  # ağdaki herkes yazabilir; araçların kendi kullanıcıları da
        versions = read_versions(self.root)
        for tool in self.tools:
            try:
                self._tool(tool)
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                self.problems.append(f"{tool['id']}: {error}")  # bir aracın ayarı bozulsa da diğerleri kurulur
                continue
            if wanted(tool):  # konteyner imajı ilk açılışta tam bu sürümle iner
                versions[tool["id"]] = {"surum": wanted(tool)}
        self._save_versions(versions)
        self.write("/etc/acil/araclar.nft", firewall(self.tools))
        rules = self.path("/opt/acil/kiosk/filtre.json")
        if rules.is_file():
            rules.write_text(json.dumps(kiosk_filter(json.loads(rules.read_text("utf-8")), self.tools), indent=2) + "\n", "utf-8")
        if any(m["id"] in ("hava", "sarsinti") for m in self.tools):
            self._systemctl("enable", "acil-sensor.service")  # sensörleri okuyan servis (acil/olcum.py)
        if any(m["kur"] == "konteyner" for m in self.tools):
            # Konteynerler cihazın ağını doğrudan kullanır: Docker güvenlik duvarına kural eklemez, dışarıya yalnız açılan noktalar görünür.
            self.write("/etc/docker/daemon.json", json.dumps({"iptables": False, "ip6tables": False, "log-driver": "journald"}, indent=2) + "\n")
            self._systemctl("enable", "docker.service", "acil-araclar.service")
        return self.problems

    def refresh(self, say=lambda text: None) -> list[str]:
        """Güncellemeden (ya da önceki sürüme dönüşten) sonra: sürümü katalogdakinden farklı araçları kurar.
        Kurulamayanların sorunlarını döndürür; onlar eski sürümleriyle çalışmaya devam eder."""
        versions, problems = read_versions(self.root), []
        for tool in self.tools:
            spec, before = wanted(tool), versions.get(tool["id"], {}).get("surum")
            if not spec or spec == before:
                continue
            say(f"{tool['ad']} güncelleniyor")
            try:
                if tool["kur"] == "konteyner":
                    self._run("docker", "pull", "--quiet", spec)  # önce iner: inmezse araç eskisiyle kalır
                self._tool(tool)
                if tool["kur"] == "konteyner":
                    compose = self.path(CONTAINERS / tool["id"] / "compose.yaml")
                    self._run("docker", "compose", "-p", f"acil-{tool['id']}", "-f", str(compose), "up", "-d", "--remove-orphans")
                for unit in tool.get("servis", []):
                    self._run("systemctl", "try-restart", unit)
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                problems.append(tool["ad"])
                self.problems.append(f"{tool['id']}: {error}")
                continue
            older = versions.get(tool["id"], {}).get("onceki")
            versions[tool["id"]] = {"surum": spec, **({"onceki": before} if before else {})}
            self._save_versions(versions)
            self._prune(tool, keep={spec, before}, drop=older)
        return problems

    def _save_versions(self, versions: dict) -> None:
        if versions or self.path(VERSIONS).exists():
            self.write("/" + str(VERSIONS), json.dumps(versions, ensure_ascii=False, indent=1) + "\n")

    def _tool(self, tool: dict) -> None:
        source = self.templates / tool["id"]
        if tool["kur"] == "pip":
            self._pip(tool)
        if tool["kur"] == "konteyner":
            target = self.path(CONTAINERS / tool["id"])
            fresh = target.with_name(target.name + ".yeni")
            shutil.rmtree(fresh, ignore_errors=True)
            shutil.copytree(source, fresh, ignore=shutil.ignore_patterns("kur.sh"))
            (fresh / ".env").write_text(f"IMAJ={tool['imaj']}\n", "utf-8")  # compose.yaml'daki ${IMAJ}
            if target.exists():
                shutil.rmtree(target)
            os.replace(fresh, target)
        hook = source / "kur.sh"
        if hook.is_file():
            self._run("sh", str(hook), str(self.root))

    def _pip(self, tool: dict) -> None:
        """Sabit sürümü kendi klasörüne kurar, sonra aracın adı o klasörü gösterir. Sanal ortam taşınamaz:
        bu yüzden sürüm klasörü yerinde kurulur ve değişen yalnız kısayoldur."""
        spec, name = tool["pip"], tool["yer"]
        base = self.path(VENVS)
        target, link = base / f"{name}-{label(spec)}", base / name
        if not (target / "bin/python").exists():
            shutil.rmtree(target, ignore_errors=True)
            base.mkdir(parents=True, exist_ok=True)
            pip = [str(target / "bin/pip"), "install", "--quiet", "--disable-pip-version-check", "--no-cache-dir"]
            try:
                self._run("python3", "-m", "venv", str(target))
                wheels = self.wheels / tool["id"] if self.wheels else None
                try:
                    if not (wheels and wheels.is_dir()):
                        raise FileNotFoundError(tool["id"])
                    self._run(*pip, "--no-index", "--find-links", str(wheels), spec)
                except (OSError, subprocess.CalledProcessError):  # paketteki dosyalar bu cihaza uymuyor: internetten
                    self._run(*pip, spec)
            except BaseException:
                shutil.rmtree(target, ignore_errors=True)
                raise
        if link.is_dir() and not link.is_symlink():  # sürümsüz eski kurulum
            shutil.rmtree(link)
        temporary = base / f".{name}.yeni"
        if temporary.is_symlink() or temporary.exists():
            temporary.unlink()
        temporary.symlink_to(target.name)
        os.replace(temporary, link)

    def _prune(self, tool: dict, keep: set, drop: str | None) -> None:
        """Yalnız şimdiki ve önceki sürüm kalır."""
        if tool["kur"] == "pip":
            names = {f"{tool['yer']}-{label(s)}" for s in keep if s}
            for folder in self.path(VENVS).glob(f"{tool['yer']}-*"):
                if folder.is_dir() and not folder.is_symlink() and folder.name not in names and folder.name != f"{tool['yer']}-sesler":
                    shutil.rmtree(folder, ignore_errors=True)
        elif tool["kur"] == "konteyner" and drop and drop not in keep:
            try:
                self._run("docker", "image", "rm", drop)
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                pass  # başka bir şey kullanıyorsa kalır

    def _systemctl(self, *args: str) -> None:
        try:
            self._run("systemctl", *(["--root", str(self.root)] if self.root != Path("/") else []), *args)
        except (OSError, subprocess.CalledProcessError) as error:
            self.problems.append(f"systemctl {' '.join(args)}: {error}")


def main(argv: list[str]) -> int:
    if argv[:1] == ["tekerlek"] and len(argv) in (2, 3):
        for folder in download_wheels(load(), Path(argv[1]), *argv[2:]):
            print(folder)
        return 0
    if len(argv) != 2 or argv[0] not in ("paketler", "kur"):
        print(__doc__, file=sys.stderr)
        return 2
    data, choice = load(), read_choice(argv[1])
    if argv[0] == "paketler":
        print(*packages(data, choice))
        return 0
    problems = Setup(data, choice, Path(os.environ.get("ARACLAR_KOK", "/"))).apply()
    for problem in problems:
        print("UYARI:", problem, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
