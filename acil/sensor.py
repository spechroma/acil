"""Hava ve sarsıntı araçlarının sensör sürücüleri (I2C ve seri bağlantı). Gerçek sensörle henüz denenmedi.

Desteklenenler, ucuz ve yaygın olanlar:
  Hava:     BME280 (sıcaklık, nem, basınç; BMP280 nemsiz), I2C 0x76 / 0x77
  Toz:      SPS30 (I2C 0x69), PMS5003 (seri, 9600 baud; varsayılan /dev/serial0, ACIL_TOZ_PORT ile değişir)
  Sarsıntı: ADXL345 (0x53 / 0x1D), ADXL355 (0x1D / 0x53, hassas), MPU6050 ve benzerleri (0x68 / 0x69)
Yazmaçlar üreticilerin belgelerinden alındı; adres çakışan sensörler kimlik yazmacından ayrılır.
"""

from __future__ import annotations

import math
import os
import struct
import time
from dataclasses import dataclass

G = 9.80665


@dataclass
class Weather:
    sicaklik: float | None = None  # °C
    nem: float | None = None  # %
    basinc: float | None = None  # hPa (bulunduğu yerdeki; deniz seviyesine çevrilmez)
    pm1: float | None = None  # µg/m³
    pm25: float | None = None
    pm10: float | None = None


def _s16(lo: int, hi: int) -> int:
    v = lo | hi << 8
    return v - 0x10000 if v & 0x8000 else v


class Bme280:
    """Bosch BME280/BMP280. Ölçüm istenince yapılır (forced mode): sensör ısınmaz, az akım çeker."""

    name = "BME280"

    def __init__(self, bus, address: int):
        self.bus, self.address = bus, address
        chip = bus.read_byte_data(address, 0xD0)
        if chip not in (0x60, 0x58):
            raise OSError(f"{address:#x} BME280 değil ({chip:#x})")
        self.humidity = chip == 0x60
        self.name = "BME280" if self.humidity else "BMP280"
        c = bus.read_i2c_block_data(address, 0x88, 26)
        self.t = (c[0] | c[1] << 8, _s16(c[2], c[3]), _s16(c[4], c[5]))
        self.p = (c[6] | c[7] << 8, *(_s16(c[i], c[i + 1]) for i in range(8, 24, 2)))
        if self.humidity:
            h = bus.read_i2c_block_data(address, 0xE1, 7)
            h4 = (h[3] << 4) | (h[4] & 0x0F)
            h5 = (h[5] << 4) | (h[4] >> 4)
            self.h = (c[25], _s16(h[0], h[1]), h[2], h4 - 0x1000 if h4 & 0x800 else h4, h5 - 0x1000 if h5 & 0x800 else h5,
                      h[6] - 0x100 if h[6] & 0x80 else h[6])
            bus.write_byte_data(address, 0xF2, 0x01)  # nem x1

    def read(self) -> Weather:
        self.bus.write_byte_data(self.address, 0xF4, 0b00100101)  # sıcaklık x1, basınç x1, tek ölçüm
        for _ in range(20):
            time.sleep(0.01)
            if not self.bus.read_byte_data(self.address, 0xF3) & 0x08:
                break
        d = self.bus.read_i2c_block_data(self.address, 0xF7, 8)
        adc_p, adc_t, adc_h = d[0] << 12 | d[1] << 4 | d[2] >> 4, d[3] << 12 | d[4] << 4 | d[5] >> 4, d[6] << 8 | d[7]
        return compensate(self.t, self.p, self.h if self.humidity else None, adc_t, adc_p, adc_h)


def compensate(t, p, h, adc_t: int, adc_p: int, adc_h: int) -> Weather:
    """BME280 belgesindeki kayan noktalı düzeltme formülleri (bölüm 8.1)."""
    t1, t2, t3 = t
    var1 = (adc_t / 16384.0 - t1 / 1024.0) * t2
    var2 = (adc_t / 131072.0 - t1 / 8192.0) ** 2 * t3
    fine = var1 + var2
    temperature = fine / 5120.0
    p1, p2, p3, p4, p5, p6, p7, p8, p9 = p
    var1 = fine / 2.0 - 64000.0
    var2 = var1 * var1 * p6 / 32768.0 + var1 * p5 * 2.0
    var2 = var2 / 4.0 + p4 * 65536.0
    var1 = (p3 * var1 * var1 / 524288.0 + p2 * var1) / 524288.0
    var1 = (1.0 + var1 / 32768.0) * p1
    pressure = None
    if var1:
        pa = (1048576.0 - adc_p - var2 / 4096.0) * 6250.0 / var1
        pa += (p9 * pa * pa / 2147483648.0 + pa * p8 / 32768.0 + p7) / 16.0
        pressure = pa / 100.0
    humidity = None
    if h:
        h1, h2, h3, h4, h5, h6 = h
        x = fine - 76800.0
        x = (adc_h - (h4 * 64.0 + h5 / 16384.0 * x)) * (h2 / 65536.0 * (1.0 + h6 / 67108864.0 * x * (1.0 + h3 / 67108864.0 * x)))
        humidity = min(100.0, max(0.0, x * (1.0 - h1 * x / 524288.0)))
    return Weather(sicaklik=round(temperature, 2), nem=None if humidity is None else round(humidity, 1),
                   basinc=None if pressure is None else round(pressure, 2))


