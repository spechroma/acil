"""Uzun sayfalardan kaynak seçimini sınar: doğru metin, başka konulu paragrafların arasına konur.

  .venv/bin/python araclar/kaynak_dene.py [--set 1|2]            → yalnız seçim: yanıt metinde kaldı mı?
  .venv/bin/python araclar/kaynak_dene.py --set 2 --model M.gguf --secim eski|yeni [--ilk N]
"""

import argparse
import importlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "araclar")]
from acil import ai  # noqa: E402
from model_dene_100 import label  # noqa: E402


def old_select(paragraphs, words, limit=900):
    """Önceki yöntem: en çok örtüşen paragraflar, kaynak başına 900 karakter."""
    stems = {ai.fold(w)[:5] for w in words}
    score = lambda t: len(stems & {ai.fold(w)[:5] for w in re.findall(r"\w+", t)})
    chosen, size = [], 0
    for i in sorted(range(len(paragraphs)), key=lambda i: (-score(paragraphs[i]), i)):
        if size and size + len(paragraphs[i]) > limit:
            continue
        chosen.append(i)
        size += len(paragraphs[i])
        if size > limit * 0.8:
            break
    return "\n".join(paragraphs[i] for i in sorted(chosen))[:limit]


def pages(questions):
    """Her soru için iki sayfa: [(başlık, paragraflar), ...]."""
    r = random.Random(7)
    pool = list({t: x for q in questions if q[0] != "çelişen" for t, x in q[2]}.items())
    for q in questions:
        used = {t for t, _ in q[2]}
        other = [p for p in pool if p[0] not in used]
        r.shuffle(other)
        out = []
        for n in range(2):
            own = [q[2][n]] if n < len(q[2]) else []
            paragraphs = [x for _, x in own + other[n * 7:n * 7 + 7]]
            r.shuffle(paragraphs)
            out.append((own[0][0] if own else other[n * 7][0], paragraphs))
        yield q, out


def sources(q, page, how, limit=ai.MAX_SOURCE_CHARS):
    words = ai.keywords(q[1])[:6]
    pick = old_select if how == "eski" else ai.select
    return [{"title": t, "text": pick(p, words, 900 if how == "eski" else limit)} for t, p in page]


def choose(q, page, a):
    s = sources(q, page, a.secim, a.sinir)
    if a.ele:
        ai.mark(s, q[1])
        s = ai.for_model(s)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="1", choices="12")
    ap.add_argument("--model")
    ap.add_argument("--secim", default="yeni", choices=["eski", "yeni"])
    ap.add_argument("--sinir", type=int, default=ai.MAX_SOURCE_CHARS, help="kaynak başına karakter")
    ap.add_argument("--ngram", action="store_true", help="uygulamadaki taslaksız hızlandırma")
    ap.add_argument("--farkli", action="store_true", help="yalnız --sinir değişince metni değişen sorular")
    ap.add_argument("--ele", action="store_true", help="uygulamadaki gibi yalnız işaretli kaynaklar modele gider")
    ap.add_argument("--ad", help="sonuç dosyasının adı")
    ap.add_argument("--ilk", type=int, default=100)
    ap.add_argument("--port", type=int, default=18084)
    a = ap.parse_args()
    data = list(pages(importlib.import_module("soru_seti" if a.set == "1" else "soru_seti_2").QUESTIONS))[:a.ilk]
    if a.farkli:
        data = [(q, p) for q, p in data if sources(q, p, a.secim) != sources(q, p, a.secim, a.sinir)]
    pack = lambda q, p: choose(q, p, a)
    if a.ele:
        data = [(q, p) for q, p in data if len(pack(q, p)) < 2]
    if not a.model:
        for how in ("eski", "yeni"):
            kept = total = chars = 0
            lost = []
            for q, page in data:
                s = sources(q, page, how)
                chars += sum(len(x["text"]) for x in s)
                # Yanıtın ayırt edici sözü özgün metinde geçiyorsa seçilen metinde de kalmalı.
                for n, (_, text) in enumerate(q[2]):
                    marks = [w for w in q[3] or [] if re.search(w, text.lower())]
                    if marks:
                        total += 1
                        ok = all(re.search(w, s[n]["text"].lower()) for w in marks)
                        kept += ok
                        if not ok:
                            lost.append(q[1])
            print(f"{how}: yanıt metinde {kept}/{total}, ortalama {chars / len(data):.0f} karakter")
            for q in lost:
                print("   kayıp:", q)
        return
    server = subprocess.Popen([os.environ.get("LLAMA_SERVER", "llama-server"), "-m", a.model, "--port", str(a.port), "-c", "2048", "-t", "4", "-np", "1",
                               "--no-webui", "--cache-ram", "0", "--reasoning-budget", "0",
                               *(["--spec-type", "ngram-simple", "--spec-ngram-simple-size-n", "3", "--spec-ngram-simple-size-m", "6"] if a.ngram else [])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base, rows = f"http://127.0.0.1:{a.port}", []
    try:
        while True:
            if server.poll() is not None:
                raise SystemExit("llama-server başlamadı")
            try:
                if httpx.get(base + "/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.2)
        for q, page in data:
            s = pack(q, page)
            r = httpx.post(base + "/v1/chat/completions", timeout=180, json={"messages": ai.build_messages(q[1], s), "max_tokens": 120, "temperature": 0,
                           "chat_template_kwargs": {"enable_thinking": False}}).raise_for_status().json()
            text, t = r["choices"][0]["message"]["content"].strip(), r["timings"]
            rows.append({"soru": q[1], "kaynak": s, "yanit": text, "etiket": label(text, q[3], q[4]), "pn": t["prompt_n"], "pms": t["prompt_ms"], "gn": t["predicted_n"], "gms": t["predicted_ms"]})
    finally:
        server.terminate()
        server.wait()
    tot = lambda k: sum(x[k] for x in rows) / len(rows)
    summary = {"set": a.set, "secim": a.secim, "sinir": a.sinir, "ngram": a.ngram, "soru": len(rows), **{e: sum(x["etiket"] == e for x in rows) for e in "DEY?"}, "istem_token": round(tot("pn")), "okuma_sn": round(tot("pms") / 1000, 2), "yazma_sn": round(tot("gms") / 1000, 2)}
    out = ROOT / "icerik/modeller/sonuc/kaynak_secimi"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"set{a.set}_{a.ad or a.secim}.json").write_text(json.dumps({"ozet": summary, "yanitlar": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
