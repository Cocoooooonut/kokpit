#!/bin/sh
# Instalace Kokpitu. Spusť: sudo ./install.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Spusť přes sudo: sudo ./install.sh"; exit 1; }
cd "$(dirname "$0")"
install -Dm755 kokpit-helper   /usr/local/libexec/kokpit-helper
install -Dm755 kokpit-helper   /usr/local/libexec/kokpit-driver-helper
install -Dm644 hw.py           /usr/local/lib/kokpit/hw.py
install -Dm644 keys.py         /usr/local/lib/kokpit/keys.py
install -Dm755 kokpit.py       /usr/local/lib/kokpit/kokpit.py
ln -sf /usr/local/lib/kokpit/kokpit.py /usr/local/bin/kokpit
install -Dm644 data/cz.kokpit.helper.policy  /usr/share/polkit-1/actions/cz.kokpit.helper.policy
install -Dm644 data/kokpit-restore.service   /etc/systemd/system/kokpit-restore.service
install -Dm644 data/cz.kokpit.Kokpit.desktop /usr/local/share/applications/cz.kokpit.Kokpit.desktop
install -dm755 /etc/kokpit
systemctl daemon-reload
systemctl enable kokpit-restore.service
echo "Hotovo. Kokpit najdeš v nabídce aplikací nebo spusť: kokpit"
echo "Tip: klávesu ROG si nastavíš v Kokpitu na stránce Zařízení."
