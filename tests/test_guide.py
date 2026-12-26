import json

import pytest
from fastapi.testclient import TestClient

from acil.app import create_app, create_guest_app
from acil.config import Config
from acil.critical import TOPICS, guide_topic, topic
from acil.guide import Guide

guide = Guide(Config().guide_file)
english = Guide(Config().guide_file.with_suffix(".en.md"))


def titles(question):
    return [e["id"] for e in guide.find(question, topic(question))]


def test_every_critical_topic_has_an_entry_and_back():
    names = {name for name, _ in TOPICS}
    assert {e["_topic"] for e in guide.entries} == names
    assert all(guide.find("", name) for name in names)  # sözcük eşleşmese de yanıt boş kalmaz


def test_entries_are_complete():
    assert len({e["id"] for e in guide.entries}) == len(guide.entries)
    for e in guide.entries:
        assert len(e["do"]) >= 3 and e["sources"], e["id"]
        assert e["call"] or e["group"] == "Afet", e["id"]


def test_english_guide_matches_the_turkish_one():
    assert english.approved == guide.approved
    assert len(english.entries) == len(guide.entries)
    groups = {"İlk yardım": "First aid", "Afet": "Disasters"}
    for tr, en in zip(guide.entries, english.entries):
        assert en["id"] == tr["id"] and en["_topic"] == tr["_topic"], tr["id"]
        assert en["group"] == groups[tr["group"]], tr["id"]
        assert len(en["sources"]) == len(tr["sources"]), tr["id"]
        assert bool(en["_words"]) == bool(tr["_words"]), tr["id"]
        assert bool(en["call"]) == bool(tr["call"]), tr["id"]
        for part in ("signs", "do", "dont"):
            assert len(en[part]) == len(tr[part]), (tr["id"], part)


@pytest.mark.parametrize("question, first", [
    ("How do I apply a tourniquet?", "turnike"),
    ("My nose is bleeding", "burun-kanamasi"),
    ("My baby is choking", "tikanma-bebek"),
    ("How do I do CPR on a child?", "kalp-masaji-cocuk"),
    ("A snake bit my leg", "yilan"),
    ("What should I do during an earthquake?", "deprem-ani"),
    ("What to do after an earthquake?", "deprem-sonrasi"),
    ("I am trapped under rubble", "enkaz"),
    ("What goes in an emergency kit?", "canta"),
    ("How do I make water safe to drink?", "su"),
])
def test_english_questions_reach_the_right_entry(question, first):
    assert english.find(question, guide_topic(topic(question), question))[0]["id"] == first


def test_guide_is_served_in_the_panel_language(tmp_path):
    client = TestClient(create_guest_app(Config(device="mock", content_dir=tmp_path)))
    tr, en = client.get("/api/guide").json(), client.get("/api/guide?dil=en").json()
    assert (tr["dil"], en["dil"]) == ("tr", "en")
    assert tr["entries"][0]["title"] == "Önce bunları yap" and en["entries"][0]["title"] == "Do these first"


@pytest.mark.parametrize("question, first", [
    ("Turnike nasıl uygulanır?", "turnike"),
    ("Kolum kanıyor", "kanama"),
    ("Burnum kanıyor ne yapmalıyım", "burun-kanamasi"),
    ("Bebeğin boğazına düğme kaçtı", "tikanma-bebek"),
    ("Boğazına lokma kaçtı", "tikanma"),
    ("Bebeğe kalp masajı nasıl yapılır", "kalp-masaji-cocuk"),
    ("Yılan ısırdı", "yilan"),
    ("Köpek ısırdı", "isirik"),
    ("Parmağı koptu, kanıyor mu bilmiyorum yarası var", "kanama"),
    ("Depremde ne yapmalıyım?", "deprem-ani"),
    ("Deprem olursa nereye gireyim?", "deprem-ani"),
    ("Deprem oluyor!", "deprem-ani"),
    ("Deprem sonrası ne yapmalıyım?", "deprem-sonrasi"),
    ("Sarsıntı bitti, neyi kapatayım?", "deprem-sonrasi"),
    ("Enkaz altında kaldım", "enkaz"),
    ("Gaz kokusu alıyorum", "gaz"),
    ("Dere suyunu nasıl içilebilir yaparım?", "su"),
    ("Afet çantasına ne koymalıyım?", "canta"),
    ("Sel geliyor ne yapmalıyım", "sel"),
])
def test_questions_reach_the_right_entry(question, first):
    assert titles(question)[0] == first


