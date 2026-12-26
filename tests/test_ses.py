"""Sesli okuma: gerçek Piper (geliştirme makinesinde .yerel/piper varsa), sahte işçiyle hata durumları, kütüphane metni."""

import asyncio
import io
import json
import sys
import wave
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from acil import ai
from acil.app import create_app, create_guest_app
from acil.config import Config
from acil.ses import Speech, SpeechError, VOICES

REAL = Path(__file__).parents[1] / ".yerel/piper"
real_piper = pytest.mark.skipif(not all((REAL / "sesler" / f"{v}.onnx").exists() for v in VOICES.values()), reason="Piper kurulu değil")

# Sahte Piper: sanal ortamın python'u yerine geçer. "çök" yazılınca süreç ölür, "boş" yazılınca sentez başarısız olur.
FAKE = r'''#!PYTHON
import json, os, sys
out = os.fdopen(os.dup(1), "wb")
os.dup2(2, 1)
print("kitaplık uyarısı", flush=True)  # standart çıktıya yazan kitaplık sesi bozmamalı
for line in sys.stdin:
    text = json.loads(line)["metin"]
    if text == "çök":
        sys.exit(1)
    data = b"" if text == "boş" else b"RIFF" + f"{os.getpid()}:{sys.argv[2].rsplit('/', 1)[-1]}:{text}".encode()
    out.write(len(data).to_bytes(4, "big") + data); out.flush()
'''


@pytest.fixture
def fake(tmp_path):
    folder = tmp_path / "piper"
    (folder / "bin").mkdir(parents=True)
    (folder / "sesler").mkdir()
    python = folder / "bin/python"
    python.write_text(FAKE.replace("PYTHON", sys.executable))
    python.chmod(0o755)
    for name in VOICES.values():
        (folder / "sesler" / f"{name}.onnx").write_bytes(b"")
    return folder


def say(speech, text, lang="tr"):
    return asyncio.run(speech.say(text, lang))


def test_languages_follow_what_is_installed(tmp_path, fake):
    assert Speech(tmp_path / "yok").languages() == []
    assert Speech(fake).languages() == ["tr", "en"]
    (fake / "sesler/en_US-ljspeech-medium.onnx").unlink()
    assert Speech(fake).languages() == ["tr"]
    with pytest.raises(SpeechError):
        say(Speech(fake), "hello", "en")


def test_worker_is_reused_restarted_and_stopped(fake):
    async def run():
        speech = Speech(fake)
        first = await speech.say("bir", "tr")
        second = await speech.say("iki", "tr")
        assert first.startswith(b"RIFF") and first.endswith(":tr_TR-dfki-medium.onnx:bir".encode())
        assert first.split(b":")[0] == second.split(b":")[0]  # model bir kez yüklenir
        english = await speech.say("one", "en")
        assert b"en_US-ljspeech-medium" in english
        with pytest.raises(SpeechError):
            await speech.say("boş", "tr")
        with pytest.raises(SpeechError):
            await speech.say("çök", "tr")  # iki denemede de çöker
        again = await speech.say("üç", "tr")
        assert again.split(b":")[0] != first.split(b":")[0]  # yeni işçi
        await speech.stop()
        assert not speech._workers
    asyncio.run(run())


def test_idle_workers_stop(fake, monkeypatch):
    async def run():
        speech = Speech(fake)
        await speech.say("bir", "tr")
        await speech.stop_if_idle()
        assert speech._workers
        monkeypatch.setattr("acil.ses.IDLE_SECONDS", -1)
        await speech.stop_if_idle()
        assert not speech._workers
    asyncio.run(run())


@pytest.fixture
def config(tmp_path, fake):
    return Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1, piper_dir=fake)


