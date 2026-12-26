"""Toplanma alanı kaynaklarını indirip icerik/harita/yerler.db içinde birleştirir.

Önce araclar/yer_dizini.py çalışmış olmalı (il sınırları ve OSM kayıtları oradan gelir).
İndirilen dosyalar icerik/kaynak/toplanma altında kalır; yenilemek için: --indir
"""

import csv
import json
import math
import pickle
import sqlite3
import sys
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import shapely
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FOLDER = ROOT / "icerik/kaynak/toplanma"
CACHE = ROOT / "icerik/kaynak/sinirlar.pickle"
DATABASE = ROOT / "icerik/harita/yerler.db"
SAME_PLACE_METERS = 60

# (dosya, kaynak adı, satılan cihazda dağıtım izni açık mı, adres, ad alanı)
# Sıra önceliktir: aynı yer iki kaynakta varsa üstteki kalır.
SOURCES = [
    ("izmir.csv", "İzmir Büyükşehir Belediyesi", True,  # CC BY 4.0
     "https://openfiles.izmir.bel.tr/100104/docs/izbb-afet-ve-acil-durum-toplanma-alanlari.csv", "ADI"),
    ("bursa.geojson", "Bursa Büyükşehir Belediyesi", True,  # Bursa Açık Veri Lisansı
     "https://bapi.bursa.bel.tr/apigateway/bbbAcikVeri_Cbs/Toplanma_yerleri", "ad"),
    ("nilufer.geojson", "Nilüfer Belediyesi", True,  # CC BY 4.0 (ULASAV kaydı)
     "https://acikveri.nilufer.bel.tr/dataset/331029d3-9a05-433d-9ffa-6fbf60f89e0f/resource/32da6abd-69a1-4295-b99f-12b17d63a215/download/afad_toplanma_alanlari_4326.geojson", "ad"),
    ("trabzon.geojson", "Trabzon Büyükşehir Belediyesi", True,  # Trabzon Açık Veri Lisansı
     "https://acikveri.trabzon.bel.tr/dataset/d1e57dc1-10cb-4260-895b-f66ea5721cf1/resource/511a8755-3c0e-479e-abfe-b61965f4ed61/download/toplanma_alanlari_geo_json.json", "nvaciklama"),
    ("konya.geojson", "Konya Büyükşehir Belediyesi", True,  # CC BY 4.0
     "https://acikveri.konya.bel.tr/dataset/9f5ca4ac-9793-48b0-b3e6-674ad9e0a201/resource/da48885b-a927-4579-b9a9-395115519f86/download/19_202103_toplanma_alanlari.geojson", "ADI"),
    ("tuzla.csv", "Tuzla Belediyesi", True,  # CC BY 4.0 (ULASAV kaydı)
     "https://veri.tuzla.bel.tr/dataset/2c554b83-ba40-4b72-89fa-744c060a7fb7/resource/1af2558b-b24e-4e50-b9ae-188f50d610e6/download/acil-durum-toplanma-alanlar.csv", "AD"),
    # AFAD/e-Devlet kayıtlarının gönüllü derlemesi. Verinin dağıtım izni belirsiz: satışa kapalı.
    ("turkiye.geojson", "AFAD kayıtları (afet.live derlemesi)", False,
     "https://raw.githubusercontent.com/himmetaga/turkiye-afet-haritasi/main/public/data/assembly-points.geojson", "name"),
]
OSM = ("OpenStreetMap", True)  # ODbL
# Kaydı olmayan iller için doğrulanmış adaylar (araclar/toplanma_aday.py yazar). Kaynak adı satırda; izin belirsiz.
VERIFIED = ROOT / "belgeler/toplanma-dogrulanan.csv"


