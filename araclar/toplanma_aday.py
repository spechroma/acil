"""Toplanma alanı kaydı olmayan ya da çok az olan iller için aday kayıtları toplar ve doğrular.

Kaynaklar ve gerekçe: belgeler/toplanma-13-il.md. Çıktılar:
  belgeler/toplanma-dogrulanan.csv  araclar/toplanma.py bunları veritabanına alır
  belgeler/toplanma-bekleyen.csv    doğrulanamayanlar; veritabanına girmez, elle incelenir

Bir kaydın doğrulanmış sayılması için:
  1. Koordinat kaynakta yazılı olmalı (adres veya addan üretilmez), en az 4 ondalık basamaklı olmalı,
     kaynağın verdiği il ve ilçe sınırının içine düşmelidir.
  2. Ad, bağımsız bir kaynakla eşleşmelidir: tarihli bir belediye/basın listesindeki alan adı ya da
     250 m içinde aynı adı taşıyan bir OpenStreetMap nesnesi. Yalnızca "Toplanma alanı 12" gibi genel adlar
     eşleşemez; bunlar bekler.
Aynı koordinattaki ya da 60 m içinde aynı adlı ikinci kayıt mükerrerdir. 60 m içinde farklı adlı kayıt elle
incelenmek üzere bekler. Var olan kayıtlarla (OSM vb.) yinelenen araclar/toplanma.py'de yine ayıklanır.

Kullanım: python araclar/toplanma_aday.py [--indir]   (--indir: kaynakları yeniden indirir)
"""

import csv
import html
import json
import math
import pickle
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from acil.places import fold  # noqa: E402
from araclar.toplanma import CACHE, DATABASE, SAME_PLACE_METERS, VERIFIED, locate  # noqa: E402

FOLDER = ROOT / "icerik/kaynak/toplanma/aday"
PENDING = ROOT / "belgeler/toplanma-bekleyen.csv"
CHECKED = "2026-12-26"  # kaynakların son okunduğu gün; yeniden indirince güncelle
SOURCE = "Afet Koordinasyon (afetkoordinasyon.com)"
SITE = "https://afetkoordinasyon.com"
OSM_METERS = 250

PROVINCES = {  # adres adı -> il adı (yerler.db)
    "tunceli": "Tunceli", "bayburt": "Bayburt", "yalova": "Yalova", "bilecik": "Bilecik", "bolu": "Bolu",
    "sinop": "Sinop", "gumushane": "Gümüşhane", "burdur": "Burdur", "artvin": "Artvin", "cankiri": "Çankırı",
    "ardahan": "Ardahan", "bartin": "Bartın", "igdir": "Iğdır",
}

# Tarihli resmî ya da basın listeleri: ad eşleşmesi için kanıt. Koordinat içermezler.
# Hepsi yalnızca il merkezini (Merkez ilçesi) kapsar; başka ilçedeki aynı adlı yere kanıt sayılmaz.
# (il, yayımlayan, tarih, adres, listenin başladığı ve bittiği metin)
LISTS = [
    ("Tunceli", "Tunceli Belediyesi", "2023-07-17",
     "https://tunceli.bel.tr/duyuru/afet-ve-acil-durum-toplanma-alanlari",
     "TABELA KODU", "DİĞER DUYURULAR"),
    ("Yalova", "Yalova Belediyesi", "tarihsiz",
     "https://www.yalova.bel.tr/sayfa/yalovada-toplanma-alanlari",
     "(39 ADET)", "Paylaş"),
    ("Yalova", "Yalova Belediyesi", "2022-03-10",
     "https://www.yalova.bel.tr/haberler/iste-yalovadaki-toplanma-alanlari",
     "afet toplanma alanları şunlardır", "Paylaş"),
    ("Bayburt", "Bayburt Belediyesi (Bayburt Gazetesi, İletişim Başkanlığı arşivi)", "2026-04-21",
     "https://www.iletisim.gov.tr/turkce/yerel_basin/detay/bayburtta-mahalle-mahalle-acil-toplanma-alanlari-aciklandi",
     "Zahit Mahallesi", "Afet İşleri Müdürlüğü yetkilileri"),  # düzyazı: adlar BAYBURT'ta, metinde geçtikleri denetlenir
    ("Bolu", "AFAD e-Devlet listesi (Bolu Gündem)", "2025-06-16",
     "https://www.bolugundem.com/haber/25252073/boluda-toplanma-alanlari-e-devlette-harita-destekli-yayinda",
     "başlıca toplanma alanları şunlar", "\n"),
    ("Bilecik", "Bilecik merkez listesi (Yarın11)", "2025-04-27",
     "https://www.yarin11.com/acil-durumda-nerede-toplanacagiz-iste-o-alanlar",
     "şu şekilde belirlendi", "Diğer yandan"),
]

