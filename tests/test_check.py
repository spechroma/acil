import asyncio

from acil import ai, check
from tests.test_ai import FakeModel, library


def source(title, text):
    return {"title": title, "text": text}


def test_numbers_in_digits_and_words():
    assert check.numbers("10.000 kişi, 2,5 litre, yirmi dört saat, iki yüz elli") == {10000, 2.5, 24, 250}
    assert check.numbers("Masanın altı boş, yüz yıkanır", sure=True) == set()


def test_unsupported_numbers():
    s = [source("Su", "Kişi başına günde üç litre su gerekir.")]
    assert check.unsupported("Günde 3 litre gerekir.", "Kaç litre?", s) == []
    assert check.unsupported("1. Günde 5 litre gerekir.", "Kaç litre?", s) == ["5"]
    assert check.unsupported("4 kişi için günde 3 litre.", "4 kişiyiz", s) == []


def test_conflict_only_when_same_subject_differs():
    a = source("A", "Afet çantası 6 ayda bir kontrol edilir.")
    assert check.conflicting([a, source("B", "Afet çantası 12 ayda bir kontrol edilir.")])
    assert not check.conflicting([a, source("B", "Yanık 20 dakika suda tutulur.")])
    assert not check.conflicting([a, a]) and not check.conflicting([a])
    assert ai.CONFLICT not in ai.build_messages("soru", [a])[1]["content"]


def test_nearest_sentence_is_marked():
    s = [source("Enerji", "Jeneratör yakıtla çalışır. Su ayda bir değişir."), source("Yol", "Köprü kapalıdır.")]
    ai.mark(s, "Jeneratör neyle çalışır?")
    assert s[0]["marks"] == ["Jeneratör yakıtla çalışır."] and s[1]["marks"] == []


def test_question_waits_while_model_is_warming_and_number_is_checked():
    class Model(FakeModel):
        async def stream(self, messages):
            yield "Jeneratör 700 volt üretir."

    async def run():
        model = Model()
        model.warming = True
        await model.busy.acquire()
        asyncio.get_running_loop().call_later(0.05, model.busy.release)
        return [e async for e in ai.answer("Jeneratör enerjisi nereden gelir?", library, model)]

    events = asyncio.run(run())
    assert [e["type"] for e in events] == ["sources", "text", "check", "done"] and events[2]["numbers"] == ["700"]


def test_model_reads_only_marked_sources_unless_they_conflict():
    a, b = source("Enerji", "Jeneratör yakıtla çalışır."), source("Yol", "Köprü kapalıdır.")
    ai.mark([a, b], "Jeneratör neyle çalışır?")
    assert ai.for_model([a, b]) == [a]
    c, d = source("A", "Afet çantası 6 ayda bir kontrol edilir."), source("B", "Afet çantası 12 ayda bir kontrol edilir.")
    ai.mark([c, d], "Çanta ne zaman kontrol edilir?")
    assert ai.for_model([c, d]) == [c, d]
