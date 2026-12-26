#!/bin/sh
# Sesli okuma: Piper Debian'da yok. Katalogdaki sabit sürüm kendi sanal ortamına pip ile kurulur (acil/araclar.py,
# bu betikten önce; /opt/acil-araclar/piper o sürümün klasörünü gösterir). Güncellemede de yeniden çalışır.
# Sesler sürümlerden ayrı klasörde durur ve bir kez iner (kurulum sırasında internet gerekir).
# Sesler Hugging Face'teki rhasspy/piper-voices deposunun sabit bir sürümünden iner; özetleri denetlenir.
#   Türkçe: tr_TR-dfki-medium (ses verisi CC BY-NC-SA 4.0, ticari kullanılamaz)
#   İngilizce: en_US-ljspeech-medium (kamu malı)
# Fettah ve Fahrettin sesleri, ses sahiplerinin isteğiyle depodan kaldırıldı; kullanılmaz.
# Panel sesi acil/piper_isci.py ile bu ortamın python'unda üretir.
set -eu
yer=/opt/acil-araclar/piper
sesler=/opt/acil-araclar/piper-sesler
surum=97f2183611472245675bc257b5849a85ad0e853e
kaynak="https://huggingface.co/rhasspy/piper-voices/resolve/$surum"

mkdir -p "$sesler"

# indir YOL DOSYA ÖZET: yarım kalan ya da bozuk dosya yerine konmaz
indir() {
  hedef="$sesler/$2"
  [ -f "$hedef" ] && echo "$3  $hedef" | sha256sum -c --status && return 0
  curl -fsSL --retry 3 --max-time 900 -o "$hedef.yarim" "$kaynak/$1/$2"
  echo "$3  $hedef.yarim" | sha256sum -c --status || { rm -f "$hedef.yarim"; echo "$2: özet tutmadı" >&2; exit 1; }
  mv "$hedef.yarim" "$hedef"
}
indir tr/tr_TR/dfki/medium tr_TR-dfki-medium.onnx 2a1eeca0c95bbd0b941544c78f2e70403c12498f6f19a6b61c3f95aa2fed8e25
indir tr/tr_TR/dfki/medium tr_TR-dfki-medium.onnx.json 78a1d043af1f005527a76cccdde27bd628264db66069f179631288cfc7c92094
indir en/en_US/ljspeech/medium en_US-ljspeech-medium.onnx 6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22
indir en/en_US/ljspeech/medium en_US-ljspeech-medium.onnx.json 141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860
# Model kartları sesin lisansını ve kaynağını yazar.
indir tr/tr_TR/dfki/medium MODEL_CARD 321ac55446e2d823feb9c12a5f74485db2aa491ccb18cb9aea69588214f6e19b
mv "$sesler/MODEL_CARD" "$sesler/tr_TR-dfki-medium.MODEL_CARD"
indir en/en_US/ljspeech/medium MODEL_CARD fbee1529c89d36b3fe76d7e9f3f832dce17f44900a52d76a9bda735654766b4d
mv "$sesler/MODEL_CARD" "$sesler/en_US-ljspeech-medium.MODEL_CARD"
# Panel sesleri $yer/sesler altında arar (acil/ses.py).
ln -sfn "$sesler" "$yer/sesler"
chmod -R a+rX "$(readlink -f "$yer")" "$sesler"
