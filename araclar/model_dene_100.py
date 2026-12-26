"""Bir modeli 100 soruluk setle sınar; yanıtı, hızı ve belleği kaydeder.

  .venv/bin/python araclar/model_dene_100.py MODEL.gguf [--yonerge A|B] [--tokenizer tokenizer.json]
Otomatik etiket ön elemedir: D doğru, E eksik/"bilgi yok", Y yanlış, ? elle okunacak.
--tokenizer: metni Kumru'nun bölücüsüyle böler (acil/kumru_bolucu.py, cihazdakiyle aynı); Kumru GGUF'ları için.
--ngl N: N katmanı ekran kartına yükler (Vulkan'lı llama-server ile, LLAMA_SERVER=...).
"""

import argparse
import importlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "araclar")]
from acil.ai import build_messages  # noqa: E402

REFUSE = re.compile(r"bilgi(si|ler)?\W+(yok|bulun|yer alm|veril|mevcut değil)|metinde\W+(bu\W+)?yok|yoktur|belirtilme|bulunma(m|z)|yer alm|içerm|bahsedilm|verilmemiş|cevap ver(e)?m|yanıt ver(ile)?m|^\W*(bilgi )?yok\W*$")


def messages(style, question, sources):
    if style == "A":
        return build_messages(question, [{"title": t, "text": x} for t, x in sources])
    if style == "C":  # soru önce, "bilgi yok" yalnız gerçekten yoksa
        body = "\n\n".join(f"{t}: {x}" for t, x in sources)
        return [{"role": "system", "content": "Sen bir afet bilgi asistanısın. Verilen metni dikkatle oku ve soruyu metne dayanarak Türkçe, kısa yanıtla."},
                {"role": "user", "content": f"Soru: {question}\n\nMetin:\n{body}\n\nSoruyu metne göre yanıtla. Yanıt metinde hiç geçmiyorsa yalnızca \"Kaynaklarda bu bilgi yok.\" yaz."}]
    if style == "D":  # uygulamanın yönergesi, Kumru'nun kendi sistem iletisiyle
        msgs = build_messages(question, [{"title": t, "text": x} for t, x in sources])
        return [{"role": "system", "content": "Adın Kumru. VNGRS tarafından Türkçe için sıfırdan eğitilmiş bir dil modelisin."}, msgs[1]]
    body = "\n".join(f"{t}: {x}" for t, x in sources)
    return [{"role": "system", "content": "Sen yardımcı bir asistansın. Soruları verilen metne göre Türkçe ve kısa yanıtlarsın."},
            {"role": "user", "content": f'{body}\n\nBu metne göre soruyu kısaca yanıtla. Metin soruyla ilgisizse "bilgi yok" de.\n\nSoru: {question}'}]


def label(text, wanted, bad):
    low = text.lower().replace("i̇", "i")
    refused = bool(REFUSE.search(low))
    if wanted is None:
        return "D" if refused and not any(re.search(b, low) for b in bad) else "?"
    if any(re.search(b, low) for b in bad):
        return "Y"
    if all(re.search(w, low) for w in wanted):
        return "?" if refused else "D"
    return "E" if refused else "?"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model", type=Path)
    ap.add_argument("--yonerge", choices="ABCD", default="A")
    ap.add_argument("--tokenizer")
    ap.add_argument("--port", type=int, default=18083)
    ap.add_argument("--ngl", type=int, default=0)
    ap.add_argument("--etiket", default="", help="sonuç dosyası adına eklenir (ör. yönerge ya da ayar denemesi)")
    ap.add_argument("--ilk", type=int, default=100)
    ap.add_argument("--set", default="1", choices=["1", "2"], help="1: ilk set, 2: eğitimden ayrı tutulan set")
    a = ap.parse_args()
    QUESTIONS = importlib.import_module("soru_seti" if a.set == "1" else "soru_seti_2").QUESTIONS
    tok = None
    if a.tokenizer:
        from acil.kumru_bolucu import KumruBolucu
        tok = KumruBolucu(Path(a.tokenizer))
    base = f"http://127.0.0.1:{a.port}"
    server = subprocess.Popen([os.environ.get("LLAMA_SERVER", "llama-server"), "-m", str(a.model), "--port", str(a.port), "-c", "2048",
                               "-t", "4", "-np", "1", "--no-webui", "--cache-ram", "0", "--reasoning-budget", "0", "-ngl", str(a.ngl)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rows, start = [], time.time()
    try:
        while True:
            if server.poll() is not None:
                raise SystemExit("llama-server başlamadı")
            try:
                if httpx.get(base + "/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        load = time.time() - start
        for kind, question, sources, wanted, bad in QUESTIONS[:a.ilk]:
            msgs, t0 = messages(a.yonerge, question, sources), time.time()
            if tok:
                r = httpx.post(base + "/completion", timeout=180, json={"prompt": tok.chat(msgs), "n_predict": 120, "temperature": 0}).raise_for_status().json()
                text = r["content"]
            else:
                r = httpx.post(base + "/v1/chat/completions", timeout=180, json={"messages": msgs, "max_tokens": 120, "temperature": 0,
                               "chat_template_kwargs": {"enable_thinking": False}}).raise_for_status().json()
                text = r["choices"][0]["message"]["content"]
            t = r["timings"]
            rows.append({"tur": kind, "soru": question, "yanit": text.strip(), "etiket": label(text.strip(), wanted, bad), "sure": round(time.time() - t0, 2),
                         "pn": t["prompt_n"], "pms": t["prompt_ms"], "gn": t["predicted_n"], "gms": t["predicted_ms"]})
        mem = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in open(f"/proc/{server.pid}/status") if l.startswith(("VmHWM", "RssAnon"))}
    finally:
        server.terminate()
        server.wait()
    tot = lambda k: sum(r[k] for r in rows)
    summary = {"model": a.model.stem + a.etiket, "yonerge": a.yonerge, **{e: sum(r["etiket"] == e for r in rows) for e in "DEY?"},
               "okuma": round(tot("pn") / tot("pms") * 1000, 1), "yazma": round(tot("gn") / tot("gms") * 1000, 1), "tepe_mb": mem["VmHWM"], "ozel_mb": mem["RssAnon"],
               "ort_sure": round(tot("sure") / len(rows), 2), "ort_yazilan": round(tot("gn") / len(rows), 1), "yukleme": round(load, 1)}
    out = ROOT / "icerik/modeller/sonuc" / ("100soru" if a.set == "1" else "100soru_set2")
    out.mkdir(parents=True, exist_ok=True)
    if a.ilk == 100:
        (out / f"{a.model.stem}{a.etiket}{'' if a.yonerge == 'A' else '-' + a.yonerge}.json").write_text(json.dumps({"ozet": summary, "yanitlar": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
