"""Modelsiz denetimler: kaynakta geçmeyen sayı, çelişen kaynak ve soruya en yakın cümle."""

import re

from .places import fold

UNITS = {w: n for n, w in enumerate("sifir bir iki uc dort bes alti yedi sekiz dokuz".split())}
TENS = {w: n * 10 for n, w in enumerate("on yirmi otuz kirk elli altmis yetmis seksen doksan".split(), 1)}
WORDS = {**UNITS, **TENS, "yuz": 100, "bin": 1000}
# Tek başına başka anlama da gelir: yüz (surat), altı (alt tarafı), yedi (yemek), bin (binmek), bir (herhangi).
UNSURE = {"bir", "on", "yuz", "alti", "yedi", "bin", "sifir"}


def _digits(text: str) -> float:
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        return float(text.replace(".", ""))  # 10.000
    return float(text.replace(",", ".")) if text.count(",") + text.count(".") <= 1 else float(re.sub(r"\D", "", text))


def numbers(text: str, sure: bool = False) -> set[float]:
    """Metindeki sayılar; yazıyla olanlar da okunur. sure: başka anlama gelebilen tek sözcükler atlanır."""
    found = {_digits(n) for n in re.findall(r"\d+(?:[.,]\d+)*", text)}
    run: list[str] = []
    for word in re.findall(r"\w+|[^\w\s]", fold(text)) + [""]:
        if word in WORDS:
            run.append(word)
            continue
        if run and not (sure and len(run) == 1 and run[0] in UNSURE):
            total = part = 0
            for w in run:
                if w == "bin":
                    total, part = total + (part or 1) * 1000, 0
                elif w == "yuz":
                    part = (part or 1) * 100
                else:
                    part += WORDS[w]
            found.add(float(total + part))
        run = []
    return found


def unsupported(answer: str, question: str, sources: list[dict]) -> list[str]:
    """Yanıtta olup ne kaynakta ne soruda geçen sayılar."""
    known = numbers(question)
    for s in sources:
        known |= numbers(f"{s['title']} {s['text']}")
    answer = re.sub(r"^\s*\d+[.)]\s", "", answer, flags=re.M)  # madde numarası
    return [f"{n:g}".replace(".", ",") for n in sorted(numbers(answer, sure=True) - known)]


def sentences(text: str) -> list[str]:
    return [s for line in text.splitlines() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜÂ0-9\"“])", line) if s]


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[^\W\d]+", fold(text)) if len(w) > 2 and w not in WORDS}


def conflicting(sources: list[dict]) -> bool:
    """İki kaynakta aynı şeyi anlatan ama farklı sayı ya da farklı tarih taşıyan cümle var mı?"""
    for i, first in enumerate(sources):
        for second in sources[i + 1:]:
            dated = any(re.search(r"\d", s["title"]) for s in (first, second)) or bool(
                re.search(r"duyuru|rapor|güncel", (first["title"] + second["title"]).lower()))
            for a in sentences(first["text"]):
                for b in sentences(second["text"]):
                    x, y = _stems(a), _stems(b)
                    same = len(x & y) / (min(len(x), len(y)) or 1)
                    if len(x & y) < 2 or a == b:
                        continue
                    m, n = numbers(a), numbers(b)
                    if same >= 0.6 and m and n and m != n or dated and same >= 0.4:
                        return True
    return False
