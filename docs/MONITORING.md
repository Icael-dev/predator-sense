# System monitoring and diagnostics

`predatorsense diagnostics` prints a human-readable report. Use
`predatorsense diagnostics --json` for a JSON report suitable for scripts.
Both forms only read standard Linux interfaces; they do not write to sysfs
or change hardware settings. The one-shot command takes two samples about
100 ms apart to calculate CPU use and network throughput.

The report distinguishes detected interfaces from tested compatibility:
`sources.predatorsense.validation` is `not_assessed`, and component states such as
`detected` mean only that the corresponding sysfs directory exists. A
detected interface is not proof that its hardware controls work on the
current laptop model.

`predatorsense doctor` checks the DMI probe policy, module and sysfs presence,
write permissions, and the system/user systemd services. It is read-only and
returns a non-zero exit status when a blocking check fails. The kernel currently
exposes PredatorSense controls only for the exact DMI product name
`Predator PH16-71`; other models are not implicitly considered compatible.
The HID keyboard is left as a transparent input device on non-target models.

The TUI's **SYSTEM** tab samples CPU use, memory, root-filesystem use,
network throughput, DRM GPU utilization/VRAM/frequency/power when exposed by the GPU driver,
temperatures, uptime and process count. Missing or unsupported values are
shown as unavailable. CPU and temperature histories are bounded to the most
recent 30 samples in memory; they are not saved to disk.

The thermal warning is informational only. It activates at 85°C and clears
at or below 80°C to avoid flicker. It does not notify outside the TUI and
never changes fan speed, power profiles or other hardware settings.

GPU telemetry varies by driver. DRM sysfs may expose `gpu_busy_percent`, VRAM
counters, current frequency and power readings on some devices; other drivers
do not provide these attributes, so individual values can be unavailable even
when the GPU itself is detected. Power readings use the standard hwmon
microwatt interface and are converted to watts; frequency values are shown in
MHz. No GPU settings are changed.