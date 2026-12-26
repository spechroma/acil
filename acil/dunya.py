"""Dünya haritasından (Protomaps günlük PMTiles dosyası) seçilen ülkeyi keser.

Yalnız gereken parçalar HTTP aralık istekleriyle iner. Çıktının düzeni baştan bellidir: dosyanın başı ve dizini
yazılır, karolar sırayla eklenir; bu yüzden yarıda kalan iş dosyanın boyundan sürer.
Biçim: https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md
"""

from __future__ import annotations

import gzip
import struct
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np

BUILDS = "https://build-metadata.protomaps.dev/builds.json"
HOST = "https://build.protomaps.com"
CELL_ZOOM = 11  # ülke alanları bu yakınlıktaki karolarla tanımlı (kurulum/ulkeler.json)
MAX_ZOOM = 15
BASE_ZOOM = 6  # her kurulumda bütün dünya bu yakınlığa kadar görünür
GAP = 128 << 10  # aradaki boşluk bundan küçükse iki parça tek istekle iner
SPAN = 8 << 20
FIELDS = struct.Struct("<8s11Q6B4iB2i")


def first_id(zoom: int) -> int:
    """Bir yakınlığın ilk karo numarası; numaralar bütün yakınlıklarda art arda gider."""
    return (4**zoom - 1) // 3


def hilbert(x: np.ndarray, y: np.ndarray, zoom: int) -> np.ndarray:
    """Karo konumunun o yakınlıktaki Hilbert sırası."""
    x, y = x.astype(np.int64), y.astype(np.int64)
    d = np.zeros_like(x)
    s = 1 << zoom >> 1
    while s:
        rx, ry = (x & s) > 0, (y & s) > 0
        d += s * s * ((3 * rx) ^ ry)
        flip = ~ry & rx
        x, y = np.where(flip, s - 1 - (x & (s - 1)), x & (s - 1)), np.where(flip, s - 1 - (y & (s - 1)), y & (s - 1))
        x, y = np.where(ry, x, y), np.where(ry, y, x)
        s >>= 1
    return d


def merge(ranges: np.ndarray) -> np.ndarray:
    """[başlangıç, bitiş) aralıklarını sıralar ve birleştirir."""
    ranges = ranges[np.argsort(ranges[:, 0], kind="stable")]
    ends = np.maximum.accumulate(ranges[:, 1])
    new = np.ones(len(ranges), bool)
    new[1:] = ranges[1:, 0] > ends[:-1]
    starts = np.flatnonzero(new)
    return np.column_stack([ranges[starts, 0], ends[np.append(starts[1:], len(ranges)) - 1]])


def tile_ranges(cells: np.ndarray, max_zoom: int = MAX_ZOOM) -> np.ndarray:
    """CELL_ZOOM hücre aralıklarının 0..max_zoom arasındaki bütün karo numaraları."""
    parts = []
    for zoom in range(max_zoom + 1):
        shift = 2 * abs(zoom - CELL_ZOOM)
        if zoom >= CELL_ZOOM:
            part = cells << shift
        else:
            part = np.column_stack([cells[:, 0] >> shift, ((cells[:, 1] - 1) >> shift) + 1])
        parts.append(part + first_id(zoom))
    return merge(np.concatenate(parts))


def country_ranges(steps: list[int] | None) -> np.ndarray:
    """ulkeler.json'daki "alan" kaydından; kayıt yoksa bütün dünya, kaba."""
    if steps:
        return tile_ranges(np.cumsum(steps, dtype=np.int64).reshape(-1, 2))
    return np.array([[0, first_id(BASE_ZOOM + 1)]], np.int64)


# --- Dizin okuma ve yazma ---
def read_varints(data: bytes) -> np.ndarray:
    raw = np.frombuffer(data, np.uint8)
    ends = np.flatnonzero(raw < 128)
    starts = np.empty_like(ends)
    starts[:1], starts[1:] = 0, ends[:-1] + 1
    place = np.arange(len(raw)) - np.repeat(starts, ends - starts + 1)
    return np.add.reduceat((raw & 127).astype(np.int64) << (7 * place), starts)


def write_varints(values: np.ndarray) -> bytes:
    values = values.astype(np.uint64)
    size = np.ones(len(values), np.int64)
    for n in range(1, 10):
        size += values >= np.uint64(1 << 7 * n)
    starts = np.cumsum(size) - size
    place = np.arange(int(size.sum())) - np.repeat(starts, size)
    out = (np.repeat(values, size) >> (7 * place).astype(np.uint64)).astype(np.uint8) & 127
    out[place < np.repeat(size, size) - 1] |= 128
    return out.tobytes()


