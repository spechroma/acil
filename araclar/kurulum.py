"""Cihaz kurulum ayarları: öncelikli ili seçer, istenirse harita içeriğini karta kopyalar.

  .venv/bin/python araclar/kurulum.py                      # ili sorar, bu bilgisayardaki içeriğe yazar
  .venv/bin/python araclar/kurulum.py --il Ankara
  .venv/bin/python araclar/kurulum.py --il İstanbul --hedef /media/kart/icerik --dagitim

--dagitim: başkasına verilecek kurulum. Uzman onayı olmayan ilk yardım rehberi gösterilmez.
Arayüzlü kurulum: acil/setup.py
"""

import argparse
import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from acil.config import Config  # noqa: E402
from acil.guide import Guide  # noqa: E402
from acil.places import fold  # noqa: E402


def provinces(database: Path) -> list[str]:
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return sorted((r[0] for r in db.execute("SELECT name FROM provinces")), key=fold)


def choose(names: list[str], wanted: str | None) -> str:
    by_key = {fold(n): n for n in names}
    while True:
        if wanted is None:
            for start in range(0, len(names), 4):
                print("".join(f"{i + 1:3} {names[i]:<16}" for i in range(start, min(start + 4, len(names)))))
            wanted = input("Öncelikli il (ad veya listedeki sıra): ").strip()
            asked = True
        else:
            asked = False
        if wanted.isdigit() and asked and 1 <= int(wanted) <= len(names):
            return names[int(wanted) - 1]
        if fold(wanted) in by_key:
            return by_key[fold(wanted)]
        if not asked:
            raise SystemExit(f"Bilinmeyen il: {wanted}")
        print(f"Bulunamadı: {wanted}\n")
        wanted = None


def install(source: Path, target: Path, province: str, shared: bool, model: str | None = None) -> dict:
    """Ayarı yazar; hedef farklıysa harita dosyalarını da kopyalar. Özet döndürür."""
    same = source.resolve() == target.resolve()
    if model and not (source / "modeller" / model).is_file():
        raise SystemExit(f"Model bulunamadı: {source / 'modeller' / model}")
    database = target / "harita/yerler.db"
    if not same:
        (target / "harita").mkdir(parents=True, exist_ok=True)
        for tiles in (source / "harita").glob("*.pmtiles"):
            shutil.copyfile(tiles, target / "harita" / tiles.name)
        shutil.copyfile(source / "harita/yerler.db", database)
        if model:
            (target / "modeller").mkdir(exist_ok=True)
            shutil.copyfile(source / "modeller" / model, target / "modeller" / model)
    with closing(sqlite3.connect(database)) as db:
        total = db.execute("SELECT count(*) FROM assembly").fetchone()[0]
        local = db.execute("SELECT count(*) FROM assembly WHERE province = ?", (province,)).fetchone()[0]
    settings = target / "kurulum.json"
    temporary = settings.with_suffix(".tmp")
    temporary.write_text(json.dumps({"il": province, "dagitim": shared, "model": model}, ensure_ascii=False, indent=2) + "\n", "utf-8")
    os.replace(temporary, settings)
    return {"toplam": total, "il": local}


def main() -> None:
    parser = argparse.ArgumentParser(description="A.C.İ.L. kurulum ayarları")
    parser.add_argument("--il", help="öncelikli il; verilmezse sorulur")
    parser.add_argument("--hedef", type=Path, help="içeriğin kopyalanacağı klasör")
    parser.add_argument("--model", help="icerik/modeller içindeki .gguf dosyası; verilmezse en büyüğü")
    parser.add_argument("--dagitim", action="store_true", help="başkasına verilecek kurulum")
    args = parser.parse_args()
    source = ROOT / "icerik"
    target = args.hedef or source
    province = choose(provinces(source / "harita/yerler.db"), args.il)
    models = sorted((source / "modeller").glob("*.gguf"), key=lambda f: f.stat().st_size)
    model = args.model or (models[-1].name if models else None)
    result = install(source, target, province, args.dagitim, model)
    print(f"Öncelikli il: {province}\nToplanma alanı: {province} {result['il']}, Türkiye {result['toplam']}")
    print(f"Yapay zekâ modeli: {model or 'yok'}")
    if result["il"] == 0:
        print(f"UYARI: {province} için hiç toplanma alanı kaydı yok.")
    if args.dagitim and not Guide(Config().guide_file).approved:
        print("UYARI: İlk yardım rehberinde uzman onayı yok; dağıtılan kurulumda gösterilmeyecek.")
    print(f"Ayar: {target / 'kurulum.json'}")


if __name__ == "__main__":
    main()
