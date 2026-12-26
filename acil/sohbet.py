"""Yerel sohbet: Wi-Fi ağındaki telefonlar ve cihaz ekranı internetsiz yazışır.

Herkese açık oda ve kişiden kişiye özel mesaj vardır. Takma ad tek başına kimlik sayılmaz: katılan
her telefon gizli bir anahtar alır, özel mesajlarını yalnız o anahtarla okur. Cihaz ekranı da bir
katılımcıdır (id 1); mesajları "cihaz" olarak işaretlenir, telefonlar bunu taklit edemez.
Anlık iletim bekleyen istekle yapılır: istemci son gördüğü mesajın numarasıyla sorar, yeni mesaj
gelene kadar yanıt bekletilir. Özel mesajlar da cihazda saklanır; cihaza erişimi olan biri teknik
olarak okuyabilir, ekranda bu söylenir.
"""

from __future__ import annotations  # Pi'deki Python 3.13: sınıfın list() yöntemi list[dict] yazımını örtüyor

import asyncio
import hashlib
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DEVICE = 1  # cihaz ekranının kimliği
KEEP = 5000  # en yeni bu kadar mesaj tutulur
FIRST = 300  # ilk açılışta gönderilen en çok mesaj
ONLINE_SECONDS = 90  # bu kadar süredir sormayan kişi çevrimdışı sayılır
MESSAGES_PER_MINUTE = 20  # bir telefonun dakikada yazabileceği
JOINS_PER_10_MINUTES = 5  # bir telefonun açabileceği yeni kimlik


