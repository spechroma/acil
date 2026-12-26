"""Türkiye dışındaki ülkeler için yer arama ve toplanma alanı dosyası üretir: harita/yerler-XX.db

Yer adları kurulum sırasında GeoNames'ten iner (CC BY 4.0, https://www.geonames.org). Toplanma alanları OpenStreetMap'tendir ve
kurulum/toplanma.tsv içinde hazır gelir (ODbL; araclar/yer_dunya.py yeniler).
"""

from __future__ import annotations

import io
import math
import sqlite3
import zipfile
from bisect import bisect_left
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import httpx

from .places import SCHEMA, index_text

GEONAMES = "https://download.geonames.org/export/dump"
# GeoNames türü -> (panelde görünen tür, arama sırası). Küçük sıra önce gelir.
CITY, TOWN, VILLAGE = ("Şehir", 0), ("İlçe merkezi", 3), ("Köy", 6)
KINDS = {
    "PPLC": CITY, "PPLA": CITY, "PPLA2": TOWN, "PPLA3": TOWN, "PPLA4": VILLAGE, "PPL": VILLAGE, "PPLL": VILLAGE, "PPLS": VILLAGE, "PPLF": VILLAGE, "PPLG": CITY,
    "PPLX": ("Mahalle", 7), "ADM1": ("Bölge", 2), "ADM2": ("İlçe", 4),
    "HSP": ("Hastane", 7), "HSPC": ("Hastane", 8), "AIRP": ("Havalimanı", 6), "PRT": ("Liman", 8), "RSTN": ("İstasyon", 8), "RSTNQ": None,
    "UNIV": ("Üniversite", 8), "PPO": ("Polis", 8), "FIRE": ("İtfaiye", 8), "PRK": ("Park", 9), "EMBS": ("Elçilik", 8),
    "MT": ("Dağ", 8), "PK": ("Dağ", 9), "LK": ("Göl", 8), "ISL": ("Ada", 7), "STM": ("Akarsu", 10), "BDG": ("Köprü", 10), "CSTL": ("Kale", 9), "MUS": ("Müze", 9),
}


def rows(text: str):
    """Yer kayıtları: (ad, tür, bölge kodu, enlem, boylam, sıra, diğer adlar)."""
    for line in text.splitlines():
        f = line.split("\t")
        if len(f) < 15 or not (found := KINDS.get(f[7])):
            continue
        kind, rank = found
        people = int(f[14] or 0)
        if people >= 100_000:
            kind, rank = (kind if f[6] == "A" else "Şehir"), min(rank, 1)
        elif people >= 10_000 and f[6] == "P":
            kind, rank = (TOWN[0] if kind == VILLAGE[0] else kind), min(rank, 3)
        # Diğer adlar: "Cologne", "Köln" ve "Kolonya" aynı yeri bulsun. Uzun listeler dizini şişirmesin diye kısaltılır.
        yield f[1], kind, f[10], float(f[4]), float(f[5]), rank - min(2.5, math.log10(people + 1) / 3), f"{f[2]} {f[3]}".replace(",", " ")[:400]


def regions(text: str) -> dict[str, str]:
    """admin1CodesASCII: "DE.07" -> "Nordrhein-Westfalen"."""
    return {p[0]: p[1] for p in (line.split("\t") for line in text.splitlines()) if len(p) > 1}


def assembly(text: str, code: str) -> list[tuple[float, float, str]]:
    """toplanma.tsv, ülke koduna göre sıralıdır: kod, enlem, boylam, ad."""
    lines = text.splitlines()
    i, out = bisect_left(lines, code + "\t"), []
    while i < len(lines) and lines[i].startswith(code + "\t"):
        _, lat, lon, name = lines[i].split("\t")
        out.append((float(lat), float(lon), name))
        i += 1
    return out


class Nearest:
    """Toplanma alanına en yakın yerleşimin adı; ızgara araması."""

    def __init__(self, places):
        self.cells = defaultdict(list)
        for name, lat, lon in places:
            self.cells[int(lat * 5), int(lon * 5)].append((lat, lon, name))

    def name(self, lat: float, lon: float) -> str:
        a, b, wide = int(lat * 5), int(lon * 5), math.cos(math.radians(lat))
        near = [p for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for p in self.cells[i, j]]
        return min(near, key=lambda p: (p[0] - lat) ** 2 + ((p[1] - lon) * wide) ** 2)[2] if near else ""


def build(path: Path, code: str, dump: str, admin: str, points: str, names_of: dict[str, str] | None = None) -> tuple[int, int]:
    """Dosyayı baştan yazar; (yer, toplanma alanı) sayısı döndürür."""
    path.unlink(missing_ok=True)
    names = regions(admin)
    places, settled = [], []
    for name, kind, region, lat, lon, rank, others in rows(dump):
        area = names.get(f"{code}.{region}", "")
        places.append((name, kind, "" if area == name else area, lat, lon, rank, others))
        if rank < 7 and kind in ("Şehir", "İlçe merkezi", "Köy"):
            settled.append((name, lat, lon))
    nearest = Nearest(settled)
    with closing(sqlite3.connect(path)) as db:
        db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
        db.executemany("INSERT INTO places VALUES (?, ?, ?, ?, ?, ?, ?)", ((i, *p[:6]) for i, p in enumerate(places, 1)))
        db.executemany("INSERT INTO places_fts (rowid, name, area) VALUES (?, ?, ?)",
                       ((i, index_text(f"{p[0]} {p[6]}"), index_text(p[2])) for i, p in enumerate(places, 1)))
        found = assembly(points, code)
        db.executemany("INSERT INTO assembly (name, area, province, lat, lon, source, open_license) VALUES (?, ?, '', ?, ?, 'OpenStreetMap', 1)",
                       ((name or "", nearest.name(lat, lon), lat, lon) for lat, lon, name in found))
        db.executemany("INSERT INTO meta VALUES (?, ?)", (names_of or {}).items())
        db.execute("INSERT INTO places_fts (places_fts) VALUES ('optimize')")
        db.commit()
        db.execute("VACUUM")
    return len(places), len(found)


def fetch(web: httpx.Client, code: str, progress, stopped) -> str | None:
    """Ülkenin GeoNames dökümü; durdurulursa None."""
    data = io.BytesIO()
    with web.stream("GET", f"{GEONAMES}/{code}.zip") as answer:
        answer.raise_for_status()
        for block in answer.iter_bytes():
            if stopped():
                return None
            data.write(block)
            progress(data.tell())
    with zipfile.ZipFile(data) as z:
        return z.read(f"{code}.txt").decode("utf-8")


def fetch_regions(web: httpx.Client) -> str:
    return web.get(f"{GEONAMES}/admin1CodesASCII.txt").raise_for_status().text
