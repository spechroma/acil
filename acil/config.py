import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    # "mock": masaüstü geliştirme (hiçbir zaman gerçek kapatma yapmaz), "pi": UPS kartlı Raspberry Pi, "pc": UPS kartı olmayan, prize takılı cihaz
    device: str = field(default_factory=lambda: os.environ.get("ACIL_DEVICE", "mock"))
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("ACIL_DATA", ROOT / "var"))
    )
    content_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("ACIL_CONTENT", ROOT / "icerik"))
    )
    web_dir: Path = ROOT / "web"
    guide_file: Path = ROOT / "rehber/rehber.md"
    kiwix_port: int = field(
        default_factory=lambda: int(os.environ.get("ACIL_KIWIX_PORT", "8081"))
    )
    # Sesli okuma: Piper'ın sanal ortamı ve sesleri (sistem/araclar/sesli-okuma/kur.sh kurar).
    piper_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("ACIL_PIPER", "/opt/acil-araclar/piper"))
    )
    # Misafir paneli kayıt formu isteklerini cihaz paneline bu porttan iletir.
    panel_port: int = field(
        default_factory=lambda: int(os.environ.get("ACIL_PANEL_PORT", "8080"))
    )
    # Güncelleme: sunucunun adresi (boşsa yalnız USB bellekle). Yayın yeri henüz seçilmedi.
    update_url: str = field(default_factory=lambda: os.environ.get("ACIL_GUNCELLEME", ""))
    # Sistem kökü: kurulu sürüm, güncellemenin önceki sürüm kopyası ve durum dosyası buna göre okunur.
    # Geliştirmede veri klasöründe sahte bir kök kullanılır.
    system_root: Path | None = None
    model_port: int = field(
        default_factory=lambda: int(os.environ.get("ACIL_MODEL_PORT", "8082"))
    )

    def __post_init__(self):
        if self.system_root is None:
            self.system_root = Path("/") if self.device != "mock" else self.data_dir / "sahte-kok"
