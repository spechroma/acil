#!/bin/sh
# A.C.İ.L.'i çalışan bir Debian 13 (trixie) tabanlı 64 bit ARM sisteme kurar: Raspberry Pi'de Raspberry Pi OS Lite,
# diğer kartlarda Armbian ya da Debian. İnternet gerekir.
#   sudo sistem/kur.sh               Pi'nin kendisinde
#   sudo TARAYICI=cog sistem/kur.sh  ya da TARAYICI=pencere: tarayıcıyı kendin seç
#   sistem/kur.sh --kok KLASÖR       yalnız dosyaları KLASÖR altına yazar (deneme, bilgisayar imajı)
#   GUNCELLEME=1 sistem/kur.sh --kok KLASÖR  güncelleme paketinin içeriği (yayin/guncelleme-yap): cihaza özel hiçbir şey üretilmez
# İçerik ayrıca /srv/acil/icerik klasörüne kopyalanır. Seri kurulum betiği Aşama 7'dedir.
# Resmî Pi OS imajının içinde, sanal makinede denendi. GERÇEK PI'DE HENÜZ DENENMEDİ.
set -eu
kaynak=$(cd "$(dirname "$0")/.." && pwd)
kok=""
klavye=/usr/share/misc/squeekboard/keyboards
[ "${1:-}" = --kok ] && kok=$(mkdir -p "$2" && cd "$2" && pwd)

ekransiz=""
if [ -z "$kok" ]; then
  [ "$(id -u)" = 0 ] || { echo "sudo ile çalıştır" >&2; exit 1; }
  [ "$(uname -m)" = aarch64 ] || { echo "Yalnız 64 bit ARM sistem (aarch64)" >&2; exit 1; }
  # Kurulum ekranında seçilenler içerik bölümündedir; ilk kurulumda bölüm henüz bağlı değildir.
  mkdir -p /srv/acil/icerik
  if bolum=$(blkid -L acil-icerik) && ! mountpoint -q /srv/acil/icerik; then mount -o ro "$bolum" /srv/acil/icerik; fi
  # Ekransız cihaz: ekran, tarayıcı ve ekran klavyesi kurulmaz; herkes telefondan kullanır, Wi-Fi ağı hep açıktır.
  # Elle de seçilebilir: sudo EKRANSIZ=1 sistem/kur.sh
  if [ -z "${EKRANSIZ:-}" ] && python3 -c 'import json, sys; sys.exit(json.load(open(sys.argv[1])).get("ekran", True) is not False)' /srv/acil/icerik/kurulum.json 2>/dev/null; then
    EKRANSIZ=1
  fi
  ekransiz=${EKRANSIZ:-}
  if [ -n "$ekransiz" ]; then
    echo "Ekransız kurulum: cihaz telefondan kullanılır"
    paketler="" ekranpaketleri=""
  else
    # Cog'un düğmelerinde fare tıklaması çalışmıyor: dokunmatik ekran yoksa (fare, klavye) diğer pencere kurulur.
    if [ -z "${TARAYICI:-}" ]; then
      if udevadm info --export-db | grep -q '^E: ID_INPUT_TOUCHSCREEN=1'; then TARAYICI=cog; else TARAYICI=pencere; fi
      echo "Tarayıcı: $TARAYICI"
    fi
    case $TARAYICI in
      cog) paketler=cog ;;
      pencere) paketler="python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0" ;;
      *) echo "TARAYICI cog ya da pencere olabilir" >&2; exit 1 ;;
    esac
    ekranpaketleri="labwc greetd squeekboard librsvg2-common swayidle wlopm fonts-noto-core"
  fi
  # Pi OS'in ilk açılış sihirbazı ekranda klavye ve kullanıcı adı sorar. Beklerken paket ayarlarını
  # kilitlediği için kurulumu yarıda bırakır; dağıtılan cihazda da görünmemeli.
  systemctl disable --now userconfig 2>/dev/null || true
  export DEBIAN_FRONTEND=noninteractive
  # Kurulum ekranında seçilen ek modüllerin paketleri.
  moduller=$(PYTHONPATH="$kaynak" python3 -m acil.araclar paketler /srv/acil/icerik/kurulum.json)
  apt-get update
  apt-get install -y --no-install-recommends python3-fastapi python3-uvicorn python3-httpx python3-smbus2 python3-numpy kiwix-tools \
    i2c-tools nftables network-manager polkitd udisks2 unattended-upgrades dbus-daemon libglib2.0-bin curl libgomp1 iw $ekranpaketleri $paketler $moduller
  [ -n "$ekransiz" ] || [ "$TARAYICI" = cog ] || apt-get remove -y cog
  # Pi OS'in squeekboard'u yalnız bu klasörü okur. Paketin kendi dosyası yanında saklanır, güncelleme bizimkini ezmez.
  for d in tr tr_wide; do dpkg-divert --local --rename --divert "$klavye/$d.asil" --add "$klavye/$d.yaml"; done
  id acil >/dev/null 2>&1 || useradd --system --home-dir /var/lib/acil --shell /usr/sbin/nologin acil
  id kiosk >/dev/null 2>&1 || useradd --create-home --groups video,render,input --shell /bin/sh kiosk
