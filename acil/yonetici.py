"""Telefondan yönetim (ekransız cihaz): kurulumda belirlenen yönetici parolası.

Parola düz yazılmaz: scrypt özeti veri klasöründe (yonetici.json, yalnız panel kullanıcısı okur) durur.
Doğru parolaya bir oturum anahtarı verilir; misafir paneli bu anahtarı taşıyan telefonun isteklerini
cihaz paneline iletir. Anahtarlar bellekte tutulur: cihaz yeniden başlayınca yeniden giriş gerekir.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

MIN_LENGTH = 8
SESSION_SECONDS = 12 * 3600
WAIT_SECONDS = 60
FAILS_PER_CLIENT = 5
FAILS_IN_TOTAL = 20  # çok telefondan tahmin denemesi de durur
# scrypt: 16 MiB bellek, 1 GB'lık kartta da birkaç yüz milisaniye.
N, R, P = 2**14, 8, 1


class Locked(Exception):
    """Çok fazla yanlış deneme."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def make_hash(password: str) -> str:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Yönetici parolası en az {MIN_LENGTH} karakter olmalı")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(digest)}"


def check_hash(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        found = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(found, base64.b64decode(digest))


def write(path: Path, password: str) -> None:
    """Kurulum (root) ya da panel yazar; dosyayı yalnız sahibi okur."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"parola": make_hash(password)}, f)
    os.replace(tmp, path)


class Yonetici:
    def __init__(self, path: Path, clock=time.time):
        self.path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._fails: dict[str, list[float]] = {}
        self._sessions: dict[str, float] = {}

    def _stored(self) -> str | None:
        try:
            return json.loads(self.path.read_text("utf-8"))["parola"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    @property
    def active(self) -> bool:
        """Parola belirlenmemişse telefondan yönetim kapalıdır."""
        return self._stored() is not None

    def login(self, password: str, client: str) -> str | None:
        now = self._clock()
        with self._lock:
            for key in list(self._fails):
                self._fails[key] = [t for t in self._fails[key] if now - t < WAIT_SECONDS]
                if not self._fails[key]:
                    del self._fails[key]
            mine = self._fails.get(client, [])
            if len(mine) >= FAILS_PER_CLIENT or sum(map(len, self._fails.values())) >= FAILS_IN_TOTAL:
                raise Locked
            stored = self._stored()
            if stored is not None and check_hash(password, stored):
                self._fails.pop(client, None)
                token = secrets.token_urlsafe(32)
                self._sessions = {k: v for k, v in self._sessions.items() if v > now}
                self._sessions[token] = now + SESSION_SECONDS
                return token
            self._fails.setdefault(client, []).append(now)
            return None

    def allowed(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            until = self._sessions.get(token)
            return until is not None and until > self._clock()

    def logout(self, token: str | None) -> None:
        with self._lock:
            self._sessions.pop(token or "", None)

    def change(self, password: str) -> None:
        """Parola değişince bütün oturumlar kapanır."""
        write(self.path, password)
        with self._lock:
            self._sessions.clear()
