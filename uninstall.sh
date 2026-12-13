#!/bin/sh
# Úplné odstranění Kokpitu. Spusť: sudo ./uninstall.sh  (přidej --purge pro smazání nastavení)
set -e
[ "$(id -u)" = 0 ] || { echo "Spusť přes sudo: sudo ./uninstall.sh"; exit 1; }
systemctl disable kokpit-restore.service 2>/dev/null || true
rm -f /usr/local/libexec/kokpit-helper /usr/local/libexec/kokpit-driver-helper /usr/local/bin/kokpit \
      /usr/share/polkit-1/actions/cz.kokpit.helper.policy \
      /etc/systemd/system/kokpit-restore.service \
      /usr/local/share/applications/cz.kokpit.Kokpit.desktop
rm -rf /usr/local/lib/kokpit
[ "$1" = "--purge" ] && rm -rf /etc/kokpit
systemctl daemon-reload
echo "Kokpit odstraněn."
