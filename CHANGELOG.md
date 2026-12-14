# Changelog

Versions follow [Semantic Versioning](https://semver.org/). Until 1.0, a minor version (0.x) may change
command names or file formats; such changes are listed here.

## Unreleased (0.3.0)

- Debian package: `kokpit_…_all.deb` is attached to every release and installs to `/usr` with its
  dependencies. `tools/build-deb.sh` builds it. It replaces an earlier `install.sh` install and keeps
  the saved settings.
- Every change on GitHub is checked automatically: Python, translations, shell scripts, the command line
  on a machine without ASUS hardware, and installing and removing the .deb.
- Machines without a dedicated GPU show "None" instead of "Off (Eco)".
- Factory fan curves for every mode: Kokpit asks the firmware for them (writing 3 to `pwmN_enable`,
  which makes the kernel read them again) when you switch to a mode, at boot, or with the new
  "Read factory curves" button. The 0.2 approach only knew the mode the laptop started in.
- Factory curves stay visible when custom curves are off; dragging a point turns custom curves on.
- Medium-width windows show the page names in full, with icons above the names.
- CPU boost per performance mode (Fans page → Cooling and performance), like G-Helper. Measured on a
  Ryzen 7 6800HS: with boost off the CPU ran 32–42 °C cooler at the same load (51 instead of 93 °C
  on one core) with the fans at half speed, at 3.2 instead of 3.9–4.3 GHz. Applied on every mode
  change made through Kokpit or noticed by it, and at boot.

## 0.2.0 (2026-12-13)

- Wide windows use two columns instead of one narrow strip in the middle.
- New Display page: refresh rate, HDR (when the panel supports it), Mini-LED local dimming
  (on Mini-LED models), panel overdrive, colour profile with ICC import, Night Light, rotation lock.
- Keyboard lighting for ROG RGB keyboards: effect, colour, speed and when the keyboard lights up
  (while starting up, while on, while asleep, while shutting down).
- The ROG key opens Kokpit by default, like Armoury Crate on Windows (only if the key isn't used yet).
- Fans page redesigned: one switch per mode for all fans, every fan visible in one graph,
  changes apply when you let go of a point, Undo in the notification, presets and slots in one menu.
- Fan slots are saved to `slots.json` (the old `sloty.json` is still read).
- The fan graph shows each fan's real factory curve (recorded at boot, since the kernel reads it
  only once) and says whether a fan runs on a factory or a custom curve.
- The rainbow wave is offered only on keyboards that can show it: Kokpit asks the keyboard whether
  its backlight is single-zone, zoned or per-key, the way G-Helper does.
- The window has a minimum size (360 × 294) and fits a narrow window without cutting anything off.

## 0.1.0 (2026-12-13)

First release. Tested on a ROG Flow X16 (GV601RM) with Debian 13 and GNOME.

- Overview: performance modes, temperatures, fan speeds, battery health, charge limit and one-time
  charge to 100 %.
- Fans: fan curve editor per fan and per mode, presets and named slots. Custom curves are loaded again
  after a mode change (the firmware drops them) and restored at boot.
- Graphics: Eco / Hybrid / dGPU only (MUX) with safety checks, dGPU status and a hint when it wastes power.
- NVIDIA driver manager for Debian 13: NVIDIA 595 (recommended), NVIDIA latest, NVK and Debian 550,
  from official repositories only, behind a separate helper that always asks for the admin password.
- Device: keyboard backlight, panel overdrive, boot sound, NVIDIA Dynamic Boost and temperature target.
- Key bindings for ASUS keys (such as the ROG key) as GNOME custom shortcuts.
- Translations: English and Czech. Follows the system language; can be changed in the app.
- Command line: `kokpit status [--json]`, `profile`, `charge`, `kbd`, `toggle`, `--version`.
- Disclaimer in the README and the About dialog.
