"""GPS alıcısından konum: gpsd servisine sorar (kurulumda GPS modülü seçildiyse)."""

from __future__ import annotations

import json
import socket
import time

HOST, PORT = "127.0.0.1", 2947


def position(address: tuple[str, int] = (HOST, PORT), wait: float = 3) -> dict:
    """durum: yok (gpsd kapalı), alici-yok, araniyor ya da var."""
    end = time.monotonic() + wait
    state = {"durum": "yok"}
    try:
        with socket.create_connection(address, 1) as link, link.makefile("rb") as lines:
            link.sendall(b'?WATCH={"enable":true,"json":true};\n')
            state = {"durum": "alici-yok"}
            while (left := end - time.monotonic()) > 0:
                link.settimeout(left)
                line = lines.readline(65536)
                if not line:
                    break
                report = json.loads(line)
                kind = report.get("class")
                if kind == "DEVICES" and report.get("devices") or kind == "DEVICE" and report.get("activated"):
                    state = {"durum": "araniyor"}
                elif kind == "TPV":
                    if report.get("mode", 0) >= 2 and "lat" in report and "lon" in report:
                        error = report.get("eph")
                        return {"durum": "var", "lat": report["lat"], "lon": report["lon"], "hata": round(error) if error else None}
                    state = {"durum": "araniyor"}
    except (OSError, ValueError, AttributeError):
        pass  # süre doldu, servis yok ya da bozuk satır: eldeki durum geçerli
    return state
