"""Hardware reading. Runs without root and never writes anything."""
import glob
import json
import os
import subprocess

from i18n import _, effective_language, install_prefix

ROOT = os.environ.get("KOKPIT_TEST_ROOT", "")
WMI = ROOT + "/sys/devices/platform/asus-nb-wmi"
HELPER = os.environ.get("KOKPIT_HELPER", install_prefix() + "/libexec/kokpit-helper")
STATE_FILE = os.environ.get("KOKPIT_TEST_STATE", "/etc/kokpit/state.json")

PROFILE_NAMES = {
    "quiet": (_("Quiet"), _("Fans barely audible, lower performance. For work and films.")),
    "low-power": (_("Power saver"), _("Lowest power draw.")),
    "balanced": (_("Balanced"), _("A sensible mix of performance and noise. For most things.")),
    "performance": (_("Performance"), _("Full performance for games and rendering, louder fans.")),
}
FAN_NAMES = {"cpu": _("CPU fan"), "gpu": _("GPU fan"), "mid": _("Middle fan")}
FAN_SHORT = {"cpu": _("CPU"), "gpu": _("GPU"), "mid": _("Middle")}  # tabs on the Fans page


def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def _int(path, default=None):
    v = _read(path)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _first(pattern):
    hits = sorted(glob.glob(ROOT + pattern))
    return hits[0] if hits else None


def hwmon(name):
    for h in glob.glob(ROOT + "/sys/class/hwmon/hwmon*"):
        if _read(h + "/name") == name:
            return h
    return None


def model():
    return _read(ROOT + "/sys/class/dmi/id/product_name", _("Unknown computer"))


def profiles():
    choices = _read(ROOT + "/sys/firmware/acpi/platform_profile_choices")
    return choices.split() if choices else []


def tablet_supported():
    """True if the laptop reports folding into a tablet (input switch SW_TABLET_MODE)."""
    import re
    for block in (_read(ROOT + "/proc/bus/input/devices", "") or "").split("\n\n"):
        sw = re.search(r"^B: SW=([0-9a-f]+)", block, re.M)
        if sw and int(sw.group(1), 16) & 0x2:
            return True
    return False


def profile():
    return _read(ROOT + "/sys/firmware/acpi/platform_profile")


def wmi(name):
    return _int(f"{WMI}/{name}")


def battery():
    bat = _first("/sys/class/power_supply/BAT*")
    if not bat:
        return None
    full, design = _int(bat + "/energy_full"), _int(bat + "/energy_full_design")
    power = _int(bat + "/power_now", 0) / 1e6
    raw = _read(bat + "/status")
    status = {"Charging": _("Charging"), "Discharging": _("On battery"), "Full": _("Full"),
              "Not charging": _("Not charging (limit)")}.get(raw, raw)
    return {
        "capacity": _int(bat + "/capacity"),
        "status": status,
        "power": power,
        "limit": _int(bat + "/charge_control_end_threshold"),
        "health": round(100 * full / design) if full and design else None,
    }


def kbd():
    led = _first("/sys/class/leds/*kbd_backlight")
    if not led:
        return None
    return {"value": _int(led + "/brightness", 0), "max": _int(led + "/max_brightness", 3)}


# ---------- keyboard lighting (Aura) ----------
# ROG keyboards with an RGB backlight are driven over USB HID (report 0x5d) by the
# "N-KEY Device". Protocol as documented by the asusctl project.

AURA_PRODUCTS = ("1854", "1866", "1869", "18c6", "19b6", "1a30")
AURA_MODES = [
    ("static", _("Static")),
    ("breathe", _("Breathing")),
    ("pulse", _("Pulse")),
    ("cycle", _("Colour cycle")),
    ("wave", _("Rainbow wave")),
]
AURA_SPEEDS = [("low", _("Slow")), ("med", _("Medium")), ("high", _("Fast"))]
AURA_POWER = [  # (key, title, subtitle)
    ("boot", _("While starting up"), None),
    ("awake", _("While on"), None),
    ("sleep", _("While asleep"), _("Uses a little battery")),
    ("shutdown", _("While shutting down"), None),
]