def _crc8(data: bytes) -> int:
    """Sensirion CRC-8 (çokterim 0x31, başlangıç 0xFF)."""
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class Sps30:
    """Sensirion SPS30 toz sensörü, I2C. Ölçüm başlatılınca sürekli ölçer (fan çalışır)."""

    name = "SPS30"
    ADDRESS = 0x69

    def __init__(self, bus, address: int = ADDRESS):
        from smbus2 import i2c_msg

        self.bus, self.address, self._msg = bus, address, i2c_msg
        if self._read(0xD002, 4)[:2] != b"00":  # ürün türü "00080000"
            raise OSError("SPS30 bulunamadı")
        self._write(0x0010, bytes([0x03, 0x00]))  # büyük-endian kayan noktalı çıktı

    def _write(self, pointer: int, data: bytes = b"") -> None:
        payload = bytes([pointer >> 8, pointer & 0xFF])
        for i in range(0, len(data), 2):
            payload += data[i:i + 2] + bytes([_crc8(data[i:i + 2])])
        self.bus.i2c_rdwr(self._msg.write(self.address, payload))

    def _read(self, pointer: int, words: int) -> bytes:
        self.bus.i2c_rdwr(self._msg.write(self.address, [pointer >> 8, pointer & 0xFF]))
        time.sleep(0.005)
        msg = self._msg.read(self.address, words * 3)
        self.bus.i2c_rdwr(msg)
        raw, out = bytes(msg), b""
        for i in range(0, len(raw), 3):
            if _crc8(raw[i:i + 2]) != raw[i + 2]:
                raise OSError("SPS30 sağlama hatası")
            out += raw[i:i + 2]
        return out

    def read(self) -> Weather:
        if not self._read(0x0202, 1)[1]:
            raise OSError("SPS30 ölçümü hazır değil")
        v = struct.unpack(">10f", self._read(0x0300, 20))
        return Weather(pm1=round(v[0], 1), pm25=round(v[1], 1), pm10=round(v[3], 1))


def pms_frame(raw: bytes) -> Weather | None:
    """PMS5003 çerçevesi: 0x42 0x4D, uzunluk 28, 13 veri, sağlama. Ortam (atmosferik) değerleri kullanılır."""
    at = raw.find(b"\x42\x4d")
    if at < 0 or len(raw) < at + 32:
        return None
    frame = raw[at:at + 32]
    words = struct.unpack(">HHHHHHHHHHHHHHHH", frame)
    if words[1] != 28 or sum(frame[:30]) & 0xFFFF != words[15]:
        return None
    return Weather(pm1=float(words[5]), pm25=float(words[6]), pm10=float(words[7]))


