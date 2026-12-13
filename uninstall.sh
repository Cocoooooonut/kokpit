#!/bin/sh
# Remove Kokpit. Run: sudo ./uninstall.sh  (add --purge to delete saved settings too)
set -e
[ "$(id -u)" = 0 ] || { echo "Run with sudo: sudo ./uninstall.sh"; exit 1; }
if dpkg-query -W -f='${Status}' kokpit 2>/dev/null | grep -q "ok installed"; then
    echo "Kokpit is installed as a .deb package. Remove it with: sudo apt remove kokpit"
    exit 1
fi
systemctl disable kokpit-restore.service 2>/dev/null || true
systemctl disable --now kokpit-tablet.service 2>/dev/null || true
rm -f /usr/local/libexec/kokpit-helper /usr/local/libexec/kokpit-driver-helper /usr/local/bin/kokpit \
      /usr/share/polkit-1/actions/cz.kokpit.helper.policy \
      /etc/systemd/system/kokpit-restore.service /etc/systemd/system/kokpit-tablet.service \
      /usr/local/share/applications/cz.kokpit.Kokpit.desktop \
      /usr/local/share/locale/*/LC_MESSAGES/kokpit.mo
rm -rf /usr/local/lib/kokpit
[ "$1" = "--purge" ] && rm -rf /etc/kokpit
systemctl daemon-reload
echo "Kokpit removed."