def aura_hidraw():
    """The hidraw node of an ASUS RGB keyboard, or None (no root needed to find it)."""
    for h in sorted(glob.glob(ROOT + "/sys/class/hidraw/hidraw*")):
        hid_id = ""
        for line in (_read(h + "/device/uevent", "") or "").splitlines():
            if line.startswith("HID_ID="):
                hid_id = line[7:].lower()
        parts = hid_id.split(":")
        if len(parts) != 3 or parts[1][-4:] != "0b05" or parts[2][-4:] not in AURA_PRODUCTS:
            continue
        try:
            with open(h + "/device/report_descriptor", "rb") as f:
                if b"\x85\x5d" in f.read():
                    return "/dev/" + os.path.basename(h)
        except OSError:
            pass
    return None


# Boards known to have a single-zone backlight, for when the keyboard hasn't been asked yet.
SINGLE_ZONE_BOARDS = ("GV601R",)


def aura_modes():
    """The lighting effects this keyboard can actually show.

    A single-zone keyboard shows one colour at a time, so its firmware has no wave (it keeps the
    previous colour; tested on GV601RM). The helper asks the keyboard for its backlight type at
    boot, the way G-Helper does; until then a short list of known boards is used.
    """
    kind = saved_state().get("aura_keyboard", {}).get("type")
    if kind is None:
        board = (_read(ROOT + "/sys/class/dmi/id/board_name", "") or "").strip()
        kind = "single" if board.startswith(SINGLE_ZONE_BOARDS) else "unknown"
    if kind == "single":
        return [(m, name) for m, name in AURA_MODES if m != "wave"]
    return AURA_MODES


def aura_power_supported():
    """Lighting per power state uses a newer packet layout (2021+ keyboards)."""
    dev = aura_hidraw()
    if not dev:
        return False
    hid_id = _read(f"{ROOT}/sys/class/hidraw/{os.path.basename(dev)}/device/uevent", "") or ""
    return any(p in hid_id.lower() for p in ("000018c6", "000019b6", "00001a30"))


def mini_led_modes():
    """Mini-LED local dimming modes the firmware offers, e.g. [0, 1, 2], or None."""
    if wmi("mini_led_mode") is None:
        return None
    avail = _read(WMI + "/available_mini_led_mode")
    try:
        return [int(v) for v in avail.split()] if avail else [0, 1]
    except ValueError:
        return [0, 1]


MINI_LED_NAMES = {
    0: (_("Off"), _("One backlight zone, like a regular display")),
    1: (_("Multi-zone"), _("Hundreds of zones dim separately: deep blacks, best for HDR")),
    2: (_("Multi-zone strong"), _("Stronger dimming, more contrast, more visible halos")),
}


def nvidia_pci():
    for dev in glob.glob(ROOT + "/sys/bus/pci/devices/*"):
        if _read(dev + "/vendor") == "0x10de" and (_read(dev + "/class") or "").startswith("0x03"):
            return dev
    return None


def dgpu():
    """dGPU state without waking it up (we never call nvidia-smi)."""
    disabled = wmi("dgpu_disable")
    dev = nvidia_pci()
    if disabled is None and not dev:
        return {"state": "none", "text": _("None"), "hint": None}
    if disabled == 1 or not dev:
        return {"state": "off", "text": _("Off (Eco)"), "hint": None}
    driver = os.path.basename(os.readlink(dev + "/driver")) if os.path.exists(dev + "/driver") else None
    rt = _read(dev + "/power/runtime_status")
    if not driver:
        return {"state": "nodriver", "text": _("On, no driver"),
                "hint": _("Without a driver it can't go to sleep and drains the battery.")}
    if rt == "suspended":
        return {"state": "sleep", "text": _("Sleeping ({driver})").format(driver=driver), "hint": None}
    return {"state": "active", "text": _("Active ({driver})").format(driver=driver), "hint": None}


def sensors():
    out = {"temps": {}, "fans": {}}
    cpu = hwmon("k10temp") or hwmon("coretemp")
    if cpu:
        out["temps"]["cpu"] = _int(cpu + "/temp1_input", 0) / 1000
    amd = hwmon("amdgpu")
    if amd:
        out["temps"]["igpu"] = _int(amd + "/temp1_input", 0) / 1000
    asus = hwmon("asus")
    if asus:
        for i in (1, 2, 3):
            label = _read(f"{asus}/fan{i}_label")
            if label:
                out["fans"][label.replace("_fan", "")] = _int(f"{asus}/fan{i}_input", 0)
    out["battery"] = battery()
    return out


