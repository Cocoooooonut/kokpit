"""Translations (gettext).

The app follows the system language unless the user picks another one in
Device → Application → Language. The choice is stored in ~/.config/kokpit/settings.json.
"""
import gettext
import json
import os

DOMAIN = "kokpit"
# Language names are written in their own language, so everyone can find theirs.
LANGUAGES = [("", None), ("en", "English"), ("cs", "Čeština")]

_HERE = os.path.dirname(os.path.realpath(__file__))
_CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                       "kokpit", "settings.json")


def install_prefix():
    """/usr for the .deb package, /usr/local for install.sh.

    The modules live in PREFIX/lib/kokpit. From a git checkout, use whichever install exists.
    """
    if os.path.basename(_HERE) == "kokpit" and os.path.basename(os.path.dirname(_HERE)) == "lib":
        return os.path.dirname(os.path.dirname(_HERE))
    for prefix in ("/usr", "/usr/local"):
        if os.path.exists(prefix + "/libexec/kokpit-helper"):
            return prefix
    return "/usr/local"


def localedir():
    dev = os.path.join(_HERE, "locale")  # running from a git checkout
    return dev if os.path.isdir(dev) else install_prefix() + "/share/locale"


def load_settings():
    try:
        with open(_CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def chosen_language():
    """The language picked in the app, or "" to follow the system."""
    return load_settings().get("language", "")


def save_setting(key, value):
    s = load_settings()
    s[key] = value
    os.makedirs(os.path.dirname(_CONFIG), exist_ok=True)
    with open(_CONFIG, "w") as f:
        json.dump(s, f, indent=2)


def set_language(code):
    save_setting("language", code)


def effective_language():
    """Two-letter code actually used, e.g. for the root helper (pkexec clears the environment)."""
    if chosen_language():
        return chosen_language()
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(var, "")
        if val and val not in ("C", "POSIX", "C.UTF-8"):
            return val.split(":")[0].split("_")[0].split(".")[0]
    return "en"


def _translation():
    lang = chosen_language()
    return gettext.translation(DOMAIN, localedir(), languages=[lang] if lang else None, fallback=True)


_ = _translation().gettext
