import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from acil import ai
from acil.app import create_app, create_guest_app, model_file
from acil.config import Config
from acil.critical import topic

PAGES = {
    "/content/a/Turnike": ("Turnike", "<p>Turnike, durmayan kanama için kol ve bacakta kullanılan sıkı bir bağdır.</p>"
                           "<table><p>tablo metni burada atlanmalı, uzun uzun</p></table>"),
    "/content/a/Kanada": ("Kanada Yayın Kurumu", "<p>Kanada'nın kamu yayıncısı olan kuruluştur ve radyo yayını yapar.</p>"),
    "/content/a/Jenerator": ("Jeneratör", "<p>Jeneratör, hareket enerjisini elektrik enerjisine çeviren makinedir.</p>"),
    "/content/a/Sansur": ("Sansür", "<p>Sansür, yayınların denetlenmesidir ve birçok ülkede uygulanır.</p>"),
}


def fake_kiwix(request):
    if request.url.path != "/search":
        return httpx.Response(200, text=PAGES[request.url.path][1]) if request.url.path in PAGES else httpx.Response(404)
    words = [ai.fold(w)[:4] for w in request.url.params["pattern"].split()]
    hits = [(p, t) for p, (t, body) in PAGES.items() if all(w in ai.fold(t + body) for w in words)]
    items = "".join(f"<item><title>{t}</title><link>{p}</link></item>" for p, t in hits)
    return httpx.Response(200, text=f"<rss><channel>{items}</channel></rss>")


library = ai.Library("http://kiwix", httpx.MockTransport(fake_kiwix))


def collect(model, question):
    async def run():
        return [e async for e in ai.answer(question, library, model)]
    return asyncio.run(run())


class FakeModel:
    def __init__(self):
        self.busy, self.messages, self.warming = asyncio.Lock(), None, False

    async def stream(self, messages):
        self.messages = messages
        yield "Turnike "
        yield "uygula."


def test_keywords_drop_question_words():
    assert ai.keywords("Deprem sırasında ne yapmalıyım?") == ["Deprem"]


def test_answer_uses_relevant_source_only():
    model = FakeModel()
    events = collect(model, "Jeneratör enerjisi nereden gelir?")
    source, = events[0]["sources"]
    assert (source["title"], source["path"]) == ("Jeneratör", "/content/a/Jenerator")
    assert "".join(e.get("text", "") for e in events) == "Turnike uygula." and events[-1] == {"type": "done", "critical": False}
    prompt = model.messages[1]["content"]
    assert "hareket enerjisini" in prompt and "Kanada" not in prompt


def test_critical_question_shows_source_without_model():
    model = FakeModel()
    events = collect(model, "Kanayan bacağa turnike nasıl uygulanır?")
    assert [e["type"] for e in events] == ["sources", "done"] and all(e["critical"] for e in events)
    source, = events[0]["sources"]  # "uygulanır" geçen Sansür maddesi gelmemeli
    assert source["title"] == "Turnike" and "sıkı bir bağdır" in source["text"] and "tablo metni" not in source["text"]
    assert model.messages is None


def test_critical_question_is_answered_while_model_is_busy():
    async def run():
        model = FakeModel()
        async with model.busy:
            critical = [e["type"] async for e in ai.answer("Turnike nasıl uygulanır?", library, model)]
            other = [e["type"] async for e in ai.answer("Jeneratör nedir?", library, model)]
        return critical, other

    assert asyncio.run(run()) == (["sources", "done"], ["sources", "error"])  # kaynak yine de gösterilir


def test_model_is_not_run_without_sources():
    model = FakeModel()
    assert collect(model, "Parasetamol dozu kaç?") == [{"type": "none", "critical": True}]
    assert collect(model, "Kolum kanıyor") == [{"type": "none", "critical": True}]  # Kanada maddesi gelmemeli
    assert collect(model, "Kuantum uygulanır mı?") == [{"type": "none", "critical": False}]
    assert collect(model, "ne nasıl?") == [{"type": "none", "critical": False}]
    assert model.messages is None