def download(refresh: bool) -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)

    def fetch(source):
        path = FOLDER / source[0]
        if path.exists() and not refresh:
            return None
        try:
            request = urllib.request.Request(source[3], headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(request, timeout=60).read()
            if not data.strip() or data.lstrip()[:1] == b"<":
                raise ValueError("beklenen veri yerine başka içerik geldi")
            path.write_bytes(data)
        except (OSError, ValueError) as error:
            return f"{source[1]}: {error}"

    with ThreadPoolExecutor(4) as pool:
        for problem in filter(None, pool.map(fetch, SOURCES)):
            print("İNDİRİLEMEDİ", problem)


def read(file: str, name_key: str):
    """(ad, enlem, boylam) üretir; koordinatı olmayan kayıt atlanır."""
    path = FOLDER / file
    if not path.exists():
        return
    if path.suffix == ".csv":
        text = path.read_text("utf-8-sig")
        for row in csv.DictReader(text.splitlines(), delimiter=";" if ";" in text[:200] else ","):
            try:
                lat, lon = float(row["ENLEM"]), float(row["BOYLAM"])
            except (TypeError, ValueError):
                continue
            if row.get("DURUM", "Aktif") != "Aktif":
                continue
            name = row[name_key].strip()
            if name[:1].isdigit() and row.get("MAHALLE"):  # "1 NO LU ..." tek başına ayırt edici değil
                name = f"{row['MAHALLE'].strip()} {name.split('AFET')[0].strip()} toplanma alanı"
            yield name, lat, lon
        return
    for feature in json.loads(path.read_text("utf-8-sig"))["features"]:
        if not feature.get("geometry"):
            continue
        geometry = shape(feature["geometry"])
        if geometry.is_empty:
            continue
        point = geometry if geometry.geom_type == "Point" else shapely.make_valid(geometry).representative_point()
        yield (feature["properties"].get(name_key) or "").strip(), point.y, point.x


def read_verified():
    """(ad, enlem, boylam, kaynak, False): belgeler/toplanma-dogrulanan.csv; kaynak adı ve adresi satırda korunur."""
    if not VERIFIED.exists():
        return
    with VERIFIED.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            yield row["ad"], float(row["enlem"]), float(row["boylam"]), row["kaynak"], False


class Nearby:
    """Yakın mesafede başka kaynaktan kayıt var mı? (ızgara araması)"""

    def __init__(self):
        self.cells = defaultdict(list)

    @staticmethod
    def cell(lat, lon):
        return int(lat * 1000), int(lon * 1000)

    def has_other(self, lat, lon, source):
        a, b = self.cell(lat, lon)
        for i in (a - 1, a, a + 1):
            for j in (b - 1, b, b + 1):
                for lat2, lon2, source2 in self.cells[i, j]:
                    east = (lon - lon2) * 111320 * math.cos(math.radians(lat))
                    if source2 != source and math.hypot((lat - lat2) * 110570, east) < SAME_PLACE_METERS:
                        return True
        return False

    def add(self, lat, lon, source):
        self.cells[self.cell(lat, lon)].append((lat, lon, source))


def locate(shapes, lons, lats):
    names = [""] * len(lons)
    geometries = [s for _, s in shapes]
    shapely.prepare(geometries)
    points, areas = shapely.STRtree(geometries).query(shapely.points(lons, lats), predicate="intersects")
    for p, a in zip(points, areas):
        names[p] = shapes[a][0]
    return names


def main() -> None:
    download("--indir" in sys.argv)
    cache = pickle.loads(CACHE.read_bytes())  # yalnızca yer_dizini.py'nin yazdığı yerel dosya
    rows = [(n, lat, lon, source, allowed)
            for file, source, allowed, _, key in SOURCES for n, lat, lon in read(file, key)]
    rows += [(n, lat, lon, *OSM) for n, lat, lon in cache["assembly"]]
    rows += list(read_verified())  # OSM'den sonra: aynı yerdeki OSM kaydı korunur
    lats, lons = [r[1] for r in rows], [r[2] for r in rows]
    provinces, districts = locate(cache["4"], lons, lats), locate(cache["6"], lons, lats)

    kept, seen, nearby = [], set(), Nearby()
    stats = defaultdict(Counter)
    for (name, lat, lon, source, allowed), province, district in zip(rows, provinces, districts):
        stats[source]["okunan"] += 1
        key = (round(lat, 5), round(lon, 5))
        if not province:
            stats[source]["il dışı"] += 1
        elif key in seen or nearby.has_other(lat, lon, source):
            stats[source]["yinelenen"] += 1
        else:
            seen.add(key)
            nearby.add(lat, lon, source)
            stats[source]["eklenen"] += 1
            area = f"{district}, {province}" if district else province
            kept.append((name or "Toplanma alanı", area, province, round(lat, 6), round(lon, 6), source, int(allowed)))

    with closing(sqlite3.connect(DATABASE)) as db, db:
        before = Counter(dict(db.execute("SELECT province, count(*) FROM assembly GROUP BY province")))
        db.execute("DELETE FROM assembly")
        db.executemany("INSERT INTO assembly (name, area, province, lat, lon, source, open_license) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)", kept)
    for source, counts in stats.items():
        print(f"{source}: {dict(counts)}")
    per = Counter(r[2] for r in kept)
    print(f"Toplam {len(kept)}, satışa açık {sum(r[6] for r in kept)}, Ankara {per['Ankara']}, İstanbul {per['İstanbul']}")
    print("Kaydı 10'dan az olan iller:", {n: per[n] for n, _ in cache["4"] if per[n] < 10})
    table = report(before, per, [n for n, _ in cache["4"]])
    (FOLDER / "rapor.json").write_text(json.dumps(table, ensure_ascii=False, indent=1), "utf-8")
    print("Kaydı olmayan iller:", [r["il"] for r in table if not r["kayit"]] or "yok")
    print("Önceki sürüme göre değişen iller:", {r["il"]: r["degisim"] for r in table if r["degisim"]} or "yok")
    print(f"İl raporu: {FOLDER / 'rapor.json'}")


def report(before: Counter, after: Counter, provinces: list[str]) -> list[dict]:
    """İl başına kayıt sayısı ve önceki sürüme göre değişim; kaydı olmayan il de listede kalır."""
    return [{"il": name, "kayit": after[name], "onceki": before[name], "degisim": after[name] - before[name]}
            for name in sorted(provinces, key=lambda n: (after[n], n))]


if __name__ == "__main__":
    main()
