"""Kurulumun çalıştığı cihazı tanır: model, mimari, bellek. Uygun işletim sistemi buna göre önerilir."""

from __future__ import annotations

import os
import platform
import re
from pathlib import Path

PI = [("pi5", r"Pi (5|500|Compute Module 5)\b"), ("pi4", r"Pi (4|400|Compute Module 4S?)\b"), ("pi3", r"Pi (3|Zero 2|Compute Module 3|2 Model B Rev 1\.2)\b")]
ARM64 = ("aarch64", "arm64")


def classify(model: str, machine: str, flags: str = "") -> str | None:
    """Katalogdaki cihaz türü; desteklenmiyorsa None."""
    machine = machine.lower()
    if "Raspberry Pi" in model:
        return next((id_ for id_, pattern in PI if re.search(pattern, model)), None)
    return "sbc" if machine in ARM64 else None  # A.C.İ.L. yalnız 64 bit ARM kartlara kurulur


def read(path: str) -> str:
    try:
        return Path(path).read_text("utf-8", "replace").rstrip("\0\n")
    except OSError:
        return ""


VENDORS = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD", "0x1022": "AMD", "0x1234": "Sanal", "0x1af4": "Sanal", "0x15ad": "VMware"}
DRIVERS = {"v3d": "VideoCore", "vc4": "VideoCore", "panfrost": "Mali", "panthor": "Mali", "lima": "Mali", "msm": "Adreno"}


def screen(folder: Path = Path("/sys/class/drm")) -> bool:
    """Karta ekran (HDMI, DSI dokunmatik ekran) takılı mı. Takılı değilse kurulum ekransız düzeni önerir."""
    return any(read(str(port / "status")) == "connected" for port in folder.glob("card[0-9]*-*"))


def graphics(folder: Path = Path("/sys/class/drm")) -> str:
    """Grafik birimlerinin üreticisi; aynı üretici bir kez yazılır."""
    found = []
    for card in sorted(folder.glob("card[0-9]*")):
        if card.name[4:].isdigit():
            driver = (card / "device/driver").resolve().name if (card / "device/driver").exists() else ""
            name = VENDORS.get(read(str(card / "device/vendor"))) or DRIVERS.get(driver)
            if name and name not in found:
                found.append(name)
    return ", ".join(found)


def detect() -> dict:
    cpu: dict[str, str] = {}
    for key, value in re.findall(r"^([^\t:]+)\s*: (.*)$", read("/proc/cpuinfo"), re.M):
        cpu.setdefault(key.strip(), value)
    model = read("/proc/device-tree/model") or cpu.get("model name") or platform.processor() or platform.machine()
    memory = re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))
    return {"tur": classify(model, platform.machine(), cpu.get("flags", "")), "ad": re.sub(r"\((R|TM)\)| CPU| @.*", "", model).strip(),
            "mimari": platform.machine(), "cekirdek": os.cpu_count(), "grafik": graphics(), "bellek": int(memory[1]) * 1024 if memory else None,
            "ekran": screen()}
