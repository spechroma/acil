"""Pil ölçümü, gerilimden kapasite hesabı ve güvenli kapanış mantığı."""

import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from statistics import median

CELLS = 4
PACK_WH = 72.0
# Hücre başına iç direnç (ohm) ve boştaki gerilim eğrisi tipik NMC 21700 değerleridir;
# seçilen hücreyle ölçülüp güncellenecek (plan, Aşama 5).
CELL_RESISTANCE = 0.035
OCV_CURVE = [
    (3.00, 0), (3.30, 5), (3.45, 10), (3.53, 20), (3.59, 30), (3.65, 40),
    (3.72, 50), (3.80, 60), (3.89, 70), (3.98, 80), (4.07, 90), (4.18, 100),
]

WARN_PERCENT = 15
SHUTDOWN_PERCENT = 10
MIN_CELL_VOLTAGE = 3.15  # en zayıf hücre, yük altında; kart üreticisinin örneğindeki sınır
MAX_CELL_SPREAD = 0.15  # V; eski ve yeni hücre karıştırılmış olabilir
CONFIRM_READS = 3
COUNTDOWN_SECONDS = 30


@dataclass
class Reading:
    voltage: float  # paket gerilimi, V
    current: float  # A; negatif = boşalıyor, pozitif = şarj oluyor
    plugged: bool
    cells: tuple[float, ...] = ()  # hücre gerilimleri, ölçülebiliyorsa

    @property
    def lowest(self) -> float:
        return min(self.cells, default=self.voltage / CELLS)


def cell_ocv(reading: Reading) -> float:
    """Akımın yol açtığı gerilim sapmasını çıkararak boştaki hücre gerilimini tahmin eder."""
    return reading.voltage / CELLS - reading.current * CELL_RESISTANCE


def percent_from_ocv(ocv: float) -> float:
    if ocv <= OCV_CURVE[0][0]:
        return 0.0
    for (v0, p0), (v1, p1) in zip(OCV_CURVE, OCV_CURVE[1:]):
        if ocv <= v1:
            return p0 + (p1 - p0) * (ocv - v0) / (v1 - v0)
    return 100.0


def ocv_from_percent(percent: float) -> float:
    percent = max(0.0, min(100.0, percent))
    for (v0, p0), (v1, p1) in zip(OCV_CURVE, OCV_CURVE[1:]):
        if percent <= p1:
            return v0 + (v1 - v0) * (percent - p0) / (p1 - p0)
    return OCV_CURVE[-1][0]


class MockBattery:
    """Geliştirme için sahte pil. Yüzde ve şarj durumu panelden değiştirilebilir."""

    def __init__(self, percent: float = 76.0, load_w: float = 5.0, clock=time.monotonic):
        self.percent = percent
        self.plugged = False
        self.load_w = load_w
        self._clock = clock
        self._last = clock()

    def set(self, percent: float | None = None, plugged: bool | None = None) -> None:
        if percent is not None:
            self.percent = percent
        if plugged is not None:
            self.plugged = plugged

    def read(self) -> Reading:
        now = self._clock()
        hours, self._last = (now - self._last) / 3600, now
        watts = 20.0 if self.plugged else -self.load_w
        self.percent = max(0.0, min(100.0, self.percent + watts * hours / PACK_WH * 100))
        ocv = ocv_from_percent(self.percent)
        current = watts / (ocv * CELLS)
        return Reading((ocv + current * CELL_RESISTANCE) * CELLS, current, self.plugged)


