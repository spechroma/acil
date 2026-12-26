"""Kablolu ağdan erişim: varsayılan açık, kapatma seçimi kurulumda korunur, panel anahtarı."""

import json

from fastapi.testclient import TestClient

from acil import ag
from acil.app import create_app
from acil.config import Config


def test_default_on_and_the_choice_survives_a_reinstall(tmp_path):
    ag.first_install(tmp_path)
    assert ag.enabled(tmp_path) and 'iifname "e*" tcp dport { 8070, 8081, 8090 } accept' in (tmp_path / ag.RULES).read_text()
    assert (tmp_path / ag.RULES).stat().st_mode & 0o777 == 0o644
    ag.write(tmp_path, False)
    assert not ag.enabled(tmp_path)
    ag.first_install(tmp_path)
    assert not ag.enabled(tmp_path)  # kullanıcı kapattıysa kurulum açmaz
    ag.write(tmp_path, True)
    assert ag.enabled(tmp_path) and not (tmp_path / ag.OFF).exists()


def test_main_firewall_includes_the_rule_file():
    from acil.config import ROOT
    rules = (ROOT / "sistem/guvenlik-duvari.nft").read_text()
    assert 'include "/etc/acil/kablolu*.nft"' in rules and ag.RULES == "etc/acil/kablolu.nft"
    policy = (ROOT / "sistem/50-acil.rules").read_text()
    assert "acil-ag@kablolu-ac.service" in policy and "acil-ag@kablolu-kapat.service" in policy


def test_panel_switch(tmp_path):
    config = Config(device="mock", data_dir=tmp_path / "veri", content_dir=tmp_path / "icerik", kiwix_port=1)
    config.content_dir.mkdir()
    (config.content_dir / "kurulum.json").write_text(json.dumps({}))
    with TestClient(create_app(config), base_url="http://127.0.0.1:8080") as c:
        assert c.get("/api/kablolu").json()["acik"] is False
        s = c.post("/api/kablolu", json={"enabled": True}).json()
        assert s["acik"] is True and s["ad"].endswith(".local")
        assert c.post("/api/kablolu", json={"enabled": False}).json()["acik"] is False