# Bayburt haberi düzyazı: alan adları haberden aynen aktarıldı (mahalle, ad). Metinde geçmeyen ad hata verir.
BAYBURT = [
    ("Zahit", "Yeni Şehir Parkı Amfi Alanı"), ("Kaleardı", "Dede Paşa Şehir Parkı"),
    ("Esentepe", "Şehit Nevzat Kaya İlkokulu bahçesi"), ("Esentepe", "çocuk oyun alanı"),
    ("Şeyhhayran", "Saray Bahçesi"), ("Şeyhhayran", "Türk Dünyası Parkı"), ("Şeyhhayran", "Şehit Nusret Parkı"),
    ("Gençosman", "Gençosman Parkı"), ("Gençosman", "sentetik saha"), ("Gençosman", "çocuk oyun alanı"),
    ("Tuzcuzade", "Muhsin Yazıcıoğlu Parkı"), ("Tuzcuzade", "kapalı halk pazarı"),
    ("Tuzcuzade", "Şehit Osman Mezarlıklar Otoparkı"), ("Şingah", "pazar alanı"),
    ("Şingah", "tarım yerleşkesi alanı"), ("Şingah", "çocuk oyun alanı"),
]

# Ad karşılaştırmasında ayırt edici sayılmayan sözcükler (fold edilmiş).
GENERIC = set("""
park parki parklari alan alani alanlari bahce bahcesi toplanma toplarma acil afet durum ve ile mahalle mahallesi mah
okul okulu ilkokulu ortaokulu lisesi anadolu mesleki teknik meslek spor sahasi saha sahalari tesis tesisi tesisleri
cami camii nolu no merkez merkezi ilcesi ilce pazar pazari yeri yeri kapali acik otopark otoparki alanı onu yani
yanindaki karsisi arkasi arka on ici kampus koy koyu meydan meydani meydani sokak cadde caddesi cad sok genel
cocuk oyun hali sentetik top bos binasi bina cevresi mevkii mevkisi sitesi site belediye belediyesi cumhuriyet sehit
the of tc il ozel idaresi mudurlugu
""".split())


def get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(request, timeout=60).read().decode("utf-8", "replace")


def cached(name: str, url: str, refresh: bool, data: bytes | None = None) -> str:
    path = FOLDER / name
    if refresh or not path.exists():
        if data is None:
            text = get(url)
            time.sleep(1)  # siteyi yormamak için
        else:
            request = urllib.request.Request(url, data=data, headers={"User-Agent": "acil-veri/1.0"})
            text = urllib.request.urlopen(request, timeout=400).read().decode()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
    return path.read_text("utf-8")


def page_text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S | re.I)
    page = re.sub(r"<(br|/p|/tr|/li|/td|/h\d)[^>]*>", "\n", page, flags=re.I)
    lines = (line.strip() for line in html.unescape(re.sub(r"<[^>]+>", " ", page)).splitlines())
    return "\n".join(line for line in lines if line)


