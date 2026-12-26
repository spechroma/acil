#!/bin/sh
# Samba: ortak klasör ağdaki herkese parolasız açılır.
set -eu
K=${1%/}
f="$K/etc/samba/smb.conf"
grep -q '^\[Paylasim\]' "$f" || cat >> "$f" <<'S'

[Paylasim]
   comment = A.C.İ.L. ortak klasör
   path = /srv/acil-paylasim
   browseable = yes
   read only = no
   guest ok = yes
   force user = nobody
   create mask = 0666
   directory mask = 2777
S
systemctl enable smbd.service nmbd.service