def read_directory(data: bytes) -> np.ndarray:
    """Satırlar: karo numarası, tekrar, uzunluk, konum."""
    values = read_varints(gzip.decompress(data))
    n = int(values[0])
    ids, runs, lengths, raw = np.cumsum(values[1:n + 1]), values[n + 1:2 * n + 1], values[2 * n + 1:3 * n + 1], values[3 * n + 1:4 * n + 1]
    # 0: bir öncekinin bittiği yer. Son açık konumdan bu yana geçen uzunluk eklenir.
    before = np.cumsum(lengths) - lengths
    known = np.maximum.accumulate(np.where(raw > 0, np.arange(n), 0))
    return np.column_stack([ids, runs, lengths, raw[known] - 1 + before - before[known]])


def write_directory(entries: np.ndarray) -> bytes:
    ids, runs, lengths, offsets = entries.T
    raw = offsets + 1
    raw[1:][offsets[1:] == offsets[:-1] + lengths[:-1]] = 0
    body = np.concatenate([[len(ids)], np.diff(ids, prepend=0), runs, lengths, raw])
    return gzip.compress(write_varints(body), 6, mtime=0)


def clip(entries: np.ndarray, ranges: np.ndarray) -> np.ndarray:
    """Kayıtların yalnız istenen aralıklara düşen kısmı."""
    start, end = entries[:, 0], entries[:, 0] + entries[:, 1]
    low = np.searchsorted(ranges[:, 1], start, "right")
    count = np.searchsorted(ranges[:, 0], end, "left") - low
    count = np.maximum(count, 0)
    row = np.repeat(np.arange(len(entries)), count)
    hit = ranges[np.repeat(low, count) + np.arange(len(row)) - np.repeat(np.cumsum(count) - count, count)]
    first = np.maximum(start[row], hit[:, 0])
    return np.column_stack([first, np.minimum(end[row], hit[:, 1]) - first, entries[row, 2], entries[row, 3]])


class Source:
    """Uzaktaki dünya dosyası."""

    def __init__(self, web: httpx.Client, url: str):
        self.web, self.url = web, url
        self.head = self.read(0, 16384)
        magic, *fields = FIELDS.unpack(self.head[:FIELDS.size])
        if magic != b"PMTiles\x03" or fields[12] != 2:
            raise ValueError("Harita dosyasının biçimi tanınmadı.")
        self.root_at, self.root_size, self.meta_at, self.meta_size, self.leaf_at, self.leaf_size, self.data_at, self.data_size = fields[:8]

    def read(self, start: int, size: int) -> bytes:
        for attempt in range(4):
            try:
                answer = self.web.get(self.url, headers={"Range": f"bytes={start}-{start + size - 1}"})
                answer.raise_for_status()
                if answer.status_code != 206 or len(answer.content) != size:
                    raise httpx.TransportError("eksik yanıt")
                return answer.content
            except httpx.TransportError:
                if attempt == 3:
                    raise
        raise AssertionError

    def entries(self, ranges: np.ndarray, stopped=lambda: False) -> np.ndarray:
        root = read_directory(self.head[self.root_at:self.root_at + self.root_size])
        found, level = [], root
        while len(level):
            tiles = level[level[:, 1] > 0]
            found.append(clip(tiles, ranges))
            leaves = level[:, 1] == 0
            ends = np.append(level[1:, 0], np.iinfo(np.int64).max)
            spans = np.column_stack([level[:, 0], ends])[leaves]
            touched = np.searchsorted(ranges[:, 1], spans[:, 0], "right") < np.searchsorted(ranges[:, 0], spans[:, 1], "left")
            wanted = level[leaves][touched]
            parts = [read_directory(blob) for blob in fetch(self, self.leaf_at, wanted[:, 3], wanted[:, 2], stopped, split=True)]
            level = np.concatenate(parts) if parts else level[:0]
        rows = np.concatenate(found)
        return rows[np.argsort(rows[:, 0], kind="stable")]


