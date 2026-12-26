"""Yerel yapay zekâ: önce Kiwix'te arar, bulunan metne dayanarak yanıtlar."""

import asyncio
import html
import itertools
import json
import logging
import math
import os
import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import httpx

from .kumru_bolucu import MARK as BOLUCU_MARK
from .kumru_bolucu import KumruBolucu, gguf_metadata
from .check import conflicting, sentences, unsupported
from .critical import guide_topic, topic
from .guide import Guide
from .places import fold

log = logging.getLogger("acil")

SYSTEM = (
    "Afet bilgi cihazısın. Yalnızca verilen metne dayanarak Türkçe, kısa ve açık yanıt ver. "
    "Metnin söylediğinin tersini söyleme, metinde olmayan ad, doz veya sayı yazma. En fazla 3 cümle."
)
CONFLICT = (
    "Bu metinler birbirinden farklı bilgi veriyor. Tarih veya saat yazıyorsa yalnız en yenisine göre yanıt ver. "
    "Yazmıyorsa iki bilgiyi de kaynağının adıyla söyle. "
)
NOT_FOUND = "Kaynaklarda bu bilgi yok."
SYSTEM_EN = (
    "You are an emergency information device. Answer in English, briefly and clearly, using only the given text. "
    "Never contradict the text, and never add a name, dose or number that is not in it. At most 3 sentences."
)
CONFLICT_EN = (
    "These texts disagree. If they give a date or time, answer only from the newest one. "
    "If they do not, give both with the name of each source. "
)
NOT_FOUND_EN = "The sources do not say."
MAX_SOURCES = 2
MAX_SOURCE_CHARS = 600  # Pi 4'te girdiyi okumak da zaman alır, kısa tutulur
CRITICAL_CHARS = 1500  # kritik konuda metni model değil kullanıcı okur
MAX_TOKENS = 220
IDLE_SECONDS = 180
CLOSE = 0.7  # bu yakınlıktaki sözcük aynı sözcük sayılır
MIN_COVERED = 0.6  # maddede bulunması gereken konu payı

STOPWORDS = set(
    "acaba ama ben bana bir biz bu cok da daha de diye en gibi hangi hangisi icin ile ise kac kadar ki kim mi "
    "misin miyim mu mü muyum nasil ne neden nedir nerede nereye niye olan olarak olur olursa onu sen siz "
    "var ve veya ya yap yapayim yapilir yapmaliyim yapmali yapmaliyiz yapabilirim yok gerekir lazim "
    "sirasinda sonra once eger her hemen icinde uzerinde ederim edilir etmeliyim verilir "
    "nereden nerde gelir neler nelerdir nasildir zaman simdi lutfen bilgi anlat soyle".split()
    + "about an and are as at by can could did do does for from get give had has have how if in into is it its me my of on or our "
    "please should so some tell than that the their them then there these they this to was we were what when where which who why "
    "will with would you your".split()
)


def build_messages(question: str, sources: list[dict], lang: str = "tr") -> list[dict]:
    body = "\n\n".join(f"{s['title']}: {s['text']}" for s in sources)
    hint = CONFLICT if conflicting(sources) else ""  # yalnız gerektiğinde: diğer soruların yönergesi değişmez
    if lang == "en":
        return [
            {"role": "system", "content": SYSTEM_EN},
            {"role": "user", "content": (
                f"Text:\n{body}\n\nQuestion: {question}\n\n"
                f"{CONFLICT_EN if hint else ''}If the text has the answer, give it briefly. If not, write only: {NOT_FOUND_EN}"
            )},
        ]
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": (
            f"Metin:\n{body}\n\nSoru: {question}\n\n"
            f"{hint}Yanıt metinde varsa kısaca söyle. Yoksa sadece şunu yaz: {NOT_FOUND}"
        )},
    ]


def keywords(question: str) -> list[str]:
    words = re.findall(r"\w+", re.sub(r"['’]\w+", "", question))  # Ankara'nın → Ankara
    return list(dict.fromkeys(w for w in words if len(w) > 1 and fold(w) not in STOPWORDS))


