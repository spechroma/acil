"""Kullanıcının haritaya eklediği noktalar. Notlarla aynı veritabanı dosyasında tutulur."""

from __future__ import annotations  # Pi'deki Python 3.13: sınıfın list() yöntemi list[dict] yazımını örtüyor

import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

KINDS = ("Buluşma yeri", "Toplanma alanı", "Su", "Barınak", "Sağlık", "Diğer")


class PointIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal[KINDS]
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Points:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS points (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "name TEXT NOT NULL, kind TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, "
                "updated REAL NOT NULL)"
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        return db

    def list(self) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, name, kind, lat, lon FROM points ORDER BY updated DESC, id DESC")
            return [dict(r) for r in rows]

    def export(self) -> list[dict]:
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute("SELECT name, kind, lat, lon, updated FROM points ORDER BY id")]

    def create(self, point: dict) -> dict:
        with closing(self._connect()) as db, db:
            cur = db.execute(
                "INSERT INTO points (name, kind, lat, lon, updated) VALUES (:name, :kind, :lat, :lon, :updated)",
                {**point, "updated": time.time()},
            )
            return {"id": cur.lastrowid, **point}

    def update(self, point_id: int, point: dict) -> dict | None:
        with closing(self._connect()) as db, db:
            cur = db.execute(
                "UPDATE points SET name=:name, kind=:kind, lat=:lat, lon=:lon, updated=:updated WHERE id=:id",
                {**point, "updated": time.time(), "id": point_id},
            )
            return {"id": point_id, **point} if cur.rowcount else None

    def delete(self, point_id: int) -> bool:
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM points WHERE id = ?", (point_id,)).rowcount > 0
