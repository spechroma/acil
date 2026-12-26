"""Sesli okuma: Piper işçilerini istenince başlatır, boşta kalınca kapatır.

Piper kendi sanal ortamındadır (sistem/araclar/sesli-okuma/kur.sh kurar); panel onu ayrı süreç
olarak çalıştırır. Her dil için bir işçi vardır; aynı anda bir metin okunur.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("acil")

VOICES = {"tr": "tr_TR-dfki-medium", "en": "en_US-ljspeech-medium"}
WORKER = Path(__file__).with_name("piper_isci.py")
IDLE_SECONDS = 300
MAX_CHARS = 1000  # istemci uzun metni parçalara böler
MAX_WAV = 50_000_000


class SpeechError(Exception):
    """Ses üretilemedi."""


class Speech:
    def __init__(self, folder: Path):
        self.folder = folder
        self._workers: dict[str, asyncio.subprocess.Process] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_used = 0.0

    @property
    def python(self) -> Path:
        return self.folder / "bin/python"

    def languages(self) -> list[str]:
        """Kurulu sesler. Piper kurulu değilse boştur."""
        if not self.python.exists():
            return []
        return [lang for lang, name in VOICES.items() if (self.folder / "sesler" / f"{name}.onnx").is_file()]

    async def _worker(self, lang: str) -> asyncio.subprocess.Process:
        process = self._workers.get(lang)
        if process and process.returncode is None:
            return process
        process = await asyncio.create_subprocess_exec(
            str(self.python), str(WORKER), str(self.folder / "sesler" / f"{VOICES[lang]}.onnx"),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        self._workers[lang] = process
        return process

    async def say(self, text: str, lang: str) -> bytes:
        if lang not in self.languages():
            raise SpeechError("Bu dilde ses kurulu değil")
        lock = self._locks.setdefault(lang, asyncio.Lock())
        async with lock:
            self._last_used = time.monotonic()
            for attempt in (1, 2):  # işçi ölmüşse bir kez yeniden başlatılır
                process = await self._worker(lang)
                try:
                    process.stdin.write(json.dumps({"metin": text}, ensure_ascii=False).encode() + b"\n")
                    await process.stdin.drain()
                    size = int.from_bytes(await process.stdout.readexactly(4), "big")
                    if size > MAX_WAV:
                        raise SpeechError("Ses beklenenden büyük")
                    data = await process.stdout.readexactly(size) if size else b""
                except (OSError, asyncio.IncompleteReadError) as error:
                    log.error("Piper işçisi yanıt vermedi (%s. deneme): %s", attempt, error)
                    await self._kill(lang)
                    continue
                if not data:
                    raise SpeechError("Ses üretilemedi")
                self._last_used = time.monotonic()
                return data
            raise SpeechError("Ses üretilemedi")

    async def _kill(self, lang: str) -> None:
        process = self._workers.pop(lang, None)
        if process and process.returncode is None:
            process.kill()
            await process.wait()

    async def stop_if_idle(self) -> None:
        if self._workers and time.monotonic() - self._last_used > IDLE_SECONDS:
            if not any(lock.locked() for lock in self._locks.values()):
                await self.stop()

    async def stop(self) -> None:
        for lang in list(self._workers):
            await self._kill(lang)
