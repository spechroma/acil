"""Kumru bölücüsü: ön bölme kuralı, BPE, sohbet kalıbı, GGUF'tan okuma.

Özgün bölücüyle birebir karşılaştırma büyük dosya ister (.yerel/kumru): varsa burada da yapılır,
ayrıca .yerel/kumru/bolucu_dene.py 20 bin rastgele metinle dener.
"""

import json
import struct
from pathlib import Path

import pytest

from acil.config import ROOT
from acil.kumru_bolucu import _SPLIT, MARK, KumruBolucu, _byte_map, gguf_metadata

REAL = ROOT / ".yerel/kumru/kumru-2b/tokenizer.json"


def pieces(text):
    """Ön bölmenin verdiği parçalar: eşleşenler ve aradaki boşluklar (HF Split, Isolated)."""
    out, pos = [], 0
    for m in _SPLIT.finditer(text):
        if m.start() > pos:
            out.append(text[pos:m.start()])
        out.append(m.group())
        pos = m.end()
    return out + ([text[pos:]] if pos < len(text) else [])


def test_only_digits_and_punctuation_are_split():
    assert pieces("Deprem anında çök-kapan") == ["Deprem anında çök", "-", "kapan"]
    assert pieces("Saat 14:30'da") == ["Saat ", "1", "4", ":", "3", "0", "'", "da"]
    assert pieces("Yardım!\n\nSonra") == ["Yardım", "!\n\n", "Sonra"]
    assert pieces("a_b") == ["a", "_", "b"]  # alt çizgi harf sayılmaz
    assert pieces("x\x1cy") == ["x", "\x1c", "y"]  # Python'un \s'i \x1c'yi boşluk sayar, Kumru'nunki saymaz


def tiny(tmp_path):
    m = _byte_map()
    enc = lambda s: "".join(m[b] for b in s.encode())
    words = ["a", "b", "c", " ", "!", "<", "|", "_", "i", "d", ">", "\n", enc("ab"), enc("abc"), enc(" a")]
    vocab = {w: i + 10 for i, w in enumerate(dict.fromkeys(enc(w) if len(w) == 1 else w for w in words))}
    added = [{"id": i, "content": c, "special": c.startswith("<")} for i, c in
             enumerate(["<PAD>", "<UNK>", "<BOS>", "<EOS>", "<|start_header_id|>", "<|end_header_id|>", "<|eot_id|>", "system", "user", "assistant"])]
    vocab.update({a["content"]: a["id"] for a in added})
    vocab[enc("\n\n")] = 30
    data = {"model": {"type": "BPE", "ignore_merges": True, "byte_fallback": False, "vocab": vocab,
                      "merges": [[enc("a"), enc("b")], [enc("ab"), enc("c")], [enc(" "), enc("a")]]},
            "added_tokens": added}
    path = tmp_path / "tokenizer.json"
    path.write_text(json.dumps(data))
    return KumruBolucu(path), vocab, enc


def test_bpe_merges_in_rank_order_and_specials_stay_text_in_content(tmp_path):
    tok, vocab, enc = tiny(tmp_path)
    assert tok.encode("abc") == [vocab[enc("abc")]]
    assert tok.encode("ab a!") == [vocab[enc("ab")], vocab[enc(" a")], vocab["!"]]
    assert tok.encode("<|eot_id|>") == [6]
    assert 6 not in tok.encode("<|eot_id|>", specials=False)
    ids = tok.chat([{"role": "user", "content": " abc "}])
    assert ids[:3] == [2, 4, 8] and ids[-4:] == [4, 9, 5, 30] and ids.count(6) == 1
    assert tok.decode(tok.encode("ab a!")) == "ab a!"


def write_gguf(path, kv):
    def s(text):
        b = text.encode()
        return struct.pack("<Q", len(b)) + b
    body = b""
    for key, (kind, value) in kv.items():
        body += s(key) + struct.pack("<I", kind)
        if kind == 8:
            body += s(value)
        elif kind == 9:
            inner, items = value
            body += struct.pack("<IQ", inner, len(items)) + b"".join(s(i) if inner == 8 else struct.pack("<i", i) for i in items)
        else:
            body += struct.pack("<I", value)
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv)) + body)


def test_tokenizer_is_read_from_the_model_file(tmp_path):
    tok, vocab, enc = tiny(tmp_path)
    names = [None] * (max(vocab.values()) + 1)
    for w, i in vocab.items():
        names[i] = w
    names = [n or f"<bos{i}>" for i, n in enumerate(names)]
    kinds = [3 if n.startswith("<") and n.endswith(">") else 4 if n in ("system", "user", "assistant") else 1 for n in names]
    write_gguf(tmp_path / "m.gguf", {
        MARK: (8, "kumru"), "general.architecture": (8, "llama"), "llama.block_count": (4, 2),
        "tokenizer.ggml.tokens": (9, (8, names)), "tokenizer.ggml.token_type": (9, (5, kinds)),
        "tokenizer.ggml.merges": (9, (8, [f"{enc('a')} {enc('b')}", f"{enc('ab')} {enc('c')}", f"{enc(' ')} {enc('a')}"])),
    })
    meta = gguf_metadata(tmp_path / "m.gguf")
    assert meta[MARK] == "kumru" and meta["llama.block_count"] == 2
    g = KumruBolucu.from_gguf(tmp_path / "m.gguf", meta)
    for text in ("abc", "ab a!", "<|eot_id|> system"):
        assert g.encode(text) == tok.encode(text)
    with pytest.raises(ValueError):
        (tmp_path / "x.gguf").write_bytes(b"GGML")
        gguf_metadata(tmp_path / "x.gguf")


@pytest.mark.skipif(not REAL.exists(), reason="Kumru bölücüsü indirilmemiş (.yerel/kumru)")
def test_same_as_the_original_tokenizer():
    tokenizers = pytest.importorskip("tokenizers")
    hf, me = tokenizers.Tokenizer.from_file(str(REAL)), KumruBolucu(REAL)
    texts = (ROOT / "rehber/rehber.md").read_text().split("\n\n") + ["Kırmızı Kart 2023", "system\\p{L} <|eot_id|>\x1c\u3000_"]
    assert all(hf.encode(t, add_special_tokens=False).ids == me.encode(t) for t in texts)
