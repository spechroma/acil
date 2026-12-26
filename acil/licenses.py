"""Cihazdaki içerik ve yazılımların kaynağı ve lisansı. Liste, gerçekten kurulu olan içerikten oluşur."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

# ZIM arşivleri lisansını içinde taşımadığından dosya adına göre bilinir: (ad kalıbı, içerik, sahip, lisans)
WIKI = "CC BY-SA 4.0"
ARCHIVES = [
    (r"mdwiki", "MDWiki", "Wiki Project Med Foundation", WIKI),
    (r"wikipedia", "Wikipedia", "Wikipedia yazarları", WIKI),
    (r"wikibooks", "Vikikitap", "Vikikitap yazarları", WIKI),
    (r"wikisource", "Vikikaynak", "Vikikaynak yazarları", WIKI),
    (r"wiktionary", "Vikisözlük", "Vikisözlük yazarları", WIKI),
    (r"wikivoyage", "Wikivoyage", "Wikivoyage yazarları", WIKI),
    (r"ifixit", "iFixit", "iFixit", "CC BY-NC-SA 3.0"),
    (r"zimgit-", "Kiwix kitaplığı (zimgit)", "Her belgenin kendi yazarı", "Belgeye göre değişir"),
    (r"libretexts", "LibreTexts", "LibreTexts yazarları", "Kitaba göre değişir"),
    (r"nhs\.uk", "NHS Medicines", "NHS (Birleşik Krallık)", "Kaynağın koşulları geçerlidir"),
    (r"beready", "Prepare", "Birleşik Krallık Hükûmeti", "Kaynağın koşulları geçerlidir"),
    (r"ready\.gov", "Ready.gov", "FEMA (ABD)", "Kaynağın koşulları geçerlidir"),
]
MODELS = [
    (r"gemma-4", "Gemma 4", "Google", "Apache 2.0"),
    (r"qwen3", "Qwen 3", "Alibaba Cloud", "Apache 2.0"),
]
# Belediye verisi: lisans adı. Adresler araclar/toplanma.py içindedir.
PLACES = {
    "İzmir Büyükşehir Belediyesi": "CC BY 4.0",
    "Bursa Büyükşehir Belediyesi": "Bursa Açık Veri Lisansı",
    "Nilüfer Belediyesi": "CC BY 4.0",
    "Trabzon Büyükşehir Belediyesi": "Trabzon Açık Veri Lisansı",
    "Konya Büyükşehir Belediyesi": "CC BY 4.0",
    "Tuzla Belediyesi": "CC BY 4.0",
    "OpenStreetMap": "ODbL 1.0",
}
# Açık lisansı olmayan ama kaynağı gösterilerek dağıtılan kayıtlar: sahip, lisans satırı
ATTRIBUTED = {
    "AFAD kayıtları (afet.live derlemesi)": (
        "AFAD. Derleyen: afet.live, github.com/himmetaga/turkiye-afet-haritasi",
        "Açık lisansı yok, kaynak gösterilmiştir",
    ),
    # 13 ilde, adları belediye listeleri ya da OpenStreetMap ile doğrulanan kayıtlar (belgeler/toplanma-dogrulanan.csv)
    "Afet Koordinasyon (afetkoordinasyon.com)": (
        "Afet Koordinasyon; kayıtları kurumlar girer. afetkoordinasyon.com",
        "Açık lisansı yok, kaynak gösterilmiştir",
    ),
}
UNKNOWN = "Lisansı bilinmiyor"
TEXTS = {
    "CC BY-SA 4.0": "cc-by-sa-4.0.txt", "CC BY 4.0": "cc-by-4.0.txt", "ODbL 1.0": "odbl-1.0.txt",
    "Apache 2.0": "apache-2.0.txt", "GPL 3.0": "gpl-3.0.txt",
}
SOFTWARE = [
    # ad, sahip, lisans, metin
    ("A.C.İ.L.", "A.C.İ.L. katkıcıları", "GPL 3.0", None),
    ("Kiwix (kiwix-serve)", "Kiwix katkıcıları", "GPL 3.0", None),
    ("llama.cpp", "ggml yazarları", "MIT", "llama.cpp.txt"),
    ("MapLibre GL JS", "MapLibre katkıcıları", "BSD 3-Clause", "maplibre.txt"),
    ("FastAPI, Starlette, Uvicorn, Pydantic, HTTPX, smbus2", "Kendi yazarları", "MIT ve BSD 3-Clause", "python.txt"),
]


def _item(name: str, owner: str, license_: str, detail: str = "", text: str | None = None) -> dict:
    return {"name": name, "owner": owner, "license": license_, "detail": detail, "text": text or TEXTS.get(license_)}


def _match(table: list, file: Path) -> dict:
    for pattern, name, owner, license_ in table:
        if re.search(pattern, file.name, re.I):
            return _item(name, owner, license_, file.name)
    return _item(file.stem, "Bilinmiyor", UNKNOWN, file.name)


def _count(database: Path) -> int:
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return db.execute("SELECT count(*) FROM assembly").fetchone()[0]


def content(folder: Path) -> list[dict]:
    items = [_match(ARCHIVES, f) for f in sorted(folder.glob("*.zim"))]
    items += [_match(MODELS, f) for f in sorted((folder / "modeller").glob("*.gguf"))]
    if any((folder / "harita").glob("*.pmtiles")):
        items.append(_item("Harita ve yer adları", "OpenStreetMap katkıcıları", "ODbL 1.0", "Harita karoları: Protomaps. Kaba yakınlıkta Natural Earth, kamu malı"))
    databases = sorted((folder / "harita").glob("yerler*.db"))
    if world := [d for d in databases if d.name != "yerler.db"]:
        items.append(_item("Yer adları", "GeoNames", "CC BY 4.0", f"geonames.org, {len(world)} ülke"))
        with_points = sum(_count(d) for d in world)
        if with_points:
            items.append(_item("Toplanma alanları (diğer ülkeler)", "OpenStreetMap katkıcıları", "ODbL 1.0", f"{with_points} kayıt"))
    database = folder / "harita/yerler.db"
    if database.is_file():
        with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT source, count(*) FROM assembly GROUP BY source ORDER BY source").fetchall()
        for source, count in rows:
            owner, license_ = ATTRIBUTED.get(source, (source, PLACES.get(source, UNKNOWN)))
            items.append(_item("Toplanma alanları", owner, license_, f"{count} kayıt"))
    return items


# Sesli okuma kuruluysa: dil, ad, sahip, lisans, ayrıntı
VOICES = {
    "tr": ("Türkçe ses (Piper, dfki)", "DFKI ses kayıtları (MaryTTS); model: Piper katkıcıları", "CC BY-NC-SA 4.0", "Ticari kullanılamaz"),
    "en": ("İngilizce ses (Piper, LJSpeech)", "Keith Ito, LibriVox kayıtları; model: Piper katkıcıları", "Kamu malı", ""),
}
SPEECH = [
    ("Piper (piper-tts)", "Open Home Foundation ve Piper katkıcıları", "GPL 3.0", None),
    ("ONNX Runtime", "Microsoft", "MIT", None),
    ("eSpeak NG", "eSpeak NG katkıcıları", "GPL 3.0", None),
]


def listing(folder: Path, voices: list[str] = ()) -> dict:
    software = SOFTWARE + (SPEECH if voices else [])
    return {
        "content": content(folder) + [_item(*VOICES[lang]) for lang in voices],
        "software": [_item(n, o, l, text=t) for n, o, l, t in software],
    }
