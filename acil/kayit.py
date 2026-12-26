"""Yaralı ve kayıp kayıt formu: kişiler, paylaşım ayarı ve telefonlar için parola.

Kayıtlar yalnız cihazda, kendi veritabanında tutulur. Cihaz ekranı her zaman tam yetkilidir.
Wi-Fi'deki telefonlar misafir panelinden gelir; misafir paneli veri klasörünü göremez, isteği
cihaz paneline iletir. Paylaşım "kapali" ise telefonlar hiçbir şey göremez, "parolali" ise
parolayla girer, "acik" ise ağa bağlanan herkes kayıtları görür ve ekler. Silme yalnız cihazdan.
"""

from __future__ import annotations  # Pi'deki Python 3.13: sınıfın list() yöntemi list[dict] yazımını örtüyor

import csv
import hashlib
import hmac
import io
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

DURUMLAR = ("Yaralı", "Kayıp", "Güvende", "Vefat")
PAYLASIM = ("kapali", "parolali", "acik")
FIELDS = ("ad", "durum", "yas", "konum", "aciklama", "iletisim", "bildiren")
MAX_RECORDS = 20_000
FAILS_PER_CLIENT = 5  # bu kadar yanlış paroladan sonra o telefon bir süre bekler
FAILS_IN_TOTAL = 30  # bütün ağdan: çok telefonla deneme de yavaşlar
WAIT_SECONDS = 60


class KisiIn(BaseModel):
    ad: str = Field(min_length=1, max_length=100)
    durum: Literal[DURUMLAR]
    yas: str = Field(default="", max_length=20)
    konum: str = Field(default="", max_length=200)  # nerede bulundu ya da en son nerede görüldü
    aciklama: str = Field(default="", max_length=2000)  # yaralanma, giysi, ayırt edici özellik
    iletisim: str = Field(default="", max_length=200)  # yakını, telefon
    bildiren: str = Field(default="", max_length=100)


class Paylasim(BaseModel):
    paylasim: Literal[PAYLASIM]


class Giris(BaseModel):
    parola: str = Field(max_length=40)
    istemci: str = Field(default="", max_length=64)


EXPORT_HEADERS = {
    "tr": ("Ad soyad", "Durum", "Yaş", "Nerede", "Açıklama", "Yakını ya da iletişim", "Kaydı yapan", "Kayıt zamanı", "Son değişiklik"),
    "en": ("Full name", "Status", "Age", "Where", "Description", "Relative or contact", "Recorded by", "Recorded", "Last change"),
}
EXPORT_STATUS = {"en": dict(zip(DURUMLAR, ("Injured", "Missing", "Safe", "Deceased")))}


def cell(value: str) -> str:
    """Tablo programı = + - @ ile başlayan hücreyi formül sayar; telefondan yazılan metin komut çalıştırmasın."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def to_csv(rows: list[dict], lang: str) -> bytes:
    """Yetkililere verilecek liste: Excel ve LibreOffice Türkçe harfleri doğru açsın diye UTF-8 BOM'lu."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(EXPORT_HEADERS[lang])
    when = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))  # noqa: E731
    for r in sorted(rows, key=lambda r: r["id"]):
        status = EXPORT_STATUS.get(lang, {}).get(r["durum"], r["durum"])
        writer.writerow([cell(v) for v in (r["ad"], status, r["yas"], r["konum"], r["aciklama"], r["iletisim"], r["bildiren"])]
                        + [when(r["olusturma"]), when(r["guncelleme"])])
    return ("\ufeff" + out.getvalue()).encode()


class Locked(Exception):
    """Çok yanlış parola: bir süre beklenmeli."""


def new_password() -> str:
    """Sesle söylenip telefona kolay yazılsın diye 8 rakam."""
    return f"{secrets.randbelow(10**8):08d}"


