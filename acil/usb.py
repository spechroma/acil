"""Takılı USB belleği bulur, iş süresince bağlar, sonra ayırır."""

import json
import logging
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("acil")

FORMATS = ("vfat", "exfat", "ntfs")  # ext4 bellekte panelin yazma izni olmaz


class UsbError(Exception):
    """İletisi kullanıcıya gösterilir."""


class FolderDisk:
    """Masaüstü geliştirme: bir klasör USB bellek yerine geçer."""

    def __init__(self, folder: Path):
        self._folder = folder

    @contextmanager
    def open(self, write: bool):
        self._folder.mkdir(parents=True, exist_ok=True)
        yield self._folder


class UsbDisk:
    """Bağlamayı udisks2 yapar; yetki sistem/50-acil.rules içindedir."""

    def __init__(self, run):
        self._run = run

    def _devices(self) -> list[dict]:
        out = self._run("lsblk", "-J", "-b", "-o", "PATH,TRAN,FSTYPE,SIZE,MOUNTPOINTS")
        return json.loads(out)["blockdevices"]

    def find(self) -> str:
        sticks = []
        for disk in self._devices():
            if disk["tran"] != "usb" or not int(disk["size"] or 0):  # boş kart okuyucu 0 bayttır
                continue
            parts = disk.get("children") or [disk]
            mounted = [m for p in [disk, *parts, *(c for p in parts for c in p.get("children") or [])] for m in p["mountpoints"] or [] if m]
            if any(not m.startswith(("/media/", "/run/media/")) for m in mounted):
                continue  # sistem ya da içerik bu diskte
            sticks.append(parts)
        if not sticks:
            raise UsbError("USB bellek bulunamadı. Takıp birkaç saniye bekle")
        if len(sticks) > 1:
            raise UsbError("Birden çok USB bellek takılı. Yalnız birini bırak")
        usable = [p for p in sticks[0] if p["fstype"] in FORMATS]
        if not usable:
            raise UsbError("USB belleğin biçimi desteklenmiyor. Bilgisayarda FAT32 ya da exFAT olarak biçimlendir")
        return max(usable, key=lambda p: int(p["size"]))["path"]

    def _mountpoint(self, path: str) -> str | None:
        out = self._run("lsblk", "-J", "-o", "PATH,MOUNTPOINTS", path)
        return next((m for m in json.loads(out)["blockdevices"][0]["mountpoints"] or [] if m), None)

    @contextmanager
    def open(self, write: bool):
        path = self.find()
        if self._mountpoint(path):  # önceki iş yarıda kalmış
            self._run("udisksctl", "unmount", "--no-user-interaction", "-b", path)
        # Geri yüklemede bellek salt okunur bağlanır, üzerine hiçbir şey yazılmaz.
        self._run("udisksctl", "mount", "--no-user-interaction", "-o", "rw" if write else "ro", "-b", path)
        try:
            folder = self._mountpoint(path)
            if not folder:
                raise OSError(f"{path} bağlandı ama klasörü bulunamadı")
            yield Path(folder)
        except BaseException:
            try:
                self._run("udisksctl", "unmount", "--no-user-interaction", "-b", path)
            except OSError as error:
                log.error("USB bellek ayrılamadı: %s", error)
            raise
        try:
            self._run("udisksctl", "unmount", "--no-user-interaction", "-b", path)
        except OSError as error:
            log.error("USB bellek ayrılamadı: %s", error)
            if write:  # veri belleğe tam geçmemiş olabilir
                raise UsbError("Yedek yazıldı ama bellek ayrılamadı. Cihazı kapatıp belleği öyle çıkar") from error
