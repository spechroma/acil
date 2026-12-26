#!/bin/bash
# Raspberry Pi OS yazılmış karta içerik bölümünü ekler. Bilgisayarda, kart Pi'de HİÇ AÇILMADAN önce çalıştırılır.
#   sudo sistem/disk.sh /dev/sdX        kart (bölüm değil, diskin kendisi)
#   sistem/disk.sh imaj.img             imaj dosyası (deneme)
# KOK_GB=24 sistem bölümünün boyutudur; içerik bölümü kalan alanı alır, sondaki %5 boş bırakılır
# (biraz küçük bir karta birebir kopyalanabilsin diye).
# GERÇEK KARTTA HENÜZ DENENMEDİ.
set -euo pipefail
export LC_ALL=C PATH="$PATH:/usr/sbin:/sbin"
hedef=${1:?"Kullanım: sudo sistem/disk.sh /dev/sdX"}
kok_gb=${KOK_GB:-24}
dur() { echo "DURDU: $*" >&2; exit 1; }

if [ -b "$hedef" ]; then
  [ "$(id -u)" = 0 ] || dur "sudo ile çalıştır"
  hedef=$(readlink -f "$hedef")
  [ "$(lsblk -dno TYPE "$hedef")" = disk ] || dur "$hedef bir disk değil. Bölüm değil, diskin kendisi verilir (/dev/sdX)"
  case "$(lsblk -dno TRAN "$hedef")" in
    usb|mmc) ;;
    *) dur "$hedef USB ya da SD kart değil" ;;
  esac
  [ -z "$(lsblk -no MOUNTPOINTS "$hedef" | tr -d '[:space:]')" ] || dur "$hedef kullanımda. Bölümlerini ayır (umount), kartı çıkarma"
  sektor=$(blockdev --getsz "$hedef")
  [ "$(blockdev --getss "$hedef")" = 512 ] || dur "beklenmeyen sektör boyutu"
elif [ -f "$hedef" ]; then
  sektor=$(($(stat -Lc %s "$hedef") / 512))
else
  dur "$hedef yok"
fi

# Yalnız yeni yazılmış Pi OS: tam iki bölüm, FAT önyükleme ve Linux kök
mapfile -t bolum < <(sfdisk -d "$hedef" 2>/dev/null | sed -nE 's/^.* : start= *([0-9]+), size= *([0-9]+), type=([0-9a-fA-F]+).*/\1 \2 \3/p')
[ "${#bolum[@]}" = 2 ] || dur "kartta 2 bölüm bekleniyordu, ${#bolum[@]} var. Önce Raspberry Pi OS Lite 64 bit yazılmalı"
read -r _ _ tur1 <<< "${bolum[0]}"
read -r kok_bas kok_boy tur2 <<< "${bolum[1]}"
[ "$tur1" = c ] && [ "$tur2" = 83 ] || dur "bölümler Raspberry Pi OS'a benzemiyor"

MB=2048 # sektör
yeni_boy=$((kok_gb * 1024 * MB))
icerik_bas=$(((kok_bas + yeni_boy + 4 * MB - 1) / (4 * MB) * (4 * MB)))
icerik_boy=$(((sektor * 95 / 100 - icerik_bas) / (4 * MB) * (4 * MB)))
[ "$kok_boy" -le "$yeni_boy" ] || dur "sistem bölümü istenenden büyük. Kart Pi'de açılmış olabilir, Pi OS'u yeniden yaz"
[ "$icerik_boy" -ge $((1024 * MB)) ] || dur "kart bu düzen için küçük"

if [ -b "$hedef" ]; then
  lsblk -o NAME,SIZE,VENDOR,MODEL,SERIAL,LABEL "$hedef"
fi
echo "Sistem: $kok_gb GB, içerik: $((icerik_boy / MB / 1024)) GB"
if [ -b "$hedef" ]; then
  read -rp "Onaylamak için diskin adını yaz ($(basename "$hedef")): " yanit
  [ "$yanit" = "$(basename "$hedef")" ] || dur "onaylanmadı, hiçbir şey değişmedi"
fi

echo ",$((icerik_bas - kok_bas))" | sfdisk -q --no-reread -N 2 "$hedef"
echo "$icerik_bas,$icerik_boy,83" | sfdisk -q --no-reread --append "$hedef"
# Kök klasörün sahibi kartı hazırlayan kişidir: içerik sudo'suz kopyalanabilsin.
mkfs.ext4 -q -F -L acil-icerik -m 0 -T largefile \
  -E "offset=$((icerik_bas * 512)),root_owner=${SUDO_UID:-$(id -u)}:${SUDO_GID:-$(id -g)}" "$hedef" "$((icerik_boy / 2))k"
sync
if [ -b "$hedef" ]; then
  partprobe "$hedef" 2>/dev/null || blockdev --rereadpt "$hedef" || echo "Kartı çıkarıp yeniden tak."
fi
sfdisk -l "$hedef"
echo "Hazır. 'acil-icerik' bölümünü bağla, içeriği kopyala, sonra kartı Pi'ye tak."