class Kayit:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS kisiler (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "ad TEXT NOT NULL, durum TEXT NOT NULL, yas TEXT NOT NULL, konum TEXT NOT NULL, "
                "aciklama TEXT NOT NULL, iletisim TEXT NOT NULL, bildiren TEXT NOT NULL, "
                "olusturma REAL NOT NULL, guncelleme REAL NOT NULL)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS ayar (ad TEXT PRIMARY KEY, deger TEXT NOT NULL)")
            # Varsayılan: telefonlarla parolayla paylaşılır. Parola ilk açılışta üretilir.
            for name, value in (("paylasim", "parolali"), ("parola", new_password()), ("gizli", secrets.token_hex(32))):
                db.execute("INSERT OR IGNORE INTO ayar (ad, deger) VALUES (?, ?)", (name, value))
        path.chmod(0o600)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")  # ani güç kesilmesinde kaydedilen kişi kaybolmasın
        return db

    # --- Kişiler ---
    def list(self) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute(f"SELECT id, {', '.join(FIELDS)}, olusturma, guncelleme FROM kisiler ORDER BY guncelleme DESC, id DESC")
            return [dict(r) for r in rows]

    def create(self, kisi: dict) -> dict:
        now = time.time()
        with closing(self._connect()) as db, db:
            if db.execute("SELECT count(*) FROM kisiler").fetchone()[0] >= MAX_RECORDS:
                raise OverflowError("Kayıt sınırına ulaşıldı")
            cur = db.execute(
                f"INSERT INTO kisiler ({', '.join(FIELDS)}, olusturma, guncelleme) "
                f"VALUES ({', '.join(':' + f for f in FIELDS)}, :now, :now)", {**kisi, "now": now},
            )
            return {"id": cur.lastrowid, **kisi, "olusturma": now, "guncelleme": now}

    def update(self, kisi_id: int, kisi: dict) -> dict | None:
        now = time.time()
        with closing(self._connect()) as db, db:
            cur = db.execute(
                f"UPDATE kisiler SET {', '.join(f'{f}=:{f}' for f in FIELDS)}, guncelleme=:now WHERE id=:id",
                {**kisi, "now": now, "id": kisi_id},
            )
            if not cur.rowcount:
                return None
            row = db.execute(f"SELECT id, {', '.join(FIELDS)}, olusturma, guncelleme FROM kisiler WHERE id = ?", (kisi_id,))
            return dict(row.fetchone())

    def delete(self, kisi_id: int) -> bool:
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM kisiler WHERE id = ?", (kisi_id,)).rowcount > 0

    def delete_all(self) -> int:
        with closing(self._connect()) as db, db:
            count = db.execute("DELETE FROM kisiler").rowcount
        with closing(self._connect()) as db:
            db.execute("VACUUM")  # silinen kişisel bilgi dosyada kalmasın
        return count

    # --- Paylaşım ---
    def _get(self, name: str) -> str:
        with closing(self._connect()) as db:
            return db.execute("SELECT deger FROM ayar WHERE ad = ?", (name,)).fetchone()[0]

    def _set(self, name: str, value: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("UPDATE ayar SET deger = ? WHERE ad = ?", (value, name))

    def settings(self) -> dict:
        return {"paylasim": self._get("paylasim"), "parola": self._get("parola")}

    def share(self, mode: str) -> dict:
        self._set("paylasim", mode)
        return self.settings()

    def renew_password(self) -> dict:
        """Yeni parola: telefonların açık oturumları da kapanır."""
        self._set("parola", new_password())
        return self.settings()

    def _token(self, password: str) -> str:
        return hmac.new(self._get("gizli").encode(), password.encode(), hashlib.sha256).hexdigest()

    def allowed(self, token: str | None) -> bool:
        """Telefon kayıtlara erişebilir mi."""
        mode = self._get("paylasim")
        if mode == "acik":
            return True
        return mode == "parolali" and bool(token) and hmac.compare_digest(token.encode(), self._token(self._get("parola")).encode())

    def login(self, password: str, client: str) -> str | None:
        """Doğru parolaya oturum anahtarı verir. Çok yanlış denemede Locked."""
        now = time.time()
        with self._lock:
            for key in list(self._fails):
                self._fails[key] = [t for t in self._fails[key] if now - t < WAIT_SECONDS]
                if not self._fails[key]:
                    del self._fails[key]
            mine = self._fails.get(client, [])
            if len(mine) >= FAILS_PER_CLIENT or sum(map(len, self._fails.values())) >= FAILS_IN_TOTAL:
                raise Locked
            expected = self._get("parola")
            if self._get("paylasim") == "parolali" and hmac.compare_digest(password.replace(" ", "").encode(), expected.encode()):
                self._fails.pop(client, None)
                return self._token(expected)
            self._fails.setdefault(client, []).append(now)
            return None
