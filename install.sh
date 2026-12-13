#!/bin/sh
# Install Kokpit. Run: sudo ./install.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Run with sudo: sudo ./install.sh"; exit 1; }
cd "$(dirname "$0")"
install -Dm755 kokpit-helper   /usr/local/libexec/kokpit-helper
install -Dm755 kokpit-helper   /usr/local/libexec/kokpit-driver-helper
install -Dm644 i18n.py         /usr/local/lib/kokpit/i18n.py
install -Dm644 hw.py           /usr/local/lib/kokpit/hw.py
install -Dm644 keys.py         /usr/local/lib/kokpit/keys.py
install -Dm755 kokpit.py       /usr/local/lib/kokpit/kokpit.py
ln -sf /usr/local/lib/kokpit/kokpit.py /usr/local/bin/kokpit
python3 tools/i18n.py compile /usr/local/share/locale
install -Dm644 data/cz.kokpit.helper.policy  /usr/share/polkit-1/actions/cz.kokpit.helper.policy
install -Dm644 data/kokpit-restore.service   /etc/systemd/system/kokpit-restore.service
install -Dm644 data/cz.kokpit.Kokpit.desktop /usr/local/share/applications/cz.kokpit.Kokpit.desktop
install -dm755 /etc/kokpit
systemctl daemon-reload
systemctl enable kokpit-restore.service
echo "Done. Open Kokpit from the app menu or run: kokpit"
echo "Tip: assign the ROG key on Kokpit's Device page."
