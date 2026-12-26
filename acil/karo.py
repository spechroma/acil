"""Cihazdaki harita dosyalarından karo okur. Birden çok ülke dosyası tek harita gibi davranır."""

from __future__ import annotations

import gzip
import json
import logging
import struct
import threading
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("acil")
BASE = "temel"  # bütün dünya, kaba: ülke dosyalarında olmayan karolar için


def tile_id(zoom: int, x: int, y: int) -> int:
    number = (4**zoom - 1) // 3
    s = 1 << zoom >> 1
    while s:
        rx, ry = int(x & s > 0), int(y & s > 0)
        number += s * s * ((3 * rx) ^ ry)
        x, y = x & (s - 1), y & (s - 1)
        if not ry:
            if rx:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        s >>= 1
    return number


def read_directory(data: bytes) -> tuple[list[int], list[tuple[int, int, int]]]:
    """Karo numaraları ve her biri için (tekrar, uzunluk, konum)."""
    values, value, shift = [], 0, 0
    for byte in gzip.decompress(data):
        value |= (byte & 127) << shift
        if byte < 128:
            values.append(value)
            value = shift = 0
        else:
            shift += 7
    n = values[0]
    ids, last = [], 0
    for step in values[1:n + 1]:
        last += step
        ids.append(last)
    rows, end = [], 0
    for run, length, raw in zip(values[n + 1:2 * n + 1], values[2 * n + 1:3 * n + 1], values[3 * n + 1:4 * n + 1]):
        at = raw - 1 if raw else end
        rows.append((run, length, at))
        end = at + length
    return ids, rows


class MapFile:
    def __init__(self, path: Path):
        self.name = path.stem
        self._file = path.open("rb")
        self._lock = threading.Lock()
        magic, *f = struct.unpack("<8s11Q6B4iB2i", self._file.read(127))
        if magic != b"PMTiles\x03" or f[12] != 2:
            raise ValueError("harita biçimi tanınmadı")
        self._root, meta, self._leaf, self._data = f[0:2], f[2:4], f[4], f[6]
        if path.stat().st_size < f[6] + f[7]:
            raise ValueError("harita dosyası eksik")
        self.bounds = [v / 1e7 for v in f[17:21]]
        info = json.loads(gzip.decompress(self._read(*meta)))
        self.date = str(info.get("planetiler:osm:osmosisreplicationtime", ""))[:10] or None
        self._directory = lru_cache(16)(lambda at, size: read_directory(self._read(at, size)))

    def _read(self, at: int, size: int) -> bytes:
        with self._lock:
            self._file.seek(at)
            return self._file.read(size)

    def tile(self, number: int) -> bytes | None:
        at, size = self._root
        for _ in range(4):
            ids, rows = self._directory(at, size)
            i = bisect_right(ids, number) - 1
            if i < 0:
                return None
            run, length, offset = rows[i]
            if run:
                return self._read(self._data + offset, length) if number < ids[i] + run else None
            at, size = self._leaf + offset, length
        return None


class Tiles:
    def __init__(self, folder: Path):
        self.files: list[MapFile] = []
        for path in sorted(folder.glob("*.pmtiles"), key=lambda p: (p.stem == BASE, p.stem)):
            try:
                self.files.append(MapFile(path))
            except (OSError, ValueError, struct.error) as error:
                log.error("%s açılamadı: %s", path.name, error)

    def tile(self, zoom: int, x: int, y: int) -> bytes | None:
        number = tile_id(zoom, x, y)
        return next((data for f in self.files if (data := f.tile(number))), None)

    def info(self) -> dict:
        """bounds: kurulu ülkelerin hepsini içeren alan; harita ona açılır."""
        corners = list(zip(*(f.bounds for f in self.files if f.name != BASE)))
        return {"available": bool(self.files), "date": min((f.date for f in self.files if f.date), default=None),
                "bounds": [min(corners[0]), min(corners[1]), max(corners[2]), max(corners[3])] if corners else None}