def words(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", fold(name)) if len(w) > 2 and w not in GENERIC and not w.isdigit()}


def same_name(a: str, b: str, drop: set[str] = frozenset()) -> bool:
    """İki ad aynı yeri mi anlatıyor? Yer adları (il, ilçe, mahalle: drop) iki taraftan da çıkarılır.
    Türleri (park, okul, cami...) çelişmemeli. En az iki ortak ayırt edici sözcük gerekir; tek sözcük ancak
    iki ad da yalnızca o sözcükse ve türleri aynıysa yeter ("Kuba Cami Bahçesi" = "Kuba Camii";
    "Atatürk Stadyumu" ≠ "Atatürk Caddesi"; "Ünlüpınar Halı Saha" ≠ "Ünlüpınar Camii")."""
    kx, ky = kinds(a), kinds(b)
    if kx and ky and not kx & ky:
        return False
    if compact(a) and compact(a) == compact(b) and kx == ky:  # aynı ad ("Yenişehir Parkı" = "Yeni Şehir Parkı")
        return True
    x, y = words(a) - drop, words(b) - drop
    common = x & y
    return len(common) >= 2 or (len(common) == 1 and x == y and (bool(kx & ky) or not (kx or ky)))


KINDS = {  # yer türü; iki adın türü varsa ve ortak değilse aynı yer sayılmaz ("Atatürk İlkokulu" ≠ "Atatürk Parkı")
    "park": "park", "parki": "park", "okul": "okul", "okulu": "okul", "ilkokulu": "okul", "ortaokulu": "okul",
    "anaokulu": "okul", "lisesi": "okul", "lise": "okul", "ilkogretim": "okul", "stad": "stad", "stadi": "stad",
    "stadyum": "stad", "stadyumu": "stad", "pazar": "pazar", "pazari": "pazar", "pazaryeri": "pazar",
    "cami": "cami", "camii": "cami", "camisi": "cami", "hastane": "hastane", "hastanesi": "hastane",
    "universitesi": "universite", "yuksekokulu": "universite", "kaymakamligi": "kamu", "valiligi": "kamu",
    "salon": "salon", "salonu": "salon", "sinema": "salon",
}


def compact(name: str) -> str:
    return "".join(w for w in re.findall(r"[a-z0-9]+", fold(name)) if w not in GENERIC and not w.isdigit())


def kinds(name: str) -> set[str]:
    return {KINDS[w] for w in re.findall(r"[a-z]+", fold(name)) if w in KINDS}


def same_quarter(a: str, b: str) -> bool:
    """Mahalle adları uyuşuyor mu ("Gazi Osman Paşa" = "Gaziosmanpaşa"); biri bilinmiyorsa engel değildir."""
    a, b = (re.sub(r"[^a-z]|mahallesi$|koyu$", "", fold(x).replace(" mahallesi", "").replace(" koyu", "")) for x in (a, b))
    return not a or not b or a == b


def meters(lat, lon, lat2, lon2) -> float:
    return math.hypot((lat - lat2) * 110570, (lon - lon2) * 111320 * math.cos(math.radians(lat)))


def decimals(value: float) -> int:
    text = repr(float(value))
    return len(text.split(".")[1].rstrip("0")) if "." in text else 0


def candidates(refresh: bool) -> list[dict]:
    """afetkoordinasyon.com il ve ilçe sayfalarındaki toplanma alanları (sayfadaki JSON-LD listesi)."""
    found = []
    for slug, province in PROVINCES.items():
        page = cached(f"afetkoordinasyon/{slug}.html", f"{SITE}/{slug}", refresh)
        for district in sorted(set(re.findall(rf'href="{SITE}/{slug}/([a-z0-9-]+)"', page))):
            url = f"{SITE}/{slug}/{district}"
            page = cached(f"afetkoordinasyon/{slug}_{district}.html", url, refresh)
            for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
                for item in json.loads(block).get("@graph", []):
                    if item.get("@type") != "ItemList" or not item["name"].endswith("Toplanma Alanları"):
                        continue
                    place_name = item["name"].removesuffix(" Toplanma Alanları")
                    for entry in item["itemListElement"]:
                        place = entry["item"]
                        found.append({
                            "il": province, "ilce_adi": place_name, "ilce_adres": district, "ad": place["name"].strip(),
                            "mahalle": place.get("address", "").strip(),
                            "enlem": place["geo"]["latitude"], "boylam": place["geo"]["longitude"], "adres": url,
                        })
    return found


def official_lists(refresh: bool) -> dict[str, list[dict]]:
    """İl -> [{ad, kod, yayimlayan, tarih, adres}] (koordinatsız listeler)."""
    result = defaultdict(list)
    for i, (province, publisher, date, url, start, end) in enumerate(LISTS):
        text = page_text(cached(f"resmi/{i}.html", url, refresh))
        body = text[text.index(start) + len(start):]
        body = body[:body.index(end)] if end in body else body
        if province == "Tunceli":  # MAHALLE / ALAN / TABELA KODU sütunları alt alta
            rows = body.splitlines()
            for at, line in enumerate(rows):
                if re.fullmatch(r"\d{4}-\d{3}-\d{2}", line):
                    result[province].append({"ad": rows[at - 1], "mahalle": rows[at - 2], "kod": line,
                                             "yayimlayan": publisher, "tarih": date, "adres": url})
            continue
        if province == "Bayburt":
            for quarter, name in BAYBURT:
                if fold(name) not in fold(body):
                    raise ValueError(f"Bayburt haberinde yok: {name}")
                result[province].append({"ad": name, "mahalle": quarter, "kod": "", "yayimlayan": publisher,
                                         "tarih": date, "adres": url})
            continue
        for line in body.splitlines():
            line, quarter = re.sub(r"^\d+\s*-\s*", "", line), ""
            head, colon, rest = line.partition(":")  # "BAHÇELİEVLER MAHALLESİ: a, b" (Bilecik, Yalova haberi)
            if colon and fold(head.strip()).endswith(("mahallesi", "koyu")):
                quarter, line = head.strip(), rest
            elif " – " in line:  # "Ad – Mahalle" (Yalova sayfası)
                line, quarter = line.rsplit(" – ", 1)
            for part in re.split(r"[,;]", line):
                part = re.sub(r"\(.*?\)", "", part).strip(" .")
                for name in {part, *re.split(r"\s+ve\s+", part, flags=re.I)}:  # "A ve B Parkı": bütünü ve parçaları
                    if words(name):
                        result[province].append({"ad": name.strip(), "mahalle": quarter, "kod": "",
                                                 "yayimlayan": publisher, "tarih": date, "adres": url})
    return result


def osm_names(refresh: bool) -> list[tuple]:
    """Hedef illerin sınır kutularındaki adlı OSM nesneleri (yol hariç): (ad sözcükleri, enlem, boylam, ad)."""
    with closing(sqlite3.connect(DATABASE)) as db:
        boxes = [db.execute("SELECT south, west, north, east FROM provinces WHERE name = ?", (p,)).fetchone()
                 for p in PROVINCES.values()]
    query = "[out:json][timeout:300];(" + "".join(
        f'nwr["name"]["highway"!~"."]({s},{w},{n},{e});' for s, w, n, e in boxes) + ");out center tags;"
    data = cached("osm-adlar.json", "https://overpass-api.de/api/interpreter", refresh,
                  urllib.parse.urlencode({"data": query}).encode())
    names = []
    for element in json.loads(data)["elements"]:
        point = element if "lat" in element else element.get("center")
        tags = element.get("tags", {})
        name = tags.get("name", "")
        if {"place", "boundary", "admin_level"} & tags.keys() or tags.get("type") in ("street", "associatedStreet"):
            continue  # yerleşim, sınır ve sokak adları bir alanın adı değildir
        if point and words(name):
            names.append((words(name), point["lat"], point["lon"], name))
    return names


def verify(found: list[dict], lists: dict, osm: list[tuple], existing: list[tuple], shapes: dict) -> None:
    """Her adaya durum ("dogrulandi", "mukerrer", "bekliyor", "reddedildi"), gerekçe ve kanıt yazar."""
    provinces = locate(shapes["4"], [c["boylam"] for c in found], [c["enlem"] for c in found])
    districts = locate(shapes["6"], [c["boylam"] for c in found], [c["enlem"] for c in found])
    grid = defaultdict(list)
    for name_words, lat, lon, name in osm:
        grid[int(lat * 200), int(lon * 200)].append((name_words, lat, lon, name))
    kept = []  # mükerrer olmayan adaylar
    seen = set()
    for c, province, district in zip(found, provinces, districts):
        lat, lon = c["enlem"], c["boylam"]
        c.update(kod="", kanit="", ilce=district, kontrol=CHECKED)
        wanted = fold(c["ilce_adi"]).replace(" ", "")
        if min(decimals(lat), decimals(lon)) < 4:
            c.update(durum="reddedildi", gerekce="koordinat yuvarlanmış (4 ondalıktan az)")
            continue
        if province != c["il"]:
            c.update(durum="reddedildi", gerekce=f"koordinat {c['il']} sınırı dışında ({province or 'Türkiye dışı'})")
            continue
        if fold(district).replace(" ", "") != wanted:
            c.update(durum="bekliyor", gerekce=f"koordinat {c['ilce_adi']} yerine {district or '?'} ilçesinde")
            continue
        key = (round(lat, 5), round(lon, 5))
        drop = words(c["il"]) | words(c["ilce_adi"]) | words(district) | words(c["mahalle"])
        name_words = words(c["ad"]) - drop
        twin = next((k for k in kept if meters(lat, lon, k["enlem"], k["boylam"]) < SAME_PLACE_METERS), None)
        old = next((e for e in existing if meters(lat, lon, e[1], e[2]) < SAME_PLACE_METERS), None)
        if key in seen or (twin and (fold(twin["ad"]) == fold(c["ad"]) or same_name(twin["ad"], c["ad"], drop))):
            c.update(durum="mukerrer", gerekce="aynı yerde aynı kayıt" + (f": {twin['ad']}" if twin else ""))
            continue
        if old:
            c.update(durum="mukerrer", gerekce=f"veritabanında var ({old[3]}: {old[0]})")
            continue
        if twin:
            c.update(durum="bekliyor", gerekce=f"{SAME_PLACE_METERS} m içinde farklı adlı kayıt var ({twin['ad']}); elle incele")
            continue
        seen.add(key)
        kept.append(c)  # sonraki adaylar bununla karşılaştırılır (doğrulanmamış olsa da)
        # Burdur'da asıl yer parantez içinde: "EMEK MAHALLESİ 4 NOLU TOPLANMA ALANI (Emekevler ... lisesi bahçesi)"
        names = [c["ad"], *re.findall(r"\(([^)]*)\)", c["ad"])]
        central = fold(district) == fold(f"{c['il']} Merkez")
        named = [e for e in lists.get(c["il"], []) if central and any(same_name(e["ad"], n, drop) for n in names)]
        listed = next((e for e in named if same_quarter(e["mahalle"], c["mahalle"])), None)
        near = None
        if not listed and any(words(n) - drop for n in names):
            a, b = int(lat * 200), int(lon * 200)
            near = next((o for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for o in grid[i, j]
                         if any(same_name(o[3], n, drop) for n in names) and meters(lat, lon, o[1], o[2]) < OSM_METERS), None)
        if listed:
            c.update(durum="dogrulandi", kod=listed["kod"], gerekce="ad resmî/basın listesinde",
                     kanit=f"{listed['yayimlayan']}, {listed['tarih']}: {listed['ad']} ({listed['adres']})")
        elif near:
            c.update(durum="dogrulandi", gerekce=f"{OSM_METERS} m içinde aynı adlı OSM nesnesi",
                     kanit=f"OpenStreetMap: {near[3]} ({round(meters(lat, lon, near[1], near[2]))} m)")
        elif named:
            c.update(durum="bekliyor", gerekce=f"listede var ama mahalle farklı: {named[0]['mahalle']}",
                     kanit=f"{named[0]['yayimlayan']}, {named[0]['tarih']}: {named[0]['ad']} ({named[0]['adres']})")
        else:
            c.update(durum="bekliyor", gerekce="ad bağımsız kaynakla eşleşmedi" if name_words else "genel ad, eşleştirilemez")


FIELDS = ["il", "ilce", "mahalle", "ad", "kod", "enlem", "boylam", "kaynak", "adres", "kontrol", "kullanim",
          "durum", "gerekce", "kanit"]


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "ilce": row["ilce"] or row["ilce_adi"], "kaynak": SOURCE,
                             "kullanim": "izin belirsiz (satışa kapalı)"})


