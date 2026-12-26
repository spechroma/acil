#!/bin/sh
# Motion: panel 8080'i, kütüphane 8081'i kullanır; Motion'ın arayüzü ve görüntüsü başka noktalara taşınır. Yalnız bu cihazdan açılır.
set -eu
K=${1%/}
sed -i -E 's/^;?\s*webcontrol_port .*/webcontrol_port 8765/; s/^;?\s*stream_port .*/stream_port 8766/; s/^;?\s*webcontrol_localhost .*/webcontrol_localhost on/; s/^;?\s*stream_localhost .*/stream_localhost on/' "$K/etc/motion/motion.conf"
grep -q '^webcontrol_port 8765' "$K/etc/motion/motion.conf" || echo 'webcontrol_port 8765' >> "$K/etc/motion/motion.conf"
grep -q '^stream_port 8766' "$K/etc/motion/motion.conf" || echo 'stream_port 8766' >> "$K/etc/motion/motion.conf"
systemctl enable motion.service
