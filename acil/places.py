"""Yer arama dizini: şema, Türkçe harf eşleme ve sorgular."""

import logging
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path

log = logging.getLogger("acil")

SCHEMA = """
CREATE TABLE places (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, area TEXT NOT NULL,
    lat REAL NOT NULL, lon REAL NOT NULL, rank INTEGER NOT NULL
);
CREATE VIRTUAL TABLE places_fts USING fts5(name, area, content='', prefix='2 3');
-- open_license: lisansı dağıtıma açıkça izin veren kaynak
CREATE TABLE assembly (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, area TEXT NOT NULL, province TEXT NOT NULL,
    lat REAL NOT NULL, lon REAL NOT NULL, source TEXT NOT NULL, open_license INTEGER NOT NULL
);
CREATE TABLE provinces (
    name TEXT PRIMARY KEY, west REAL NOT NULL, south REAL NOT NULL, east REAL NOT NULL, north REAL NOT NULL
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def fold(text: str) -> str:
    """'Iğdır', 'IĞDIR' ve 'igdir' aynı sonucu versin."""
    text = text.replace("ı", "i").replace("I", "i").replace("İ", "i")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


# Kısaltma ve ekli yazılışlar tek biçime iner: "Bağdat Cd." = "Bağdat Caddesi"
_GROUPS = {
    "cad": "cad cd cadde caddesi",
    "sok": "sok sk sokak sokagi",
    "mah": "mah mh mahalle mahallesi",
    "blv": "blv bul bulvar bulvari",
}
_CANONICAL = {word: key for key, words in _GROUPS.items() for word in words.split()}


def index_text(text: str) -> str:
    """Dizine yazılacak metin: özgün sözcükler ve ortak kısaltmaları."""
    words = re.findall(r"\w+", fold(text))
    return " ".join(words + [c for w in words if (c := _CANONICAL.get(w)) and c != w])


def match_text(query: str) -> str:
    words = re.findall(r"\w+", fold(query))
    return " ".join(f'"{_CANONICAL.get(w, w)}"*' for w in words)


class Places:
    """Harita klasöründeki bütün yer dosyaları: yerler.db (Türkiye) ve yerler-XX.db (diğer ülkeler)."""

    def __init__(self, folder: Path, province: str | None = None):
        self._folder = folder
        self._province = province

    @property
    def files(self) -> list[Path]:
        return sorted(self._folder.glob("yerler*.db"))

    @property
    def available(self) -> bool:
        return bool(self.files)

    @staticmethod
    def _connect(path: Path) -> sqlite3.Connection:
        # İçerik bölümü salt okunur bağlanacağı için günlük dosyası oluşturulmaz.
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def _each(self, read) -> list:
        """read(dosya, bağlantı) sonuçlarını birleştirir; bozuk bir ülke dosyası diğerlerini durdurmaz."""
        found = []
        for path in self.files:
            try:
                with closing(self._connect(path)) as db:
                    found += read(path, db)
            except sqlite3.DatabaseError as error:
                log.error("%s okunamadı: %s", path.name, error)
        return found

    def search(self, query: str, limit: int = 20) -> list[dict]:
        match = match_text(query)
        if not match:
            return []

        def read(path: Path, db: sqlite3.Connection) -> list[dict]:
            # Yer adı, il/ilçe adıyla birlikte de aranabilir: "cumhuriyet kadıköy"
            rows = db.execute(
                "SELECT p.name, p.kind, p.area, p.lat, p.lon, "
                "p.rank + bm25(places_fts, 10.0, 1.0) "
                "- CASE WHEN p.area = ? OR p.area LIKE ? THEN 3 ELSE 0 END AS score FROM places_fts f "
                "JOIN places p ON p.id = f.rowid WHERE places_fts MATCH ? "
                "ORDER BY score, p.id LIMIT ?",
                (self._province, f"%, {self._province}", match, limit * 3),
            ).fetchall()
            country = {}
            if rows and path.name != "yerler.db":
                meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
                country = {"country": meta.get("ad", ""), "country_en": meta.get("ad_en", "")}
            return [{**r, **country} for r in rows]

        found = self._each(read)
        first = re.findall(r"\w+", fold(query))[0]
        for place in found:
            # Aranan sözcükle başlayan ad, onu yalnızca içeren adın önüne geçer.
            place["score"] -= 4 * fold(place["name"]).startswith(first)
        found.sort(key=lambda place: place.pop("score"))
        return found[:limit]

    def assembly(self) -> dict:
        rows = self._each(lambda _, db: db.execute("SELECT name, area, source, lat, lon FROM assembly").fetchall())
        return {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": r["name"], "area": r["area"], "source": r["source"]},
                    "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
                }
                for r in rows
            ],
        }

    def region(self) -> dict | None:
        """Kurulumda seçilen il ve harita sınırları."""
        database = self._folder / "yerler.db"
        if not self._province or not database.is_file():
            return None
        with closing(self._connect(database)) as db:
            row = db.execute("SELECT * FROM provinces WHERE name = ?", (self._province,)).fetchone()
            count = db.execute("SELECT count(*) FROM assembly WHERE province = ?", (self._province,)).fetchone()[0]
        if row is None:
            return None
        return {
            "name": row["name"],
            "bounds": [[row["west"], row["south"]], [row["east"], row["north"]]],
            "assembly": count,  # 0 ise panel "bu bölgenin verisi eksik olabilir" der
        }
