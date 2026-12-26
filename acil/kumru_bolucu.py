"""Kumru'nun sözcük bölücüsü (tokenizer), saf Python ile.

llama.cpp Kumru'nun ön bölme kuralını tanımıyor: dönüştürülen dosya metni başka türlü böler ve model kendi
eğitildiğinden farklı parçalar görür. Bu yüzden Kumru'ya metin değil, burada bölünmüş token numaraları gönderilir
(llama-server /completion, "prompt": [numaralar]). Bağımlılığı yoktur; Hugging Face `tokenizers` ile aynı sonucu
verdiği tests/test_kumru_bolucu.py'de ve .yerel/kumru/bolucu_dene.py ile büyük bir metin üzerinde denenir.

Kumru'nun kuralındaki ters bölüler iki kez yazılmış: harf ve boşluk kuralları tutmaz, yalnız tek rakam ve noktalama
öbekleri ayrılır; harfler ve boşluklar bölünmeden kalır ("ĠanÄ±ndaĠ" gibi boşlukla biten parçalar bu yüzdendir).
Aşağıdaki desen o kuralın Python karşılığıdır; tuhaf görünen seçenekler özgün kuraldaki yazım hatalarının birebir
karşılığıdır ve yalnız metinde ters bölü geçerse işe karışır.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

# Oniguruma'nın \s'i: Python'un \s'inden farklı olarak \x1c-\x1f'yi içermez.
_WS = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
_PUNCT = rf"(?:[^{_WS}\w]|_)"  # [^\s\p{{L}}\p{{N}}]: Python'un \w'si harf, sayı ve alt çizgidir
_SPLIT = re.compile(
    r"\d"
    r"|\\p\{N\}"
    rf"| ?{_PUNCT}+[\r\n]*"
    r"|[^\\rnp{L}N]?\\p\{L\}+"
    r"|\\s*[\\rn]+"
    r"|\\s+(?!\\S)"
    r"|\\s+"
)


def _byte_map() -> dict[int, str]:
    """GPT-2'nin bayt → görünür karakter eşlemesi (ByteLevel)."""
    keep = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    chars, n = keep[:], 0
    for b in range(256):
        if b not in keep:
            keep.append(b)
            chars.append(256 + n)
            n += 1
    return dict(zip(keep, map(chr, chars)))


MARK = "acil.bolucu"  # GGUF'ta bu anahtar "kumru" ise metni bu bölücü böler (.yerel/kumru/donustur.py yazar)
_GGUF_TYPES = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def gguf_metadata(path: Path) -> dict:
    """GGUF dosyasının başındaki anahtar-değer bilgisi (sözlük dahil); tensörler okunmaz."""
    import struct

    with open(path, "rb") as f:
        def read(fmt):
            size = struct.calcsize(fmt)
            return struct.unpack(fmt, f.read(size))[0]

        def text():
            return f.read(read("<Q")).decode("utf-8", errors="surrogateescape")

        def value(kind):
            if kind == 8:
                return text()
            if kind == 9:
                inner, n = read("<I"), read("<Q")
                return [value(inner) for _ in range(n)]
            return read(_GGUF_TYPES[kind])

        if f.read(4) != b"GGUF":
            raise ValueError("GGUF değil")
        read("<I")
        read("<Q")
        return {text(): value(read("<I")) for _ in range(read("<Q"))}


