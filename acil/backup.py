"""Notların ve noktaların USB belleğe yedeklenmesi ve geri yüklenmesi.

Yedek tek bir JSON dosyasıdır. Geri yükleme yalnızca eksikleri ekler; cihazdaki hiçbir kaydı
silmez ya da değiştirmez. Yedekten sonra değiştirilen notun eski hâli ayrı bir not olarak gelir.
"""

import json
import os
import re
import stat
import time
from contextlib import closing, suppress
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from .notes import NoteIn, Notes
from .points import PointIn, Points
from .usb import UsbError

NAME = re.compile(r"acil-yedek-\d{4}-\d\d-\d\d-\d{6}(-\d+)?\.json")
MAX_BYTES = 50_000_000
SHOWN = 20


class SavedNote(NoteIn):
    updated: float = Field(ge=0, le=1e11, allow_inf_nan=False)


class SavedPoint(PointIn):
    updated: float = Field(ge=0, le=1e11, allow_inf_nan=False)


class Backup(BaseModel):
    kind: str = Field(pattern="^acil-yedek$")
    version: int = Field(ge=1, le=1)
    created: float = Field(ge=0, le=1e11, allow_inf_nan=False)
    notes: list[SavedNote]
    points: list[SavedPoint]


def write(folder: Path, notes: Notes, points: Points) -> dict:
    """Yedeği yazar, diskten geri okuyup karşılaştırır."""
    now = time.time()
    backup = {
        "kind": "acil-yedek", "version": 1, "created": now,
        "notes": [{k: n[k] for k in ("body", "updated")} for n in notes.list()],
        "points": points.export(),
    }
    data = json.dumps(backup, ensure_ascii=False, indent=1).encode()
    if len(data) > MAX_BYTES:
        raise UsbError("Notlar yedeklenemeyecek kadar büyük")
    target = save(folder, "acil-yedek", ".json", data, now)
    return {"file": target.name, "notes": len(backup["notes"]), "points": len(backup["points"])}


def save(folder: Path, prefix: str, suffix: str, data: bytes, now: float) -> Path:
    """Dosyayı yeni adla yazar, diskten geri okuyup karşılaştırır; yarıda kalırsa iz bırakmaz."""
    stem = prefix + "-" + time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now))
    target, extra = folder / f"{stem}{suffix}", 1
    while target.exists():  # saat geri kalmış olabilir; eski dosyanın üstüne yazılmaz
        extra += 1
        target = folder / f"{stem}-{extra}{suffix}"
    partial = target.with_suffix(".yarim")
    try:
        with open(partial, "xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)  # denetim bellekten değil diskten okusun
        if partial.read_bytes() != data:
            raise UsbError("Yazılan yedek doğrulanamadı, bellek bozuk olabilir")
        partial.rename(target)
    except BaseException:
        with suppress(OSError):  # bellek çekilmiş olabilir
            partial.unlink(missing_ok=True)
        raise
    return target


def read(folder: Path, name: str) -> Backup:
    if not NAME.fullmatch(name):
        raise UsbError("Yedek dosyası bulunamadı")
    try:
        with open(os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                raise UsbError("Yedek dosyası okunamıyor")
            return Backup.model_validate_json(file.read(MAX_BYTES + 1))
    except FileNotFoundError as error:
        raise UsbError("Yedek dosyası bulunamadı") from error
    except ValidationError as error:
        raise UsbError("Yedek dosyası bozuk ya da bu sürüme uygun değil") from error


def catalog(folder: Path) -> list[dict]:
    """En yeni yedekler; bozuk olanlar da gösterilir ki kullanıcı nedenini bilsin."""
    result = []
    for name in sorted((p.name for p in folder.iterdir() if NAME.fullmatch(p.name)), reverse=True)[:SHOWN]:
        try:
            backup = read(folder, name)
            result.append({"file": name, "created": backup.created, "notes": len(backup.notes), "points": len(backup.points)})
        except (UsbError, OSError):
            result.append({"file": name, "broken": True})
    return result


def restore(backup: Backup, notes: Notes) -> dict:
    """Notlar ve noktalar aynı veritabanındadır; hepsi tek işlemde eklenir, yarıda kalırsa hiçbiri eklenmez."""
    added = {"notes": 0, "points": 0, "same": 0}
    place = lambda name, kind, lat, lon: (name, kind, round(lat, 6), round(lon, 6))  # noqa: E731
    with closing(notes.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        bodies = {row["body"] for row in db.execute("SELECT body FROM notes")}
        for note in backup.notes:
            if note.body in bodies:
                added["same"] += 1
                continue
            bodies.add(note.body)
            db.execute("INSERT INTO notes (body, updated) VALUES (?, ?)", (note.body, note.updated))
            added["notes"] += 1
        places = {place(*row) for row in db.execute("SELECT name, kind, lat, lon FROM points")}
        for p in backup.points:
            key = place(p.name, p.kind, p.lat, p.lon)
            if key in places:
                added["same"] += 1
                continue
            places.add(key)
            db.execute("INSERT INTO points (name, kind, lat, lon, updated) VALUES (?, ?, ?, ?, ?)",
                       (p.name, p.kind, p.lat, p.lon, p.updated))
            added["points"] += 1
    return added