def test_panel_reads_aloud_but_phones_do_not(config):
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        assert c.get("/api/services").json()["sesli"] == ["tr", "en"]
        res = c.post("/api/sesli", json={"metin": "Kanamayı durdur.", "dil": "tr"})
        assert res.status_code == 200 and res.headers["content-type"] == "audio/wav" and res.content.endswith("Kanamayı durdur.".encode())
        assert c.post("/api/sesli", json={"metin": "x" * 1001}).status_code == 422
        assert c.post("/api/sesli", json={"metin": "x", "dil": "de"}).status_code == 422
        names = [i["name"] for i in c.get("/api/licenses").json()["content"]]
        assert "Türkçe ses (Piper, dfki)" in names
        assert "Piper (piper-tts)" in [i["name"] for i in c.get("/api/licenses").json()["software"]]
        assert c.get("/api/kutuphane/metin", params={"yol": "/etc/passwd"}).status_code == 400
    with TestClient(create_guest_app(config), base_url="http://10.42.0.1") as c:
        assert c.get("/api/services").json()["sesli"] == []
        assert c.post("/api/sesli", json={"metin": "x"}).status_code in (404, 405)
        assert c.get("/api/kutuphane/metin", params={"yol": "/content/a"}).status_code == 404


def test_panel_without_piper(tmp_path):
    config = Config(device="mock", data_dir=tmp_path, content_dir=tmp_path, kiwix_port=1, piper_dir=tmp_path / "yok")
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        assert c.get("/api/services").json()["sesli"] == []
        assert c.post("/api/sesli", json={"metin": "x"}).status_code == 503
        assert "Piper (piper-tts)" not in [i["name"] for i in c.get("/api/licenses").json()["software"]]


def kiwix(request):
    if request.url.path == "/catalog/v2/languages":
        entries = "".join(f"<entry><title>{n}</title><dc:language>{c}</dc:language></entry>" for c, n in (("eng", "English"), ("tur", "Türkçe")))
        return httpx.Response(200, text=f'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/terms/">{entries}</feed>')
    if request.url.path == "/search":
        code = request.url.params["books.filter.lang"]
        title = {"tur": "Kanama", "eng": "Bleeding"}[code]
        return httpx.Response(200, text=f"<rss><channel><item><title>{title}</title><link>/content/wikipedia_{code[:2]}_all/{title}</link>"
                                        "<description>...Yaraya <b>bastır</b>  ve   &lt;i&gt;bekle&lt;/i&gt;</description></item>"
                                        "<item><title>Dış</title><link>http://x/y</link></item></channel></rss>")
    if request.url.path == "/content/wikipedia_tu_all/Kanama":
        return httpx.Response(200, text="<html><head><title>Kanama &amp; ilk yardım</title><script>p()</script></head><body>"
                                        "<p>Yaraya temiz bir bezle doğrudan bastır.</p><table><tr><td><p>tablodaki metin okunmaz, atlanır</p></td></tr></table>"
                                        "<ul><li>Kanama durmazsa hemen 112'yi ara.</li></ul></body></html>")
    return httpx.Response(404)


def test_library_search_list_and_article_text():
    library = ai.Library("http://kiwix", httpx.MockTransport(kiwix))
    found = asyncio.run(library.search("kanama"))
    assert [d["kod"] for d in found["diller"]] == ["eng", "tur"]
    assert [(h["title"], h["dil"]) for h in found["sonuclar"]] == [("Bleeding", "eng"), ("Kanama", "tur")]  # dış bağlantı atlanır
    assert found["sonuclar"][1]["snippet"] == "…Yaraya bastır ve bekle…"
    article = asyncio.run(library.article("/content/wikipedia_tu_all/Kanama"))
    assert article == {"baslik": "Kanama & ilk yardım", "paragraflar": ["Yaraya temiz bir bezle doğrudan bastır.", "Kanama durmazsa hemen 112'yi ara."]}
    with pytest.raises(LookupError):
        asyncio.run(library.article("/content/yok"))


@real_piper
def test_real_piper_speaks_both_languages():
    async def run():
        speech = Speech(REAL)
        try:
            for lang, text in (("tr", "Kanamayı durdurmak için yaraya bastır."), ("en", "Press on the wound.")):
                data = await speech.say(text, lang)
                with wave.open(io.BytesIO(data)) as wav:
                    assert wav.getframerate() == 22050 and wav.getnframes() / 22050 > 1
        finally:
            await speech.stop()
    asyncio.run(run())
