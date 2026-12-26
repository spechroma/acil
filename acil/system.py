"""Cihaza dokunan işlemler. Masaüstünde hiçbiri gerçekten uygulanmaz."""

import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger("acil")

HOTSPOT = "acil-erisim"  # NetworkManager bağlantısının adı (sistem/kur.sh oluşturur)
MIN_BRIGHTNESS = 10  # %; ekran tamamen kararırsa kullanıcı geri açamaz


class MockSystem:
    simulated = True

    def __init__(self):
        self.hotspot = False
        self.powered_off = False
        self.brightness = 70

    def set_hotspot(self, enabled: bool) -> None:
        self.hotspot = enabled
        log.warning("Wi-Fi ağı (benzetim): %s", "açık" if enabled else "kapalı")

    def set_brightness(self, percent: int) -> None:
        self.brightness = max(MIN_BRIGHTNESS, min(100, percent))

    def poweroff(self) -> None:
        self.powered_off = True
        log.warning("Cihaz kapanıyor (benzetim)")



def run_command(*command: str, timeout: int = 30) -> str:
    """Komutu çalıştırır; hata olursa OSError verir."""
    try:
        return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout).stdout
    except subprocess.CalledProcessError as error:
        raise OSError(f"{command[0]}: {error.stderr.strip()}") from error
    except subprocess.TimeoutExpired as error:
        raise OSError(f"{command[0]} yanıt vermedi") from error


class PiSystem:
    """Gerçek cihaz. Yetkiler pi/ altındaki polkit ve udev kurallarından gelir."""

    simulated = False

    def __init__(self, run=run_command, backlights: Path = Path("/sys/class/backlight"), clock=time.monotonic):
        self._run = run
        self._backlights = backlights
        self._clock = clock
        self._hotspot = False
        self._asked: float | None = None
        self.powered_off = False

    @property
    def hotspot(self) -> bool:
        # Durum iki saniyede bir sorulur; her seferinde nmcli başlatmak pil harcar.
        if self._asked is None or self._clock() - self._asked > 30:
            self._asked = self._clock()
            try:
                self._hotspot = HOTSPOT in self._run("nmcli", "-g", "NAME", "connection", "show", "--active").splitlines()
            except OSError as error:
                log.error("Wi-Fi durumu okunamadı: %s", error)
        return self._hotspot

    def set_hotspot(self, enabled: bool) -> None:
        self._asked = None  # komut başarısız olsa da gerçek durum yeniden sorulsun
        if enabled:
            self._run("nmcli", "radio", "wifi", "on")
            self._run("nmcli", "connection", "up", HOTSPOT)
        else:
            if self.hotspot:
                self._run("nmcli", "connection", "down", HOTSPOT)
            self._run("nmcli", "radio", "wifi", "off")  # kapalıyken verici de kapansın
        self._asked = None

    def _backlight(self) -> Path | None:
        return next(iter(sorted(self._backlights.glob("*"))), None)

    @property
    def brightness(self) -> int | None:
        light = self._backlight()
        if light is None:
            return None
        try:
            return round(100 * int((light / "brightness").read_text()) / int((light / "max_brightness").read_text()))
        except (OSError, ValueError, ZeroDivisionError):
            return None

    def set_brightness(self, percent: int) -> None:
        light = self._backlight()
        if light is None:
            raise OSError("Ekran parlaklığı denetlenemiyor")
        highest = int((light / "max_brightness").read_text())
        (light / "brightness").write_text(str(max(1, round(highest * max(MIN_BRIGHTNESS, min(100, percent)) / 100))))

    def poweroff(self) -> None:
        self._run("systemctl", "poweroff")
        self.powered_off = True

