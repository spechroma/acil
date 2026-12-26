"""kurulum/katalog.json içindeki sürüm, adres, boyut ve sağlama toplamlarını yeniler.

  .venv/bin/python araclar/katalog_guncelle.py

Elle yazılan alanlara (ad, açıklama, seviye) dokunmaz. Bir kayıt bulunamazsa eskisi kalır ve bildirilir.
"""

import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "kurulum/katalog.json"
KIWIX = "https://download.kiwix.org/zim"
web = httpx.Client(follow_redirects=True, timeout=60)


@cache
def folder(name: str) -> str:
    return web.get(f"{KIWIX}/{name}/").raise_for_status().text


def kiwix(source: dict) -> dict:
    names = re.findall(rf'href="({re.escape(source["on"])}_(\d{{4}}-\d\d[a-z]?)\.zim)"', folder(source["klasor"]))
    if not names:
        raise LookupError("Kiwix'te yok")
    name, version = max(names, key=lambda n: n[1])
    url = f"{KIWIX}/{source['klasor']}/{name}"
    digest = web.get(url + ".sha256").raise_for_status().text.split()[0]
    size = int(web.head(url).raise_for_status().headers["content-length"])
    return {"surum": version, "dosya": name, "url": url, "boyut": size, "sha256": digest}


def huggingface(source: dict) -> dict:
    info = web.get(f"https://huggingface.co/api/models/{source['depo']}", params={"blobs": "true"}).raise_for_status().json()
    file = next(f for f in info["siblings"] if f["rfilename"] == source["ad"])
    # Adres belirli bir sürüme sabitlenir: depo değişirse sağlama toplamı tutmaz olurdu.
    url = f"https://huggingface.co/{source['depo']}/resolve/{info['sha']}/{source['ad']}"
    return {"surum": info["lastModified"][:10], "dosya": f"modeller/{source['ad']}", "url": url,
            "boyut": file["size"], "sha256": file["lfs"]["sha256"]}


def own(source: dict) -> dict:
    """Bizim ürettiğimiz dosya. Yayın adresi belli olana kadar yalnız bu bilgisayardan kopyalanır."""
    path = ROOT / "icerik" / source["yol"]
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {"dosya": source["yol"], "boyut": path.stat().st_size, "sha256": digest}


SOURCES = {"kiwix": kiwix, "huggingface": huggingface, "kendi": own}


def refresh(item: dict) -> str | None:
    if item.get("yakinda") or item["kaynak"]["tur"] == "kesit":  # harita kesitleri: araclar/ulkeler.py
        return None
    try:
        item.update(SOURCES[item["kaynak"]["tur"]](item["kaynak"]))
    except (httpx.HTTPError, LookupError, StopIteration, OSError, KeyError) as error:
        return f"{item['id']}: {error!r}"
    return None


def main() -> None:
    catalog = json.loads(CATALOG.read_text("utf-8"))
    with ThreadPoolExecutor(4) as pool:
        failed = [e for e in pool.map(refresh, catalog["icerik"]) if e]
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n", "utf-8")
    for item in catalog["icerik"]:
        if "boyut" in item:
            print(f"{item['boyut'] / 1e9:8.2f} GB  {item.get('surum', ''):11} {item['id']}")
    if failed:
        sys.exit("GÜNCELLENEMEDİ:\n  " + "\n  ".join(failed))


if __name__ == "__main__":
    main()
