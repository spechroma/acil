"""Hava ölçümü ve sarsıntı kaydı: sensörleri okuyan servis (acil-sensor.service) ve panelin okuduğu kayıtlar.

Hava: dakikada bir okunur, 5 dakikalık ortalama hava.db'ye yazılır (90 gün). 3 saatte 3 hPa'dan çok basınç
düşüşü "hava bozabilir" uyarısıdır (meteorolojide kullanılan basınç eğilimi kuralı).
Sarsıntı: ivmeölçer saniyede 100 kez okunur. Yerçekimi ayrılır, kısa/uzun süreli ortalama oranı (STA/LTA) yükselince
kayıt başlar; 5 saniye öncesiyle birlikte en çok 2 dakika saklanır (sarsinti.db). Erken uyarı vermez: cihaz
sarsıntıyı ancak kendisi sallanınca görür. Tek sensör ve masada duran cihaz: şiddet yaklaşıktır.
"""

from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import threading
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path

from .sensor import G, Weather

log = logging.getLogger("acil")

STEP = 300  # sn, kayıt aralığı
KEEP_DAYS = 90
FALL_3H = 3.0  # hPa
STATUS = "sensor-durum.json"
FIELDS = ("sicaklik", "nem", "basinc", "pm1", "pm25", "pm10")

# PM2.5 ve PM10 için ABD Çevre Koruma Ajansı'nın hava kalitesi dilimleri (24 saatlik ortalamaya göre tanımlıdır).
PM25 = ((12.0, "İyi"), (35.4, "Orta"), (55.4, "Hassas kişiler için sağlıksız"), (150.4, "Sağlıksız"), (250.4, "Çok sağlıksız"))
PM10 = ((54, "İyi"), (154, "Orta"), (254, "Hassas kişiler için sağlıksız"), (354, "Sağlıksız"), (424, "Çok sağlıksız"))


def quality(pm25: float | None, pm10: float | None) -> str | None:
    levels = [label for value, table in ((pm25, PM25), (pm10, PM10)) if value is not None
              for label in [next((name for limit, name in table if value <= limit), "Tehlikeli")]]
    order = [name for _, name in PM25] + ["Tehlikeli"]
    return max(levels, key=order.index) if levels else None


def _db(path: Path, schema: str) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, check_same_thread=False, timeout=5)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(schema)
    return db


class Hava:
    def __init__(self, path: Path):
        self.db = _db(path, "CREATE TABLE IF NOT EXISTS hava (zaman INTEGER PRIMARY KEY, sicaklik REAL, nem REAL, basinc REAL, pm1 REAL, pm25 REAL, pm10 REAL);")
        self._lock = threading.Lock()

    def add(self, when: float, readings: list[Weather]) -> None:
        """Bir aralığın okumalarının ortalaması; eksik değerler ortalamaya girmez."""
        row = {}
        for name in FIELDS:
            values = [getattr(r, name) for r in readings if getattr(r, name) is not None]
            row[name] = round(sum(values) / len(values), 2) if values else None
        if not any(v is not None for v in row.values()):
            return
        with self._lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO hava VALUES (?,?,?,?,?,?,?)", (int(when), *(row[n] for n in FIELDS)))
            self.db.execute("DELETE FROM hava WHERE zaman < ?", (int(when - KEEP_DAYS * 86400),))

    def series(self, since: float) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM hava WHERE zaman >= ? ORDER BY zaman", (int(since),)).fetchall()
        return [dict(zip(("zaman", *FIELDS), r)) for r in rows]

    def summary(self, now: float, days: float = 1) -> dict:
        rows = self.series(now - max(days, 1) * 86400)
        last = rows[-1] if rows and rows[-1]["zaman"] >= now - 3 * STEP else None
        old = [r for r in rows if r["basinc"] is not None and now - 3.5 * 3600 <= r["zaman"] <= now - 2.5 * 3600]
        then = min(old, key=lambda r: abs(r["zaman"] - (last["zaman"] - 3 * 3600)), default=None) if last else None
        change = round(last["basinc"] - then["basinc"], 1) if then and last["basinc"] is not None else None
        day = [r for r in rows if r["zaman"] >= now - 86400]
        avg = lambda k: (lambda v: round(sum(v) / len(v), 1) if v else None)([r[k] for r in day if r[k] is not None])
        return {
            "son": last,
            "seri": [r for r in rows if r["zaman"] >= now - days * 86400],
            "basinc_3s": change,
            "uyari": "dusus" if change is not None and change <= -FALL_3H else None,
            "gunluk": {"pm25": avg("pm25"), "pm10": avg("pm10"), "en_dusuk": min((r["sicaklik"] for r in day if r["sicaklik"] is not None), default=None),
                       "en_yuksek": max((r["sicaklik"] for r in day if r["sicaklik"] is not None), default=None)},
            "kalite": quality(avg("pm25"), avg("pm10")),
        }


def intensity(pga: float) -> int:
    """Yer ivmesinden (m/s²) yaklaşık Mercalli şiddeti; Worden ve ark. 2012 bağıntısı."""
    cm = max(pga * 100, 1e-3)
    mmi = 1.78 + 1.55 * math.log10(cm) if math.log10(cm) <= 1.57 else -1.60 + 3.70 * math.log10(cm)
    return int(min(10, max(1, round(mmi))))


