#!/bin/sh
# CUPS: yazıcı ağdaki cihazlarla paylaşılır. Yazıcı eklemek için yönetici hesabının parolası sorulur.
set -eu
K=${1%/}
f="$K/etc/cups/cupsd.conf"
sed -i -E 's/^Listen localhost:631/Port 631/; s/^Browsing .*/Browsing Yes/' "$f"
grep -q '^ServerAlias' "$f" || sed -i '1i ServerAlias *' "$f"
# Yalnız yerel ağ: <Location /> bölümüne izin eklenir.
grep -q 'Allow @LOCAL' "$f" || sed -i '/^<Location \/>/,/^<\/Location>/ s/^\(\s*Order allow,deny\)$/\1\n  Allow @LOCAL/' "$f"
grep -q '^DefaultShared' "$f" || echo 'DefaultShared Yes' >> "$f"
! id yonetici >/dev/null 2>&1 || usermod -aG lpadmin yonetici
systemctl enable cups.service
