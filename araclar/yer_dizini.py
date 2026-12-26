"""OSM verisinden yer arama dizinini üretir: icerik/harita/yerler.db

Kullanım: .venv/bin/python araclar/yer_dizini.py   (pip install osmium shapely gerekir)
Ardından araclar/toplanma.py çalıştırılır; toplanma alanları oradan eklenir.
"""

import os
import pickle
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import osmium
import shapely
from shapely import wkb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from acil.places import SCHEMA, fold, index_text  # noqa: E402

SOURCE = ROOT / "icerik/kaynak/turkey-latest.osm.pbf"
CACHE = ROOT / "icerik/kaynak/sinirlar.pickle"
TARGET = ROOT / "icerik/harita/yerler.db"

# tür: (etiket, sıra) - küçük sıra önce gelir
PLACE = {
    "city": ("Şehir", 0), "province": ("İl", 0), "town": ("İlçe merkezi", 2),
    "district": ("İlçe", 3), "suburb": ("Semt", 5), "village": ("Köy", 6),
    "quarter": ("Mahalle", 6), "neighbourhood": ("Mahalle", 6), "hamlet": ("Mezra", 8),
    "island": ("Ada", 6), "locality": ("Mevki", 10),
}
POI = {
    ("amenity", "hospital"): ("Hastane", 5), ("amenity", "clinic"): ("Sağlık merkezi", 6),
    ("amenity", "doctors"): ("Sağlık merkezi", 7), ("amenity", "pharmacy"): ("Eczane", 9),
    ("amenity", "police"): ("Polis", 7), ("amenity", "fire_station"): ("İtfaiye", 7),
    ("amenity", "school"): ("Okul", 9), ("amenity", "university"): ("Üniversite", 7),
    ("amenity", "place_of_worship"): ("İbadet yeri", 10), ("amenity", "fuel"): ("Akaryakıt", 10),
    ("amenity", "drinking_water"): ("İçme suyu", 9), ("amenity", "shelter"): ("Barınak", 9),
    ("amenity", "townhall"): ("Belediye", 7), ("amenity", "bus_station"): ("Otogar", 7),
    ("amenity", "community_centre"): ("Toplum merkezi", 9),
    ("railway", "station"): ("İstasyon", 7), ("aeroway", "aerodrome"): ("Havalimanı", 5),
    ("leisure", "park"): ("Park", 9), ("leisure", "stadium"): ("Stadyum", 8),
    ("natural", "peak"): ("Tepe", 10), ("natural", "spring"): ("Pınar", 10),
    ("shop", "supermarket"): ("Market", 10),
}
KEYS = ["place", "amenity", "railway", "aeroway", "leisure", "natural", "shop", "highway",
        "emergency", "boundary"]


def classify(tags):
    if tags.get("place") in PLACE:
        return PLACE[tags["place"]]
    for key in ("amenity", "railway", "aeroway", "leisure", "natural", "shop"):
        hit = POI.get((key, tags.get(key)))
        if hit:
            return hit
    return None


def main():
    started = time.time()
    rows, streets, assembly = [], {}, []  # rows: [ad, tür, sıra, lon, lat]
    admin = {"4": [], "6": []}
    geometry = osmium.geom.WKBFactory()
    broken = 0

    processor = (
        osmium.FileProcessor(str(SOURCE))
        .with_locations()
        .with_areas(osmium.filter.KeyFilter(*KEYS))
        .with_filter(osmium.filter.KeyFilter(*KEYS))
    )
    for obj in processor:
        tags = obj.tags
        name = tags.get("name")
        is_assembly = tags.get("emergency") == "assembly_point"

        if obj.is_way():
            if name and "highway" in tags and not obj.is_closed() and len(obj.nodes) > 1:
                node = obj.nodes[len(obj.nodes) // 2]
                if node.location.valid():
                    streets.setdefault(name, []).append((node.lon, node.lat))
            continue
        kind = classify(tags) if name else None
        if obj.is_node():
            if not obj.location.valid():
                continue
            lon, lat = obj.lon, obj.lat
        elif obj.is_area():
            level = tags.get("admin_level") if tags.get("boundary") == "administrative" else None
            boundary = name and level in admin
            if not (kind or is_assembly or boundary):
                continue
            try:
                shape = wkb.loads(geometry.create_multipolygon(obj), hex=True)
            except RuntimeError:
                broken += 1
                continue
            if boundary:
                admin[level].append((name, shape))
            point = shape.representative_point()
            lon, lat = point.x, point.y
        else:
            continue
        if is_assembly:
            assembly.append((name or "Toplanma alanı", lat, lon))
        if kind:
            rows.append((name, kind[0], kind[1], lon, lat))
    print(f"okundu: {len(rows)} yer, {len(streets)} sokak adı, {len(assembly)} toplanma alanı, "
          f"il {len(admin['4'])}, ilçe {len(admin['6'])}, bozuk alan {broken}, {time.time()-started:.0f} sn", flush=True)

    # araclar/toplanma.py il sınırlarını ve OSM toplanma alanlarını buradan okur.
    CACHE.write_bytes(pickle.dumps({**admin, "assembly": assembly}))

    def locate(level, lons, lats):
        names = [""] * len(lons)
        shapes = [s for _, s in admin[level]]
        shapely.prepare(shapes)
        tree = shapely.STRtree(shapes)
        points, areas = tree.query(shapely.points(lons, lats), predicate="intersects")
        for p, a in zip(points, areas):
            names[p] = admin[level][a][0]
        return names

    street_rows = [(n, "Sokak", 8, lon, lat) for n, pts in streets.items() for lon, lat in pts]
    everything = rows + street_rows
    lons, lats = [r[3] for r in everything], [r[4] for r in everything]
    districts, provinces = locate("6", lons, lats), locate("4", lons, lats)

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    temporary = TARGET.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    db = sqlite3.connect(temporary)
    db.executescript(SCHEMA)
    seen, counts = set(), Counter()
    for (name, kind, rank, lon, lat), district, province in zip(everything, districts, provinces):
        area = ", ".join(dict.fromkeys(x for x in (district, province) if x and x != name))
        # Parçalı sokaklar ve hem nokta hem alan olarak çizilmiş yerler tek satır olur.
        key = (fold(name), kind, area)
        if key in seen:
            continue
        seen.add(key)
        counts[kind] += 1
        cur = db.execute(
            "INSERT INTO places (name, kind, area, lat, lon, rank) VALUES (?, ?, ?, ?, ?, ?)",
            (name, kind, area, round(lat, 6), round(lon, 6), rank),
        )
        db.execute("INSERT INTO places_fts (rowid, name, area) VALUES (?, ?, ?)",
                   (cur.lastrowid, index_text(name), index_text(area)))
    db.executemany("INSERT INTO provinces VALUES (?, ?, ?, ?, ?)",
                   [(name, *shape.bounds) for name, shape in admin["4"]])
    date = osmium.io.Reader(str(SOURCE)).header().get("osmosis_replication_timestamp", "")[:10]
    db.execute("INSERT INTO meta VALUES ('date', ?)", (date,))
    db.commit()
    db.execute("INSERT INTO places_fts (places_fts) VALUES ('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(temporary, TARGET)
    print(dict(counts.most_common()))
    print(f"{TARGET} {TARGET.stat().st_size/1e6:.0f} MB, veri tarihi {date}, {time.time()-started:.0f} sn")


if __name__ == "__main__":
    main()
