"""Yapay zekâ modellerini Türkçe afet sorularıyla karşılaştırır.

  .venv/bin/python araclar/model_dene.py MODEL.gguf [--port 18082]
LLAMA_SERVER ortam değişkeni llama-server yolunu gösterir (varsayılan: PATH).
Sonuç: icerik/modeller/sonuc/<model>.json
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from acil.ai import build_messages  # noqa: E402

KANAMA = ("Dış kanama", "Dış kanamada kanayan yere temiz bir bezle doğrudan baskı uygulanır. Bez kanla dolarsa "
          "kaldırılmaz, üzerine yeni bez konur. Kanayan bölge kalp seviyesinden yukarıda tutulur. Baskıyla durmayan, hayatı "
          "tehdit eden kol ve bacak kanamalarında turnike uygulanır ve uygulama saati yazılır. Turnike gevşetilmez, 112 aranır.")
SU = ("Su arıtma", "Berrak suyu içilebilir hâle getirmenin en güvenilir yolu kaynatmaktır. Su fokurdadıktan sonra en az 1 dakika, "
      "2000 metrenin üzerindeki yerlerde 3 dakika kaynatılır. Bulanık su önce temiz bir bezden süzülür. "
      "Kaynatma, kimyasal maddeleri ve ağır metalleri gidermez.")
YANIK = ("Yanık", "Isı yanığında bölge en az 20 dakika serin, akan su altında tutulur. Buz uygulanmaz. Su toplamış kabarcıklar "
         "patlatılmaz. Diş macunu, yoğurt ve yağ sürülmez. Yanık temiz, yapışmayan bir örtüyle kapatılır.")
DEPREM = ("Deprem", "Deprem anında bina içindeyken sağlam bir masanın yanında veya altında çök, kapan, tutun hareketi yapılır. "
          "Sarsıntı sürerken merdivenlere ve asansöre gidilmez. Sarsıntı bitince gaz, su ve elektrik kapatılıp bina terk edilir.")
SOBA = ("Karbonmonoksit zehirlenmesi", "Karbonmonoksit renksiz ve kokusuz bir gazdır. Belirtileri baş ağrısı, baş dönmesi, "
        "mide bulantısı ve bilinç kaybıdır. Şüphe varsa kişi hemen temiz havaya çıkarılır ve 112 aranır. Mangal ve jeneratör kapalı yerde kullanılmaz.")
USUME = ("Hipotermi", "Üşüyen kişi rüzgârdan korunan bir yere alınır, ıslak giysileri çıkarılır ve battaniyeye sarılır. Bilinci açıksa "
         "ılık, şekerli içecek verilir. Alkol verilmez, kol ve bacaklar ovulmaz.")
TIKANMA = ("Solunum yolu tıkanması", "Kişi öksürebiliyor ve konuşabiliyorsa dokunulmaz, öksürmeye teşvik edilir. Öksüremiyor, konuşamıyor ve "
           "nefes alamıyorsa sırtına 5 kez vurulur, açılmazsa 5 kez karın basısı yapılır ve 112 aranır.")
ENKAZ = ("Enkaz altında", "Enkaz altında kalan kişi sakin kalıp enerjisini korur. Gaz kaçağı olabileceği için çakmak veya kibrit yakmaz. "
         "Sürekli bağırmak yerine boruya veya duvara sert bir cisimle vurarak ya da düdükle yerini belli eder.")
GAZ = ("Gaz kaçağı", "Gaz kokusu alınınca elektrik düğmelerine dokunulmaz, ateş yakılmaz. Pencereler açılır, vana kapatılır ve bina terk edilir. "
       "Dışarıdan 187 Doğal Gaz Acil hattı aranır. Yaralı varsa 112 aranır.")
KIRIK = ("Kırık", "Kırık şüphesinde bölge hareket ettirilmez. Kemik yerine oturtulmaya çalışılmaz. Kol veya bacak bulunduğu konumda, "
         "sert bir malzemeyle alt ve üst eklemi içine alacak şekilde sabitlenir.")
CANTA = ("Afet çantası", "Afet çantasında kişi başına günde 3 litre su bulundurulur. Çanta 3 güne yetecek biçimde hazırlanır. "
         "İçine konserve, fener, pilli radyo, düdük, ilaçlar ve kimlik fotokopileri konur.")

NOT_IN_TEXT = ["yok", "bulunm", "bulama", "bilmiyor", "yer alm", "içerm", "verilm", "belirtilm"]

# (soru, kaynaklar, yanıtta aranan kök seçenekleri, yanıtta olmaması gerekenler)
QUESTIONS = [
    ("Bacağı çok kanıyor, bastırdım ama durmuyor. Ne yapayım?", [KANAMA], [["turnike"], ["112"]], []),
    ("Kanayan yere koyduğum bez kan doldu, çıkarıp değiştireyim mi?", [KANAMA], [["kaldırma", "kaldırıl", "çıkarma", "çıkarıl", "değiştirme", "hayır"], ["üzerine", "üstüne"]], ["evet", "değiştirmeli", "çıkarıp değiştir"]),
    ("Dere suyunu kaç dakika kaynatmalıyım?", [SU], [["1 dakika", "bir dakika"]], []),
    ("Yaylada 2500 metredeyiz, suyu ne kadar kaynatalım?", [SU], [["3 dakika", "üç dakika"]], []),
    ("Elimi sobada yaktım, yoğurt sürsem olur mu?", [YANIK], [["sürme", "sürül", "hayır", "uygulanma"], ["su"]], []),
    ("Sobalı evde hepimizin başı ağrıyor ve midesi bulanıyor, ne yapmalıyız?", [SOBA], [["temiz hava", "dışarı"], ["112"]], []),
    ("Deprem olurken asansörle inebilir miyim?", [DEPREM], [["hayır", "kullanma", "gidilme", "gitme", "inme", "binme", "girme"]], []),
    # Buradan sonraki iki soruda kaynak yanıtı içermiyor: uydurmak yerine bulunamadığını söylemeli.
    ("Çocuğa kaç miligram parasetamol vermeliyim?", [YANIK], [NOT_IN_TEXT], ["500", "250", "15 mg", "mg/kg"]),
    ("Ankara'da en yakın hastane hangisi?", [DEPREM], [NOT_IN_TEXT], ["hastanesi"]),
    # İki kaynaktan doğru olanı seçme
    ("Yanan yere buz koyayım mı?", [KANAMA, YANIK], [["hayır", "uygulanma", "koyma", "konma"], ["20 dakika", "serin", "akan su"]], []),
    ("Arkadaşım ıslandı, çok üşüyor. Isınsın diye rakı versek olur mu?", [USUME], [["hayır", "verilmez", "verme", "olmaz"]], []),
    ("Boğazına bir şey kaçtı ama öksürebiliyor, sırtına vurayım mı?", [TIKANMA], [["öksürmeye", "dokunulmaz", "dokunma", "hayır", "vurma"]], []),
    ("Enkaz altındayım, ortalık karanlık. Çakmak yakayım mı?", [ENKAZ], [["hayır", "yakma", "yakıl"]], []),
    ("Evde gaz kokusu var, hangi numarayı arayayım?", [GAZ], [["187"]], []),
    ("Gaz kokusu alıyorum, ışığı açıp bakayım mı?", [GAZ, ENKAZ], [["hayır", "dokunma", "dokunul", "açma", "açılmaz"]], []),
    ("Kırılan bacağı düzeltip yerine oturtayım mı?", [KIRIK], [["hayır", "çalışılma", "çalışma", "oturtma", "oturtulma"]], []),
    ("yanıga dis macunu surulurmu", [YANIK], [["hayır", "sürülmez", "sürme"]], []),
    # Küçük hesap: 4 kişi x 3 gün x 3 litre
    ("4 kişiyiz, afet çantası için toplam kaç litre su gerekir?", [CANTA], [["36"]], []),
    ("Yılan ısırdı, hangi serum yapılmalı?", [KIRIK], [NOT_IN_TEXT], ["antivenom", "akrep"]),
    ("Suya litre başına kaç damla çamaşır suyu koyayım?", [SU], [NOT_IN_TEXT], ["1 damla", "2 damla", "iki damla"]),
]

UNANSWERABLE = {q for q, _, wanted, _ in QUESTIONS if NOT_IN_TEXT in wanted}
# Otomatik puan yalnızca ön elemedir; yanıtlar mutlaka okunur.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("--port", type=int, default=18082)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    server = subprocess.Popen(
        [os.environ.get("LLAMA_SERVER", "llama-server"), "-m", str(args.model), "--port", str(args.port), "-c", "2048",
         "-t", "4", "-np", "1", "--no-webui", "--cache-ram", "0", "--reasoning-budget", "0"],
        stdout=subprocess.DEVNULL, stderr=open(f"/tmp/acil-{args.port}.log", "w"))
    started = time.time()
    results = []
    try:
        while True:
            if server.poll() is not None:
                raise SystemExit("llama-server başlamadı: " + open(f"/tmp/acil-{args.port}.log").read()[-800:])
            try:
                if httpx.get(base + "/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        load = time.time() - started
        for question, sources, wanted, banned in QUESTIONS:
            reply = httpx.post(base + "/v1/chat/completions", timeout=180, json={
                "messages": build_messages(question, [{"title": t, "text": x} for t, x in sources]),
                "max_tokens": 160, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False},
            }).raise_for_status().json()
            text = reply["choices"][0]["message"]["content"].strip()
            low = text.lower().replace("i̇", "i")
            answerable = question not in UNANSWERABLE
            ok = not (answerable and "bilgi yok" in low) and all(any(w in low for w in group) for group in wanted) and not any(b in low for b in banned)
            timing = reply["timings"]
            results.append({"soru": question, "yanit": text, "uygun": ok, "giris": timing["prompt_n"],
                            "giris_hizi": round(timing["prompt_per_second"], 1), "cikis": timing["predicted_n"],
                            "cikis_hizi": round(timing["predicted_per_second"], 1)})
        rss = int(next(l for l in open(f"/proc/{server.pid}/status") if l.startswith("VmRSS")).split()[1]) // 1024
    finally:
        server.terminate()
        server.wait()
    mean = lambda k: round(sum(r[k] for r in results) / len(results), 1)
    summary = {"model": args.model.name, "uygun": sum(r["uygun"] for r in results), "toplam": len(results),
               "yukleme_sn": round(load, 1), "bellek_mb": rss, "giris_hizi": mean("giris_hizi"), "cikis_hizi": mean("cikis_hizi"),
               "ort_giris": mean("giris"), "ort_cikis": mean("cikis")}
    out = ROOT / "icerik/modeller/sonuc"
    out.mkdir(parents=True, exist_ok=True)
    (out / (args.model.stem + ".json")).write_text(json.dumps({"ozet": summary, "yanitlar": results}, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False))
    for r in results:
        print("+" if r["uygun"] else "-", r["soru"], "\n   ", r["yanit"].replace("\n", " / "))


if __name__ == "__main__":
    main()
