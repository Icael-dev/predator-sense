# PredatorSense for Linux

**PredatorSense for Linux** is a native **GTK 4 + libadwaita** desktop application, CLI controller, and out-of-tree kernel module for Acer Predator laptops on **Arch Linux** (and Arch-based distributions such as CachyOS and EndeavourOS).

It is an independent community project developed and maintained by **@Icael-dev**, and is not affiliated with Acer.

---

## Screenshots

![PredatorSense Dashboard](docs/screenshots/dashboard.png)

### Performance Monitoring

| CPU | Memory & Virtual |
| --- | --- |
| ![CPU](docs/screenshots/performance-cpu.png) | ![Memory](docs/screenshots/performance-memory.png) |

| GPU (NVIDIA + Intel i915) | Network |
| --- | --- |
| ![GPU](docs/screenshots/performance-gpu.png) | ![Network](docs/screenshots/performance-network.png) |

| Storage | Thermals (3×3 hwmon grid) |
| --- | --- |
| ![Storage](docs/screenshots/performance-storage.png) | ![Thermals](docs/screenshots/performance-thermals.png) |

### Lighting Studio

| Keyboard RGB (EC Effects) | Per-Key Designs |
| --- | --- |
| ![Keyboard RGB](docs/screenshots/lighting-keyboard.png) | ![Per-Key Designs](docs/screenshots/lighting-designs.png) |

| Per-Key Animations | Rear Lightbar |
| --- | --- |
| ![Per-Key Animations](docs/screenshots/lighting-animations.png) | ![Custom Keys](docs/screenshots/lighting-custom-keys.png) |
| ![HSV Color Wheel](docs/screenshots/lighting-colorwheel.png) | ![Rear Lightbar](docs/screenshots/lighting-lightbar.png) |

![Unified Scenes](docs/screenshots/lighting-unified.png)

### Dynamic Theme Accents (Power Modes)

| Eco Mode | Quiet Mode |
| --- | --- |
| ![Power Eco](docs/screenshots/power-eco.png) | ![Power Quiet](docs/screenshots/power-quiet.png) |

| Balanced Mode | Performance Mode |
| --- | --- |
| ![Power Balanced](docs/screenshots/power-balanced.png) | ![Power Performance](docs/screenshots/power.png) |

![Power Turbo](docs/screenshots/power-turbo.png)

### Fans, Battery, Game Sync & Diagnostics

| AeroBlade 3D Fans & Custom Curves | Battery Care |
| --- | --- |
| ![Fans](docs/screenshots/fans.png) | ![Battery](docs/screenshots/battery.png) |

| Game Sync | Health & Diagnostics |
| --- | --- |
| ![Game Sync](docs/screenshots/gamesync.png) | ![System Info](docs/screenshots/system-info.png) |

![Diagnostics](docs/screenshots/diagnostics.png)

---

## Features

### Desktop Application (`predatorsense`)
Nine focused pages in a responsive dark Predator-themed interface with chamfered cards and live mode-driven accents (minimum & default floating size `1020×740`):

- **Dashboard** — Quick overview of system status, active thermal/power profile, display backlight slider, and fast controls.
- **Performance** — Full-width horizontal top tabs with real-time TMOG-style scrolling charts and circular gauges across:
  - **CPU**, **Memory** (RAM, virtual memory, Swap & ZRAM), **GPU** (all detected GPUs with dual NVIDIA/Intel chart), **Network**, and **Storage** (with live USB/external hot-plug detection).
  - **Thermals** — Compact **3×3 grid** of 9 hwmon sensor gauges (`CPU`, `GPU`, `CHASSIS`, `NVME`, `CPU PKG`, `RAM`, `WI-FI`, `CPU PEAK`, `NVME 2`), hottest-sensor history chart, and raw hwmon table.
