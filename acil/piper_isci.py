"""Piper ses işçisi: Piper'ın kendi sanal ortamındaki Python ile çalışır, panel (ses.py) başlatır.

  /opt/acil-araclar/piper/bin/python piper_isci.py SES.onnx

Model bir kez yüklenir. Her satırda bir JSON ({"metin": "..."}) okur; yanıtı 4 baytlık uzunluk
ve ardından WAV olarak yazar. Uzunluk 0 ise sentez başarısız olmuştur. Yalnız standart kitaplık ve Piper.
"""

import io
import json
import os
import sys
import wave

# Yanıt kanalı ayrı tutulur, Piper yüklenmeden önce: kitaplıkların standart çıktıya yazdığı uyarı sesi bozmasın.
OUT = os.fdopen(os.dup(1), "wb")
os.dup2(2, 1)
sys.stdout = sys.stderr

try:
    from piper_tts import PiperVoice  # noqa: E402
except ImportError:  # Piper 1.9'dan eski adı
    from piper import PiperVoice  # noqa: E402


def main() -> None:
    out = OUT
    voice = PiperVoice.load(sys.argv[1])
    for line in sys.stdin:
        try:
            text = json.loads(line)["metin"]
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                voice.synthesize_wav(text, wav)
            data = buffer.getvalue()
        except Exception as error:  # noqa: BLE001 - tek metnin hatası işçiyi düşürmesin
            print(f"sentez başarısız: {error}", file=sys.stderr, flush=True)
            data = b""
        out.write(len(data).to_bytes(4, "big") + data)
        out.flush()


if __name__ == "__main__":
    main()
