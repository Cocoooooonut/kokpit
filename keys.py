"""Klávesové zkratky přes vlastní zkratky GNOME (nepotřebuje root ani službu na pozadí).

Kokpit spravuje jen své vlastní položky – ty, jejichž cesta obsahuje „/kokpit“.
"""
from gi.repository import Gio

BASE = "org.gnome.settings-daemon.plugins.media-keys"
ITEM = BASE + ".custom-keybinding"
PREFIX = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"

ACTIONS = [
    ("kokpit", "Otevřít Kokpit"),
    ("kokpit profil dalsi", "Přepnout režim výkonu"),
    ("kokpit profil tichy", "Režim Tichý"),
    ("kokpit profil vyvazeny", "Režim Vyvážený"),
    ("kokpit profil vykon", "Režim Výkon"),
    ("kokpit klavesnice dalsi", "Přepnout podsvícení klávesnice"),
    ("kokpit prepnout panel_od", "Zapnout/vypnout overdrive displeje"),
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
    for b in list_bindings():  # jedna klávesa = jedna akce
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