- **Lighting Studio** — Unified live preview and control hub:
  - **Keyboard RGB** — Hardware EC effects, right-side control column (`Pause Preview`, `LEDs Off`, `Never off`, `Timeout`), `%` brightness, and global/zone color.
  - **Per-Key Designs & Animations** — 21 static designs and 27 live Python animations (including `color_wheel`, `vortex_drift`, `dual_vortex`, `equalizer`, `cyberpunk`, `radar`, `lava`, `snake`, `explosion`, `breathing`, `rainbow_breathing`, `neon`, `ripple`, `scanner`, `starfield`, `heartbeat`, `ocean_wave`, `aurora_flow`, `matrix_rain`, `comet`, `fire`, `plasma`, etc.) with live speed multiplier (`0.25×–10.0×`), custom color support on monochrome animations, **Custom Keys** overlay (`Pin over anim` with 16 presets), and real-time 15 FPS preview synced with `keyboard0/frame`.
  - **Rear Lightbar** — Effect mode tiles with automatic color-picker gating for multicolor modes, custom color selection (including monochrome `wave`), shared `%` brightness, hardware speed (`1–255`), and 19 custom Python animations (live speed `0.25×–25.0×`, live custom color on monochrome animations, and synced previews).
  - **Unified Scenes** — 9 synchronized keyboard + lightbar scenes (`predator-cyan`, `stealth-ice`, `cyber-mauve`, `forest`, `ocean`, `rainbow`, `red-alert`, `sunset`, `off`).
- **Fans** — Live AeroBlade 3D RPM tachometers (with `%` indicators), real **WMBH fan control** (`Auto`, `Max`, and `Manual` 0–100%), and **Custom Fan Curves** (4-point temperature → `%` interpolation for CPU & GPU with `100%` safety override at `≥ 90 °C`).
- **Power** — Platform profile switching (`eco`, `quiet`, `balanced`, `performance`, `turbo`, depending on firmware) with independent AC/battery auto-profile policy (manual mode selection never overwrites saved defaults), competing power manager detection, and `LCD Overdrive`.
- **Battery** — Charge health limit (`80%` / `100%`) and battery calibration control where supported by the firmware.
- **Game Sync** — Automatic per-game/app rule engine (`~/.config/predatorsense/game-sync.json`) switching power profile, unified RGB scene, and fan mode (`Auto`/`Max`) with automatic restore on exit, activity log, and cross-DE quick-pick (Hyprland, Niri, Sway/i3, X11, KDE Plasma & GNOME).
- **Diagnostics** — `predatorsense doctor` checks, active power manager detection (`power-profiles-daemon`, `tuned`, `auto-cpufreq`, `system76-power`, `tlp`), PredatorSense hardware button status, and background RGB worker log.

### Hardware & System Integration
- **PredatorSense hardware button** (`predatorsense-buttond` / `predatorsense-button.service`) — Read-only `hidraw` listener on USB `04f2:0117` (interface `02`) that launches or focuses the app.
- **Passwordless permissions** (`predatorsense-perms.service` + `udev/70-predatorsense.rules`) — Grants members of the `predatorsense` group access to `/sys/class/predatorsense/` controls and the button `hidraw` node.
- **Optional user services** — `predatorsense-restore.service` (restore saved settings on login) and `predatorsense-powerwatch.service` (auto-switch platform profile on AC/battery transitions).
- **Single-source versioning** — All components read the version from [`VERSION`](VERSION).

---

## Hardware Status & Safety

The driver matches hardware interfaces, not DMI model names:
- **Keyboard RGB & button**: USB HID `04f2:0117` (tested on Acer Predator PH18-71 / PH16-71 family).
- **WMI / ACPI features**: Exposed under `/sys/class/predatorsense/` only when supported by the laptop's firmware (battery limit, lightbar, gaming/WMBH fan control, platform profiles).

Detection does not guarantee every operation is validated on every model. Consult [`docs/MODELS.md`](docs/MODELS.md) before relying on a feature. Battery calibration may run a full discharge/recharge cycle. Never use this software as a substitute for firmware thermal protection.

---

## Requirements (Arch Linux)

- **System**: Arch Linux (or derivative), `systemd`, `udev`, `base-devel`, `dkms` (recommended), and headers matching your running kernel (e.g. `linux-headers`, `linux-cachyos-headers`, `linux-zen-headers`).
- **Desktop app**: `python`, `gtk4`, `libadwaita`, `python-gobject`, `python-cairo`.

```bash
sudo pacman -S --needed base-devel dkms linux-headers gtk4 libadwaita python-gobject python-cairo
```

---

## Installation

### Full install (kernel module + userspace — recommended)

```bash
sudo make module-install
```

This installs userspace files, configures udev rules and `predatorsense-perms.service`, enables the hardware button listener (`predatorsense-button.service`) for the invoking user, and builds/installs the kernel module via **DKMS** (auto-rebuilds on kernel upgrades) or falls back to a manual build.

Explicit targets:

