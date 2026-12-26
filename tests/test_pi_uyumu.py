"""Pi OS'teki (Debian trixie) daha eski sürümlerle uyum. İkisi de Pi OS imajındaki denemede çıkan hatalardır."""

import importlib
import inspect
import pkgutil
import re
from pathlib import Path

import pytest

import acil

SERVER = Path(__file__).parents[1] / ".yerel/arm64-pi4/llama-server"


@pytest.mark.parametrize("name", [m.name for m in pkgutil.iter_modules(acil.__path__)])
def test_annotations_load_on_python_313(name):
    # Python 3.13 tür yazımlarını dosya yüklenirken hesaplar, 3.14 ancak sorulunca.
    if name == "dunya":
        pytest.importorskip("numpy")
    if name == "piper_isci":
        pytest.skip("Piper'ın kendi sanal ortamında çalışır; test_ses.py gerçek Piper'la dener")
    module = importlib.import_module(f"acil.{name}")
    owners = [module, *(c for _, c in inspect.getmembers(module, inspect.isclass) if c.__module__ == module.__name__)]
    for owner in owners:
        for _, function in inspect.getmembers(owner, inspect.isfunction):
            inspect.get_annotations(function)


@pytest.mark.skipif(not SERVER.exists(), reason="Pi için derlenmiş llama-server yok")
def test_llama_server_runs_with_pi_glibc():
    needed = {tuple(map(int, v.split(b"."))) for v in re.findall(rb"GLIBC_(\d+\.\d+)", SERVER.read_bytes())}
    assert max(needed) <= (2, 41)
