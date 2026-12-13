#!/bin/sh
# Build a Debian package: tools/build-deb.sh  ->  dist/kokpit_VERSION_all.deb
# Needs only dpkg-deb and python3 (no root, no debhelper).
set -e
umask 022
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' kokpit.py | sed 's/-/~/')   # 0.3.0-dev -> 0.3.0~dev
[ -n "$VERSION" ] || { echo "VERSION not found in kokpit.py"; exit 1; }
BUILD=$(mktemp -d)
trap 'rm -rf "$BUILD"' EXIT
R=$BUILD/root

install -Dm755 kokpit-helper "$R/usr/libexec/kokpit-helper"
install -Dm755 kokpit-helper "$R/usr/libexec/kokpit-driver-helper"
for module in *.py; do
    install -Dm644 "$module" "$R/usr/lib/kokpit/$module"
done
chmod 755 "$R/usr/lib/kokpit/kokpit.py"
mkdir -p "$R/usr/bin"
ln -s ../lib/kokpit/kokpit.py "$R/usr/bin/kokpit"
python3 tools/i18n.py compile "$R/usr/share/locale" >/dev/null
mkdir -p "$R/usr/share/polkit-1/actions" "$R/usr/lib/systemd/system"
sed "s#@LIBEXECDIR@#/usr/libexec#" data/cz.kokpit.helper.policy > "$R/usr/share/polkit-1/actions/cz.kokpit.helper.policy"
for unit in kokpit-restore.service kokpit-tablet.service; do
    sed "s#@LIBEXECDIR@#/usr/libexec#" data/$unit > "$R/usr/lib/systemd/system/$unit"
done
install -Dm644 data/cz.kokpit.Kokpit.desktop "$R/usr/share/applications/cz.kokpit.Kokpit.desktop"
install -Dm644 README.md "$R/usr/share/doc/kokpit/README.md"
gzip -9n < CHANGELOG.md > "$BUILD/changelog.gz"
install -Dm644 "$BUILD/changelog.gz" "$R/usr/share/doc/kokpit/changelog.gz"
cat > "$BUILD/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Kokpit
Source: https://github.com/Cocoooooonut/kokpit

Files: *
Copyright: Kokpit contributors
License: GPL-3+
 On Debian systems, the full text of the GNU General Public License version 3
 can be found in /usr/share/common-licenses/GPL-3.
EOF
install -Dm644 "$BUILD/copyright" "$R/usr/share/doc/kokpit/copyright"
find "$R" -type d -exec chmod 755 {} +

mkdir -p "$R/DEBIAN"
SIZE=$(du -sk --exclude=DEBIAN "$R" | cut -f1)
cat > "$R/DEBIAN/control" <<EOF
Package: kokpit
Version: $VERSION
Architecture: all
Maintainer: Cocoooooonut <179128937+Cocoooooonut@users.noreply.github.com>
Installed-Size: $SIZE
Depends: python3, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.5), pkexec | policykit-1, systemd
Recommends: power-profiles-daemon, colord
Section: utils
Priority: optional
Homepage: https://github.com/Cocoooooonut/kokpit
Description: control center for ASUS ROG and TUF laptops
 Kokpit sets performance modes, fan curves, the battery charge limit, graphics
 modes (GPU MUX), keyboard lighting and display options of ASUS ROG and TUF
 laptops. It talks to the kernel's asus-wmi driver directly and needs no daemon.
 .
 Unofficial and not affiliated with ASUS or NVIDIA.
EOF

cat > "$R/DEBIAN/preinst" <<'EOF'
#!/bin/sh
set -e
# An earlier install.sh install in /usr/local would shadow the package (its systemd unit in
# /etc wins over the packaged one), so remove it. Saved settings in /etc/kokpit stay.
if [ "$1" = install ] && [ -e /usr/local/libexec/kokpit-helper ]; then
    echo "Kokpit: removing the earlier install in /usr/local (your settings are kept)"
    systemctl disable kokpit-restore.service >/dev/null 2>&1 || true
    systemctl disable --now kokpit-tablet.service >/dev/null 2>&1 || true
    rm -f /usr/local/libexec/kokpit-helper /usr/local/libexec/kokpit-driver-helper /usr/local/bin/kokpit \
          /etc/systemd/system/kokpit-restore.service /etc/systemd/system/kokpit-tablet.service \
          /usr/local/share/applications/cz.kokpit.Kokpit.desktop \
          /usr/local/share/locale/*/LC_MESSAGES/kokpit.mo
    rm -rf /usr/local/lib/kokpit
fi
EOF
cat > "$R/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    install -dm755 /etc/kokpit
    if [ -d /run/systemd/system ]; then
        systemctl daemon-reload
        systemctl enable kokpit-restore.service >/dev/null 2>&1 || true
        systemctl try-restart kokpit-tablet.service >/dev/null 2>&1 || true
    fi
fi
EOF
cat > "$R/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = remove ]; then
    systemctl disable kokpit-restore.service >/dev/null 2>&1 || true
    systemctl disable --now kokpit-tablet.service >/dev/null 2>&1 || true
fi
rm -rf /usr/lib/kokpit/__pycache__
EOF
cat > "$R/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = purge ]; then
    rm -rf /etc/kokpit
fi
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload >/dev/null 2>&1 || true
fi
EOF
chmod 755 "$R/DEBIAN/preinst" "$R/DEBIAN/postinst" "$R/DEBIAN/prerm" "$R/DEBIAN/postrm"

mkdir -p dist
OUT="dist/kokpit_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$R" "$OUT" >/dev/null
echo "$OUT"
