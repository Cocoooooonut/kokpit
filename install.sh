#!/bin/sh
# Install Kokpit to /usr/local. Run: sudo ./install.sh
# (The .deb package installs to /usr instead; see tools/build-deb.sh.)
set -e
umask 022
[ "$(id -u)" = 0 ] || { echo "Run with sudo: sudo ./install.sh"; exit 1; }
cd "$(dirname "$0")"
if dpkg-query -W -f='${Status}' kokpit 2>/dev/null | grep -q "ok installed"; then
    echo "Kokpit is installed as a .deb package. Update it with the newer .deb, or remove it first:"
    echo "  sudo apt remove kokpit"
    exit 1
fi
PREFIX=/usr/local
install -Dm755 kokpit-helper   $PREFIX/libexec/kokpit-helper
install -Dm755 kokpit-helper   $PREFIX/libexec/kokpit-driver-helper
rm -rf $PREFIX/lib/kokpit
for module in *.py; do                       # every module next to kokpit.py
    install -Dm644 "$module" "$PREFIX/lib/kokpit/$module"
done
chmod 755 $PREFIX/lib/kokpit/kokpit.py
ln -sf $PREFIX/lib/kokpit/kokpit.py $PREFIX/bin/kokpit
python3 tools/i18n.py compile $PREFIX/share/locale
sed "s#@LIBEXECDIR@#$PREFIX/libexec#" data/cz.kokpit.helper.policy > /usr/share/polkit-1/actions/cz.kokpit.helper.policy
for unit in kokpit-restore.service kokpit-tablet.service; do
    sed "s#@LIBEXECDIR@#$PREFIX/libexec#" data/$unit > /etc/systemd/system/$unit
    chmod 644 /etc/systemd/system/$unit
done
chmod 644 /usr/share/polkit-1/actions/cz.kokpit.helper.policy
install -Dm644 data/cz.kokpit.Kokpit.desktop $PREFIX/share/applications/cz.kokpit.Kokpit.desktop
install -dm755 /etc/kokpit
systemctl daemon-reload
systemctl disable kokpit-restore.service 2>/dev/null || true   # drop links from older versions
systemctl enable kokpit-restore.service
systemctl try-restart kokpit-tablet.service    # pick up a new helper if tablet actions are on
echo "Done. Open Kokpit from the app menu or run: kokpit"
echo "Tip: assign the ROG key on Kokpit's Device page."
