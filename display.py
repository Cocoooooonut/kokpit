"""Built-in display settings through GNOME (Mutter) and colord over D-Bus. Runs as the user, no root.

Everything here is optional: on another desktop, or when a service is missing, the functions
return None and Kokpit hides the matching rows.
"""
import os
import re
import shutil
import subprocess

from gi.repository import Gio, GLib

MUTTER = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
COLORD = ("org.freedesktop.ColorManager", "/org/freedesktop/ColorManager", "org.freedesktop.ColorManager")
COLOR_MODE_DEFAULT, COLOR_MODE_HDR = 0, 1  # Mutter: 0 = SDR, 1 = BT.2100 (HDR)


def _call(bus_type, dest, path, iface, method, args=None, reply=None):
    try:
        bus = Gio.bus_get_sync(bus_type)
        return bus.call_sync(dest, path, iface, method, args, reply and GLib.VariantType(reply),
                             Gio.DBusCallFlags.NONE, 3000, None)
    except GLib.Error:
        return None


def _prop(bus_type, dest, path, iface, name):
    r = _call(bus_type, dest, path, "org.freedesktop.DBus.Properties", "Get",
              GLib.Variant("(ss)", (iface, name)), "(v)")
    return r.unpack()[0] if r else None


# ---------- Mutter ----------

def _state():
    r = _call(Gio.BusType.SESSION, *MUTTER, "GetCurrentState")
    return r.unpack() if r else None


def builtin():
    """The built-in panel: refresh rates at the current resolution, HDR support and the current values."""
    st = _state()
    if not st:
        return None
    serial, monitors, logical, props = st
    for (connector, vendor, product, mserial), modes, mprops in monitors:
        if not mprops.get("is-builtin"):
            continue
        current = next((m for m in modes if m[6].get("is-current")), None)
        if not current:
            return None  # panel is off (lid closed, external display only)
        rates = sorted({(round(m[3]), m[0]) for m in modes
                        if (m[1], m[2]) == (current[1], current[2])
                        and m[6].get("refresh-rate-mode", "fixed") == "fixed"}, reverse=True)
        # One mode per whole number of Hz (a panel may list 165.00 and 165.04).
        seen, unique = set(), []
        for hz, mode_id in rates:
            if hz not in seen:
                seen.add(hz)
                unique.append((hz, mode_id))
        return {
            "connector": connector,
            "rates": unique,
            "rate": round(current[3]),
            "hdr_supported": COLOR_MODE_HDR in mprops.get("supported-color-modes", []),
            "hdr": mprops.get("color-mode") == COLOR_MODE_HDR,
        }
    return None


def apply_builtin(mode_id=None, hdr=None):
    """Change the built-in panel's mode or colour mode, keep everything else as it is."""
    st = _state()
    if not st:
        return False
    serial, monitors, logical, props = st
    current_mode = {}
    color_mode = {}
    for (connector, *_rest), modes, mprops in monitors:
        cur = next((m[0] for m in modes if m[6].get("is-current")), None)
        if cur:
            current_mode[connector] = cur
        if "color-mode" in mprops:
            color_mode[connector] = mprops["color-mode"]
    target = (builtin() or {}).get("connector")
    out = []
    for x, y, scale, transform, primary, specs, lprops in logical:
        mons = []
        for connector, *_rest in specs:
            mode = mode_id if connector == target and mode_id else current_mode.get(connector)
            mprops = {}
            cm = color_mode.get(connector)
            if connector == target and hdr is not None:
                cm = COLOR_MODE_HDR if hdr else COLOR_MODE_DEFAULT
            if cm is not None:
                mprops["color-mode"] = GLib.Variant("u", cm)
            mons.append((connector, mode, mprops))
        out.append((x, y, scale, transform, primary, mons))
    layout = {}
    if "layout-mode" in props:
        layout["layout-mode"] = GLib.Variant("u", props["layout-mode"])
    args = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 2, out, layout))  # 2 = persistent
    return _call(Gio.BusType.SESSION, *MUTTER, "ApplyMonitorsConfig", args) is not None


# ---------- colord ----------

def gnome_version():
    try:
        out = subprocess.run(["gnome-shell", "--version"], capture_output=True, text=True, timeout=3).stdout
        return int(re.search(r"(\d+)", out).group(1))
    except (OSError, subprocess.SubprocessError, AttributeError, ValueError):
        return None


def _colord_device():
    r = _call(Gio.BusType.SYSTEM, *COLORD, "GetDevicesByKind", GLib.Variant("(s)", ("display",)), "(ao)")
    for path in (r.unpack()[0] if r else []):
        if _prop(Gio.BusType.SYSTEM, COLORD[0], path, "org.freedesktop.ColorManager.Device", "Embedded"):
            return path
    return None


def profiles():
    """Profiles assigned to the built-in panel: [(object path, title, file)], the default first."""
    dev = _colord_device()
    if not dev:
        return None, []
    out = []
    for p in _prop(Gio.BusType.SYSTEM, COLORD[0], dev, "org.freedesktop.ColorManager.Device", "Profiles") or []:
        title = _prop(Gio.BusType.SYSTEM, COLORD[0], p, "org.freedesktop.ColorManager.Profile", "Title") or ""
        fname = _prop(Gio.BusType.SYSTEM, COLORD[0], p, "org.freedesktop.ColorManager.Profile", "Filename") or ""
        out.append((p, title, fname))
    return dev, out


def enabled(dev):
    return bool(_prop(Gio.BusType.SYSTEM, COLORD[0], dev, "org.freedesktop.ColorManager.Device", "Enabled"))


def set_enabled(dev, on):
    return _call(Gio.BusType.SYSTEM, COLORD[0], dev, "org.freedesktop.ColorManager.Device", "SetEnabled",
                 GLib.Variant("(b)", (on,))) is not None


def make_default(dev, profile):
    return _call(Gio.BusType.SYSTEM, COLORD[0], dev, "org.freedesktop.ColorManager.Device",
                 "MakeProfileDefault", GLib.Variant("(o)", (profile,))) is not None


def import_profile(dev, src):
    """Copy an ICC file to ~/.local/share/icc (colord watches it) and assign it to the panel."""
    dest_dir = os.path.join(GLib.get_user_data_dir(), "icc")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(src))
    if os.path.abspath(src) != dest:
        shutil.copyfile(src, dest)
    r = None
    for _attempt in range(20):  # colord notices new files within a moment
        r = _call(Gio.BusType.SYSTEM, *COLORD, "FindProfileByFilename", GLib.Variant("(s)", (dest,)), "(o)")
        if r:
            break
        GLib.usleep(150_000)
    if not r:
        return None
    path = r.unpack()[0]
    _call(Gio.BusType.SYSTEM, COLORD[0], dev, "org.freedesktop.ColorManager.Device", "AddProfile",
          GLib.Variant("(so)", ("hard", path)))
    make_default(dev, path)
    return path


# ---------- GNOME settings ----------

def gsettings(schema):
    src = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new(schema) if src and src.lookup(schema, True) else None


def has_accelerometer():
    for d in os.listdir("/sys/bus/iio/devices") if os.path.isdir("/sys/bus/iio/devices") else []:
        try:
            with open(f"/sys/bus/iio/devices/{d}/name") as f:
                if f.read().strip().startswith("accel"):
                    return True
        except OSError:
            pass
    return False
