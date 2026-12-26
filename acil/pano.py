"""Duyuru panosu: ağdaki herkesin okuyup takma adla yazabildiği ortak sayfa.

Telefonlar giriş yapmadan yazar. Cihazdan yazılanlar "cihaz" olarak işaretlenir; telefonlar bunu
taklit edemez, böylece koordinasyon noktasının duyuruları ayırt edilir. Silme yalnız cihazdan.
Misafir paneli veri klasörünü göremez; telefon istekleri cihaz paneline iletilir.
"""

from __future__ import annotations  # Pi'deki Python 3.13: sınıfın list() yöntemi list[dict] yazımını örtüyor

import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

KEEP = 2000  # en yeni bu kadar mesaj tutulur
PER_MINUTE = 5  # bir telefonun dakikada yazabileceği


class MesajIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)  # yalnız boşluktan oluşan mesaj yazılmaz
    ad: str = Field(min_length=1, max_length=40)
    metin: str = Field(min_length=1, max_length=1000)


class TelefonMesaj(MesajIn):
    istemci: str = Field(default="", max_length=64)


class TooFast(Exception):
    """Telefon çok sık yazıyor."""


class Pano:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._recent: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS mesajlar (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "ad TEXT NOT NULL, metin TEXT NOT NULL, cihaz INTEGER NOT NULL, zaman REAL NOT NULL)"
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        return db

    def list(self) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, ad, metin, cihaz, zaman FROM mesajlar ORDER BY id DESC")
            return [{**dict(r), "cihaz": bool(r["cihaz"])} for r in rows]

    def add(self, ad: str, metin: str, device: bool, client: str = "") -> dict:
        now = time.time()
        if not device:
            with self._lock:
                for key in list(self._recent):
                    self._recent[key] = [t for t in self._recent[key] if now - t < 60]
                    if not self._recent[key]:
                        del self._recent[key]
                if len(self._recent.get(client, [])) >= PER_MINUTE:
                    raise TooFast
                self._recent.setdefault(client, []).append(now)
        with closing(self._connect()) as db, db:
            cur = db.execute("INSERT INTO mesajlar (ad, metin, cihaz, zaman) VALUES (?, ?, ?, ?)", (ad, metin, int(device), now))
            db.execute("DELETE FROM mesajlar WHERE id <= ?", (cur.lastrowid - KEEP,))
            return {"id": cur.lastrowid, "ad": ad, "metin": metin, "cihaz": device, "zaman": now}

    def delete(self, mesaj_id: int) -> bool:
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM mesajlar WHERE id = ?", (mesaj_id,)).rowcount > 0

    def delete_all(self) -> int:
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM mesajlar").rowcount