class KumruBolucu:
    def __init__(self, path: Path | None = None, *, vocab: dict | None = None, merges: list | None = None,
                 added: dict | None = None, special: dict | None = None):
        if path is not None:
            data = json.loads(Path(path).read_text("utf-8"))
            model = data["model"]
            assert model["type"] == "BPE" and model.get("ignore_merges") and not model.get("byte_fallback")
            vocab, merges = model["vocab"], model["merges"]
            added = {a["content"]: a["id"] for a in data["added_tokens"]}
            special = {a["content"]: a["id"] for a in data["added_tokens"] if a["special"]}
        self.vocab: dict[str, int] = vocab
        self.ranks = {tuple(m if isinstance(m, list) else m.split(" ")): i for i, m in enumerate(merges)}
        self.added, self.special = added, special
        self.names = {i: s for s, i in self.vocab.items()}
        self.unk = self.vocab.get("<UNK>", 1)
        self._bytes = _byte_map()
        self._back = {c: b for b, c in self._bytes.items()}
        # Eklenen tokenler (özel olmayan "system", "assistant", "content" dahil) metinde önce ayrılır; uzun olan önce.
        self._added_re = re.compile("|".join(re.escape(t) for t in sorted(self.added, key=len, reverse=True)))
        self._bpe = lru_cache(maxsize=50_000)(self._merge)

    @classmethod
    def from_gguf(cls, path: Path, meta: dict | None = None) -> "KumruBolucu":
        """Sözlük ve birleştirmeler GGUF'un içinden: ayrı bir dosya gerekmez. Türü 3 (denetim) olanlar özel,
        4 (kullanıcı tanımlı: "system", "assistant", "content") özel olmayan eklenmiş tokendir."""
        meta = meta or gguf_metadata(path)
        tokens, kinds = meta["tokenizer.ggml.tokens"], meta["tokenizer.ggml.token_type"]
        vocab = {t: i for i, t in enumerate(tokens)}
        added = {t: i for i, (t, k) in enumerate(zip(tokens, kinds)) if k in (3, 4)}
        special = {t: i for i, (t, k) in enumerate(zip(tokens, kinds)) if k == 3}
        return cls(vocab=vocab, merges=meta["tokenizer.ggml.merges"], added=added, special=special)

    def token(self, text: str) -> int:
        return self.added[text]

    def encode(self, text: str, specials: bool = True) -> list[int]:
        """specials=False: metin içindeki "<|eot_id|>" gibi yazılar özel token sayılmaz (kaynak metin için)."""
        ids: list[int] = []
        start = 0
        if specials:
            for m in self._added_re.finditer(text):
                ids += self._plain(text[start:m.start()])
                ids.append(self.added[m.group()])
                start = m.end()
        ids += self._plain(text[start:])
        return ids

    def _plain(self, text: str) -> list[int]:
        ids: list[int] = []
        pos = 0
        for m in _SPLIT.finditer(text):
            if m.start() > pos:
                ids += self._piece(text[pos:m.start()])
            if m.end() > m.start():
                ids += self._piece(m.group())
            pos = m.end()
        if pos < len(text):
            ids += self._piece(text[pos:])
        return ids

    def _piece(self, piece: str) -> tuple[int, ...]:
        return self._bpe("".join(self._bytes[b] for b in piece.encode("utf-8")))

    def _merge(self, word: str) -> tuple[int, ...]:
        if word in self.vocab:  # ignore_merges: sözlükte bütün olarak varsa birleştirme yapılmaz
            return (self.vocab[word],)
        parts = list(word)
        while len(parts) > 1:
            best = min(range(len(parts) - 1), key=lambda i: self.ranks.get((parts[i], parts[i + 1]), 1 << 30))
            pair = (parts[best], parts[best + 1])
            if pair not in self.ranks:
                break
            merged, i = [], 0
            while i < len(parts):
                if i < len(parts) - 1 and (parts[i], parts[i + 1]) == pair:
                    merged.append(parts[i] + parts[i + 1])
                    i += 2
                else:
                    merged.append(parts[i])
                    i += 1
            parts = merged
        return tuple(self.vocab.get(p, self.unk) for p in parts)

    def decode(self, ids: list[int]) -> str:
        out = bytearray()
        for i in ids:
            name = self.names.get(i, "")
            if name in self.special:
                continue
            out += bytes(self._back[c] for c in name if c in self._back)
        return out.decode("utf-8", errors="replace")

    def chat(self, messages: list[dict]) -> list[int]:
        """Kumru'nun sohbet kalıbı: <BOS> ve her mesaj için başlık, içerik, <|eot_id|>; sonunda yanıt başlığı.
        İçerik özel token sayılmaz: kaynak metinde "<|eot_id|>" yazsa bile mesaj bitmiş olmaz."""
        start, end, eot = self.token("<|start_header_id|>"), self.token("<|end_header_id|>"), self.token("<|eot_id|>")
        ids = [self.token("<BOS>")]
        for m in messages:
            # "\n\n" içerikle birlikte bölünür: Kumru boşluğu ayırmaz, ikisi tek parça olabilir.
            ids += [start, *self.encode(m["role"]), end, *self.encode("\n\n" + m["content"].strip(), specials=False), eot]
        return ids + [start, *self.encode("assistant"), end, *self.encode("\n\n")]