class PowerMonitor:
    """Okumaları süzer; düşük pili doğrulayıp geri sayım sonunda on_shutdown çağırır."""

    def __init__(self, battery, on_shutdown, clock=time.monotonic):
        self.battery = battery
        self.on_shutdown = on_shutdown
        self._clock = clock
        self._readings: deque[Reading] = deque(maxlen=5)
        self._low_count = 0
        self._deadline: float | None = None
        self._fired = False
        self._error = True

    def reset(self) -> None:
        self._readings.clear()
        self._low_count, self._deadline, self._fired = 0, None, False

    def poll(self) -> None:
        try:
            reading = self.battery.read()
        except OSError:
            # Okunamayan pil "boş" sayılmaz; başlamış bir geri sayım ise sürer.
            self._error = True
            reading = None
        else:
            self._error = False
            if self._readings and self._readings[-1].plugged != reading.plugged:
                self._readings.clear()
            self._readings.append(reading)

        if reading is not None:
            if reading.plugged:
                self._low_count, self._deadline, self._fired = 0, None, False
            else:
                low = (
                    self.percent <= SHUTDOWN_PERCENT
                    or reading.lowest < MIN_CELL_VOLTAGE
                )
                self._low_count = self._low_count + 1 if low else 0
                if self._low_count >= CONFIRM_READS and self._deadline is None:
                    self._deadline = self._clock() + COUNTDOWN_SECONDS

        if self._deadline is not None and not self._fired and self._clock() >= self._deadline:
            self._fired = True
            self.on_shutdown()

    @property
    def percent(self) -> float:
        return percent_from_ocv(median(cell_ocv(r) for r in self._readings))

    def status(self) -> dict:
        if not self._readings:
            return {"available": False, "level": "unknown"}
        last = self._readings[-1]
        percent = self.percent
        watts = median(r.voltage * r.current for r in self._readings)
        countdown = None
        if self._deadline is not None:
            countdown = max(0, round(self._deadline - self._clock()))
        if countdown is not None:
            level = "critical"
        elif percent <= WARN_PERCENT and not last.plugged:
            level = "warning"
        else:
            level = "normal"
        hours_left = None
        if not last.plugged and watts < -0.1:
            hours_left = round(
                PACK_WH * max(0, percent - SHUTDOWN_PERCENT) / 100 / -watts, 1
            )
        return {
            "available": not self._error,
            "level": level,
            "percent": round(percent),
            "voltage": round(last.voltage, 2),
            "cell_voltage": round(last.voltage / CELLS, 3),
            "watts": round(abs(watts), 1),
            "plugged": last.plugged,
            "hours_left": hours_left,
            "countdown": countdown,
            "uneven": bool(last.cells) and max(last.cells) - min(last.cells) > MAX_CELL_SPREAD,
        }


class LaptopMonitor:
    """Bilgisayarın kendi pili (/sys/class/power_supply). Masaüstünde pil yoktur; kapatma kararı verilmez."""

    LOW = 5  # %; dizüstü pili kendi yüzdesini ölçer

    def __init__(self, on_shutdown, folder: Path = Path("/sys/class/power_supply"), clock=time.monotonic):
        self.on_shutdown, self._folder, self._clock = on_shutdown, folder, clock
        self._low_count, self._deadline, self._fired, self._status = 0, None, False, {"absent": True, "level": "none"}

    def reset(self) -> None:
        self._low_count, self._deadline, self._fired = 0, None, False

    def _batteries(self) -> list[dict]:
        found = []
        for path in sorted(self._folder.glob("*")):
            def value(name, path=path):
                try:
                    return (path / name).read_text().strip()
                except OSError:
                    return ""
            # Kablosuz fare gibi aygıtların pili de burada görünür (scope: Device).
            if value("type") == "Battery" and value("scope") != "Device" and value("capacity").isdigit():
                number = lambda name: int(value(name) or 0) / 1e6
                volt = number("voltage_now")
                found.append({
                    "percent": int(value("capacity")), "draining": value("status") == "Discharging", "volt": volt,
                    "watts": number("power_now") or number("current_now") * volt,
                    "left": number("energy_now") or number("charge_now") * volt, "full": number("energy_full") or number("charge_full") * volt,
                })
        return found

    def poll(self) -> None:
        cells = self._batteries()
        if not cells:
            self._status = {"absent": True, "level": "none"}
            self.reset()
            return
        full, watts = sum(c["full"] for c in cells), sum(c["watts"] for c in cells)
        left = sum(c["left"] for c in cells)
        percent = round(100 * left / full) if full and all(c["full"] for c in cells) else round(sum(c["percent"] for c in cells) / len(cells))
        draining = any(c["draining"] for c in cells)
        if not draining:
            self.reset()
        else:
            self._low_count = self._low_count + 1 if percent <= self.LOW else 0
            if self._low_count >= CONFIRM_READS and self._deadline is None:
                self._deadline = self._clock() + COUNTDOWN_SECONDS
        if self._deadline is not None and not self._fired and self._clock() >= self._deadline:
            self._fired = True
            self.on_shutdown()
        self._status = {
            "available": True, "percent": min(100, percent), "plugged": not draining, "uneven": False, "cell_voltage": None,
            "level": "critical" if self._deadline is not None else "warning" if draining and percent <= WARN_PERCENT else "normal",
            "voltage": round(cells[0]["volt"], 2), "watts": round(watts, 1), "hours_left": round(left / watts, 1) if draining and watts > 0.5 else None,
            "countdown": None if self._deadline is None else max(0, round(self._deadline - self._clock())),
        }

    def status(self) -> dict:
        return self._status
