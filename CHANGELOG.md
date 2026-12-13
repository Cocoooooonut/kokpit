# Changelog

Versions follow [Semantic Versioning](https://semver.org/). Until 1.0, a minor version (0.x) may change
command names or file formats; such changes are listed here.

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
