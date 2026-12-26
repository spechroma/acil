"""Pi ve benzeri kartlarda içerik için ayrı, salt okunur bağlanan dosya sistemi (uzaktan kurulum)."""

from __future__ import annotations

import os
from functools import partial
from pathlib import Path

from .system import run_command

# Yavaş kartta biçimlendirme ve paket kurulumu dakikalar sürebilir.
patient = partial(run_command, timeout=3600)


def extra_system(tools: int) -> int:
    """Araçlar için gereken yer: kurulum payıyla, tam MiB."""
    return -(-int(tools * 1.25) // 1024**2) * 1024**2


def content_image(target: Path, size: int, run=run_command) -> None:
    """Kart Pi'de açıldıktan sonra kurulan cihazda içerik bölümü yoktur (sistem bölümü bütün kartı kaplar).
    İçerik, sistem bölümündeki bir dosyanın içinde ayrı bir dosya sistemine yazılır; kurulumdan sonra salt okunur bağlanır
    (sistem/kur.sh). Zaten ayrı bir bölüm ya da dosya bağlıysa dokunulmaz; dosya küçük kalırsa büyütülür."""
    image = target.parent / "icerik.img"
    target.mkdir(parents=True, exist_ok=True)
    size = -(-size // 1024**2) * 1024**2
    if os.path.ismount(target):
        if not image.is_file() or image.stat().st_size >= size:
            return
        run("umount", str(target))
        run("truncate", "-s", str(size), str(image))
        run("e2fsck", "-fp", str(image))
        run("resize2fs", str(image))
    elif not image.is_file():
        run("fallocate", "-l", str(size), str(image))
        run("mkfs.ext4", "-q", "-F", "-m", "0", "-T", "largefile", str(image))
    run("mount", "-o", "loop,noatime", str(image), str(target))
