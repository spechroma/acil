"""kurulum/ulkeler.json dosyasını üretir: her ülkenin adı, kıtası, kapladığı karolar ve harita boyutu.

  .venv/bin/python araclar/ulkeler.py SINIRLAR.geojson

Sınırlar: Natural Earth 1:50m ülkeler (kamu malı), ne_50m_admin_0_countries. Boyutlar dünya dosyasının dizininden ölçülür
(yaklaşık 350 MB iner, diske yazılmaz).
"""

import json
import sys
from pathlib import Path

import httpx
import numpy as np
import shapely

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from acil.dunya import CELL_ZOOM, MAX_ZOOM, Source, fetch, first_id, hilbert, latest_build, merge, read_directory  # noqa: E402

CONTINENTS = {"Europe": "avrupa", "Asia": "asya", "Africa": "afrika", "North America": "kuzey-amerika", "South America": "guney-amerika",
              "Oceania": "okyanusya", "Seven seas (open ocean)": "okyanusya", "Antarctica": "antarktika"}


def lon(x, n):
    return x / n * 360 - 180


def lat(y, n):
    return np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y / n))))


def cells(shape) -> np.ndarray:
    """Alana değen CELL_ZOOM karoları, Hilbert aralıkları olarak."""
    shapely.prepare(shape)
    x, y, inside = np.array([0]), np.array([0]), np.array([False])
    for zoom in range(1, CELL_ZOOM + 1):
        x = (x[:, None] * 2 + np.array([0, 1, 0, 1])).ravel()
        y = (y[:, None] * 2 + np.array([0, 0, 1, 1])).ravel()
        inside = np.repeat(inside, 4)
        n, edge = 2**zoom, np.flatnonzero(~inside)
        boxes = shapely.box(lon(x[edge], n), lat(y[edge] + 1, n), lon(x[edge] + 1, n), lat(y[edge], n))
        touch = shapely.intersects(shape, boxes)
        inside[edge] = touch & shapely.contains(shape, boxes)
        keep = np.ones(len(x), bool)
        keep[edge] = touch
        x, y, inside = x[keep], y[keep], inside[keep]
    d = np.sort(hilbert(x, y, CELL_ZOOM))
    return merge(np.column_stack([d, d + 1]))


def cell_sizes(source: Source) -> np.ndarray:
    """Her CELL_ZOOM hücresinin, altındaki bütün karolarla birlikte kapladığı bayt."""
    total = np.zeros(4**CELL_ZOOM)
    root = read_directory(source.head[source.root_at:source.root_at + source.root_size])
    for n, blob in enumerate(fetch(source, source.leaf_at, root[:, 3], root[:, 2], lambda: False, split=True)):
        rows = read_directory(blob)
        for zoom in range(CELL_ZOOM, MAX_ZOOM + 1):
            here = rows[(rows[:, 0] >= first_id(zoom)) & (rows[:, 0] < first_id(zoom + 1))]
            if len(here):
                total += np.bincount((here[:, 0] - first_id(zoom)) >> 2 * (zoom - CELL_ZOOM), here[:, 2], 4**CELL_ZOOM)
        if n % 500 == 0:
            print(f"\r{n}/{len(root)}", end="", flush=True, file=sys.stderr)
    return total


def main() -> None:
    features = json.loads(Path(sys.argv[1]).read_text("utf-8"))["features"]
    with httpx.Client(timeout=60) as web:
        build = latest_build(web)
        sizes = np.concatenate([[0], np.cumsum(cell_sizes(Source(web, build["url"])))])
    areas: dict[str, list] = {}  # aynı kodlu adalar ülkesine katılır
    for f in features:
        p = f["properties"]
        code = p["ISO_A2_EH"] if p["ISO_A2_EH"] != "-99" else p["ADM0_A3"]
        if code == "KAS":  # yerleşim olmayan buzul, komşu ülkelerin içinde
            continue
        areas.setdefault(code, []).append((shapely.make_valid(shapely.geometry.shape(f["geometry"])), p))
    countries = []
    for code, parts in areas.items():
        shape, p = shapely.union_all([s for s, _ in parts]), max(parts, key=lambda part: part[0].area)[1]
        # Sınırlar kabadır; kıyı ve sınırdaki yerler eksik kalmasın diye biraz genişletilir.
        area = cells(shapely.box(-180, -85, 180, 85).intersection(shape.buffer(0.05)))
        size = int((sizes[area[:, 1]] - sizes[area[:, 0]]).sum() * 1.03) + 2_000_000  # düşük yakınlıklar ve dizin
        steps = np.diff(area.ravel(), prepend=0).tolist()  # küçük sayılar: dosya kısa kalır
        main_part = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
        view = [round(v, 1) for v in main_part.bounds]  # harita ilk açılışta ülkenin ana parçasını gösterir
        countries.append({"kod": code, "ad": p["NAME_TR"], "ad_en": "Türkiye" if code == "TR" else p["NAME_EN"], "kita": CONTINENTS[p["CONTINENT"]], "boyut": size, "sinir": view, "alan": steps})
    out = ROOT / "kurulum/ulkeler.json"
    rows = ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in countries)
    out.write_text(f'{{"tarih":"{build["tarih"]}","dunya":{build["boyut"]},"ulkeler":[\n{rows}\n]}}\n', "utf-8")
    print(f"\n{len(countries)} ülke, {out.stat().st_size / 1e6:.1f} MB; toplam {sum(c['boyut'] for c in countries) / 1e9:.0f} GB")


if __name__ == "__main__":
    main()