class _Text(HTMLParser):
    """Maddeden paragraf ve liste metnini çıkarır; tablo, dipnot ve betikleri atlar."""

    SKIP = {"table", "style", "script", "sup", "nav", "footer", "figure", "head"}
    BLOCK = {"p", "li", "dd"}

    def __init__(self):
        super().__init__()
        self.paragraphs, self._current, self._skip, self._depth = [], [], 0, 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in self.BLOCK:
            self._flush()
            self._depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self._flush()
            self._depth = max(0, self._depth - 1)

    def handle_data(self, data):
        if self._depth and not self._skip:
            self._current.append(data)

    def _flush(self):
        text = " ".join("".join(self._current).split())
        if len(text) > 30 and not text.startswith("↑"):  # ↑: Vikipedi dipnotu
            self.paragraphs.append(text)
        self._current = []


def extract(html: str) -> list[str]:
    parser = _Text()
    parser.feed(html)
    parser.close()
    parser._flush()
    return parser.paragraphs


_SUFFIX = re.compile(r"(l[ea]r|[dt][ea]|n?[iu]n?|[ea]|s[iu]|y[eaiu]|n[ea])\w{0,4}")


def _likeness(word: str, other: str) -> float:
    """Aranan sözcükle metindeki sözcüğün kök yakınlığı: "kanıyor" ile "kanama" az, "çarpan" ile "çarpması" çok."""
    if word == other:
        return 1.0
    if len(word) <= 4 and other.startswith(word):
        # Kısa sözcük başka sözcüğün başı olabilir: "sel" ile "selde" aynı, "Selim" değil.
        return 1.0 if _SUFFIX.fullmatch(other[len(word):]) and other[len(word):] not in ("im", "um") else 0.0
    same = len(os.path.commonprefix((word, other)))
    return 1.0 if same >= 5 else {4: 0.7, 3: 0.3}.get(same, 0.0)


def _matches(text: str, words: list[str]) -> list[float]:
    own = {fold(w) for w in re.findall(r"\w+", text)}
    return [max((_likeness(w, o) for o in own), default=0.0) for w in words]


def select(paragraphs: list[str], words: list[str], limit: int = MAX_SOURCE_CHARS) -> str:
    """Soruyla en ilgili paragrafları özgün sırasıyla seçer; sığmayan paragrafı cümle sınırında kısaltır."""
    words = [fold(w) for w in words]
    found = [_matches(p, words) for p in paragraphs]
    # Az paragrafta geçen sözcük konuyu daha iyi belirler.
    weight = [1 / (1 + sum(column)) for column in zip(*found)]
    score = [sum(w * f for w, f in zip(weight, row)) for row in found]
    chosen, size = {}, 0
    for i in sorted(range(len(paragraphs)), key=lambda i: (-score[i], i)):
        room = limit - size
        if chosen and (not score[i] or len(paragraphs[i]) > room):
            continue  # ilgisiz paragrafla yer doldurmak yalnızca zaman kaybettirir
        chosen[i] = _shorten(paragraphs[i], words, weight, room)
        size += len(chosen[i]) + 1
        if size > limit * 0.8:
            break
    return "\n".join(chosen[i] for i in sorted(chosen))


def _shorten(text: str, words: list[str], weight: list[float], room: int) -> str:
    """Metnin, soruyla en çok örtüşen kesintisiz cümle dizisini verir."""
    if len(text) <= room:
        return text
    parts, best = sentences(text), (-1.0, "")
    for i in range(len(parts)):
        run = parts[i]
        for following in parts[i + 1:]:
            if len(run) + 1 + len(following) > room:
                break
            run += " " + following
        value = sum(w * f for w, f in zip(weight, _matches(run[:room], words)))
        if value > best[0]:
            best = (value, run[:room])
    return best[1]


def mark(sources: list[dict], question: str, count: int = 2) -> None:
    """Soruya en yakın cümleleri işaretler; kullanıcı modeli beklemeden yanıtı görebilir."""
    words = [fold(w) for w in keywords(question)[:6]]
    parts = [(s, part) for s in sources for part in sentences(s["text"])]
    found = [_matches(part, words) for _, part in parts]
    weight = [1 / (1 + sum(column)) for column in zip(*found)]
    score = [sum(w * f for w, f in zip(weight, row)) for row in found]
    for s in sources:
        s["marks"] = []
    for i in sorted(range(len(parts)), key=lambda i: -score[i])[:count]:
        if score[i]:
            parts[i][0]["marks"].append(parts[i][1])


def for_model(sources: list[dict]) -> list[dict]:
    """Modelin okuyacağı kaynaklar: işaretli cümlesi olmayan atlanır, çünkü Pi 4'te okumak yavaştır."""
    if conflicting(sources):
        return sources
    return [s for s in sources if s["marks"]] or sources


ATOM = {"a": "http://www.w3.org/2005/Atom", "dc": "http://purl.org/dc/terms/"}


