# Hardware and Feature Support

PredatorSense is **model-name agnostic**: it detects the interfaces exposed by
the Linux kernel and firmware rather than allowing or blocking a laptop by DMI
product name. In practice this makes it **semi-universal** across Acer Predator
Helios laptops on Arch Linux:

- Standard Linux and WMI interfaces work across models that expose them.
- USB keyboard RGB, key layout previews, and the hardware PredatorSense button
  currently target the **`04f2:0117`** controller family.

Interface detection does **not** guarantee that every operation is validated on
an untested laptop.

## Tested Reference Hardware

- **Acer Predator PH18-71** (Arch Linux, `PH18-71` / `PH16-71` family):
  - Keyboard RGB + per-key lighting: USB HID `04f2:0117`
  - PredatorSense hardware button: USB HID `04f2:0117` interface `02` (`/dev/hidraw*`)
  - Battery health limit & calibration: Acer WMI `WMBE`
  - Rear lightbar, LCD overdrive, and WMBH fan control (`auto` / `max` / `manual`): Acer WMI `WMBH`
  - Dual GPU telemetry: Intel iGPU (`i915`, `rc6_residency_ms`) + NVIDIA RTX 4060 Laptop GPU (`nvidia-smi` when active)

## Compatibility Matrix

| Feature | Interface | Scope | Status |
|---|---|---|---|
| System monitoring (`CPU`, `RAM`/Swap/ZRAM, `Network`, `Storage`, `Thermals` 3×3) | `/proc`, `/sys`, `hwmon`, DRM | **Universal** (all Linux laptops) | Tested on `PH18-71` |
| GPU telemetry (NVIDIA / Intel / AMD) | DRM sysfs, `rc6_residency_ms`, `nvidia-smi` (only when active) | **Universal** (driver-dependent) | Tested on `PH18-71` |
| Power / thermal profiles | Linux `platform_profile` | **Universal** (firmware-dependent) | Tested on `PH18-71` |
| Battery health limit & calibration | Acer WMI `WMBE` | **Semi-universal** (when exposed by firmware) | Tested on `PH18-71` |
| Rear lightbar & gaming settings | Acer WMI `WMBH` | **Semi-universal** (effects vary by BIOS) | Tested on `PH18-71` |
| AeroBlade fan RPM & manual speed (`Auto` / `Max` / `Manual`) | Acer WMI `WMBH` (`gaming0/fan_mode`, `gaming0/fan_speed`) | **Semi-universal** (when exposed by firmware) | Tested on `PH18-71` |
| Keyboard RGB & per-key lighting | USB HID `04f2:0117` | **Controller-specific** (`04f2:0117`) | Tested on `PH18-71` |
| PredatorSense hardware button | USB HID `04f2:0117`, interface `02` | **Controller-specific** (`04f2:0117`) | Tested on `PH18-71` |

## Confirmed Hardware Notes (`PH18-71`)

- **Rear lightbar `wave` mode (`0x04`)** is **monochrome** on tested hardware and
  uses the selected RGB color.
- **Built-in EC keyboard effects** do not expose a hardware speed register.
  Live animation speed control (`0.25×–10.0×`) applies to per-key Python
  animations only.
- **Hardware `Fn + F11` / `Fn + F12` brightness keys** do not adjust brightness
  while a live per-key Python animation is actively streaming frames; use the
  brightness slider in **Lighting Studio**.
- **Intel iGPU (`i915`)** has no dedicated VRAM, memory clock, or `hwmon`
  temperature sensor; shared RAM is used and die temperature corresponds to
  `CPU PKG`.
- **`boot_sound` (`WMBH` `0x0102`/`0x0202`)** is accepted by sysfs on `PH18-71`
  but had no effect on the Acer POST startup chime across cold reboots; the
  toggle was removed from the UI (configure it directly in the BIOS).

## What to Expect on Other Predator Helios Models

- **Same generation sharing `04f2:0117` + `WMBE`/`WMBH`**: most features should
  work out of the box, though individual BIOS behaviors (e.g. lightbar effects,
  charge threshold, or WMBH fan commands) should be verified before relying on
  them.
- **Different keyboard controller (e.g. 4-zone RGB or another USB ID)**:
  monitoring, power profiles, and any exposed `WMBE`/`WMBH` features will still
  work, while keyboard RGB and the hardware button will require a dedicated
  protocol/keymap implementation.

## Adding Hardware Support

1. Record the USB IDs, interface number, WMI GUIDs, kernel version, and
   relevant driver logs. Do not rely on the laptop's marketing name alone.
2. Confirm protocol behavior on the exact controller and firmware before
   exposing a write operation.
3. Add a controller-specific keymap only for the matching USB identity; the
   generic UI can display detected cells without claiming a physical layout.
4. Document each feature as **detected**, **tested**, or **unavailable**. A
   matching USB ID or WMI GUID alone is not evidence that a command is safe or
   functional.
