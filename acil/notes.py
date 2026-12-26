from __future__ import annotations  # Pi'deki Python 3.13: sınıfın list() yöntemi list[dict] yazımını örtüyor

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field


class NoteIn(BaseModel):
    body: str = Field(max_length=200_000)


class Notes:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS notes ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL, updated REAL NOT NULL)"
            )

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.row_factory = sqlite3.Row
        # Ani güç kesilmesinde kaydedilmiş not kaybolmasın.
        db.execute("PRAGMA synchronous=FULL")
        return db

    def list(self) -> list[dict]:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id, body, updated FROM notes ORDER BY updated DESC, id DESC")
            return [dict(r) for r in rows]

    def create(self, body: str) -> dict:
        now = time.time()
        with closing(self.connect()) as db, db:
            cur = db.execute("INSERT INTO notes (body, updated) VALUES (?, ?)", (body, now))
            return {"id": cur.lastrowid, "body": body, "updated": now}

    def update(self, note_id: int, body: str) -> dict | None:
        now = time.time()
        with closing(self.connect()) as db, db:
            cur = db.execute(
                "UPDATE notes SET body = ?, updated = ? WHERE id = ?", (body, now, note_id)
            )
            return {"id": note_id, "body": body, "updated": now} if cur.rowcount else None

    def delete(self, note_id: int) -> bool:
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount > 0
