"""Ekran oturumu betiği: ekran kartı sürücüsü yoksa görüntüyü işlemci çizer."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "sistem/kiosk/oturum"


@pytest.mark.parametrize("driver, software", [("i915", False), ("vc4-drm", False), ("virtio_gpu", True), ("simple-framebuffer", True), (None, True)])
def test_renderer(tmp_path, driver, software):
    card = tmp_path / "card0/device"
    card.mkdir(parents=True)
    if driver:
        (tmp_path / driver).mkdir()
        (card / "driver").symlink_to(tmp_path / driver)
    text = SCRIPT.read_text("utf-8").replace("/sys/class/drm", str(tmp_path)).replace("exec dbus-run-session labwc", 'echo "[$WLR_RENDERER]"')
    env = {k: v for k, v in os.environ.items() if k != "WLR_RENDERER"}
    out = subprocess.run(["sh", "-c", text], capture_output=True, text=True, check=True, env=env).stdout
    assert out.strip() == ("[pixman]" if software else "[]")
