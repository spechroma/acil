import gzip
import json
import socket
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from acil.app import create_guest_app
from acil.config import Config
from acil.karo import Tiles, tile_id
from acil.konum import position

np = pytest.importorskip("numpy")
from acil import dunya  # noqa: E402

META = gzip.compress(json.dumps({"planetiler:osm:osmosisreplicationtime": "2026-12-19T00:00:00Z"}).encode())


def world(top=6):
    """Küçük dünya: her karonun içeriği kendi numarası. Yaprak dizinli, kaynak dosyayla aynı düzende."""
    n = dunya.first_id(top + 1)
    tiles = [gzip.compress(b"deniz", mtime=0) if i % 7 == 0 else gzip.compress(str(i).encode(), mtime=0) for i in range(n)]
    body, seen, rows = b"", {}, []
    for i, tile in enumerate(tiles):
        if tile not in seen:
            seen[tile] = len(body)
            body += tile
        rows.append([i, 1, len(tile), seen[tile]])
    leaves, root = b"", []
    for k in range(0, n, 500):
        blob = dunya.write_directory(np.array(rows[k:k + 500]))
        root.append([k, 0, len(blob), len(leaves)])
        leaves += blob
    top_dir = dunya.write_directory(np.array(root))
    start = 16384
    head = dunya.FIELDS.pack(b"PMTiles\x03", 127, len(top_dir), start + len(body), len(META), start + len(body) + len(META), len(leaves), start, len(body),
                             n, n, len(seen), 1, 2, 2, 1, 0, top, 0, 0, 0, 0, 0, 0, 0)
    return (head + top_dir).ljust(start, b"\0") + body + META + leaves


DATA = world()


def serve(request):
    a, b = map(int, request.headers["range"].removeprefix("bytes=").split("-"))
    return httpx.Response(206, content=DATA[a:b + 1])


@pytest.fixture
def source():
    with httpx.Client(transport=httpx.MockTransport(serve)) as web:
        yield dunya.Source(web, "https://ornek/dunya.pmtiles")


def cut(source, tmp_path, name, ranges, **more):
    plan = dunya.make_plan(source, ranges, **more)
    part = tmp_path / f"{name}.pmtiles"
    assert dunya.extract(source, plan, part, lambda: False, lambda n: None)
    return plan, part


def test_hilbert_and_varints_agree_with_the_reader():
    for zoom in (0, 1, 5, 15):
        x, y = np.random.default_rng(zoom).integers(0, 2**zoom, (2, 50))
        got = dunya.hilbert(x, y, zoom) + dunya.first_id(zoom)
        assert got.tolist() == [tile_id(zoom, int(a), int(b)) for a, b in zip(x, y)]
    assert [tile_id(1, *t) for t in ((0, 0), (0, 1), (1, 1), (1, 0))] == [1, 2, 3, 4]  # belirtimdeki sıra
    values = np.array([0, 127, 128, 2**14, 2**40])
    assert dunya.read_varints(dunya.write_varints(values)).tolist() == values.tolist()


def test_cut_files_act_as_one_map(source, tmp_path):
    cut(source, tmp_path, "AA", np.array([[2000, 2100], [3000, 3001]]), bounds=(1, 2, 3, 4))
    cut(source, tmp_path, "temel", np.array([[0, 85]]))
    tiles = Tiles(tmp_path)
    numbers = {tile_id(z, x, y): tiles.tile(z, x, y) for z in range(7) for x in range(2**z) for y in range(2**z)}
    assert {n for n, d in numbers.items() if d} == {*range(85), *range(2000, 2100), 3000}
    for n, data in numbers.items():
        assert data is None or gzip.decompress(data) == (b"deniz" if n % 7 == 0 else str(n).encode())
    assert tiles.info() == {"available": True, "date": "2026-12-19", "bounds": [1, 2, 3, 4]}


def test_interrupted_cut_resumes_and_matches(source, tmp_path, monkeypatch):
    monkeypatch.setattr(dunya, "SPAN", 200)
    plan, whole = cut(source, tmp_path, "tam", np.array([[100, 900]]))
    part, sizes = tmp_path / "yarim", []
    assert not dunya.extract(source, plan, part, lambda: len(sizes) > 5, sizes.append)
    assert len(plan.head) < part.stat().st_size < plan.size == whole.stat().st_size
    with part.open("ab") as f:
        f.write(b"yarim karo")
    assert dunya.extract(source, plan, part, lambda: False, sizes.append) and part.read_bytes() == whole.read_bytes()


def test_country_cells_cover_every_zoom():
    ranges = dunya.tile_ranges(np.array([[5, 7]]))
    size = sum(int(b - a) for a, b in ranges)
    assert size == 12 + sum(2 * 4**k for k in range(5)) - 1  # kaba yakınlıklarda birer karo


def test_bad_file_is_skipped_and_tiles_are_served(source, tmp_path):
    folder = tmp_path / "harita"
    folder.mkdir()
    (folder / "bozuk.pmtiles").write_bytes(b"x" * 500)
    cut(source, folder, "temel", np.array([[0, 85]]))
    c = TestClient(create_guest_app(Config(device="mock", content_dir=tmp_path, kiwix_port=1)))
    answer = c.get("/harita/1/0/0")
    assert answer.content == b"1" and answer.headers["content-encoding"] == "gzip"
    assert [c.get(f"/harita/{t}").status_code for t in ("6/3/3", "1/2/0", "99/0/0", "-1/0/0")] == [404] * 4
    assert c.get("/api/position").status_code == 404  # misafir konumu göremez


def gpsd(*lines):
    server = socket.create_server(("127.0.0.1", 0))

    def run():
        link, _ = server.accept()
        with link:
            link.recv(100)
            link.sendall(b"".join(json.dumps(x).encode() + b"\r\n" for x in lines))
            threading.Event().wait(0.4)
    threading.Thread(target=run, daemon=True).start()
    return server.getsockname()


DEVICE = {"class": "DEVICES", "devices": [{"path": "/dev/ttyACM0"}]}


@pytest.mark.parametrize("lines,state", [
    ([{"class": "DEVICES", "devices": []}], "alici-yok"),
    ([DEVICE, {"class": "TPV", "mode": 1}], "araniyor"),
    ([DEVICE, {"class": "TPV", "mode": 3, "lat": 39.9, "lon": 32.8, "eph": 7.6}], "var"),
])
def test_gps_states(lines, state):
    got = position(gpsd(*lines), 0.3)
    assert got["durum"] == state and (state != "var" or got == {"durum": "var", "lat": 39.9, "lon": 32.8, "hata": 8})


def test_gps_without_service():
    with socket.create_server(("127.0.0.1", 0)) as free:
        address = free.getsockname()
    assert position(address) == {"durum": "yok"}