fi

koy() { install -D -m "$1" "$kaynak/$2" "$kok$3"; }

# Uygulama
mkdir -p "$kok/opt/acil" "$kok/srv/acil/icerik"
rm -rf "$kok/opt/acil/acil" "$kok/opt/acil/web" "$kok/opt/acil/rehber"
cp -r "$kaynak/acil" "$kaynak/web" "$kaynak/rehber" "$kok/opt/acil/"
# Ek araçların şablonları ve kataloğu: araçlar kurulan sistemin içinde ayarlanır (acil/araclar.py).
# Kurulum ekranı da kopyalanır: panelden içerik eklerken ve çıkarırken açılır (acil/icerik.py).
rm -rf "$kok/opt/acil/sistem/araclar" "$kok/opt/acil/kurulum"
mkdir -p "$kok/opt/acil/sistem"
cp -r "$kaynak/sistem/araclar" "$kok/opt/acil/sistem/"
cp -r "$kaynak/kurulum" "$kok/opt/acil/kurulum"
install -m 755 "$kaynak/sistem/araclar-baslat" "$kok/opt/acil/sistem/araclar-baslat"
# Sürüm ve güncellemelerin imzasını doğrulayan açık anahtar (acil/guncelleme.py).
install -m 644 "$kaynak/SURUM" "$kok/opt/acil/SURUM"
install -m 644 "$kaynak/sistem/guncelleme-anahtari.pem" "$kok/opt/acil/sistem/guncelleme-anahtari.pem"
surum=$(cat "$kaynak/SURUM")
find "$kok/opt/acil" -name __pycache__ -prune -exec rm -rf {} +
koy 755 .yerel/arm64-pi4/llama-server /opt/acil/bin/llama-server

# Servisler, yetkiler, güvenlik duvarı
for s in panel misafir kiwix araclar guncelle@ icerik-kurulum ag@ sensor; do koy 644 sistem/servis/acil-$s.service /etc/systemd/system/acil-$s.service; done
# Güvenlik güncellemeleri: yalnız Debian güvenlik deposu, kendiliğinden yeniden başlatma yok. Açık/kapalı ayarı panelden değişir,
# güncelleme paketi o ayarı ezmez.
koy 644 sistem/guvenlik-guncellemeleri.conf /etc/apt/apt.conf.d/52acil-guvenlik
if [ -z "${GUNCELLEME:-}" ] && [ ! -e "$kok/etc/apt/apt.conf.d/20auto-upgrades" ]; then
  printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > "$kok/etc/apt/apt.conf.d/20auto-upgrades"
