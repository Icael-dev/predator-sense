# SPDX-License-Identifier: GPL-2.0-only
"""Read-only system metrics and capability diagnostics for PredatorSense."""
from __future__ import annotations

import datetime
import glob
import os
import platform
import re
import shutil
import subprocess
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any


def assess_model(product_name: str | None) -> dict[str, Any]:
    """Report the detected model without gating controls by DMI identity."""
    product_name = product_name.strip() if product_name else None
    return {
        "product_name": product_name,
        "status": "detected" if product_name else "unknown",
        "validation": "not_assessed",
        "detail": (
            "DMI model identity is informational; controls are not gated by model name."
            if product_name else
            "DMI product name is unavailable; controls are not gated by model name."
        ),
    }


class SystemMonitor:
    """Collect a lightweight snapshot from standard Linux interfaces."""

    def __init__(self, *, proc_root: Path = Path("/proc"),
                 sys_root: Path = Path("/sys"), root_path: Path = Path("/")):
        self.proc_root = Path(proc_root)
        self.sys_root = Path(sys_root)
        self.root_path = Path(root_path)
        self._cpu_previous: tuple[int, int] | None = None
        self._network_previous: tuple[float, int, int] | None = None
        self._rc6_previous: dict[str, tuple[float, int]] = {}

    @staticmethod
    def _read_int(path: Path) -> int | None:
        try:
            return int(path.read_text().strip())
        except (OSError, ValueError):
            return None

    def _cpu_percent(self) -> float | None:
        try:
            fields = (self.proc_root / "stat").read_text().splitlines()[0].split()
            if fields[0] != "cpu" or len(fields) < 5:
                return None
            counters = [int(value) for value in fields[1:9]]
        except (OSError, ValueError, IndexError):
            return None

        total = sum(counters)
        idle = counters[3] + (counters[4] if len(counters) > 4 else 0)
        previous = self._cpu_previous
        self._cpu_previous = (total, idle)
        if previous is None:
            return None
        total_delta = total - previous[0]
        idle_delta = idle - previous[1]
        if total_delta <= 0 or idle_delta < 0:
            return None
        return round(max(0.0, min(100.0,
                                 100.0 * (total_delta - idle_delta) / total_delta)), 1)

    def _memory(self) -> dict[str, int | float | None]:
        values: dict[str, int] = {}
        try:
            for line in (self.proc_root / "meminfo").read_text().splitlines():
                key, _, remainder = line.partition(":")
                if key not in ("MemTotal", "MemAvailable"):
                    continue
                fields = remainder.split()
                if fields:
                    values[key] = int(fields[0]) * 1024
        except (OSError, ValueError):
            pass

        total = values.get("MemTotal")
        available = values.get("MemAvailable")
        used_percent = None
        if total and total > 0 and available is not None:
            available = max(0, min(total, available))
            used_percent = round(100.0 * (total - available) / total, 1)
        return {
            "total_bytes": total,
            "available_bytes": available,
            "used_percent": used_percent,
        }

    def _uptime(self) -> float | None:
        try:
            return round(float((self.proc_root / "uptime").read_text().split()[0]), 1)
        except (OSError, ValueError, IndexError):
            return None

    def _disk(self) -> dict[str, int | float | None]:
        try:
            usage = shutil.disk_usage(self.root_path)
        except OSError:
            return {"total_bytes": None, "used_bytes": None, "used_percent": None}
        return {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "used_percent": round(100.0 * usage.used / usage.total, 1)
            if usage.total else None,
        }

    def _network(self) -> dict[str, int | float | None]:
        rx_bytes = 0
        tx_bytes = 0
        try:
            lines = (self.proc_root / "net/dev").read_text().splitlines()[2:]
            for line in lines:
                interface, separator, counters = line.partition(":")
                if not separator or interface.strip() == "lo":
                    continue
                fields = counters.split()
                if len(fields) >= 9:
                    rx_bytes += int(fields[0])
                    tx_bytes += int(fields[8])
        except (OSError, ValueError):
            return {"rx_bytes_per_second": None, "tx_bytes_per_second": None}

        now = time.monotonic()
        previous = self._network_previous
        self._network_previous = (now, rx_bytes, tx_bytes)
        rx_rate = tx_rate = None
        if previous is not None:
            elapsed = now - previous[0]
            rx_delta = rx_bytes - previous[1]
            tx_delta = tx_bytes - previous[2]
            if elapsed > 0 and rx_delta >= 0 and tx_delta >= 0:
                rx_rate = round(rx_delta / elapsed, 1)
                tx_rate = round(tx_delta / elapsed, 1)
        return {"rx_bytes_per_second": rx_rate, "tx_bytes_per_second": tx_rate}

    def _process_count(self) -> int | None:
        try:
            return sum(path.name.isdecimal() for path in self.proc_root.iterdir())
        except OSError:
            return None

    @staticmethod
    def _query_nvidia_smi() -> list[dict[str, Any]]:
        smi = shutil.which("nvidia-smi")
        if not smi:
            return []
        try:
            res = subprocess.run(
                [
                    smi,
                    "--query-gpu=utilization.gpu,memory.used,memory.total,power.draw,clocks.gr",
                    "--format=csv,noheader,nounits",
                ],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, check=False, timeout=1.5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        if res.returncode != 0:
            return []

        def _parse_float(value: str) -> float | None:
            try:
                return float(value)
            except ValueError:
                return None

        out: list[dict[str, Any]] = []
        for line in res.stdout.splitlines():
            parts = [part.strip() for part in line.split(",")]
            if len(parts) < 5:
                continue
            mem_used = _parse_float(parts[1])
            mem_total = _parse_float(parts[2])
            util = _parse_float(parts[0])
            out.append({
                "utilization_percent": round(util) if util is not None and 0 <= util <= 100 else None,
                "vram_used_bytes": int(mem_used * 1024 * 1024) if mem_used is not None and mem_used >= 0 else None,
                "vram_total_bytes": int(mem_total * 1024 * 1024) if mem_total is not None and mem_total > 0 else None,
                "power_watts": _parse_float(parts[3]),
                "frequency_mhz": _parse_float(parts[4]),
            })
        return out

    def _gpus(self) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        nv_cache: list[dict[str, Any]] | None = None
        nv_idx = 0
        pattern = str(self.sys_root / "class/drm/card[0-9]*")
        for card_path in sorted(Path(path) for path in glob.glob(pattern)):
            if not re.fullmatch(r"card\d+", card_path.name):
                continue
            device_path = card_path / "device"
            vendor = self._read_text(device_path / "vendor")
            if vendor is None:
                continue
            utilization: int | float | None = self._read_int(device_path / "gpu_busy_percent")
            if utilization is not None and not 0 <= utilization <= 100:
                utilization = None
            vram_used = self._read_int(device_path / "mem_info_vram_used")
            vram_total = self._read_int(device_path / "mem_info_vram_total")
            frequency_mhz = self._gpu_frequency_mhz(device_path, card_path)
            power_watts = self._gpu_power_watts(device_path)
            runtime_status = self._read_text(device_path / "power/runtime_status")
            try:
                driver = (device_path / "driver").resolve(strict=True).name
            except (OSError, RuntimeError):
                driver = None

            if (
                vendor.lower() == "0x10de"
                and driver == "nvidia"
                and runtime_status == "active"
                and utilization is None
            ):
                if nv_cache is None:
                    nv_cache = self._query_nvidia_smi()
                if nv_idx < len(nv_cache):
                    nv = nv_cache[nv_idx]
                    nv_idx += 1
                    if utilization is None:
                        utilization = nv["utilization_percent"]
                    if vram_used is None:
                        vram_used = nv["vram_used_bytes"]
                    if vram_total is None:
                        vram_total = nv["vram_total_bytes"]
                    if frequency_mhz is None:
                        frequency_mhz = nv["frequency_mhz"]
                    if power_watts is None:
                        power_watts = nv["power_watts"]

            if utilization is None:
                utilization = self._intel_rc6_utilization(card_path)

            cards.append({
                "card": card_path.name,
                "vendor": vendor,
                "device": self._read_text(device_path / "device"),
                "driver": driver,
                "runtime_status": runtime_status,
                "utilization_percent": utilization,
                "vram_used_bytes": vram_used if vram_used is not None and vram_used >= 0 else None,
                "vram_total_bytes": vram_total if vram_total is not None and vram_total > 0 else None,
                "frequency_mhz": frequency_mhz,
                "power_watts": power_watts,
            })
        return cards

    def _intel_rc6_utilization(self, card_path: Path) -> float | None:
        """Estimate Intel i915 GT0 activity from rc6_residency_ms deltas."""
        rc6_path = card_path / "gt/gt0/rc6_residency_ms"
        rc6_enable = self._read_int(card_path / "gt/gt0/rc6_enable")
        if rc6_enable == 0:
            return None
        rc6_ms = self._read_int(rc6_path)
        if rc6_ms is None or rc6_ms < 0:
            return None
        now = time.monotonic()
        previous = self._rc6_previous.get(card_path.name)
        self._rc6_previous[card_path.name] = (now, rc6_ms)
        if previous is None:
            return None
        elapsed_ms = (now - previous[0]) * 1000.0
        idle_delta = rc6_ms - previous[1]
        if elapsed_ms <= 0 or idle_delta < 0:
            return None
        active = 100.0 * (1.0 - (idle_delta / elapsed_ms))
        return round(max(0.0, min(100.0, active)), 1)

    def _gpu_frequency_mhz(self, device_path: Path, card_path: Path | None = None) -> float | None:
        candidates = [device_path / "gt_cur_freq_mhz"]
        if card_path is not None:
            candidates.insert(0, card_path / "gt/gt0/rps_cur_freq_mhz")
        for candidate in candidates:
            current_mhz = self._read_int(candidate)
            if current_mhz is not None and current_mhz > 0:
                return float(current_mhz)

        for hwmon in sorted((device_path / "hwmon").glob("hwmon*")):
            frequency_hz = self._read_int(hwmon / "freq1_input")
            if frequency_hz is not None and frequency_hz > 0:
                return round(frequency_hz / 1_000_000, 1)

        try:
            dpm_states = (device_path / "pp_dpm_sclk").read_text().splitlines()
        except OSError:
            return None
        for line in dpm_states:
            if "*" not in line:
                continue
            match = re.search(r"(\d+(?:\.\d+)?)\s*MHz", line, re.IGNORECASE)
            if match:
                return float(match.group(1))
        return None

    def _gpu_power_watts(self, device_path: Path) -> float | None:
        for hwmon in sorted((device_path / "hwmon").glob("hwmon*")):
            for name in ("power1_average", "power1_input"):
                power_microwatts = self._read_int(hwmon / name)
                if power_microwatts is not None and power_microwatts >= 0:
                    return round(power_microwatts / 1_000_000, 1)
        return None

    @staticmethod
    def _read_text(path: Path) -> str | None:
        try:
            return path.read_text().strip() or None
        except OSError:
            return None

    def snapshot(self) -> dict[str, Any]:
        return {
            "timestamp": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "cpu_percent": self._cpu_percent(),
            "memory": self._memory(),
            "disk": self._disk(),
            "network": self._network(),
            "uptime_seconds": self._uptime(),
            "process_count": self._process_count(),
            "gpus": self._gpus(),
        }


class ThermalAlert:
    """In-memory high-temperature state with hysteresis; never changes hardware."""

    def __init__(self, threshold_c: int = 85, hysteresis_c: int = 5):
        if threshold_c <= 0 or hysteresis_c < 0 or hysteresis_c >= threshold_c:
            raise ValueError("threshold must be positive and hysteresis below threshold")
        self.threshold_c = threshold_c
        self.hysteresis_c = hysteresis_c
        self.active = False

    def update(self, temperature_c: int | float | None) -> bool:
        if temperature_c is None:
            return self.active
        if self.active:
            if temperature_c <= self.threshold_c - self.hysteresis_c:
                self.active = False
        elif temperature_c >= self.threshold_c:
            self.active = True
        return self.active


def format_bytes(value: int | None) -> str:
    if value is None:
        return "unavailable"
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return "unavailable"


def sparkline(values: Iterable[float]) -> str:
    points = list(values)
    if not points:
        return "—"
    levels = "▁▂▃▄▅▆▇█"
    low, high = min(points), max(points)
    if high == low:
        return levels[len(levels) // 2] * len(points)
    span = high - low
    return "".join(levels[min(7, round((value - low) / span * 7))]
                   for value in points)


def _read_optional(path: Path) -> str | None:
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def _systemd_unit_status(unit: str, user: bool = False) -> str:
    if user and not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        uid = os.getuid()
        if not Path(f"/run/user/{uid}/bus").exists():
            return "unknown"
    command = ["systemctl"]
    if user:
        command.append("--user")
    command.extend(("is-active", "--quiet", unit))
    try:
        result = subprocess.run(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False, timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return "active" if result.returncode == 0 else "inactive"


def _systemd_oneshot_status(unit: str, user: bool = False) -> str:
    """Return status for a Type=oneshot unit (which is 'inactive' after exiting)."""
    if user and not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        uid = os.getuid()
        if not Path(f"/run/user/{uid}/bus").exists():
            return "unknown"
    command = ["systemctl"]
    if user:
        command.append("--user")
    command.extend(("show", "-p", "UnitFileState", "-p", "Result", "-p", "ExecMainStatus", unit))
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, check=False, timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if result.returncode != 0:
        return "unknown"
    props: dict[str, str] = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()
    state = props.get("UnitFileState", "")
    result_str = props.get("Result", "")
    if state in ("enabled", "enabled-runtime", "static"):
        if result_str in ("", "success"):
            return "active"
        return "failed"
    if state in ("disabled", "not-found", "masked"):
        return "inactive"
    return "unknown"


def collect_doctor(*, proc_root: Path = Path("/proc"),
                   sys_root: Path = Path("/sys"),
                   systemd_query=None) -> dict[str, Any]:
    """Check PredatorSense readiness without changing system or hardware state."""
    proc_root = Path(proc_root)
    sys_root = Path(sys_root)
    product_name = _read_optional(sys_root / "class/dmi/id/product_name")
    compatibility = assess_model(product_name)
    ps_root = sys_root / "class/predatorsense"
    query = systemd_query or _systemd_unit_status

    checks: list[dict[str, str]] = []

    def add_check(name: str, status: str, details: str, action: str = "") -> None:
        check = {"name": name, "status": status, "details": details}
        if action:
            check["action"] = action
        checks.append(check)

    if product_name:
        add_check(
            "model", "pass",
            f"{product_name} detected; controls are not gated by model name. "
            "Feature validation is not assessed.",
        )
    else:
        add_check(
            "model", "warn", compatibility["detail"],
        )

    try:
        loaded_from_proc = any(
            line.split(maxsplit=1)[0] == "predatorsense"
            for line in (proc_root / "modules").read_text().splitlines()
            if line.split()
        )
    except OSError:
        loaded_from_proc = False
    module_loaded = (sys_root / "module/predatorsense").is_dir() or loaded_from_proc
    add_check(
        "module", "pass" if module_loaded else "fail",
        "Kernel module is loaded." if module_loaded else "Kernel module is not loaded.",
        "Run `sudo modprobe predatorsense` after installing the module." if not module_loaded else "",
    )

    sysfs_present = ps_root.is_dir()
    add_check(
        "sysfs", "pass" if sysfs_present else "fail",
        "PredatorSense sysfs class is present." if sysfs_present else "PredatorSense sysfs class is missing.",
        "Check `sudo modprobe predatorsense` and `journalctl -k` for probe errors."
        if not sysfs_present else "",
    )

    write_paths = [
        *ps_root.glob("keyboard*/apply"),
        *ps_root.glob("battery*/health_mode"),
        *ps_root.glob("lightbar*/apply"),
        *ps_root.glob("gaming*/lcd_overdrive"),
    ] if sysfs_present else []
    pp_path = sys_root / "firmware/acpi/platform_profile"
    if pp_path.exists():
        write_paths.append(pp_path)
    writable = [path for path in write_paths if os.access(path, os.W_OK)]
    if writable:
        add_check("permissions", "pass", f"Write access is available for {len(writable)} control attribute(s).")
    elif write_paths:
        add_check(
            "permissions", "warn", "Control attributes exist but are not writable by this user.",
            "Check membership in the `predatorsense` group and the installed udev/systemd permission rules.",
        )
    else:
        add_check(
            "permissions", "warn", "No writable PredatorSense control attributes were found.",
            "Check whether the corresponding hardware interface was detected and permissions are configured.",
        )

    services = (
        ("predatorsense-perms.service", False, False,
         "Enable the system permissions service with `sudo systemctl enable --now predatorsense-perms.service`."),
        ("predatorsense-restore.service", True, True,
         "Enable with `systemctl --user enable --now predatorsense-restore.service` if login restoration is desired."),
        ("predatorsense-powerwatch.service", True, False,
         "Enable with `systemctl --user enable --now predatorsense-powerwatch.service` if AC/battery switching is desired."),
        ("predatorsense-button.service", True, False,
         "Enable with `systemctl --user enable --now predatorsense-button.service` for Predator button and Fn brightness sync."),
        ("predatorsense-gamesync.service", True, False,
         "Enable with `systemctl --user enable --now predatorsense-gamesync.service` to run Game Sync even when the app is closed."),
    )
    for unit, user_service, is_oneshot, action in services:
        if systemd_query is None and is_oneshot:
            state = _systemd_oneshot_status(unit, user_service)
        else:
            state = query(unit, user_service)
        if state == "active":
            add_check(f"service:{unit}", "pass", f"{unit} is active/enabled.")
        elif state == "failed":
            add_check(f"service:{unit}", "warn", f"{unit} last run failed.", action)
        elif state == "inactive":
            add_check(f"service:{unit}", "warn", f"{unit} is inactive.", action)
        else:
            add_check(f"service:{unit}", "warn", f"Could not determine whether {unit} is active.")

    return {
        "system": {"product_name": product_name},
        "compatibility": compatibility,
        "ok": not any(check["status"] == "fail" for check in checks),
        "checks": checks,
    }


def format_doctor(report: dict[str, Any]) -> str:
    product_name = report["system"].get("product_name") or "unknown model"
    lines = [f"PredatorSense doctor — {product_name}"]
    for check in report["checks"]:
        lines.append(f"[{check['status'].upper()}] {check['name']}: {check['details']}")
        if check.get("action"):
            lines.append(f"  Action: {check['action']}")
    lines.append("Result: " + ("ready with no blocking checks" if report["ok"] else "not ready"))
    return "\n".join(lines)


def collect_capabilities(*, proc_root: Path = Path("/proc"),
                         sys_root: Path = Path("/sys")) -> dict[str, Any]:
    """Lightweight capability/source probe without running a full metrics snapshot."""
    proc_root = Path(proc_root)
    sys_root = Path(sys_root)
    ps_root = sys_root / "class/predatorsense"
    component_prefixes = {
        "keyboard": "keyboard",
        "battery": "battery",
        "gaming": "gaming",
        "lightbar": "lightbar",
    }
    components = {}
    for name, prefix in component_prefixes.items():
        try:
            detected = ps_root.is_dir() and any(
                path.is_dir() and path.name.startswith(prefix)
                for path in ps_root.iterdir()
            )
        except OSError:
            detected = False
        components[name] = "detected" if detected else "not_detected"
    dmi = sys_root / "class/dmi/id"
    product_name = _read_optional(dmi / "product_name")
    return {
        "system": {
            "os": platform.platform(),
            "vendor": _read_optional(dmi / "sys_vendor"),
            "product_name": product_name,
            "product_version": _read_optional(dmi / "product_version"),
        },
        "compatibility": assess_model(product_name),
        "sources": {
            "cpu": "detected" if (proc_root / "stat").is_file() else "not_detected",
            "memory": "detected" if (proc_root / "meminfo").is_file() else "not_detected",
            "predatorsense": {
                "status": "detected" if ps_root.is_dir() else "not_detected",
                "validation": "not_assessed",
                "components": components,
            },
        },
    }


def collect_diagnostics(*, proc_root: Path = Path("/proc"),
                        sys_root: Path = Path("/sys"),
                        root_path: Path = Path("/"),
                        sample_interval: float = 0.0) -> dict[str, Any]:
    """Report detected interfaces, not an assertion of model validation."""
    caps = collect_capabilities(proc_root=proc_root, sys_root=sys_root)
    # Keep a null result for missing files and a string status for every source.
    monitor = SystemMonitor(proc_root=proc_root, sys_root=sys_root, root_path=root_path)
    metrics = monitor.snapshot()
    if sample_interval > 0:
        time.sleep(sample_interval)
        metrics = monitor.snapshot()
    sources = dict(caps["sources"])
    sources["gpu"] = "detected" if metrics["gpus"] else "not_detected"
    return {
        "generated_at": metrics["timestamp"],
        "system": caps["system"],
        "compatibility": caps["compatibility"],
        "sources": sources,
        "metrics": metrics,
    }


def format_diagnostics(report: dict[str, Any]) -> str:
    system = report["system"]
    sources = report["sources"]
    metrics = report["metrics"]
    hardware = " ".join(value for value in
                        (system.get("vendor"), system.get("product_name")) if value)
    lines = [f"System: {hardware or system.get('os', 'unknown')}"]
    model = report["compatibility"]
    lines.append(
        f"Model: {model['product_name'] or 'unknown'} "
        f"({model['status']}; feature validation {model['validation']})"
    )
    predator = sources["predatorsense"]
    lines.append(f"PredatorSense interfaces: {predator['status']} "
                 "(hardware validation not assessed)")
    for component, status in predator["components"].items():
        lines.append(f"  {component}: {status}")
    for source in ("cpu", "memory", "gpu"):
        lines.append(f"{source.upper()} source: {sources[source]}")
    cpu_percent = metrics.get("cpu_percent")
    lines.append(f"CPU usage: {cpu_percent:.1f}%" if cpu_percent is not None
                 else "CPU usage: unavailable")
    memory = metrics.get("memory", {})
    mem_total = memory.get("total_bytes")
    mem_available = memory.get("available_bytes")
    mem_used = mem_total - mem_available if mem_total is not None and mem_available is not None else None
    mem_percent = memory.get("used_percent")
    lines.append(
        f"Memory: {mem_percent:.1f}% used ({format_bytes(mem_used)} / {format_bytes(mem_total)})"
        if mem_percent is not None else "Memory: unavailable"
    )
    disk = metrics.get("disk", {})
    disk_percent = disk.get("used_percent")
    lines.append(
        f"Root filesystem: {disk_percent:.1f}% used "
        f"({format_bytes(disk.get('used_bytes'))} / {format_bytes(disk.get('total_bytes'))})"
        if disk_percent is not None else "Root filesystem: unavailable"
    )
    network = metrics.get("network", {})
    rx = network.get("rx_bytes_per_second")
    tx = network.get("tx_bytes_per_second")
    lines.append(
        f"Network: RX {format_bytes(int(rx))}/s, TX {format_bytes(int(tx))}/s"
        if rx is not None and tx is not None else "Network throughput: unavailable"
    )
    for gpu in metrics.get("gpus", []):
        utilization = gpu.get("utilization_percent")
        if utilization is not None:
            detail = f"{gpu['card']} GPU usage: {utilization:g}%"
        elif gpu.get("runtime_status") == "suspended":
            detail = f"{gpu['card']} GPU usage: suspended"
        else:
            detail = f"{gpu['card']} GPU usage: unavailable"
        vram_used = gpu.get("vram_used_bytes")
        vram_total = gpu.get("vram_total_bytes")
        if vram_used is not None and vram_total is not None:
            detail += f", VRAM {format_bytes(vram_used)} / {format_bytes(vram_total)}"
        frequency = gpu.get("frequency_mhz")
        power = gpu.get("power_watts")
        if frequency is not None:
            detail += f", frequency {frequency:g} MHz"
        if power is not None:
            detail += f", power {power:.1f} W"
        if gpu.get("driver"):
            detail += f" ({gpu['driver']})"
        lines.append(detail)
    return "\n".join(lines)