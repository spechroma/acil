"""Waveshare UPS HAT (E) sürücüsü.

Yazmaçlar üreticinin belgesi ve örnek koduyla karşılaştırıldı; gerçek kartta henüz denenmedi.
https://www.waveshare.com/wiki/UPS_HAT_(E)_Register

Gücü kesme komutu burada değildir: dosyalar kapandıktan sonra sistem/guc-kes betiği gönderir.
"""

from .battery import Reading

ADDRESS = 0x2D
IDENTITY = 0x0A  # 0x00 yazmacının sabit değeri
VBUS_PRESENT = 4000  # mV
# Type-C çift yönlüdür: kart telefonu beslerken de bu uçta gerilim görülebilir. Pil belirgin biçimde
# boşalıyorsa "şarja takılı" sayılmaz; sayılsaydı düşük pilde kapanış iptal olurdu.
DISCHARGING = -100  # mA


def _word(data, at: int) -> int:
    return data[at] | data[at + 1] << 8


def _signed(value: int) -> int:
    return value - 0x10000 if value & 0x8000 else value


class UpsHat:
    def __init__(self, bus=None):
        self._bus = bus
        self._checked = False

    def _read(self, register: int, length: int) -> list[int]:
        if self._bus is None:
            from smbus2 import SMBus  # yalnız cihazda gerekir

            self._bus = SMBus(1)
        data = self._bus.read_i2c_block_data(ADDRESS, register, length)
        if len(data) != length:
            raise OSError(f"Pil kartı eksik veri gönderdi: {register:#04x}")
        return data

    def read(self) -> Reading:
        if not self._checked:
            if self._read(0x00, 1)[0] != IDENTITY:
                raise OSError("0x2D adresindeki aygıt UPS HAT (E) değil")
            self._checked = True
        vbus = _word(self._read(0x10, 2), 0)
        pack = self._read(0x20, 4)
        cells = self._read(0x30, 8)
        voltage, current = _word(pack, 0), _signed(_word(pack, 2))
        cell_mv = [_word(cells, i) for i in range(0, 8, 2)]
        if not 8000 <= voltage <= 18000 or not all(1500 <= c <= 4500 for c in cell_mv):
            # Bozuk okuma "pil boş" sayılmaz. Hücre takılı değilse de buraya düşer.
            raise OSError(f"Pil kartı olanaksız değer gönderdi: {voltage} mV, hücreler {cell_mv}")
        return Reading(voltage / 1000, current / 1000, vbus >= VBUS_PRESENT and current > DISCHARGING,
                       tuple(c / 1000 for c in cell_mv))
