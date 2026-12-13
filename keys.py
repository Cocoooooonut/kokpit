"""Key bindings through GNOME custom shortcuts (no root, no background service).

Kokpit only manages its own entries: those whose path contains "/kokpit".
"""
from gi.repository import Gio

from i18n import _

BASE = "org.gnome.settings-daemon.plugins.media-keys"
ITEM = BASE + ".custom-keybinding"
PREFIX = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"

ACTIONS = [
    ("kokpit", _("Open Kokpit")),
    ("kokpit profile next", _("Cycle performance mode")),
    ("kokpit profile quiet", _("Mode: {name}").format(name=_("Quiet"))),
    ("kokpit profile balanced", _("Mode: {name}").format(name=_("Balanced"))),
    ("kokpit profile performance", _("Mode: {name}").format(name=_("Performance"))),
    ("kokpit kbd next", _("Cycle keyboard backlight")),
    ("kokpit toggle panel_od", _("Toggle panel overdrive")),
]
ACTION_NAMES = dict(ACTIONS)


def available():
    src = Gio.SettingsSchemaSource.get_default()
    return bool(src and src.lookup(BASE, True) and src.lookup(ITEM, True))


def _base():
    return Gio.Settings.new(BASE)


def _item(path):
    return Gio.Settings.new_with_path(ITEM, path)


def list_bindings():
    out = []
    for path in _base().get_strv("custom-keybindings"):
        if "/kokpit" in path:
            s = _item(path)
            out.append({"path": path, "binding": s.get_string("binding"), "command": s.get_string("command")})
    return out


def add(binding, command):
    paths = list(_base().get_strv("custom-keybindings"))
    for b in list_bindings():  # one key = one action
        if b["binding"] == binding:
            remove(b["path"])
            paths.remove(b["path"])
    n = 0
    while f"{PREFIX}kokpit-{n}/" in paths:
        n += 1
    path = f"{PREFIX}kokpit-{n}/"
    s = _item(path)
    s.set_string("name", "Kokpit: " + ACTION_NAMES.get(command, command))
    s.set_string("command", command)
    s.set_string("binding", binding)
    _base().set_strv("custom-keybindings", paths + [path])


def remove(path):
    base = _base()
    base.set_strv("custom-keybindings", [p for p in base.get_strv("custom-keybindings") if p != path])
    s = _item(path)
    for k in ("name", "command", "binding"):
        s.reset(k)


# The ROG key (KEY_PROG1 in the kernel's hid-asus and asus-wmi drivers, XF86Launch1 in GNOME)
# opens Armoury Crate on Windows. Kokpit does the same, once, unless the user already uses the key.
ROG_KEY = "XF86Launch1"


def ensure_rog_key():
    import i18n
    if i18n.load_settings().get("rog_key_default") or not available():
        return False
    used = any(_item(p).get_string("binding") == ROG_KEY for p in _base().get_strv("custom-keybindings"))
    if not used:
        add(ROG_KEY, "kokpit")
    i18n.save_setting("rog_key_default", True)
    return not used