fi
# Kimlik (güncelleme paketi için; cihazda aşağıda Debian'ın dosyası kenara alınarak yazılır).
[ -z "$kok" ] || { mkdir -p "$kok/usr/lib"; sed "s/@SURUM@/$surum/" "$kaynak/sistem/kimlik/os-release" > "$kok/usr/lib/os-release"; }
koy 755 sistem/icerik /usr/local/sbin/acil-icerik
koy 644 sistem/50-acil.rules /etc/polkit-1/rules.d/50-acil.rules
koy 644 sistem/90-acil-isik.rules /etc/udev/rules.d/90-acil-isik.rules
koy 755 sistem/guvenlik-duvari.nft /etc/nftables.conf
# Kablolu ağdan erişim: kullanıcı panelden kapatmadıysa açık. Güncelleme paketine girmez, cihazdaki seçimi ezmez.
[ -n "${GUNCELLEME:-}" ] || KOK="$kok" PYTHONPATH="$kaynak" python3 -m acil.ag kur
mkdir -p "$kok/etc/systemd/journald.conf.d" "$kok/etc/modules-load.d" "$kok/usr/lib/systemd/system-shutdown"
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=32M\n' > "$kok/etc/systemd/journald.conf.d/acil.conf"
koy 755 sistem/guc-kes /usr/lib/systemd/system-shutdown/acil-guc-kes
echo i2c-dev > "$kok/etc/modules-load.d/acil.conf"

# Ekran
koy 644 sistem/kiosk/greetd.toml /etc/greetd/config.toml
koy 755 sistem/kiosk/autostart /home/kiosk/.config/labwc/autostart
koy 644 sistem/kiosk/rc.xml /home/kiosk/.config/labwc/rc.xml
koy 644 sistem/kiosk/tr.yaml "$klavye/tr.yaml"
# Ekran kendini büyük tanıtırsa klavye basık çizilir ve "wide" düzeni seçilir: tuşlar yine ekranı doldursun.
sed 's/height: 52/height: 35/' "$kaynak/sistem/kiosk/tr.yaml" > "$kok$klavye/tr_wide.yaml"
koy 644 sistem/kiosk/90_acil.gschema.override /usr/share/glib-2.0/schemas/90_acil.gschema.override
koy 644 sistem/kiosk/filtre.json /opt/acil/kiosk/filtre.json
koy 644 sistem/kiosk/pencere.py /opt/acil/kiosk/pencere.py
koy 755 sistem/kiosk/oturum /opt/acil/kiosk/oturum
koy 644 sistem/kimlik/logo.svg /opt/acil/kiosk/logo.svg

[ -n "${GUNCELLEME:-}" ] || wifi=$(HEP_ACIK="$ekransiz" "$kaynak/sistem/wifi-kur" "$kok")

