# Kokpit

A lightweight control center for ASUS gaming laptops (ROG / TUF) on Linux:
performance modes, fan curves, battery charge limit, GPU modes (Eco / Hybrid / MUX),
NVIDIA driver management, key bindings, keyboard backlight and panel overdrive,
in one native GTK4 / libadwaita window.

> **Why does this exist?**
> Yes, this repo was made mostly by Claude. I got frustrated with the UX of the existing
> Armoury Crate alternatives on Linux (Debian, in my case). The community tools do amazing
> work on the hardware side, but using them still means config files and terminal commands,
> and somehow that ended up feeling worse than Armoury Crate itself, an app famous for
> being really bad. Kokpit is my attempt at the missing piece: a simple, friendly app on top.
>
> It was developed mainly on the hardware I have access to: an **ASUS ROG Flow X16
> (GV601RM)** with a **Ryzen 7 6800HS** and an **RTX 3060**.

## Design principles

The list below comes from the most common complaints about Armoury Crate on forums and Reddit:

| Complaint about Armoury Crate | What Kokpit does instead |
|---|---|
| A dozen background services and programs, gigabytes on disk | No resident service. A tiny helper runs only for the moment a setting changes, and a one-shot unit at boot restores your settings, then exits. |
| Slow, laggy UI that takes a while to start | Native GTK4 that starts instantly. |
| Ads, news feeds, accounts, "featured" content | None. The app never touches the network, except when you explicitly install an NVIDIA driver. |
| Telemetry | None. |
| Settings and fan curves reset after crashes, updates or reboots | Settings live in `/etc/kokpit/state.json` and are restored at boot. Fan curves are stored per performance mode and re-applied when you switch modes, even through Fn+F5 or the GNOME menu (while Kokpit is open). |
| Cluttered UI with features your laptop doesn't have | Only shows what your hardware actually exposes. |
| Reinstalls itself, needs a dedicated uninstall tool | `sudo ./uninstall.sh` removes everything. Nothing comes back. |
| Dangerous combinations without warning | The helper refuses unsafe states, e.g. Eco mode together with MUX (black screen after reboot), or turning off a dGPU a driver is still using. Every change that needs a reboot asks first. |

It also adds a few things on top:

- **One-time charge to 100 %**: charges fully once, and your normal limit returns after the next reboot.
- **Smart hints**: for example, it warns you when the NVIDIA GPU is powered on without a driver and silently draining your battery.
- **Key bindings**: assign actions to the ROG key or any other key or combination
  (open Kokpit, cycle performance modes, keyboard backlight, panel overdrive or any command), with an on-screen notification.
- **Fan curve slots**: save the curves of all fans under your own name (e.g. "Gaming", "Night") and load them into any performance mode.
- **NVIDIA driver manager**: replaces the NVIDIA app and manual driver installation on Debian (see below).
- **CLI and JSON** for scripts and other tools.

## NVIDIA drivers (Debian 13)

Kokpit installs drivers only from official sources and shows the full apt log while doing it.
Installing or removing a driver always asks for the administrator password.

| Option | Source | Status |
|---|---|---|
| **NVIDIA 595** (open kernel modules) | NVIDIA's official apt repository for Debian 13, pinned to the 595 branch | Recommended. Includes the December 2026 security fix (CVE-2026-65152). |
| **NVIDIA latest** (open kernel modules) | NVIDIA's official apt repository for Debian 13 | Slightly experimental. Newest features, but security fixes sometimes land in the next release. |
| **NVK** (nouveau + Mesa) | Debian | Experimental. Fully open source, Vulkan works, slower in games, no CUDA or NVENC. |
| **Debian 550** | Debian `non-free` | Not recommended. According to the Debian wiki, this branch is no longer maintained and has known security issues. |