class Detector:
    """STA/LTA tetikleyici. feed() her örnekte çağrılır; sarsıntı bitince olayı döndürür."""

    def __init__(self, rate: int = 100, sta: float = 0.5, lta: float = 30.0, on: float = 4.0, off: float = 1.5,
                 min_peak: float = 0.05, min_seconds: float = 1.0, before: float = 5.0, longest: float = 120.0):
        self.rate, self.on, self.off, self.min_peak, self.min_seconds = rate, on, off, min_peak, min_seconds
        self.a_sta, self.a_lta = 1 / (sta * rate), 1 / (lta * rate)
        self.warm = int(lta * rate)
        self.longest = int(longest * rate)
        self.mean = None
        self.sta = self.lta = 0.0
        self.n = 0
        self.before = deque(maxlen=int(before * rate))
        self.event = None
        self.quiet = 0

    def feed(self, when: float, xyz: tuple[float, float, float]) -> dict | None:
        a = [v * G for v in xyz]
        if self.mean is None:
            self.mean = a
        k = 1 / (2 * self.rate)  # yaklaşık 2 saniyelik ortalama: yerçekimi ve yavaş eğilme
        self.mean = [m + k * (v - m) for m, v in zip(self.mean, a)]
        dyn = math.sqrt(sum((v - m) ** 2 for v, m in zip(a, self.mean)))
        self.n += 1
        e = dyn * dyn
        self.sta += self.a_sta * (e - self.sta)
        if self.event is None:
            self.lta += self.a_lta * (e - self.lta)  # olay sürerken uzun ortalama donar
        ratio = self.sta / self.lta if self.lta > 1e-12 else 0.0
        sample = (when, dyn)
        if self.event is None:
            self.before.append(sample)
            if self.n > self.warm and ratio >= self.on:
                # "Güçlü" sayılan örnek: gürültünün belirgin üstü. Süre bunlardan ölçülür, oran yavaş söndüğü için ondan değil.
                self.event = {"baslangic": when, "ornek": list(self.before), "tepe": dyn, "esik": max(self.min_peak / 2, 3 * math.sqrt(self.lta)),
                              "ilk": when, "son": when, "guclu": 1}
                self.quiet = 0
            return None
        ev = self.event
        ev["ornek"].append(sample)
        ev["tepe"] = max(ev["tepe"], dyn)
        if dyn >= ev["esik"]:
            ev["guclu"] += 1
            ev["son"] = when
        self.quiet = self.quiet + 1 if ratio < self.off else 0
        if self.quiet < 2 * self.rate and len(ev["ornek"]) < self.longest:
            return None
        self.event = None
        self.before.clear()
        seconds = ev["son"] - ev["ilk"]
        if ev["tepe"] < self.min_peak or ev["guclu"] < self.min_seconds * self.rate / 2:
            return None  # kapı çarpması, adım: kısa ya da zayıf
        step = max(1, self.rate // 50)  # kayıt saniyede 50 nokta
        wave = [round(max(v for _, v in ev["ornek"][i:i + step]), 4) for i in range(0, len(ev["ornek"]), step)]
        return {"baslangic": ev["baslangic"], "sure": round(seconds, 1), "tepe": round(ev["tepe"], 4),
                "siddet": intensity(ev["tepe"]), "dalga": wave, "aralik": step / self.rate, "once": round(ev["baslangic"] - ev["ornek"][0][0], 2)}


class Sarsinti:
    def __init__(self, path: Path):
        self.db = _db(path, "CREATE TABLE IF NOT EXISTS sarsinti (id INTEGER PRIMARY KEY, baslangic REAL, sure REAL, tepe REAL, siddet INTEGER, sensor TEXT, dalga TEXT);")
        self._lock = threading.Lock()

    def add(self, event: dict, sensor: str) -> None:
        wave = json.dumps({"aralik": event["aralik"], "once": event["once"], "deger": event["dalga"]})
        with self._lock, self.db:
            self.db.execute("INSERT INTO sarsinti (baslangic, sure, tepe, siddet, sensor, dalga) VALUES (?,?,?,?,?,?)",
                            (event["baslangic"], event["sure"], event["tepe"], event["siddet"], sensor, wave))
            self.db.execute("DELETE FROM sarsinti WHERE id NOT IN (SELECT id FROM sarsinti ORDER BY id DESC LIMIT 1000)")

    def list(self) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT id, baslangic, sure, tepe, siddet, sensor FROM sarsinti ORDER BY id DESC LIMIT 200").fetchall()
        return [dict(zip(("id", "baslangic", "sure", "tepe", "siddet", "sensor"), r)) for r in rows]

    def get(self, event_id: int) -> dict | None:
        with self._lock:
            row = self.db.execute("SELECT id, baslangic, sure, tepe, siddet, sensor, dalga FROM sarsinti WHERE id = ?", (event_id,)).fetchone()
        if not row:
            return None
        return {**dict(zip(("id", "baslangic", "sure", "tepe", "siddet", "sensor"), row[:6])), "dalga": json.loads(row[6])}

    def clear(self) -> None:
        with self._lock, self.db:
            self.db.execute("DELETE FROM sarsinti")


def read_status(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / STATUS).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


class Olcum:
    """Sensörleri okuyan iki iş parçacığı. Servis olarak (main) ya da geliştirmede panelin içinde çalışır."""

    def __init__(self, data_dir: Path, finder, want_weather: bool, want_shake: bool, clock=time.time):
        self.data_dir, self.finder, self.clock = data_dir, finder, clock
        self.want_weather, self.want_shake = want_weather, want_shake
        self.hava = Hava(data_dir / "hava.db")
        self.sarsinti = Sarsinti(data_dir / "sarsinti.db")
        self.found = {"hava": None, "toz": None, "ivme": None}
        self.stop = threading.Event()
        self.last = None

    def _status(self) -> None:
        info = {k: (v.name if v else None) for k, v in self.found.items()}
        tmp = self.data_dir / (STATUS + ".tmp")
        tmp.write_text(json.dumps({**info, "zaman": int(self.clock()), "son": self.last and asdict(self.last)}, ensure_ascii=False), "utf-8")
        os.replace(tmp, self.data_dir / STATUS)

    def scan(self) -> None:
        try:
            self.found = self.finder()
        except OSError as error:
            log.error("Sensörler aranamadı: %s", error)
        self._status()

    def weather_loop(self) -> None:
        readings, started = [], self.clock()
        while not self.stop.is_set():
            if not (self.found["hava"] or self.found["toz"]):
                self.scan()  # sonradan takılan sensör de bulunur
            now = self.clock()
            reading = Weather()
            for key in ("hava", "toz"):
                sensor = self.found[key]
                if sensor:
                    try:
                        got = sensor.read()
                        if got:
                            reading = Weather(**{n: getattr(got, n) if getattr(got, n) is not None else getattr(reading, n) for n in FIELDS})
                    except OSError as error:
                        log.warning("%s okunamadı: %s", sensor.name, error)
            if any(getattr(reading, n) is not None for n in FIELDS):
                readings.append(reading)
                self.last = reading
                self._status()
            if now - started >= STEP and readings:
                self.hava.add(started + STEP / 2, readings)
                readings, started = [], now
            self.stop.wait(60)

    def shake_loop(self) -> None:
        while not self.stop.is_set() and not self.found["ivme"]:
            self.scan()
            self.stop.wait(60)
        sensor = self.found["ivme"]
        if not sensor:
            return
        det = Detector(rate=sensor.rate)
        period, fails = 1 / sensor.rate, 0
        nxt = time.monotonic()
        while not self.stop.is_set():
            try:
                event = det.feed(self.clock(), sensor.read())
                fails = 0
            except OSError as error:
                fails += 1
                if fails in (1, 100):
                    log.warning("%s okunamadı: %s", sensor.name, error)
                event = None
            if event:
                self.sarsinti.add(event, sensor.name)
                log.info("Sarsıntı kaydedildi: %.2f m/s², %s sn", event["tepe"], event["sure"])
            nxt += period
            delay = nxt - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                nxt = time.monotonic()  # geride kaldıysa yakalamaya çalışmaz

    def start(self) -> None:
        self.scan()
        if self.want_weather:
            threading.Thread(target=self.weather_loop, daemon=True, name="hava").start()
        if self.want_shake:
            threading.Thread(target=self.shake_loop, daemon=True, name="sarsinti").start()


def main() -> None:
    """acil-sensor.service: kurulumda hava ya da sarsıntı seçildiyse çalışır."""
    from smbus2 import SMBus

    from .sensor import find

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    data_dir = Path(os.environ.get("ACIL_DATA", "/var/lib/acil"))
    content = Path(os.environ.get("ACIL_CONTENT", "/srv/acil/icerik"))
    try:
        chosen = json.loads((content / "kurulum.json").read_text("utf-8")).get("moduller", [])
    except (OSError, ValueError):
        chosen = []
    # Pi'de 1 numaralı veriyolu; başka kartlarda numara değişir (Orange Pi'de 0, 2, 3...): hepsine bakılır.
    numbers = [int(os.environ["ACIL_I2C"])] if os.environ.get("ACIL_I2C") else sorted(
        int(p.name.split("-")[1]) for p in Path("/dev").glob("i2c-*") if p.name.split("-")[1].isdigit())
    buses = []
    for n in sorted(numbers, key=lambda n: n != 1):
        try:
            buses.append(SMBus(n))
        except OSError:
            continue

    def finder():
        found = {"hava": None, "toz": None, "ivme": None}
        for bus in buses:
            for key, sensor in find(bus, serial=False).items():
                found[key] = found[key] or sensor
        if not found["toz"]:  # seri toz sensörü bir kez aranır
            found["toz"] = find(None)["toz"]
        return found

    service = Olcum(data_dir, finder, "hava" in chosen, "sarsinti" in chosen)
    service.start()
    service.stop.wait()


if __name__ == "__main__":
    main()
