import re
from html.parser import HTMLParser

from acil.config import ROOT
from acil.critical import topic
from acil.kayit import DURUMLAR
from acil.points import KINDS
from acil.yerler_indir import KINDS as PLACE_KINDS

WEB = ROOT / "web"
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜâ]")
KEYS = set()
for quoted in re.findall(r"""(?:"((?:[^"\\]|\\.)+)"|'([^'\n]+)'): ["']""", (WEB / "dil.js").read_text("utf-8")):
    KEYS.add(quoted[0] or quoted[1])


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.texts = []

    def handle_starttag(self, tag, attrs):
        self.texts += [v for k, v in attrs if k in ("placeholder", "aria-label", "title")]

    def handle_data(self, data):
        self.texts.append(data.strip())


def test_panel_texts_have_english():
    page = Page()
    page.feed((WEB / "index.html").read_text("utf-8"))
    assert {t for t in page.texts if t and t != "A.C.İ.L." and t not in KEYS} <= {"Title"}
    for name in ("app.js", "map.js"):
        code = (WEB / name).read_text("utf-8")
        used = {s.replace('\\"', '"') for s in re.findall(r'\bt\("((?:[^"\\]|\\.)+)"', code)}
        assert used <= KEYS and len(used) > 15
        # t() dışında kalan Türkçe metin: yalnız yer türlerinin yakınlık tablosu ve dil düğmesi
        rest = re.sub(r'\bt\("(?:[^"\\]|\\.)+"', "", re.sub(r"//.*|const ZOOM.*", "", code))
        assert {s for s in re.findall(r'"([^"\n]+)"', rest) if TURKISH.search(s)} - KEYS <= {"Türkçe"}


def test_server_texts_have_english():
    for name in ("usb.py", "backup.py"):
        assert set(re.findall(r'UsbError\("([^"]+)"\)', (ROOT / "acil" / name).read_text("utf-8"))) <= KEYS
    app = (ROOT / "acil/app.py").read_text("utf-8")
    assert set(re.findall(r'errno\.\w+: "([^"]+)"', app)) <= KEYS
    assert set(re.findall(r'"type": "error", "text": "([^"]+)"', (ROOT / "acil/ai.py").read_text("utf-8"))) <= KEYS
    kayit_errors = set(re.findall(r'HTTPException\(\d+, "([^"]+)"\)', app)) - {"Cihaz bu işlemi yapamadı", "Not bulunamadı", "Nokta bulunamadı", "Kayıt formu kurulu değil", "Kayıtlar paylaşılmıyor", "Duyuru panosu kurulu değil", "Yerel sohbet kurulu değil", "Yapay zekâ modeli cihazda yok"}
    assert kayit_errors <= KEYS
    assert set(DURUMLAR) <= KEYS
    # Güncelleme hataları ve kurucunun durum iletileri ekranda gösterilir.
    update = (ROOT / "acil/guncelleme.py").read_text("utf-8")
    shown = set(re.findall(r'UpdateError\("([^"]+)"\)', update)) | set(re.findall(r'status\([^,]+, "\w+", "([^"]+)"', update))
    shown |= set(re.findall(r'download_error = "([^"]+)"', update)) | set(re.findall(r'"(Güvenlik güncellemeleri \w+)"', update))
    assert len(shown) > 25 and shown <= KEYS, shown - KEYS
    assert set(KINDS) <= KEYS and {k[0] for k in PLACE_KINDS.values() if k} <= KEYS


def test_english_emergencies_get_no_summary():
    for question in ("how do I stop bleeding", "Can I drink river water", "what to do during an earthquake", "how much ibuprofen can I give a child",
                     "my baby is choking", "he is not breathing", "snake bit my leg", "I burnt my hand", "she had a seizure", "dust in my eye",
                     "generator inside the house", "my father has chest pain", "how to purify water", "he swallowed bleach", "broken arm splint"):
        assert topic(question), question
    for question in ("capital of France", "history of the Ottoman Empire", "how do I fix a bicycle tyre", "who wrote Hamlet", "how to tie a bowline knot"):
        assert topic(question) is None, question
