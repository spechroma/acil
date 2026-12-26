import json
import re
from pathlib import Path

KIOSK = Path(__file__).resolve().parent.parent / "sistem/kiosk"


def allowed(url: str) -> bool:
    ok = True
    for rule in json.loads((KIOSK / "filtre.json").read_text()):
        if re.search(rule["trigger"]["url-filter"], url):
            ok = rule["action"]["type"] == "ignore-previous-rules"
    return ok


def test_filter_allows_only_panel_and_library():
    assert allowed("http://127.0.0.1:8080/#map")
    assert allowed("http://127.0.0.1:8081/content/x")
    assert allowed("blob:http://127.0.0.1:8080/1")
    for url in ("https://example.com/", "http://127.0.0.1:8082/", "http://127.0.0.1.example.com:8080/",
                "http://example.com/http://127.0.0.1:8080/", "file:///etc/passwd"):
        assert not allowed(url)


def test_filter_has_no_disjunction():
    # WebKit "|" desteklemez; Cog kural dosyasını okuyamazsa yalnız uyarı yazıp filtresiz devam eder.
    assert "|" not in (KIOSK / "filtre.json").read_text()