def fetch(source: Source, base: int, offsets, lengths, stopped, split=False):
    """Konuma göre sıralı parçaları indirir. Yakın olanlar tek istekte birleşir; dört istek birlikte gider."""
    if not len(offsets):
        return
    ends = offsets + lengths
    jobs, first = [], 0
    for i in range(1, len(offsets) + 1):
        if i == len(offsets) or offsets[i] - ends[i - 1] > GAP or ends[i - 1] - offsets[first] >= SPAN:
            jobs.append((first, i))
            first = i

    def load(job):
        a, b = job
        start = int(offsets[a])
        data = source.read(base + start, int(ends[b - 1]) - start)
        if not split and int(lengths[a:b].sum()) == len(data):
            return [data]
        pieces = [data[int(o) - start:int(o) - start + int(n)] for o, n in zip(offsets[a:b], lengths[a:b])]
        return pieces if split else [b"".join(pieces)]

    with ThreadPoolExecutor(4) as pool:
        waiting, rest = deque(), iter(jobs)
        try:
            while True:
                while len(waiting) < 8 and (job := next(rest, None)):
                    waiting.append(pool.submit(load, job))
                if not waiting or stopped():
                    return
                yield from waiting.popleft().result()
        finally:
            for future in waiting:
                future.cancel()


@dataclass
class Plan:
    head: bytes  # başlık, dizin ve bilgi: karolardan önceki her şey
    offsets: np.ndarray  # kaynaktaki karolar, konuma göre sıralı
    lengths: np.ndarray

    @property
    def size(self) -> int:
        return len(self.head) + int(self.lengths.sum())


def make_plan(source: Source, ranges: np.ndarray, stopped=lambda: False, bounds=(-180, -85, 180, 85)) -> Plan:
    rows = source.entries(ranges, stopped)
    offsets, index, inverse = np.unique(rows[:, 3], return_index=True, return_inverse=True)
    lengths = rows[index, 2]
    moved = rows.copy()
    moved[:, 3] = (np.cumsum(lengths) - lengths)[inverse]
    leaf_rows = 4096
    while True:
        leaves, root, at = [], [], 0
        for i in range(0, len(moved), leaf_rows):
            blob = write_directory(moved[i:i + leaf_rows].copy())
            root.append([moved[i, 0], 0, len(blob), at])
            leaves.append(blob)
            at += len(blob)
        top = write_directory(np.array(root, np.int64))
        if len(top) <= 16384 - FIELDS.size:
            break
        leaf_rows *= 2
    meta = source.read(source.meta_at, source.meta_size)
    leaf = b"".join(leaves)
    meta_at = FIELDS.size + len(top)
    data_at = meta_at + len(meta) + len(leaf)
    header = FIELDS.pack(b"PMTiles\x03", FIELDS.size, len(top), meta_at, len(meta), meta_at + len(meta), len(leaf), data_at, int(lengths.sum()),
                         int(moved[:, 1].sum()), len(moved), len(offsets), 1, 2, 2, 1, 0, MAX_ZOOM, *(int(v * 1e7) for v in bounds), 0, 0, 0)
    return Plan(header + top + meta + leaf, offsets, lengths)


def extract(source: Source, plan: Plan, part: Path, stopped, progress) -> bool:
    """Planı `part` dosyasına yazar. Durdurulursa False döner; yeniden çağrılınca kaldığı yerden sürer."""
    have = part.stat().st_size if part.is_file() else 0
    if have < len(plan.head) or have > plan.size or not part.open("rb").read(len(plan.head)) == plan.head:
        part.write_bytes(plan.head)
        have = len(plan.head)
    ends = len(plan.head) + np.cumsum(plan.lengths)
    done = int(np.searchsorted(ends, have, "right"))  # tam yazılmış karolar
    start = int(ends[done - 1]) if done else len(plan.head)
    with part.open("r+b") as out:
        out.truncate(start)
        out.seek(start)
        progress(start)
        for data in fetch(source, source.data_at, plan.offsets[done:], plan.lengths[done:], stopped):
            out.write(data)
            progress(out.tell())
        out.flush()
    return part.stat().st_size == plan.size


def latest_build(web: httpx.Client) -> dict:
    """Kullanılacak dünya dosyası: url, boyut, tarih, md5 (base64).

    Pazartesi dosyaları bir ay, diğerleri bir hafta saklanır: yarım kalan indirme sürebilsin diye en yeni pazartesi seçilir.
    """
    builds = web.get(BUILDS).raise_for_status().json()
    mondays = [b for b in builds if datetime.strptime(b["key"][:8], "%Y%m%d").weekday() == 0]
    newest = max(mondays or builds, key=lambda b: b["key"])
    day = newest["key"][:8]
    return {"url": f"{HOST}/{newest['key']}", "boyut": newest["size"], "md5": newest["md5sum"], "tarih": f"{day[:4]}-{day[4:6]}-{day[6:]}"}
