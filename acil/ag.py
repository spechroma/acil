"""Kablolu ağdan erişim: cihaz modeme kabloyla bağlıysa o ağdaki telefon ve bilgisayarlar da misafir panelini açar.

Varsayılan açıktır, panelin Sistem sayfasından kapatılır. Güvenlik duvarı kuralı /etc/acil/kablolu.nft dosyasıdır
(sistem/guvenlik-duvari.nft içeri alır); kapatılınca dosya silinir ve /etc/acil/kablolu-kapali yazılır, kurulum ve
güncelleme bu seçimi ezmez. Panel kuralı kendisi yazamaz: root servisini başlatır (acil-ag@kablolu-ac|kapat.service).
"""

from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
import sys
from pathlib import Path

RULES = "etc/acil/kablolu.nft"
OFF = "etc/acil/kablolu-kapali"
WIRED = ("e",)  # eth0, end0, enp3s0, enx…: Linux'ta kablolu arabirimlerin adı "e" ile başlar
PORTS = (8070, 8081, 8090)  # içerik ekranı (açıkken), kütüphane, misafir paneli

FIREWALL = f"""# Kablolu ağdan erişim (acil/ag.py yazar; panelden kapatılınca silinir).
add rule inet acil giris iifname "e*" tcp dport {{ {", ".join(map(str, PORTS))} }} accept
add rule inet acil giris iifname "e*" udp dport 5353 accept comment "acil.local"
add rule inet acil yonlendir iifname "e*" tcp dport 80 redirect to :8090
"""


def enabled(root: Path = Path("/")) -> bool:
    return (root / RULES).is_file()


def write(root: Path, on: bool) -> None:
    rules, off = root / RULES, root / OFF
    rules.parent.mkdir(parents=True, exist_ok=True)
    if on:
        tmp = rules.with_suffix(".tmp")
        tmp.write_text(FIREWALL, "utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, rules)
        off.unlink(missing_ok=True)
    else:
        off.touch()
        rules.unlink(missing_ok=True)


def first_install(root: Path) -> None:
    """Kurulumda: kullanıcı kapatmadıysa açık."""
    if not (root / OFF).exists():
        write(root, True)


def addresses() -> list[str]:
    """Kablolu arabirimlerin IPv4 adresleri: panel "bu adresle açılır" diye gösterir."""
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 3 and parts[1].startswith(WIRED):
            try:
                found.append(str(ipaddress.ip_interface(parts[3]).ip))
            except ValueError:
                continue
    return found


def name() -> str:
    return socket.gethostname() + ".local"


def main(action: str, root: Path = Path("/")) -> None:
    """Root servisi: kuralı yazar ve güvenlik duvarını yeniden yükler."""
    write(root, action == "kablolu-ac")
    subprocess.run(["nft", "-f", "/etc/nftables.conf"], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("kablolu-ac", "kablolu-kapat", "kur"):
        sys.exit("kullanım: python3 -m acil.ag kablolu-ac|kablolu-kapat|kur")
    if sys.argv[1] == "kur":
        first_install(Path(os.environ.get("KOK") or "/"))
    else:
        main(sys.argv[1])