**About "unlocked" drivers:** [nvdriver](https://github.com/QuixiAI/nvdriver) (QuixiAI) is a
reverse-engineered kernel module that claims to remove NVIDIA's software locks (NVENC session limit,
P2P, vGPU licensing). Kokpit lists it but deliberately does not install it with one click: version 0.1
is very new, it has only been tested on real hardware with a Tesla V100 (laptop GPUs only in emulation),
and it replaces the kernel driver itself. Revisit it once it matures.

## Screens

- **Přehled** (Overview): temperatures, fan speeds, battery, performance mode, charge limit and battery health
- **Ventilátory** (Fans): drag-and-drop fan curve editor per fan and per mode, presets and your own slots
- **Grafika** (Graphics): Eco / Hybrid / dGPU only (MUX), dGPU status, NVIDIA driver manager
- **Zařízení** (Device): keyboard backlight, key bindings, panel overdrive, boot sound, NVIDIA Dynamic Boost and temperature target

> The UI is currently in Czech. Translations are welcome.

## Requirements

- Linux 6.x with the `asus-nb-wmi` driver (mainline kernel, nothing extra to install)
- Python 3, GTK 4, libadwaita ≥ 1.5, polkit
  (Debian / Ubuntu: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`)

Tested on a ROG Flow X16 (GV601RM, Ryzen 7 6800HS, RTX 3060) with Debian 13 and GNOME. Other ROG / TUF models
should work as long as the kernel exposes the same interfaces. Reports are welcome.

## Install

```sh
sudo ./install.sh
```

Uninstall: `sudo ./uninstall.sh` (add `--purge` to also delete saved settings).

## Command line

```sh
kokpit stav            # status
kokpit stav --json     # machine-readable status
kokpit profil vykon    # tichy | vyvazeny | vykon | dalsi (next)
kokpit nabijeni 80     # charge limit 20–100
kokpit klavesnice dalsi        # keyboard backlight 0–3 | dalsi (next)
kokpit prepnout panel_od       # toggle panel overdrive (or boot_sound)
```

## For other tools (asusctl, scripts, widgets…)

Kokpit talks to the kernel directly (`/sys/firmware/acpi/platform_profile`,
`/sys/devices/platform/asus-nb-wmi/*`, the `asus_custom_fan_curve` hwmon device),
so it needs no daemon and has no dependency on asusctl. Other projects can reuse its pieces:

- **`kokpit stav --json`**: everything Kokpit knows about the machine as JSON, read without root
  and without waking up the dGPU.
- **`kokpit-helper`**: a small, auditable root helper with a whitelist of settings and
  validated values (`set KEY VALUE`, `fan-curve PROFILE FAN JSON`, `fan-reset`, `restore`),
  exposed through polkit action `cz.kokpit.helper`.
- **`/etc/kokpit/state.json`**: a plain JSON file with saved settings and per-profile fan curves.
- **`~/.config/kokpit/sloty.json`**: the user's fan curve slots.
- **Key bindings** are ordinary GNOME custom shortcuts (paths containing `/kokpit`), visible in GNOME Settings too.

Avoid running Kokpit and `asusd` at the same time for the same feature (e.g. fan curves),
since both write to the same kernel files.

## Security

The helper is installed twice, with two polkit actions:

- **`kokpit-helper`** (hardware settings) can be run by the **active local user** without a password,
  the same model asusd and power-profiles-daemon use. It only accepts a fixed list of settings and
  checks every value's range. If you prefer a password prompt, change its `allow_active` to
  `auth_admin_keep` in `/usr/share/polkit-1/actions/cz.kokpit.helper.policy`.
- **`kokpit-driver-helper`** (driver install / removal) **always requires the administrator password**,
  because it runs apt, edits apt sources and downloads NVIDIA's keyring package over HTTPS.
  It refuses to run under the other name, and vice versa.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

ASUS, ROG, TUF and Armoury Crate are trademarks of ASUSTeK Computer Inc.
This project is not affiliated with or endorsed by ASUS.
