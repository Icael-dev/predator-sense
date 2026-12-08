# Model support matrix

This matrix is informational: the kernel driver does not gate controls by DMI
product name. It binds to matching USB IDs and WMI GUIDs, which does not prove
that every command is compatible with every laptop using those interfaces.
Use the per-feature status below to distinguish reported or tested behavior
from functions that remain untested; a detected interface is not a guarantee.

## Status legend

- ✅ working — feature confirmed by the maintainer or a reproducible report
- 🟡 partial — loads, hardware responds, but not all sub-features
- ❌ broken — known not to work, do not enable
- ⬜ untested — no data either way; do not enable

## Matrix

| `system-product-name` | BIOS range | RGB | Turbo | Fans | Battery | Notes |
|-----------------------|------------|-----|-------|------|---------|-------|
| Predator PH16-71      | INSYDE V1.16 (2023-11-02) | ⬜ HID-PERKEY path planned | ⬜ | ⬜ | ⬜ | **primary target** — `04F2:0117` USB HID, codename `Helios_16_Discovery_RTX` |
| Predator PH18-71      |            | 🟡 | ⬜ | ⬜ | ⬜ | User-reported visual test of keyboard RGB/lightbar and AC/battery profile switching; other controls untested |
| Predator PHN16-71     |            | (Linuwu-Sense) | ⬜ | ⬜ | ⬜ | Helios Neo — different chassis, EC/WMI 4-zone keyboard |
| Predator PHN16-72     |            | ⬜  | ⬜    | ⬜   | ⬜      |       |
| _add as reports come in_ |         |     |       |      |         |       |

## Adding a model

1. Collect the machine's identity: `cat /sys/class/dmi/id/product_name`
   and the keyboard's USB id from `lsusb` (the PH16-71 is `04F2:0117`).
2. Open an issue with those identifiers and relevant kernel logs. Include
   `/sys/class/predatorsense/` when the relevant interface is present.
3. Record observations per feature in this table. A matching USB ID or WMI
   GUID is not itself evidence that its protocol is safe or functional on a
   particular model.
4. If identifiers or behavior differ, treat the model as untested and verify
   individual controls before relying on them.
