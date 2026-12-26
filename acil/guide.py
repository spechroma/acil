"""İlk yardım ve afet rehberi: rehber/rehber.md dosyasını okur."""

import re
from pathlib import Path

from .places import fold

LISTS = {"Tanı:": "signs", "Yap:": "do", "Yapma:": "dont"}
# İlk satır "onay: <durum>, <tarih>". Yalnızca bu sözcükler tanınır; serbest metin (ör. bir ad) taslak sayılır.
# kaynak: resmî kaynaklarla karşılaştırıldı, uzman görmedi. uzman: bağımsız uzman inceledi.
STATUS = {"kaynaklara dayalı": "kaynak", "source-based": "kaynak", "uzman": "uzman", "expert": "uzman"}


class Guide:
    def __init__(self, path: Path):
        text = path.read_text("utf-8")
        head = re.match(r"onay:[ \t]*([^,\n]*),[ \t]*(\d{4}-\d{2}-\d{2})[ \t]*$", text, flags=re.M)
        self.status = STATUS.get(head[1].strip(), "taslak") if head and head.start() == 0 else "taslak"
        self.date = head[2] if self.status != "taslak" else None
        self.approved = self.status != "taslak"  # dağıtılan kurulumda gösterilebilir
        *sections, sources = re.split(r"^# ", text, flags=re.M)[1:]
        if not sources.startswith("Kaynaklar\n"):
            raise ValueError("Rehberin son bölümü 'Kaynaklar' olmalı")
        names = dict(line.split(" | ")[:2] for line in sources.splitlines()[1:] if line)
        self.entries = [self._parse(section, names) for section in sections]

    @staticmethod
    def _parse(section: str, names: dict) -> dict:
        head, *lines = section.splitlines()
        key, group, title = head.split(" | ")
        entry = {"id": key, "group": group, "title": title, "signs": [], "do": [], "dont": [], "call": "",
                 "_topic": None, "_words": None}
        current = None
        for line in filter(None, lines):
            name, _, value = line.partition(": ")
            if line in LISTS:
                current = entry[LISTS[line]]
            elif line.startswith("- ") and current is not None:
                current.append(line[2:])
            elif name == "konu":
                entry["_topic"] = value
            elif name == "ara":
                entry["_words"] = re.compile(r"\b(?:" + "|".join(value.split()) + ")")
            elif name == "kaynak":
                entry["sources"] = [names[k] for k in value.split(", ")]
            elif name == "112":
                entry["call"] = value
            elif name != "uzman":  # onaylayacak kişiye sorular; cihazda gösterilmez
                raise ValueError(f"Rehberde anlaşılmayan satır ({key}): {line}")
        return entry

    @staticmethod
    def _clean(entry: dict) -> dict:
        return {k: v for k, v in entry.items() if not k.startswith("_")}

    def public(self) -> dict:
        return {"approved": self.approved, "status": self.status, "date": self.date, "entries": [self._clean(e) for e in self.entries]}

    def find(self, question: str, subject: str) -> list[dict]:
        """Konunun maddeleri; "ara" sözcüğü olanlar yalnızca soruda geçiyorsa, en başta."""
        text = fold(question)
        entries = [e for e in self.entries if e["_topic"] == subject]
        special = [e for e in entries if e["_words"] and e["_words"].search(text)]
        return [self._clean(e) for e in special + [e for e in entries if not e["_words"]]]