class Katil(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    ad: str = Field(min_length=1, max_length=40)


class TelefonKatil(Katil):
    istemci: str = Field(default="", max_length=64)


class MesajIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    metin: str = Field(min_length=1, max_length=2000)
    alici: int | None = Field(default=None, ge=1)  # boşsa herkese


class TelefonMesaj(MesajIn):
    istemci: str = Field(default="", max_length=64)


class TooFast(Exception):
    """Telefon çok sık yazıyor ya da çok kimlik açıyor."""


class NoSuchPerson(Exception):
    """Özel mesajın alıcısı yok."""


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class Limiter:
    def __init__(self, count: int, seconds: float):
        self.count, self.seconds = count, seconds
        self._seen: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def take(self, key: str) -> None:
        now = time.time()
        with self._lock:
            for k in list(self._seen):
                self._seen[k] = [t for t in self._seen[k] if now - t < self.seconds]
                if not self._seen[k]:
                    del self._seen[k]
            if len(self._seen.get(key, [])) >= self.count:
                raise TooFast
            self._seen.setdefault(key, []).append(now)


class Sohbet:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._waiting: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()
        self._waiting_lock = threading.Lock()
        self._messages = Limiter(MESSAGES_PER_MINUTE, 60)
        self._joins = Limiter(JOINS_PER_10_MINUTES, 600)
        # Silme olunca değişir: istemci elindeki listeyi bırakıp baştan yükler. Yeniden başlatınca da değişir.
        self._epoch_base, self._epoch = secrets.token_hex(4), 0
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS kisiler (id INTEGER PRIMARY KEY AUTOINCREMENT, ad TEXT NOT NULL, "
                "anahtar TEXT NOT NULL, cihaz INTEGER NOT NULL, gorulme REAL NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS mesajlar (id INTEGER PRIMARY KEY AUTOINCREMENT, gonderen INTEGER NOT NULL, "
                "alici INTEGER, metin TEXT NOT NULL, zaman REAL NOT NULL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS mesaj_alici ON mesajlar (alici, gonderen)")
            # Cihaz ekranı: anahtarı yoktur, yalnız cihaz panelinden konuşur. Adı katılınca verilir.
            db.execute("INSERT OR IGNORE INTO kisiler (id, ad, anahtar, cihaz, gorulme) VALUES (?, '', '', 1, 0)", (DEVICE,))
        path.chmod(0o600)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        return db

    # --- Kimlik ---
    def join(self, ad: str, client: str) -> dict:
        """Telefon için yeni kimlik. Anahtar yalnız bir kez döner, veritabanında özeti durur."""
        self._joins.take(client)
        key = secrets.token_urlsafe(32)
        with closing(self._connect()) as db, db:
            cur = db.execute("INSERT INTO kisiler (ad, anahtar, cihaz, gorulme) VALUES (?, ?, 0, ?)", (ad, digest(key), time.time()))
        return {"id": cur.lastrowid, "ad": ad, "anahtar": key}

    def rename(self, person: int, ad: str) -> dict:
        with closing(self._connect()) as db, db:
            db.execute("UPDATE kisiler SET ad = ? WHERE id = ?", (ad, person))
        self._notify()  # kişi listesindeki ad değişti
        return self.me(person)

    def who(self, key: str | None) -> int | None:
        if not key:
            return None
        with closing(self._connect()) as db:
            row = db.execute("SELECT id FROM kisiler WHERE anahtar = ? AND cihaz = 0", (digest(key),)).fetchone()
        return row["id"] if row else None

    def me(self, person: int) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT id, ad, cihaz FROM kisiler WHERE id = ?", (person,)).fetchone()
        if not row or not row["ad"]:
            return None
        return {"id": row["id"], "ad": row["ad"], "cihaz": bool(row["cihaz"])}

    # --- Mesajlar ---
    def send(self, person: int, metin: str, alici: int | None, client: str | None = None) -> dict:
        if client is not None:
            self._messages.take(f"{client}/{person}")
        with closing(self._connect()) as db, db:
            if alici is not None and (alici == person or not db.execute("SELECT 1 FROM kisiler WHERE id = ? AND ad != ''", (alici,)).fetchone()):
                raise NoSuchPerson
            cur = db.execute("INSERT INTO mesajlar (gonderen, alici, metin, zaman) VALUES (?, ?, ?, ?)", (person, alici, metin, time.time()))
            db.execute("DELETE FROM mesajlar WHERE id <= ?", (cur.lastrowid - KEEP,))
            message = self._messages_for(db, person, cur.lastrowid - 1, 1)[0]
        self._notify()
        return message

    def _messages_for(self, db: sqlite3.Connection, person: int, after: int, limit: int) -> list[dict]:
        rows = db.execute(
            "SELECT * FROM (SELECT m.id, m.gonderen, g.ad AS gonderen_ad, g.cihaz, m.alici, a.ad AS alici_ad, m.metin, m.zaman "
            "FROM mesajlar m JOIN kisiler g ON g.id = m.gonderen LEFT JOIN kisiler a ON a.id = m.alici "
            "WHERE m.id > ? AND (m.alici IS NULL OR m.alici = ? OR m.gonderen = ?) ORDER BY m.id DESC LIMIT ?) ORDER BY id",
            (after, person, person, limit),
        )
        return [{**dict(r), "cihaz": bool(r["cihaz"])} for r in rows]

    def news(self, person: int, after: int) -> dict:
        """Kişinin görebileceği yeni mesajlar ve şu an bağlı olanlar."""
        now = time.time()
        with closing(self._connect()) as db, db:
            db.execute("UPDATE kisiler SET gorulme = ? WHERE id = ?", (now, person))
            messages = self._messages_for(db, person, after, FIRST)
            # İstemci bir sonrakinde buradan sorar. Ayrı sorguyla en büyük numara alınsaydı arada gelen mesaj atlanabilirdi.
            last = messages[-1]["id"] if messages else after
            people = db.execute(
                # Cihaz koordinasyon noktasıdır: adı varsa hep listelenir, mesajlar ekran açılınca okunur.
                "SELECT id, ad, cihaz FROM kisiler WHERE ad != '' AND id != ? AND (gorulme > ? OR cihaz = 1) ORDER BY cihaz DESC, ad",
                (person, now - ONLINE_SECONDS),
            )
            return {"mesajlar": messages, "son": last, "donem": f"{self._epoch_base}-{self._epoch}", "kisiler": [{**dict(p), "cihaz": bool(p["cihaz"])} for p in people]}

    async def wait(self, person: int, after: int, epoch: str, seconds: float) -> dict:
        """Yeni mesaj gelene, bir mesaj silinene ya da süre dolana kadar bekler."""
        deadline = time.monotonic() + seconds
        while True:
            changed = asyncio.Event()
            entry = (asyncio.get_running_loop(), changed)
            with self._waiting_lock:
                self._waiting.add(entry)  # önce kaydol, sonra bak: arada gelen mesaj kaçmasın
            try:
                found = self.news(person, after)
                left = deadline - time.monotonic()
                if found["mesajlar"] or left <= 0 or found["donem"] != epoch:
                    return found
                try:
                    await asyncio.wait_for(changed.wait(), left)
                except asyncio.TimeoutError:
                    return self.news(person, after)
            finally:
                with self._waiting_lock:
                    self._waiting.discard(entry)

    def _notify(self) -> None:
        """Bekleyen istekleri uyandırır; uç noktalar ayrı iş parçacığında çalışabilir."""
        with self._waiting_lock:
            waiting = list(self._waiting)
        for loop, changed in waiting:
            if not loop.is_closed():
                loop.call_soon_threadsafe(changed.set)

    def delete(self, message: int) -> bool:
        """Cihaz herkese açık mesajı siler; özel mesajlara dokunmaz."""
        with closing(self._connect()) as db, db:
            done = db.execute("DELETE FROM mesajlar WHERE id = ? AND alici IS NULL", (message,)).rowcount > 0
        if done:
            self._epoch += 1
            self._notify()
        return done

    def delete_all(self) -> int:
        with closing(self._connect()) as db, db:
            count = db.execute("DELETE FROM mesajlar").rowcount
        with closing(self._connect()) as db:
            db.execute("VACUUM")  # özel mesajlar dosyada kalmasın
        self._epoch += 1
        self._notify()
        return count