def main() -> None:
    refresh = "--indir" in sys.argv
    shapes = pickle.loads(CACHE.read_bytes())  # yalnızca yer_dizini.py'nin yazdığı yerel dosya
    with closing(sqlite3.connect(DATABASE)) as db:
        existing = db.execute(
            "SELECT name, lat, lon, source, province FROM assembly WHERE province IN (%s) AND source != ?"
            % ",".join("?" * len(PROVINCES)), (*PROVINCES.values(), SOURCE)).fetchall()
    found = candidates(refresh)
    verify(found, official_lists(refresh), osm_names(refresh), existing, shapes)
    write(VERIFIED, [c for c in found if c["durum"] == "dogrulandi"])
    write(PENDING, [c for c in found if c["durum"] != "dogrulandi"])
    counts = defaultdict(Counter)
    for c in found:
        counts[c["il"]][c["durum"]] += 1
    print(f"{'İl':<10} aday doğrulandı mükerrer bekliyor reddedildi")
    for province in PROVINCES.values():
        n = counts[province]
        print(f"{province:<10} {sum(n.values()):>4} {n['dogrulandi']:>10} {n['mukerrer']:>8} {n['bekliyor']:>8} {n['reddedildi']:>10}")
    print(f"Doğrulanan: {VERIFIED}\nBekleyen: {PENDING}")


if __name__ == "__main__":
    main()