@pytest.mark.parametrize("question", ["En büyük deprem hangisi?", "Selim kimdir?", "Çığ nedir?", "Tsunami nasıl oluşur?",
                                      "Deprem neden olur?", "Depremler nerede oluyor?"])
def test_encyclopedia_questions_stay_with_the_model(question):
    assert topic(question) is None


def test_guide_answers_without_model_or_library(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "d", content_dir=tmp_path, kiwix_port=1)
    with TestClient(create_app(config), base_url="http://127.0.0.1") as c:
        events = [json.loads(line) for line in c.post("/api/ask", json={"question": "Turnike nasıl uygulanır?"}).text.splitlines()]
    assert [e["type"] for e in events] == ["guide", "done"]
    assert events[0]["entries"][0]["title"] == "Turnike"
    assert events[0]["status"] == c.get("/api/guide").json()["status"]  # rehber ekranıyla aynı durum


def test_guests_can_read_and_expert_notes_stay_private(tmp_path):
    reply = TestClient(create_guest_app(Config(device="mock", content_dir=tmp_path))).get("/api/guide")
    assert len(reply.json()["entries"]) == len(guide.entries)
    assert "uzman:" not in reply.text and "_words" not in reply.text


def test_unapproved_guide_is_hidden_on_distributed_devices(tmp_path):
    draft, approved = tmp_path / "taslak.md", tmp_path / "onayli.md"
    text = Config().guide_file.read_text("utf-8")
    body = text.split("\n", 1)[1]
    draft.write_text("onay:\n" + body, "utf-8")
    approved.write_text("onay: uzman, 2027-01-15\n" + body, "utf-8")
    (tmp_path / "kurulum.json").write_text('{"dagitim": true}')
    for path, visible in ((draft, False), (approved, True)):
        client = TestClient(create_guest_app(Config(device="mock", content_dir=tmp_path, guide_file=path)))
        assert client.get("/api/services").json()["guide"] is visible
        assert bool(client.get("/api/guide").json()["entries"]) is visible


def test_guide_status_is_read_only_from_known_words(tmp_path):
    body = Config().guide_file.read_text("utf-8").split("\n", 1)[1]
    cases = {
        "onay: kaynaklara dayalı, 2026-12-25": ("kaynak", "2026-12-25"),
        "onay: source-based, 2026-12-25": ("kaynak", "2026-12-25"),
        "onay: uzman, 2027-01-15": ("uzman", "2027-01-15"),
        "onay: expert, 2027-01-15": ("uzman", "2027-01-15"),
        "onay: Ad Soyad, 2027-01-15": ("taslak", None),  # serbest metin uzman onayı sayılmaz
        "onay: uzman": ("taslak", None),  # tarihsiz
        "onay:": ("taslak", None),
    }
    for head, (status, date) in cases.items():
        path = tmp_path / "rehber.md"
        path.write_text(head + "\n" + body, "utf-8")
        read = Guide(path)
        assert (read.status, read.date, read.approved) == (status, date, status != "taslak"), head
    assert guide.status == english.status == "kaynak"


def test_panel_and_answers_show_the_same_guide_status():
    client = TestClient(create_guest_app(Config(device="mock")))
    for dil in ("tr", "en"):
        assert client.get(f"/api/guide?dil={dil}").json()["status"] == "kaynak"
