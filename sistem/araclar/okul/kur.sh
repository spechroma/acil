#!/bin/sh
# Kolibri Debian'da yok: katalogdaki sabit sürüm kendi sanal ortamına pip ile kurulur (acil/araclar.py,
# bu betikten önce; /opt/acil-araclar/kolibri o sürümün klasörünü gösterir). Güncellemede de yeniden çalışır.
# Ders içerikleri sonradan Kolibri'nin kendi ekranından indirilir.
set -eu
K=${1%/}
id kolibri >/dev/null 2>&1 || useradd --system --home-dir /var/lib/acil-araclar/kolibri --create-home --shell /usr/sbin/nologin kolibri
cat > "$K/etc/systemd/system/acil-kolibri.service" <<'U'
[Unit]
Description=Kolibri çevrimdışı okul
After=network.target

[Service]
User=kolibri
Environment=KOLIBRI_HOME=/var/lib/acil-araclar/kolibri KOLIBRI_HTTP_PORT=8280
ExecStart=/opt/acil-araclar/kolibri/bin/kolibri start --foreground
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
U
systemctl enable acil-kolibri.service