```bash
sudo make dkms-install                  # Force DKMS (/usr/src/predatorsense-<version>/)
sudo make manual-install                # One-shot build for the current kernel only
sudo make module-install SECUREBOOT=1   # Sign module for Secure Boot (sbctl or --mok-*)
```

### Update userspace only

After pulling new changes that only touch Python/assets (no kernel module changes):

```bash
sudo make module-install
```

### Uninstall

```bash
sudo make uninstall   # Removes module, DKMS entry, userspace, rules, and services
sudo make purge       # Same as uninstall + removes ~/.config/predatorsense and ~/.cache/predatorsense
```

See [`docs/INSTALL.md`](docs/INSTALL.md) for Secure Boot, permissions, `install.sh` flags, and service details.

---

## Usage

```bash
predatorsense                   # Launch the native GTK 4 desktop app
predatorsense --toggle          # Toggle window open/close (used by the PredatorSense key)
predatorsense --help            # Full CLI command reference
predatorsense --version         # Print version from VERSION
predatorsense --diagnostics     # Print system diagnostics report (or: predatorsense diagnostics)
predatorsense --doctor          # Run hardware/service readiness checks (or: predatorsense doctor)
```

### Power Policy

Configure automatic profile switching on AC/battery changes:

```bash
predatorsense power-policy                  # Show current policy
predatorsense power-policy ac balanced      # Profile on AC (default: balanced)
predatorsense power-policy battery quiet    # Profile on battery (default: quiet)
```

To apply automatically when plugging/unplugging power:

```bash
systemctl --user enable --now predatorsense-powerwatch.service
```

To restore saved hardware settings at login:

```bash
systemctl --user enable --now predatorsense-restore.service
```

---

## Repository Structure

| Path | Description |
| --- | --- |
| `app/` | Native GTK 4 + libadwaita desktop app (`window.py`, `widgets.py`, `data.py`, `button.py`, `theme.py`, `pages/`) |
| `cli/` | Canonical `predatorsense` CLI, monitor helpers, `animations/`, `designs/`, and `keymaps/` |
| `kernel/` | Out-of-tree `predatorsense` kernel module (`main`, `battery`, `gaming`, `dkms.conf`, `Makefile`) |
| `tui/` | Shared Python client library (`client.py`, `tui_common.py`) used by the desktop app |
| `assets/` | Official icons, desktop entry, banner logo, and sidebar emblem |
| `systemd/` | System (`predatorsense-perms`) and user (`restore`, `powerwatch`, `button`) service units |
| `udev/` | Device permissions for `/sys/class/predatorsense/` and the `hidraw` Predator button |
| `docs/` | Detailed documentation (`INSTALL.md`, `MODELS.md`, `MONITORING.md`, `sysfs.md`) |
| `tests/` | Unit test suite (`102` tests) |
| `VERSION` | Single source of truth for the project version |

---

## Documentation

- [Installation & Secure Boot](docs/INSTALL.md)
- [Hardware & Model Support](docs/MODELS.md)
- [sysfs Interface Reference](docs/sysfs.md)
- [Monitoring & Diagnostics](docs/MONITORING.md)
- [Keyboard Animations](cli/animations/README.md) · [Keyboard Designs](cli/designs/README.md) · [Unified Scenes](cli/designs/unified/README.md)

---

## Development & Tests

Run the unit tests from the repository root:

```bash
PYTHONPATH=cli python -m unittest discover -s tests -q
```

Verify syntax of Python modules:

```bash
python -m py_compile app/*.py app/pages/*.py
```

The kernel module is built separately via `kernel/Makefile` (or DKMS via `install.sh`). A successful build does not establish hardware compatibility on untested models.

---

## Known Notes

- `Fn + F11` / `Fn + F12` brightness sync via `predatorsense-buttond` matches the PH18-71 firmware's 4 discrete steps (`25%`) in Hardware EC effects, and uses 20 smooth perceptual steps (`5%`) in `perkey` mode (designs, animations, and Custom Keys). The GUI slider remains free at `1%` precision in all modes.
- Rear lightbar `wave` mode is monochrome on tested hardware and uses the selected RGB color.
- Built-in EC keyboard effects do not expose a hardware speed register; live speed control (`0.25×–10.0×`) applies to per-key Python animations.

---

## Maintainer & Credits

Developed and maintained by **@Icael-dev**.  
Built with contributions from the PredatorSense Linux community.

## License

`GPL-2.0-only`. See [`LICENSE`](LICENSE).
