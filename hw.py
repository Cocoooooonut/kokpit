"""Čtení hardwaru – běží bez práv roota, nic nezapisuje."""
import glob
import json
import os
import subprocess

ROOT = os.environ.get("KOKPIT_TEST_ROOT", "")
WMI = ROOT + "/sys/devices/platform/asus-nb-wmi"
HELPER = os.environ.get("KOKPIT_HELPER", "/usr/local/libexec/kokpit-helper")
STATE_FILE = os.environ.get("KOKPIT_TEST_STATE", "/etc/kokpit/state.json")

PROFILE_NAMES = {
    "quiet": ("Tichý", "Ventilátory skoro neslyšíš, nižší výkon. Na práci a filmy."),
    "low-power": ("Úsporný", "Nejnižší spotřeba."),
    "balanced": ("Vyvážený", "Rozumný kompromis výkonu a hluku. Na většinu věcí."),
    "performance": ("Výkon", "Plný výkon pro hry a renderování, ventilátory hlasitěji."),
}
FAN_NAMES = {"cpu": "Procesor", "gpu": "Grafika", "mid": "Prostřední"}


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
    return _read(ROOT + "/sys/class/dmi/id/product_name", "Neznámý počítač")


def profiles():
    choices = _read(ROOT + "/sys/firmware/acpi/platform_profile_choices")
    return choices.split() if choices else []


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
    status = {"Charging": "Nabíjí se", "Discharging": "Na baterii", "Full": "Nabito",
              "Not charging": "Nenabíjí se (limit)"}.get(_read(bat + "/status"), _read(bat + "/status"))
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


def nvidia_pci():
    for dev in glob.glob(ROOT + "/sys/bus/pci/devices/*"):
        if _read(dev + "/vendor") == "0x10de" and (_read(dev + "/class") or "").startswith("0x03"):
            return dev
    return None


def dgpu():
    """Stav dedikované grafiky bez jejího probouzení (nevoláme nvidia-smi)."""
    disabled = wmi("dgpu_disable")
    dev = nvidia_pci()
    if disabled == 1 or not dev:
        return {"state": "off", "text": "Vypnutá (Eco)", "hint": None}
    driver = os.path.basename(os.readlink(dev + "/driver")) if os.path.exists(dev + "/driver") else None
    rt = _read(dev + "/power/runtime_status")
    if not driver:
        return {"state": "nodriver", "text": "Zapnutá, bez ovladače",
                "hint": "Nemá ovladač, takže se neumí uspat a vybíjí baterii."}
    if rt == "suspended":
        return {"state": "sleep", "text": f"Spí ({driver})", "hint": None}
    return {"state": "active", "text": f"Aktivní ({driver})", "hint": None}


def sensors():
    out = {"temps": {}, "fans": {}}
    k10 = hwmon("k10temp") or hwmon("coretemp")
    if k10:
        out["temps"]["cpu"] = _int(k10 + "/temp1_input", 0) / 1000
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
    """Body křivky, kterou firmware právě používá, a zda je vlastní (enable == 1)."""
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
    if args and args[0].startswith("driver"):
        return ["pkexec", DRIVER_HELPER, *args]
    if os.getuid() == 0:
        return [HELPER, *args]
    if os.environ.get("KOKPIT_NO_PKEXEC"):
        return ["python3", HELPER, *args]
    return ["pkexec", HELPER, *args]


def run_helper(*args):
    """Synchronní volání (pro CLI). Vrací (ok, chybová hláška)."""
    r = subprocess.run(helper_argv(*args), capture_output=True, text=True)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


# ---------- ovladače NVIDIA ----------

DRIVERS = [
    ("nvidia-595", "NVIDIA 595", "Doporučeno",
     "Oficiální ovladač s open moduly z repozitáře NVIDIE pro Debian 13. Stabilní větev "
     "s prosincovou bezpečnostní opravou (CVE-2026-65152)."),
    ("nvidia-latest", "NVIDIA nejnovější", "Mírně experimentální",
     "Nejnovější verze z repozitáře NVIDIE. Novinky dřív, ale bezpečnostní opravy občas "
     "přijdou až v další verzi."),
    ("nvk", "NVK (open-source)", "Experimentální",
     "Plně otevřený ovladač nouveau a NVK z Mesy, nic z cizích zdrojů. Vulkan funguje, "
     "ale ve hrách je pomalejší a chybí CUDA a NVENC."),
    ("debian-550", "Debian 550", "Nedoporučeno",
     "Jediný ovladač přímo z repozitáře Debianu. Podle wiki Debianu už není udržovaný "
     "a má známé bezpečnostní chyby."),
]


def _pkg_version(name):
    r = subprocess.run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev} ${Version}", name],
                       capture_output=True, text=True)
    parts = r.stdout.split()
    return parts[1] if r.returncode == 0 and parts[:1] == ["ii"] else None


def os_release():
    out = {}
    for line in (_read(ROOT + "/etc/os-release", "") or "").splitlines():
        k, _, v = line.partition("=")
        out[k] = v.strip('"')
    return out


def driver_manager_supported():
    """Repozitář NVIDIE i balíčky jsou napsané pro Debian 13 – jinde by mohly rozbít systém."""
    r = os_release()
    return r.get("ID") == "debian" and r.get("VERSION_ID") == "13"


def driver_status():
    """Co je nainstalované a co je opravdu načtené v jádře."""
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
    return {"choice": choice, "installed": installed, "loaded": loaded,
            "reboot": bool(installed) and installed != loaded and not (loaded or "").startswith(installed or "-")}
