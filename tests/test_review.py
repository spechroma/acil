"""Uzman inceleme belgesi rehberin tamamını ve bütün soruları içermeli."""

import sys
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "araclar"))

from acil.guide import Guide  # noqa: E402
from inceleme_belgesi import build, fingerprint, questions  # noqa: E402

GUIDE = ROOT / "rehber" / "rehber.md"


def test_document_holds_every_line_and_question():
    text = "".join(ET.fromstring(build(GUIDE, date(2027, 1, 5))).itertext())
    for entry in Guide(GUIDE).entries:
        for line in [entry["title"], entry["call"], *entry["signs"], *entry["do"], *entry["dont"]]:
            assert line in text
    asked = questions(GUIDE.read_text("utf-8"))
    assert len(asked) == GUIDE.read_text("utf-8").count("\nuzman: ")
    assert all(question in text for question in asked.values())


def test_code_changes_with_text_but_not_with_approval():
    assert fingerprint("onay:\nmetin") == fingerprint("onay: Ad, unvan\nmetin") != fingerprint("onay:\nbaşka")