async def languages(client) -> list[dict]:
    """Kütüphanedeki kitapların dilleri. Kiwix farklı dillerdeki kitapları tek aramada birleştirmez, dil başına aranır."""
    reply = await client.get("/catalog/v2/languages")
    if reply.status_code != 200:
        return []
    return [{"kod": e.findtext("dc:language", "", ATOM), "ad": e.findtext("a:title", "", ATOM)} for e in ET.fromstring(reply.content).findall("a:entry", ATOM)]


SEARCH_RESULTS = 15
ARTICLE_CHARS = 60_000  # çok uzun maddenin baş kısmı okunur


def _plain(html_text: str) -> str:
    """Arama özetindeki ve başlıktaki HTML'i düz metne çevirir."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", html_text))).strip()


def _snippet(element) -> str:
    """kiwix-serve özeti <b> etiketli ve "..." ile çevrili gelir: düz metin, başında ve sonunda tek "…"."""
    text = _plain("".join(element.itertext())).strip(". ") if element is not None else ""
    return f"…{text}…" if text else ""


class Library:
    """kiwix-serve üzerinden kaynak bulma."""

    def __init__(self, base: str, transport=None):
        self._base = base
        self._transport = transport

    async def languages(self) -> list[dict]:
        try:
            async with httpx.AsyncClient(base_url=self._base, timeout=5, transport=self._transport) as client:
                return await languages(client)
        except (httpx.HTTPError, ET.ParseError):
            return []

    async def _search(self, client, pattern: str, codes: list[str]) -> tuple[list[dict], int]:
        """Bulunan maddeler ve toplam sonuç sayısı, bütün dillerde."""
        parts = await asyncio.gather(*(self._search_one(client, pattern, code) for code in codes or [None]))
        # Her dilin ilk sonucu, sonra ikincisi: bir dil ötekini listeden atmaz.
        hits = [h for row in itertools.zip_longest(*(p for p, _ in parts)) for h in row if h]
        return hits, sum(n for _, n in parts)

    async def _search_one(self, client, pattern: str, code: str | None) -> tuple[list[dict], int]:
        only = {"books.filter.lang": code} if code else {}
        reply = await client.get("/search", params={"pattern": pattern, "format": "xml", "pageLength": 5, **only})
        if reply.status_code != 200:
            return [], 0
        root = ET.fromstring(reply.content)
        hits = [
            {"title": item.findtext("title") or "", "path": item.findtext("link") or ""}
            for item in root.iter("item")
        ]
        total = re.sub(r"\D", "", root.findtext(".//{http://a9.com/-/spec/opensearch/1.1/}totalResults") or "")
        return hits, int(total) if total else len(hits)

    async def search(self, pattern: str) -> dict:
        """Panelin kendi arama listesi: her dilden sonuçlar, kısa özetiyle."""
        async with httpx.AsyncClient(base_url=self._base, timeout=10, transport=self._transport) as client:
            spoken = await languages(client)
            codes = [x["kod"] for x in spoken] if len(spoken) > 1 else [None]

            async def one(code):
                only = {"books.filter.lang": code} if code else {}
                reply = await client.get("/search", params={"pattern": pattern, "format": "xml", "pageLength": SEARCH_RESULTS, **only})
                if reply.status_code != 200:
                    return []
                return [
                    {"title": item.findtext("title") or "", "path": item.findtext("link") or "",
                     "snippet": _snippet(item.find("description")), "dil": code or (spoken[0]["kod"] if spoken else None)}
                    for item in ET.fromstring(reply.content).iter("item")
                ]

            parts = await asyncio.gather(*(one(code) for code in codes))
        hits = [h for part in parts for h in part if h["path"].startswith("/content/")]
        return {"diller": spoken, "sonuclar": hits}

    async def article(self, path: str) -> dict:
        """Sesli okuma için maddenin başlığı ve paragrafları."""
        async with httpx.AsyncClient(base_url=self._base, timeout=10, transport=self._transport) as client:
            page = await client.get(path, follow_redirects=True)
        if page.status_code != 200:
            raise LookupError(path)
        title = re.search(r"<title[^>]*>(.*?)</title>", page.text, re.S | re.I)
        paragraphs, size = [], 0
        for paragraph in extract(page.text):
            size += len(paragraph)
            if size > ARTICLE_CHARS:
                break
            paragraphs.append(paragraph)
        return {"baslik": _plain(title.group(1)) if title else "", "paragraflar": paragraphs}

    async def find(self, question: str, subject: str | None = None) -> list[dict]:
        """Soruya uygun maddeler. subject verilirse her madde o konuyu içermek zorundadır."""
        words = keywords(question)[:6]
        if subject:
            words = list(dict.fromkeys(subject.split() + words))[:8]
        if not words:
            return []
        async with httpx.AsyncClient(base_url=self._base, timeout=10, transport=self._transport) as client:
            # Kiwix tüm sözcükleri birlikte arar; sonuç yoksa sözcükler tek tek denenir.
            spoken = [x["kod"] for x in await languages(client)]
            codes = spoken if len(spoken) > 1 else []
            patterns = list(dict.fromkeys(([subject] if subject else []) + [" ".join(words), *words]))
            found = dict(zip(patterns, await asyncio.gather(*(self._search(client, p, codes) for p in patterns))))
            hits = [h for part, _ in found.values() for h in part if h["path"].startswith("/content/")]
            # Kütüphanede az geçen sözcük sorunun konusudur ("turnike"), çok geçen değildir ("uygulanır").
            names = [fold(w) for w in words]
            weight = [1 / math.log2(2 + found[w][1]) for w in words]

            def covered(text):
                return sum(w for w, m in zip(weight, _matches(text, names)) if m >= CLOSE) / sum(weight)

            order = {h["path"]: i for i, h in reversed(list(enumerate(hits)))}
            unique = {h["path"]: h for h in hits}.values()
            sources = []
            for hit in sorted(unique, key=lambda h: (-covered(h["title"]), order[h["path"]]))[:8]:
                page = await client.get(hit["path"], follow_redirects=True)
                if page.status_code != 200:
                    continue
                text = select(extract(page.text), words, CRITICAL_CHARS if subject else MAX_SOURCE_CHARS)
                whole = hit["title"] + " " + text
                # Soruyla ilgisiz madde modeli yanıltır; hiç kaynak vermemek daha iyidir.
                if subject:
                    # Kritik konuda sözcüğün metinde geçmesi yetmez, madde o konuyu anlatmalıdır.
                    parts = [fold(w) for w in subject.split()]
                    about = max(_matches(hit["title"], parts)) == 1 or any(min(_matches(hit["title"], aid)) == 1 for aid in (["ilk", "yardim"], ["first", "aid"]))
                    fits = about and min(_matches(whole, parts)) == 1
                else:
                    fits = covered(whole) >= MIN_COVERED
                if text and fits:
                    sources.append({"title": hit["title"], "path": hit["path"], "text": text})
                if len(sources) == MAX_SOURCES:
                    break
            return sources


class Model:
    """llama-server sürecini istenince başlatır, boşta kalınca kapatır."""

    def __init__(self, path: Path | None, port: int, binary: str | None = None):
        self.path = path
        self.port = port
        self._binary = binary or os.environ.get("LLAMA_SERVER", "llama-server")
        self._process: asyncio.subprocess.Process | None = None
        self._start_lock = asyncio.Lock()
        self.busy = asyncio.Lock()
        self.warming = False
        self._last_used = 0.0
        self._tokenizer = None  # Kumru: metni uygulama böler (acil/kumru_bolucu.py), modele numara gider
        self._checked = False

    def tokenizer(self):
        """GGUF'ta "acil.bolucu: kumru" yazıyorsa Kumru'nun bölücüsü; yoksa None (metni llama-server böler)."""
        if not self._checked and self.path is not None:
            self._checked = True
            try:
                meta = gguf_metadata(self.path)
                if meta.get(BOLUCU_MARK) == "kumru":
                    self._tokenizer = KumruBolucu.from_gguf(self.path, meta)
            except (OSError, ValueError, KeyError) as error:
                log.error("Model bilgisi okunamadı: %s", error)
        return self._tokenizer

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def start(self) -> None:
        async with self._start_lock:
            self._last_used = time.monotonic()
            if self.running:
                return
            # --cache-ram 0: varsayılan ayar eski soruları saklamak için 8 GB'a kadar bellek kullanır.
            self._process = await asyncio.create_subprocess_exec(
                self._binary, "-m", str(self.path), "--host", "127.0.0.1", "--port", str(self.port),
                "-c", "2048", "-t", str(os.cpu_count() or 4), "-np", "1", "--no-webui", "--cache-ram", "0", "--reasoning-budget", "0",
                # Yanıt çoğunlukla kaynaktaki sözleri yineler; bunları tahmin edip toplu doğrulamak yazmayı hızlandırır.
                "--spec-type", "ngram-simple", "--spec-ngram-simple-size-n", "3", "--spec-ngram-simple-size-m", "6",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            async with httpx.AsyncClient(timeout=2) as client:
                for _ in range(600):
                    if not self.running:
                        raise RuntimeError("llama-server beklenmedik biçimde kapandı")
                    try:
                        if (await client.get(f"http://127.0.0.1:{self.port}/health")).status_code == 200:
                            return
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)
            await self.stop()
            raise RuntimeError("model zamanında yüklenemedi")

    async def stop(self) -> None:
        if self.running:
            self._process.terminate()
            try:
                await asyncio.wait_for(self._process.wait(), 5)
            except asyncio.TimeoutError:
                self._process.kill()
                await self._process.wait()
        self._process = None

    async def stop_if_idle(self) -> None:
        if self.running and not self.busy.locked() and time.monotonic() - self._last_used > IDLE_SECONDS:
            await self.stop()

    async def warm(self) -> None:
        """Modeli yükler ve her soruda aynı olan yönergeyi okutur; ilk soru beklemesin."""
        if self.path is None or self.running or self.busy.locked():
            return
        async with self.busy:
            self.warming = True
            try:
                async for _ in self.stream(build_messages("", []), 1):
                    pass
            finally:
                self.warming = False

    async def stream(self, messages: list[dict], limit: int = MAX_TOKENS):
        await self.start()
        tok = await asyncio.to_thread(self.tokenizer)
        if tok:  # llama.cpp Kumru'nun ön bölme kuralını bilmez: numaralar gönderilir
            url = f"http://127.0.0.1:{self.port}/completion"
            body = {"prompt": tok.chat(messages), "n_predict": limit, "temperature": 0.1, "stream": True, "cache_prompt": True}
            pick = lambda data: data.get("content")
        else:
            url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
            body = {"messages": messages, "max_tokens": limit, "temperature": 0.1, "stream": True,
                    "chat_template_kwargs": {"enable_thinking": False}}
            pick = lambda data: data["choices"][0]["delta"].get("content")
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10, read=300)) as client:
                async with client.stream("POST", url, json=body) as reply:
                    reply.raise_for_status()
                    async for line in reply.aiter_lines():
                        if not line.startswith("data: ") or line == "data: [DONE]":
                            continue
                        text = pick(json.loads(line[6:]))
                        if text:
                            yield text
        finally:
            self._last_used = time.monotonic()


async def answer(question: str, library: Library, model: Model, guide: Guide | None = None, lang: str = "tr"):
    """Olay üretir: guide, sources, text, none, error, done. Kritik konuda model çalışmaz (critical: true)."""
    subject = topic(question)
    entries = guide.find(question, guide_topic(subject, question)) if guide and subject else []
    if entries:
        yield {"type": "guide", "entries": entries, "approved": guide.approved, "status": guide.status, "critical": True}
        yield {"type": "done", "critical": True}
        return
    try:
        sources = await library.find(question, subject)
    except (httpx.HTTPError, ET.ParseError) as error:
        log.error("Kütüphane araması başarısız: %s", error)
        yield {"type": "error", "text": "Kütüphaneye ulaşılamıyor.", "critical": bool(subject)}
        return
    if not sources:
        # Kaynak yoksa model hiç çalıştırılmaz: uydurma yanıt ve boşa pil tüketimi olmaz.
        yield {"type": "none", "critical": bool(subject)}
        return
    mark(sources, question)
    yield {"type": "sources", "sources": sources, "critical": bool(subject)}
    if subject:
        yield {"type": "done", "critical": True}
        return
    if model.busy.locked() and not model.warming:  # hazırlanıyorsa beklenir
        yield {"type": "error", "text": "Yapay zekâ başka bir soruyu yanıtlıyor. Kaynağı okuyabilir ya da birazdan yeniden sorabilirsin."}
        return
    async with model.busy:
        said = ""
        try:
            async for text in model.stream(build_messages(question, for_model(sources), lang)):
                said += text
                yield {"type": "text", "text": text}
        except (httpx.HTTPError, OSError, RuntimeError) as error:
            log.error("Yapay zekâ yanıt veremedi: %s", error)
            yield {"type": "error", "text": "Yapay zekâ yanıt veremedi."}
            return
    if strange := unsupported(said, question, sources):
        yield {"type": "check", "numbers": strange}
    yield {"type": "done", "critical": False}