if [ -z "$kok" ]; then
  chown -R acil:acil /var/lib/acil && chmod 700 /var/lib/acil && chmod 600 /var/lib/acil/wifi.json
  chown -R kiosk:kiosk /home/kiosk/.config
  # Pil kartı (UPS HAT) ve saat modülü (DS3231) Raspberry Pi'nin I2C ayarıyla açılır. Diğer kartlarda bu ayar
  # kartın kendi aracıyla (armbian-config) yapılır; kart yoksa pil "yok" görünür, kapanış yine çalışır.
  ayarla=/boot/firmware/config.txt
  if [ -f "$ayarla" ]; then
    for satir in dtparam=i2c_arm=on dtoverlay=i2c-rtc,ds3231; do grep -qx "$satir" "$ayarla" || echo "$satir" >> "$ayarla"; done
  fi
  # Kimlik: taban Raspberry Pi OS, üstündeki sistem kendi adıyla görünür (sistem/kimlik).
  [ -e /usr/lib/os-release.debian ] || dpkg-divert --quiet --local --rename --divert /usr/lib/os-release.debian --add /usr/lib/os-release
  sed "s/@SURUM@/$surum/" "$kaynak/sistem/kimlik/os-release" > /usr/lib/os-release
  for f in issue issue.net; do install -m 644 "$kaynak/sistem/kimlik/issue" /etc/$f; done
  printf 'A.C.İ.L., Raspberry Pi OS (Debian 13) tabanlıdır; Raspberry Pi ve Debian projelerinin ürünü değildir.\nPaketlerin lisansları /usr/share/doc klasöründedir.\n' > /etc/motd
  # Ağda "acil.local" adıyla bulunur; aynı ağda ikinci cihaz kendiliğinden acil-2 olur.
  if [ "$(hostname)" != acil ]; then
    sed -i "s/^127\.0\.1\.1\s.*/127.0.1.1 acil/" /etc/hosts; grep -q '^127.0.1.1' /etc/hosts || echo '127.0.1.1 acil' >> /etc/hosts
    hostnamectl set-hostname acil
  fi
  if command -v raspi-config >/dev/null; then
    raspi-config nonint do_wifi_country TR
    raspi-config nonint do_configure_keyboard tr  # Pi OS'in "gb" ayarı ekran klavyesini de İngilizce yapar
  else
    # Wi-Fi ülke kodu erişim noktasının kanallarını belirler; klavye düzeni ekran klavyesini de etkiler.
    echo 'options cfg80211 ieee80211_regdom=TR' > /etc/modprobe.d/acil-wifi.conf
    iw reg set TR 2>/dev/null || true
    sed -i 's/^XKBLAYOUT=.*/XKBLAYOUT="tr"/; s/^XKBVARIANT=.*/XKBVARIANT=""/' /etc/default/keyboard 2>/dev/null || true
  fi
  timedatectl set-timezone Europe/Istanbul
  glib-compile-schemas /usr/share/glib-2.0/schemas
  # İçerik bölümü (sistem/disk.sh hazırlar) salt okunur bağlanır: ani güç kesilmesinde yazılmakta olan bir şey olmaz.
  # nofail: bölüm bozulsa da cihaz açılır; notlar ve acil rehber sistem bölümündedir.
  if [ -f /srv/acil/icerik.img ]; then
    # Kart Pi'de açıldıktan sonra kurulduysa içerik bölüm yerine dosyanın içindedir (acil/disk.py, content_image).
    grep -q '^/srv/acil/icerik.img ' /etc/fstab ||
      echo '/srv/acil/icerik.img /srv/acil/icerik ext4 loop,ro,noatime,nodev,nosuid,noexec,nofail 0 0' >> /etc/fstab
  elif blkid -L acil-icerik >/dev/null; then
    grep -q '^LABEL=acil-icerik ' /etc/fstab ||
      echo 'LABEL=acil-icerik /srv/acil/icerik ext4 ro,noatime,nodev,nosuid,noexec,nofail,x-systemd.device-timeout=15s 0 2' >> /etc/fstab
  else
    echo "UYARI: içerik bölümü yok, içerik sistem bölümünde duracak (bkz. sistem/disk.sh)" >&2
  fi
  PYTHONPATH=/opt/acil python3 -m acil.araclar kur /srv/acil/icerik/kurulum.json
  systemctl daemon-reload
  systemctl enable nftables acil-panel acil-misafir acil-kiwix acil-guncelle@kurtar.service
  # Ağı NetworkManager yönetir. Pi OS'in ilk açılışta etkinleştirdiği ikinci yönetici her açılışı 2 dakika bekletir.
  systemctl disable systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service
  systemctl disable udisks2  # yalnız yedeklemede, istenince başlar
  if [ -n "$ekransiz" ]; then
    systemctl disable greetd 2>/dev/null || true
    systemctl set-default multi-user.target
  else
    systemctl enable greetd
    systemctl set-default graphical.target
  fi
  echo "Bitti. Wi-Fi: $wifi. İçeriği /srv/acil/icerik altına koyup yeniden başlat."
fi
