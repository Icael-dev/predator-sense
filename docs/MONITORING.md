# System Monitoring and Diagnostics

## CLI Commands

`predatorsense diagnostics` prints a human-readable snapshot. Use
`predatorsense diagnostics --json` for structured JSON output suitable for
scripts. Both commands are **read-only**: they never write to sysfs or change
hardware settings. The one-shot command takes two samples about 100 ms apart to
compute CPU utilization, network throughput, and Intel iGPU (`i915`) RC6
activity deltas.

The report distinguishes detected interfaces from validated compatibility:
`sources.predatorsense.validation` is `not_assessed`, and component states such
as `detected` only mean the corresponding sysfs directory exists.

`predatorsense doctor` checks:
- DMI product name (informational only; never gates controls)
- `predatorsense` kernel module loaded
- `/sys/class/predatorsense/` presence
- Write permissions on control attributes
- System and user systemd units (`predatorsense-perms`, `predatorsense-restore`,
  `predatorsense-powerwatch`)

It is read-only and returns a non-zero exit code if any blocking check fails.

## Desktop App (`Performance` Page)

The native **GTK 4 + libadwaita** desktop app displays live telemetry across six
sub-views using TMOG-style scrolling charts and circular gauges:

- **CPU** — Total utilization, dynamic per-core bars, frequency, and load.
- **Memory** — Physical RAM, virtual/committed memory, page cache, Swap, and
  ZRAM (with compression ratio).
- **GPU** — Circular gauges, combined NVIDIA/Intel utilization chart, and
  per-GPU cards for all detected DRM devices.
- **Network** — Combined RX/TX throughput chart and per-interface stats.
- **Storage** — Disk usage gauges and I/O throughput with live USB/external
  drive hot-plug detection.
- **Thermals** — Compact **3×3 grid** of 9 `hwmon` sensor gauges (`CPU`, `GPU`,
  `CHASSIS`, `NVME`, `CPU PKG`, `RAM`, `WI-FI`, `CPU PEAK`, `NVME 2`), hottest
  sensor history chart, and raw sensor table.

The thermal warning is informational only: it activates at **85 °C** and clears
at or below **80 °C** (hysteresis) to avoid flicker. It never modifies fan
speed, power profiles, or other hardware settings.

## GPU Telemetry Details

GPU telemetry varies by driver and never wakes a suspended discrete GPU:

- **NVIDIA dGPU (`nvidia`)**:
  - `nvidia-smi` is queried **only when `power/runtime_status == "active"`**.
  - When suspended, diagnostics reports `suspended` instead of waking the GPU.
  - Exposes utilization `%`, VRAM used/total, GPU/memory clocks, temperature,
    and power draw (W).
- **Intel iGPU (`i915` / `xe`)**:
  - Utilization is estimated without root privileges from deltas of
    `card*/gt/gt0/rc6_residency_ms` (skipped if `rc6_enable == 0`).
  - Frequency is read from `card*/gt/gt0/rps_cur_freq_mhz` (falling back to
    `gt_cur_freq_mhz`).
  - Integrated GPUs share system RAM and do not expose dedicated VRAM, memory
    clock, or a separate `hwmon` temperature sensor.
- **AMD / generic DRM**:
  - Reads `gpu_busy_percent`, `mem_info_vram_used` / `mem_info_vram_total`, and
    `hwmon` frequency/power (`freq1_input`, `power1_average` / `power1_input`)
    when exposed by the driver.
