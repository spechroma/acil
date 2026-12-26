"""kurulum/toplanma.tsv dosyasını ve ülkelerin yer arama boyutlarını yeniler.

  .venv/bin/python araclar/yer_dunya.py SINIRLAR.geojson

Toplanma alanları OpenStreetMap'ten gelir (emergency=assembly_point), QLever'in açık OSM sorgu sunucusuyla okunur. Veri © OpenStreetMap katkıcıları, ODbL. Türkiye yazılmaz: onun daha geniş kaynakları var (toplanma.py).
Yer adları GeoNames'ten kurulum sırasında iner; burada yalnız boyutları ölçülür.
"""

import json
import re
import sys
from pathlib import Path

import httpx
import numpy as np
import shapely

ROOT = Path(__file__).resolve().parent.parent
SERVER = "https://qlever.dev/api/osm-planet"
GEONAMES = "https://download.geonames.org/export/dump/"
SAME = {"CYN": "CY", "SOL": "SO"}  # GeoNames'te ayrı dosyası olmayan ülkeler
QUERY = """PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:> PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT ?x ?name ?w WHERE { ?x osmkey:emergency "assembly_point" . ?x geo:hasGeometry/geo:asWKT ?w . OPTIONAL { ?x osmkey:name ?name } }"""


def main() -> None:
    features = json.loads(Path(sys.argv[1]).read_text("utf-8"))["features"]
    codes = [f["properties"]["ISO_A2_EH"] if f["properties"]["ISO_A2_EH"] != "-99" else f["properties"]["ADM0_A3"] for f in features]
    shapes = [shapely.make_valid(shapely.geometry.shape(f["geometry"])) for f in features]
    answer = httpx.post(SERVER, data={"query": QUERY}, headers={"Accept": "application/sparql-results+json"}, timeout=90, follow_redirects=True)
    found = answer.raise_for_status().json()["results"]["bindings"]
    points = shapely.centroid(shapely.from_wkt([b["w"]["value"] for b in found]))
    which = shapely.STRtree(shapes).query_nearest(points, max_distance=0.1, all_matches=False)
    country = np.full(len(points), -1)
    country[which[0]] = which[1]
    codes = [SAME.get(c, c) for c in codes]
    out = set()
    for b, p, c in zip(found, points, country):
        if c >= 0 and codes[c] != "TR":
            name = " ".join(b.get("name", {}).get("value", "").split())
            out.add(f"{codes[c]}\t{p.y:.5f}\t{p.x:.5f}\t{name}")
    (ROOT / "kurulum/toplanma.tsv").write_text("\n".join(sorted(out)) + "\n", "utf-8")
    page = httpx.get(GEONAMES, timeout=30).raise_for_status().text
    sizes = {m[1]: float(m[2]) * {"K": 1e3, "M": 1e6}[m[3]] for m in re.finditer(r'href="([A-Z]{2})\.zip".*?\s([\d.]+)([KM])\s', page)}
    world = json.loads((ROOT / "kurulum/ulkeler.json").read_text("utf-8"))
    for country in world["ulkeler"]:
        code = SAME.get(country["kod"], country["kod"])
        if code in sizes and code != "TR":
            # Hazırlanan dosya, inen dökümün yaklaşık iki katı yer tutar (LU, GR ve DE ile ölçüldü).
            country["yer"] = {"kod": code, "boyut": int(sizes[code] * 2 + 150_000)}
        else:
            print("yer araması yok:", country["kod"], country["ad"])
    (ROOT / "kurulum/ulkeler.json").write_text(json.dumps(world, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(found)} kayıt okundu, {len(out)} yazıldı")


if __name__ == "__main__":
    main()