class Pms5003:
    """Plantower PMS5003, seri bağlantı. pyserial gerekmez: termios ile 9600 baud ham okuma."""

    name = "PMS5003"

    def __init__(self, port: str):
        import termios

        self.fd = os.open(port, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
        attrs = termios.tcgetattr(self.fd)
        attrs[0] = attrs[1] = attrs[3] = 0  # ham: yankı, satır düzeni, dönüştürme yok
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[4] = attrs[5] = termios.B9600
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        if self.read() is None:
            os.close(self.fd)
            raise OSError(f"{port}: PMS5003 verisi yok")

    def read(self) -> Weather | None:
        data = b""
        end = time.monotonic() + 3  # sensör saniyede bir çerçeve gönderir
        while time.monotonic() < end:
            try:
                data = (data + os.read(self.fd, 256))[-128:]
            except BlockingIOError:
                time.sleep(0.05)
                continue
            at = len(data) - 32
            while at >= 0:  # en yeni tam çerçeve
                if data[at:at + 2] == b"\x42\x4d" and (found := pms_frame(data[at:])):
                    return found
                at -= 1
        return None


class Accelerometer:
    name = ""
    rate = 100  # Hz

    def read(self) -> tuple[float, float, float]:
        """İvme, g cinsinden."""
        raise NotImplementedError


class Adxl345(Accelerometer):
    name = "ADXL345"

    def __init__(self, bus, address: int):
        if bus.read_byte_data(address, 0x00) != 0xE5:
            raise OSError("ADXL345 değil")
        self.bus, self.address = bus, address
        bus.write_byte_data(address, 0x2C, 0x0A)  # 100 Hz
        bus.write_byte_data(address, 0x31, 0x08)  # tam çözünürlük, ±2 g
        bus.write_byte_data(address, 0x2D, 0x08)  # ölçüm

    def read(self):
        d = self.bus.read_i2c_block_data(self.address, 0x32, 6)
        return tuple(_s16(d[i], d[i + 1]) * 0.0039 for i in (0, 2, 4))


class Adxl355(Accelerometer):
    """Düşük gürültülü ADXL355 (deprem ölçüm ağlarında kullanılan türden). ±2 g, 125 Hz."""

    name = "ADXL355"
    rate = 125

    def __init__(self, bus, address: int):
        if bus.read_byte_data(address, 0x00) != 0xAD or bus.read_byte_data(address, 0x02) != 0xED:
            raise OSError("ADXL355 değil")
        self.bus, self.address = bus, address
        bus.write_byte_data(address, 0x2C, 0x81)  # ±2 g
        bus.write_byte_data(address, 0x28, 0x05)  # 125 Hz
        bus.write_byte_data(address, 0x2D, 0x00)  # ölçüm

    def read(self):
        d = self.bus.read_i2c_block_data(self.address, 0x08, 9)
        out = []
        for i in (0, 3, 6):
            v = d[i] << 12 | d[i + 1] << 4 | d[i + 2] >> 4
            out.append((v - 0x100000 if v & 0x80000 else v) / 256000.0)
        return tuple(out)


class Mpu6050(Accelerometer):
    name = "MPU6050"
    KNOWN = {0x68: "MPU6050", 0x70: "MPU6500", 0x71: "MPU9250", 0x73: "MPU9255", 0x98: "MPU6050"}

    def __init__(self, bus, address: int):
        who = bus.read_byte_data(address, 0x75)
        if who not in self.KNOWN:
            raise OSError("MPU6050 değil")
        self.name = self.KNOWN[who]
        self.bus, self.address = bus, address
        bus.write_byte_data(address, 0x6B, 0x00)  # uyandır
        bus.write_byte_data(address, 0x1A, 0x03)  # 44 Hz alçak geçiren süzgeç
        bus.write_byte_data(address, 0x1C, 0x00)  # ±2 g

    def read(self):
        d = self.bus.read_i2c_block_data(self.address, 0x3B, 6)
        return tuple(_s16(d[i + 1], d[i]) / 16384.0 for i in (0, 2, 4))


def _try(factory, *args):
    try:
        return factory(*args)
    except (OSError, ValueError):
        return None


def find(bus, toz_port: str | None = None, serial: bool = True) -> dict:
    """Takılı sensörleri bulur: {"hava": Bme280|None, "toz": Sps30|Pms5003|None, "ivme": Accelerometer|None}."""
    found = {"hava": None, "toz": None, "ivme": None}
    if bus is not None:
        found["hava"] = next(filter(None, (_try(Bme280, bus, a) for a in (0x76, 0x77))), None)
        for address in (0x1D, 0x53):  # ADXL355 ve ADXL345 aynı adresleri kullanır: kimlikten ayrılır
            found["ivme"] = found["ivme"] or _try(Adxl355, bus, address) or _try(Adxl345, bus, address)
        mpu_at = None
        for address in (0x68, 0x69):
            if not found["ivme"] and (m := _try(Mpu6050, bus, address)):
                found["ivme"], mpu_at = m, address
        if mpu_at != 0x69:
            found["toz"] = _try(Sps30, bus)
    port = toz_port or os.environ.get("ACIL_TOZ_PORT", "/dev/serial0")
    if serial and not found["toz"] and os.path.exists(port):
        found["toz"] = _try(Pms5003, port)
    return found


# --- Geliştirme ve deneme için sahte sensörler ---
class MockWeather:
    name = "Sahte BME280 + toz"

    def __init__(self, clock=time.time):
        self.clock = clock

    def read(self) -> Weather:
        day = self.clock() / 86400 * 2 * math.pi
        return Weather(sicaklik=round(18 + 6 * math.sin(day), 2), nem=round(55 - 15 * math.sin(day), 1),
                       basinc=round(1008 + 4 * math.sin(day / 3), 2), pm1=6.0, pm25=round(11 + 8 * math.sin(day * 2) ** 2, 1),
                       pm10=round(20 + 10 * math.sin(day * 2) ** 2, 1))


class MockAccelerometer(Accelerometer):
    """Masada duran cihaz: yerçekimi ve küçük gürültü. shake() çağrılınca birkaç saniyelik sarsıntı ekler."""

    name = "Sahte ivmeölçer"

    def __init__(self, seed: int = 1):
        import random

        self.random = random.Random(seed)
        self.left = 0
        self.n = 0

    def shake(self, seconds: float = 6) -> None:
        self.left = int(seconds * self.rate)

    def read(self):
        self.n += 1
        noise = lambda: self.random.gauss(0, 0.0015)
        if self.left:
            self.left -= 1
            k = 0.08 * math.sin(self.n / self.rate * 2 * math.pi * 2.5) * min(1, self.left / 100)
            return (k + noise(), 0.6 * k + noise(), 1 + noise())
        return (noise(), noise(), 1 + noise())