FAN_INDEX = {"cpu": 1, "gpu": 2, "mid": 3}


def fan_curve_supported():
    return hwmon("asus_custom_fan_curve") is not None


def fan_curve_live(fan):
    """Points the firmware currently holds and whether a custom curve is active (enable == 1)."""
    d = hwmon("asus_custom_fan_curve")
    i = FAN_INDEX[fan]
    if not d or not os.path.exists(f"{d}/pwm{i}_enable"):
        return None, False
    pts = [[_int(f"{d}/pwm{i}_auto_point{p}_temp", 0), _int(f"{d}/pwm{i}_auto_point{p}_pwm", 0)]
           for p in range(1, 9)]
    return pts, _int(f"{d}/pwm{i}_enable") == 1


def saved_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


DRIVER_HELPER = os.path.join(os.path.dirname(HELPER), "kokpit-driver-helper")


def helper_argv(*args):
    # pkexec clears the environment, so the helper gets the language as an argument.
    args = ("--lang", effective_language(), *args)
    if args[2].startswith("driver"):
        return ["pkexec", DRIVER_HELPER, *args]
    if os.getuid() == 0:
        return [HELPER, *args]
    if os.environ.get("KOKPIT_NO_PKEXEC"):
        return ["python3", HELPER, *args]
    return ["pkexec", HELPER, *args]


def run_helper(*args):
    """Synchronous call (for the CLI). Returns (ok, error message)."""
    r = subprocess.run(helper_argv(*args), capture_output=True, text=True)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


# ---------- NVIDIA drivers ----------

DRIVERS = [
    ("nvidia-595", _("NVIDIA 595"), _("Recommended"),
     _("Official driver with open kernel modules from NVIDIA's repository for Debian 13. "
       "Stable branch with the December security fix (CVE-2026-65152).")),
    ("nvidia-latest", _("NVIDIA latest"), _("Slightly experimental"),
     _("Newest version from NVIDIA's repository. New features first, but security fixes "
       "sometimes only arrive in the next release.")),
    ("nvk", _("NVK (open source)"), _("Experimental"),
     _("Fully open nouveau and NVK driver from Mesa, nothing from third-party sources. "
       "Vulkan works, but games run slower and there is no CUDA or NVENC.")),
    ("debian-550", _("Debian 550"), _("Not recommended"),
     _("The only driver straight from Debian's repository. According to the Debian wiki "
       "it is no longer maintained and has known security issues.")),
]


def _pkg_version(name):
    r = subprocess.run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev} ${Version}", name],
                       capture_output=True, text=True)
    parts = r.stdout.split()
    return parts[1] if r.returncode == 0 and parts[:1] == ["ii"] else None


def os_release():
    out = {}
    for line in (_read(ROOT + "/etc/os-release", "") or "").splitlines():
        key, _sep, val = line.partition("=")
        out[key] = val.strip('"')
    return out


def driver_manager_supported():
    """NVIDIA's repository and package names are for Debian 13; elsewhere they could break the system."""
    r = os_release()
    return r.get("ID") == "debian" and r.get("VERSION_ID") == "13"


def driver_status():
    """What is installed, and what is actually loaded in the kernel."""
    if os.path.exists(ROOT + "/sys/module/nvidia"):
        loaded = f"NVIDIA {_read(ROOT + '/sys/module/nvidia/version', '')}".strip()
    elif os.path.exists(ROOT + "/sys/module/nouveau"):
        loaded = "nouveau / NVK"
    else:
        loaded = None
    pkg = _pkg_version("nvidia-open") or _pkg_version("nvidia-driver")
    choice = saved_state().get("driver")
    installed = None
    if pkg:
        installed = f"NVIDIA {pkg.split('-')[0]}"
    elif choice == "nvk":
        installed = "nouveau / NVK"
    return {"choice": choice, "installed": installed, "loaded": loaded}
