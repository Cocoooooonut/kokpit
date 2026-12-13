# Kokpit

A lightweight control center for ASUS gaming laptops (ROG / TUF) on Linux:
performance modes, fan curves, battery charge limit, GPU modes (Eco / Hybrid / MUX),
NVIDIA driver management, display settings (refresh rate, HDR, Mini-LED dimming, colour profiles),
keyboard lighting and key bindings, in one native GTK4 / libadwaita window.

> **Why does this exist?**
> Yes, this repo was made mostly by Claude. I got frustrated with the UX of the existing
> Armoury Crate alternatives on Linux (Debian, in my case). The community tools do amazing
> work on the hardware side, but using them still means config files and terminal commands,
> and somehow that ended up feeling worse than Armoury Crate itself, an app famous for
> being really bad. Kokpit is my attempt at the missing piece: a simple, friendly app on top.
>
> It was developed mainly on the hardware I have access to: an **ASUS ROG Flow X16
> (GV601RM)** with a **Ryzen 7 6800HS** and an **RTX 3060**.

## Disclaimer

**Use at your own risk.** Kokpit is an unofficial hobby project, provided as is, without any warranty
(see sections 15 and 16 of the [GPL](LICENSE)). Please read this before installing:

- It changes firmware and hardware settings through the kernel: performance modes, fan curves, charge
  limit, GPU MUX and Eco mode. A wrong GPU mode can leave you with a black screen until the next
  reboot or a BIOS reset, and an aggressive custom fan curve can let the laptop run hot.
  The values Kokpit accepts are limited and checked, but the firmware is ASUS's, not ours.
- The NVIDIA driver manager runs `apt` as root: it removes the current driver, adds NVIDIA's apt
  repository and builds a kernel module. Make sure you have a way back (a backup, a live USB,
  or at least a TTY login) before switching drivers.
- Most of the code was written by an AI (Claude) and tested on a single machine (see above).
  Other models may expose the same interfaces with different behaviour.
- Kokpit is not affiliated with, endorsed by or supported by ASUS or NVIDIA. Don't ask their support
  about it; open an [issue](https://github.com/Cocoooooonut/kokpit/issues) here instead.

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

- **Overview**: temperatures, fan speeds, battery, performance mode, charge limit and battery health
- **Fans**: one graph with every fan, drag a point and it applies (with Undo), one switch per mode,
  presets and your own slots
- **Graphics**: Eco / Hybrid / dGPU only (MUX), dGPU status, NVIDIA driver manager
- **Display**: refresh rate, HDR, Mini-LED local dimming, panel overdrive, colour profile (with ICC import),
  Night Light, rotation lock
- **Device**: keyboard brightness and RGB lighting (effect, colour, speed, when it lights up), key bindings
  (the ROG key opens Kokpit by default), boot sound, NVIDIA Dynamic Boost and temperature target, app language

Some of these appear only on hardware that has them (HDR and Mini-LED dimming, for example, were written
against the kernel and GNOME interfaces but not tested on a Mini-LED panel yet; reports welcome).

**Colour profiles:** ASUS's GameVisual presets are ICC profiles made for each panel. Kokpit can import such a
profile (or one from your own calibration) and assign it to the built-in display. Note that GNOME before
version 49 applies only the calibration curves stored in a profile, not the full colour conversion.

## Languages

Kokpit follows the system language and falls back to English. You can pick another language on the
Device page. Available now: English, Czech.

Adding a language needs nothing but Python:

```sh
python3 tools/i18n.py extract          # refresh po/kokpit.pot from the source code
cp po/kokpit.pot po/de.po              # start a new language, then fill in the msgstr lines
python3 tools/i18n.py update           # later: merge new strings into every po/*.po
python3 tools/i18n.py check            # list untranslated strings
python3 tools/i18n.py compile          # build ./locale for running from the source folder
```

Then add the language to `LANGUAGES` in `i18n.py` and open a pull request.

## Requirements

- Linux 6.x with the `asus-nb-wmi` driver (mainline kernel, nothing extra to install)
- Python 3, GTK 4, libadwaita ≥ 1.5, polkit
  (Debian / Ubuntu: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`)

Tested on a ROG Flow X16 (GV601RM, Ryzen 7 6800HS, RTX 3060) with Debian 13 and GNOME. Other ROG / TUF models
should work as long as the kernel exposes the same interfaces. Reports are welcome.

## Install

**Debian, Ubuntu and derivatives:** download `kokpit_…_all.deb` from the
[latest release](https://github.com/Cocoooooonut/kokpit/releases/latest) and install it:

```sh
sudo apt install ./kokpit_*_all.deb
```

apt installs the dependencies too. Update by installing a newer .deb, remove with `sudo apt remove kokpit`
(`sudo apt purge kokpit` also deletes saved settings). An earlier `install.sh` install is replaced
automatically and your settings are kept.

**Other distributions:** download the source of the latest release and run the installer, which installs
to `/usr/local`:

```sh
curl -L https://github.com/Cocoooooonut/kokpit/archive/refs/tags/v0.2.0.tar.gz | tar xz
cd kokpit-0.2.0
sudo ./install.sh
```

Uninstall: `sudo ./uninstall.sh` (add `--purge` to also delete saved settings).

To try the development version, `git clone` the repository and run `sudo ./install.sh` in it,
or build a package with `tools/build-deb.sh` (needs only `dpkg-deb` and Python).

## Command line

```sh
kokpit status              # status
kokpit status --json       # machine-readable status
kokpit profile performance # quiet | balanced | performance | next
kokpit charge 80           # charge limit 20–100
kokpit kbd next            # keyboard backlight 0–3 | next
kokpit toggle panel_od     # toggle panel overdrive (or boot_sound)
kokpit --version
```

The Czech command names from earlier versions (`stav`, `profil`, `nabijeni`, `klavesnice`, `prepnout`,
`dalsi`) still work, so existing key bindings keep working.

## For other tools (asusctl, scripts, widgets…)

Kokpit talks to the kernel directly (`/sys/firmware/acpi/platform_profile`,
`/sys/devices/platform/asus-nb-wmi/*`, the `asus_custom_fan_curve` hwmon device),
so it needs no daemon and has no dependency on asusctl. Other projects can reuse its pieces:

- **`kokpit status --json`**: everything Kokpit knows about the machine as JSON, read without root
  and without waking up the dGPU.
- **`kokpit-helper`**: a small, auditable root helper with a whitelist of settings and
  validated values (`set KEY VALUE`, `fan-curve PROFILE FAN JSON`, `fan-reset`, `aura`, `aura-probe`, `restore`),
  exposed through polkit action `cz.kokpit.helper`.
- **`/etc/kokpit/state.json`**: a plain JSON file with saved settings and per-profile fan curves.
- **`~/.config/kokpit/slots.json`**: the user's fan curve slots. **`~/.config/kokpit/settings.json`**: app preferences (language).
- **Key bindings** are ordinary GNOME custom shortcuts (paths containing `/kokpit`), visible in GNOME Settings too.

The RGB keyboard protocol comes from the documentation and code of
[asusctl](https://gitlab.com/asus-linux/asusctl) and [G-Helper](https://github.com/seerge/g-helper);
thanks to both projects.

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

## Releases

`main` is where development happens and may be unfinished. For everyday use, take the latest
[release](https://github.com/Cocoooooonut/kokpit/releases): those are versions tested on real hardware.
Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

ASUS, ROG, TUF and Armoury Crate are trademarks of ASUSTeK Computer Inc.
This project is not affiliated with or endorsed by ASUS.
