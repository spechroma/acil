#!/bin/sh
# Hava aracı: Raspberry Pi'de PMS5003 toz sensörü için seri bağlantı açılır, seri konsol kapatılır.
# Diğer kartlarda sensör USB-seri dönüştürücüyle takılır (ACIL_TOZ_PORT=/dev/ttyUSB0, acil-sensor.service).
kok=${1:-/}
ayar="$kok/boot/firmware/config.txt"
[ -f "$ayar" ] || exit 0
grep -qx enable_uart=1 "$ayar" || echo enable_uart=1 >> "$ayar"
satir="$kok/boot/firmware/cmdline.txt"
[ -f "$satir" ] && sed -i 's/console=serial0,[0-9]* //' "$satir"
exit 0