@pytest.mark.parametrize("question, expected", [
    ("Kolum çok kanıyor", "kanama"), ("burnum kaniyor", "burun kanaması"), ("Gözüme çamaşır suyu sıçradı", "göz yaralanması"),
    ("Bayılan kişiye su içireyim mi?", "bayılma"), ("Kaç doz ilaç vereyim?", "ilaç"), ("Yağmur suyu içilir mi?", "su arıtma"),
    ("Kanada nerede?", None), ("Nöbetçi eczane nerede?", None), ("Kırıkkale nüfusu kaç?", None), ("Derin dondurucu", None),
    ("Yararlı bitkiler", None), ("Toplanma alanı neresi?", None),
])
def test_critical_topics(question, expected):
    assert topic(question) == expected


def test_short_words_do_not_match_longer_names():
    assert ai._likeness("sel", "selde") == 1 and ai._likeness("sel", "selim") == 0 and ai._likeness("kanama", "kanada") < 1


def test_library_failure_is_reported():
    def down(_):
        raise httpx.ConnectError("kapalı")

    async def run():
        lib = ai.Library("http://kiwix", httpx.MockTransport(down))
        return [e async for e in ai.answer("deprem", lib, FakeModel())]

    assert asyncio.run(run())[0]["type"] == "error"


def test_missing_server_binary_is_reported(tmp_path):
    model = ai.Model(tmp_path / "x.gguf", 1, binary="/yok/llama-server")
    assert collect(model, "Jeneratör nedir?")[-1]["type"] == "error"


def test_long_sources_are_trimmed():
    assert len(ai.select(["deprem " * 400, "su " * 20], ["deprem"])) <= ai.MAX_SOURCE_CHARS


def test_select_matches_turkish_word_forms():
    pages = ["Deprem sırasında masanın altına girilir.", "Burun kanaması olan kişi oturtulur, başı öne eğilir.", "Sel suyuna girilmez."]
    assert ai.select(pages, ["Burnum", "kanıyor"]) == pages[1]


def test_select_shortens_at_sentence_boundary():
    filler = "Bu cümle konu dışı bilgi verir. " * 30
    text = ai.select([filler + "Turnike gevşetilmez. Uygulama saati yazılır. " + filler], ["turnike"])
    assert "Turnike gevşetilmez." in text and len(text) <= ai.MAX_SOURCE_CHARS and text.endswith(".")


def test_extract_skips_footnotes():
    html = "<p>Turnike kol ve bacak kanamalarında kullanılır.</p><li>↑ Turnike kaynağı, 12 Mayıs 2020 tarihinde arşivlendi.</li>"
    assert ai.extract(html) == ["Turnike kol ve bacak kanamalarında kullanılır."]


def test_model_choice_and_access(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "d", content_dir=tmp_path, kiwix_port=1)
    assert model_file(config) is None
    with TestClient(create_app(config), base_url="http://127.0.0.1") as c:
        assert c.post("/api/ask", json={"question": "deprem"}).status_code == 503
    assert TestClient(create_guest_app(config)).post("/api/ask", json={"question": "deprem"}).status_code in (404, 405)
    (tmp_path / "modeller").mkdir()
    (tmp_path / "modeller/buyuk.gguf").write_bytes(b"xx")
    (tmp_path / "modeller/kucuk.gguf").write_bytes(b"x")
    assert model_file(config).name == "buyuk.gguf"
    (tmp_path / "kurulum.json").write_text('{"model": "kucuk.gguf"}')
    assert model_file(config).name == "kucuk.gguf"


def test_mixed_language_library_is_searched_per_language():
    """Kiwix, farklı dillerdeki kitapları tek aramada 400 ile reddeder."""
    asked = set()

    def mixed(request):
        if request.url.path == "/catalog/v2/languages":
            entries = "".join(f"<entry><title>{n}</title><dc:language>{c}</dc:language></entry>" for c, n in (("eng", "English"), ("tur", "Türkçe")))
            return httpx.Response(200, text=f'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/terms/">{entries}</feed>')
        if request.url.path == "/search":
            code = request.url.params.get("books.filter.lang")
            asked.add(code)
            if code is None:
                return httpx.Response(400, text="<error/>")
            if code == "eng":
                return httpx.Response(200, text="<rss><channel/></rss>")
        return fake_kiwix(request)
    lib = ai.Library("http://kiwix", httpx.MockTransport(mixed))
    source, = asyncio.run(lib.find("Jeneratör enerjisi nereden gelir?"))
    assert source["title"] == "Jeneratör" and asked == {"eng", "tur"}
    assert asyncio.run(lib.languages()) == [{"kod": "eng", "ad": "English"}, {"kod": "tur", "ad": "Türkçe"}]
