# Hardware and feature support

PredatorSense is model-name agnostic: it detects the interfaces exposed by the
kernel and firmware rather than allowing or blocking a laptop by DMI name.
Interface detection does not prove that every operation is supported. Feature
availability and behavior depend on the controller, firmware, kernel drivers,
and the interfaces present on a particular system.

## Current backend coverage

| Feature | Interface | Current behavior |
|---|---|---|
| Keyboard RGB | USB HID `04f2:0117`, interface 3 | Driver currently implements this controller protocol; other keyboards need their own validated protocol and mapping. |
| Battery health and calibration | Acer WMI `WMBE` | Exposed when the firmware publishes the matching WMI interface; charge limits may be firmware-fixed. |
| Gaming settings and lightbar | Acer WMI `WMBH` | Exposed when the matching interface is present; available operations and effects are firmware-dependent. |
| Power profiles | Linux `platform_profile` | Read and set through the standard kernel interface when available. |
| System monitoring | Linux `/proc`, `sysfs`, DRM and `hwmon` | Read-only and best-effort; each metric may be unavailable depending on drivers. |

## Adding hardware support

1. Record the USB IDs, interface number, WMI GUIDs, kernel version, and
   relevant driver logs. Do not rely on the laptop's marketing name alone.
2. Confirm protocol behavior on the exact controller and firmware before
   exposing a write operation.
3. Add a controller-specific keymap only for the matching USB identity; the
   generic UI can display detected cells without claiming a physical layout.
4. Document each feature as detected, tested, or unavailable. A matching USB
   ID or WMI GUID alone is not evidence that a command is safe or functional.
