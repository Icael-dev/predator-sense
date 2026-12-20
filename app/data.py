# SPDX-License-Identifier: GPL-2.0-only
"""Backend bridge connecting the desktop app to PredatorSenseClient and Linux telemetry."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
for _cand in (PROJECT_ROOT / "tui", PROJECT_ROOT / "cli", PROJECT_ROOT):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from client import PredatorSenseClient
from predatorsense_monitor import (
    SystemMonitor,
    ThermalAlert,
    collect_capabilities,
    collect_doctor,
    format_bytes,
    format_doctor,
)
from tui_common import POWER_LABELS, parse_color

GAMING_SYSFS = Path("/sys/class/predatorsense/gaming0")
BACKLIGHT_SYSFS = Path("/sys/class/backlight")
BG_LOG_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "background.log"
BG_PID_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "background.pid"

_SAFE_BACKLIGHT_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_BACKLIGHT_TYPE_PRIORITY = {"firmware": 0, "platform": 1, "raw": 2}

KNOWN_POWER_MANAGERS: tuple[tuple[str, str], ...] = (
    ("power-profiles-daemon", "power-profiles-daemon.service"),
    ("tuned", "tuned.service"),
    ("auto-cpufreq", "auto-cpufreq.service"),
    ("system76-power", "system76-power.service"),
    ("tlp", "tlp.service"),
)
_ACTIVE_PM_STATES = frozenset({"active", "activating", "reloading", "deactivating"})
_SAFE_INACTIVE_PM_STATES = frozenset({"inactive", "dead", "not-found", "masked"})


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _read_int(path: Path) -> int | None:
    text = _read_text(path)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def read_app_version() -> str:
    for cand in (
        PROJECT_ROOT / "VERSION",
        Path("/usr/local/share/predatorsense/VERSION"),
        Path("/usr/share/predatorsense/VERSION"),
    ):
        text = _read_text(cand)
        if text:
            return text
    return "unknown"


def parse_cpu_list(raw: str | None) -> tuple[int, ...]:
    """Parse Linux sysfs CPU list syntax like '0-15' or '0,2-5' into sorted ints."""
    if not raw:
        return ()
    out: list[int] = []
    for part in raw.strip().split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                lo, hi = int(bounds[0]), int(bounds[1])
            except ValueError:
                continue
            if 0 <= lo <= hi and (hi - lo) <= 2048:
                out.extend(range(lo, hi + 1))
        else:
            try:
                val = int(part)
            except ValueError:
                continue
            if val >= 0:
                out.append(val)
    return tuple(sorted(set(out)))


class CpuTelemetryTracker:
    """Zero-dependency per-core CPU load, hybrid P/E topology, freq, and Intel EPP reader."""

    def __init__(self, *, proc_root: Path = Path("/proc"), sys_root: Path = Path("/sys")):
        self.proc_root = Path(proc_root)
        self.sys_root = Path(sys_root)
        self._prev_cores: dict[int, tuple[int, int]] = {}
        self._static: dict[str, Any] | None = None

    def _load_static(self) -> dict[str, Any]:
        if self._static is not None:
            return self._static
        model = None
        cpuinfo = self.proc_root / "cpuinfo"
        text = _read_text(cpuinfo)
        if text:
            for line in text.splitlines():
                if line.lower().startswith("model name"):
                    model = line.split(":", 1)[1].strip()
                    break

        p_cores = parse_cpu_list(_read_text(self.sys_root / "devices/cpu_core/cpus"))
        e_cores = parse_cpu_list(_read_text(self.sys_root / "devices/cpu_atom/cpus"))
        is_hybrid = bool(p_cores and e_cores)

        cpu_dir = self.sys_root / "devices/system/cpu"
        phys_pairs: set[tuple[str, str]] = set()
        cpu_indices: list[int] = []
        if cpu_dir.is_dir():
            for entry in sorted(cpu_dir.glob("cpu[0-9]*")):
                suffix = entry.name[3:]
                if not suffix.isdigit():
                    continue
                idx = int(suffix)
                cpu_indices.append(idx)
                pkg = _read_text(entry / "topology/physical_package_id")
                cid = _read_text(entry / "topology/core_id")
                if pkg is not None and cid is not None:
                    phys_pairs.add((pkg, cid))

        self._static = {
            "model_name": model,
            "logical_cpus": len(cpu_indices),
            "physical_cores": len(phys_pairs) if phys_pairs else None,
            "is_hybrid": is_hybrid,
            "p_cores": p_cores,
            "e_cores": e_cores,
            "cpu_indices": tuple(sorted(cpu_indices)),
        }
        return self._static

    def read(self) -> dict[str, Any]:
        topo = self._load_static()
        per_core: dict[int, float] = {}
        stat_text = _read_text(self.proc_root / "stat")
        if stat_text:
            for line in stat_text.splitlines():
                if not line.startswith("cpu") or line.startswith("cpu "):
                    continue
                parts = line.split()
                suffix = parts[0][3:]
                if not suffix.isdigit() or len(parts) < 5:
                    continue
                idx = int(suffix)
                try:
                    vals = [int(v) for v in parts[1:9]]
                except ValueError:
                    continue
                total = sum(vals)
                idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
                prev = self._prev_cores.get(idx)
                self._prev_cores[idx] = (total, idle)
                if prev is not None:
                    dt = total - prev[0]
                    di = idle - prev[1]
                    if dt > 0 and di >= 0:
                        per_core[idx] = round(max(0.0, min(100.0, 100.0 * (dt - di) / dt)), 1)

        cpufreq_dir = self.sys_root / "devices/system/cpu/cpufreq"
        freqs_mhz: dict[int, float] = {}
        driver = governor = epp = None
        epp_avail: list[str] = []

        if cpufreq_dir.is_dir():
            for pdir in sorted(cpufreq_dir.glob("policy[0-9]*")):
                if driver is None:
                    driver = _read_text(pdir / "scaling_driver")
                if governor is None:
                    governor = _read_text(pdir / "scaling_governor")
                if epp is None:
                    epp = _read_text(pdir / "energy_performance_preference")
                if not epp_avail:
                    raw_avail = _read_text(pdir / "energy_performance_available_preferences")
                    if raw_avail:
                        epp_avail = raw_avail.split()

        for idx in topo["cpu_indices"]:
            khz = _read_int(self.sys_root / f"devices/system/cpu/cpu{idx}/cpufreq/scaling_cur_freq")
            if khz is not None and khz > 0:
                freqs_mhz[idx] = round(khz / 1000.0, 0)

        ordered_usage = tuple(per_core[i] for i in sorted(per_core))
        avg_freq = round(sum(freqs_mhz.values()) / len(freqs_mhz), 0) if freqs_mhz else None
        max_freq = max(freqs_mhz.values()) if freqs_mhz else None

        return {
            "model_name": topo["model_name"],
            "logical_cpus": topo["logical_cpus"] or len(ordered_usage),
            "physical_cores": topo["physical_cores"],
            "is_hybrid": topo["is_hybrid"],
            "p_cores": topo["p_cores"],
            "e_cores": topo["e_cores"],
            "per_core_usage": ordered_usage,
            "core_freqs_mhz": freqs_mhz,
            "avg_freq_mhz": avg_freq,
            "max_freq_mhz": max_freq,
            "scaling_driver": driver,
            "scaling_governor": governor,
            "epp": epp,
            "epp_available": epp_avail,
        }


def read_backlight_info(sys_root: Path = BACKLIGHT_SYSFS) -> dict[str, Any] | None:
    """Discover the best real /sys/class/backlight device (firmware > platform > raw)."""
    if not sys_root.is_dir():
        return None
    candidates: list[tuple[int, str, Path]] = []
    try:
        entries = list(sys_root.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not _SAFE_BACKLIGHT_NAME_RE.match(entry.name):
            continue
        b_type = (_read_text(entry / "type") or "raw").lower()
        prio = _BACKLIGHT_TYPE_PRIORITY.get(b_type, 9)
        candidates.append((prio, entry.name, entry))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    _, name, path = candidates[0]
    max_b = _read_int(path / "max_brightness")
    cur_b = _read_int(path / "actual_brightness")
    if cur_b is None:
        cur_b = _read_int(path / "brightness")
    if max_b is None or max_b <= 0 or cur_b is None:
        return None
    cur_b = max(0, min(max_b, cur_b))
    pct = round(100.0 * cur_b / max_b)
    return {
        "name": name,
        "type": (_read_text(path / "type") or "unknown").lower(),
        "brightness": cur_b,
        "max_brightness": max_b,
        "percent": int(pct),
    }


def set_backlight_percent(
    device_name: str,
    percent: int,
    *,
    sys_root: Path = BACKLIGHT_SYSFS,
    runner=None,
) -> subprocess.CompletedProcess[str]:
    """Set display brightness via systemd-logind SetBrightness (no root/pkexec needed)."""
    if not _SAFE_BACKLIGHT_NAME_RE.match(device_name):
        return subprocess.CompletedProcess([], 1, "", f"Invalid backlight device: {device_name!r}")
    info = read_backlight_info(sys_root)
    if info is None or info["name"] != device_name:
        max_b = _read_int(sys_root / device_name / "max_brightness")
    else:
        max_b = info["max_brightness"]
    if not max_b or max_b <= 0:
        return subprocess.CompletedProcess([], 1, "", "Backlight device unavailable")

    clamped = max(1, min(100, int(round(percent))))
    raw = max(1, min(max_b, int(round(max_b * clamped / 100.0))))

    busctl = shutil.which("busctl")
    if not busctl:
        return subprocess.CompletedProcess([], 1, "", "busctl not found")

    cmd = [
        busctl, "--system", "call",
        "org.freedesktop.login1",
        "/org/freedesktop/login1/session/auto",
        "org.freedesktop.login1.Session",
        "SetBrightness",
        "ssu",
        "backlight",
        device_name,
        str(raw),
    ]
    run_fn = runner or subprocess.run
    try:
        res = run_fn(cmd, shell=False, capture_output=True, text=True, timeout=3.0, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))
    if res.returncode != 0:
        return res
    return subprocess.CompletedProcess(cmd, 0, f"{clamped}%", "")


def detect_power_managers(*, state_query=None) -> list[dict[str, Any]]:
    """Read-only systemd check for competing power managers (fail-closed -> 'unknown')."""
    def _query(unit: str) -> str:
        if not shutil.which("systemctl"):
            return "unknown"
        try:
            res = subprocess.run(
                ["systemctl", "is-active", unit],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            out = (res.stdout or "").strip().lower()
            if out in _ACTIVE_PM_STATES or out in _SAFE_INACTIVE_PM_STATES or out in ("failed", "unknown"):
                return out
            return "unknown"
        except (OSError, subprocess.TimeoutExpired):
            return "unknown"

    fn = state_query or _query
    results: list[dict[str, Any]] = []
    for name, unit in KNOWN_POWER_MANAGERS:
        state = (fn(unit) or "unknown").strip().lower()
        results.append({
            "name": name,
            "unit": unit,
            "state": state,
            "active": state in _ACTIVE_PM_STATES,
            "unknown": state not in _ACTIVE_PM_STATES and state not in _SAFE_INACTIVE_PM_STATES,
        })
    return results


def read_battery_extras(bat_device: str | None) -> dict[str, Any]:
    """Read optional extra sysfs fields (cycle_count, temp, thresholds, behaviour)."""
    out: dict[str, Any] = {}
    if not bat_device:
        return out
    p = Path(bat_device)
    if not p.is_dir():
        return out
    cc = _read_int(p / "cycle_count")
    if cc is not None:
        out["cycle_count"] = cc
    temp_tenths = _read_int(p / "temp")
    if temp_tenths is not None:
        out["temp_c"] = round(temp_tenths / 10.0, 1)
    start_t = _read_int(p / "charge_control_start_threshold")
    if start_t is not None:
        out["charge_start_threshold"] = start_t
    beh = _read_text(p / "charge_behaviour")
    if beh:
        out["charge_behaviour"] = beh
    return out


def format_battery_capacity(info: dict[str, Any]) -> tuple[str, str, float | None]:
    """Return (current_str, design_str, health_pct) supporting charge_* and energy_*."""
    if info.get("energy_full") and info.get("energy_full_design"):
        try:
            full = int(info["energy_full"]) / 1_000_000.0
            design = int(info["energy_full_design"]) / 1_000_000.0
            pct = (full / design * 100.0) if design > 0 else None
            return f"{full:.1f} Wh", f"{design:.1f} Wh", pct
        except ValueError:
            pass
    if info.get("charge_full") and info.get("charge_full_design"):
        try:
            full = int(info["charge_full"]) / 1_000.0
            design = int(info["charge_full_design"]) / 1_000.0
            pct = (full / design * 100.0) if design > 0 else None
            return f"{full:.0f} mAh", f"{design:.0f} mAh", pct
        except ValueError:
            pass
    return "Unavailable", "Unavailable", None


def read_gaming_misc() -> dict[str, int | None]:
    """Read WMBH gaming misc toggles (lcd_overdrive, boot_sound) if exposed."""
    out: dict[str, int | None] = {}
    for attr in ("lcd_overdrive", "boot_sound"):
        p = GAMING_SYSFS / attr
        if not p.exists():
            continue
        out[attr] = _read_int(p)
    return out


def read_bg_status() -> dict[str, Any]:
    """Read live background animation worker status from pidfile + /proc + log (symlink-safe)."""
    info: dict[str, Any] = {"running": False, "pid": None, "anim_name": None, "last_error": None}
    if not BG_PID_PATH.is_symlink() and BG_PID_PATH.is_file():
        try:
            pid = int(BG_PID_PATH.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            pid = 0
        if pid > 1:
            try:
                raw = Path(f"/proc/{pid}/cmdline").read_bytes()
                parts = [p.decode("utf-8", errors="ignore") for p in raw.split(b"\x00") if p]
                if "_run-loop" in parts and any("predatorsense" in p for p in parts):
                    info["running"] = True
                    info["pid"] = pid
                    if "--anim" in parts:
                        ai = parts.index("--anim")
                        if ai + 1 < len(parts):
                            info["anim_name"] = parts[ai + 1]
            except OSError:
                pass
    if not BG_LOG_PATH.is_symlink() and BG_LOG_PATH.is_file():
        try:
            for line in reversed(BG_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]):
                low = line.lower()
                if any(tok in low for tok in ("error", "failed", "invalid frame", "permission denied", "traceback")):
                    info["last_error"] = line.strip()[:160]
                    break
        except OSError:
            pass
    return info


def read_bg_log(lines: int = 60) -> str:
    if BG_LOG_PATH.is_symlink() or not BG_LOG_PATH.is_file():
        return "(no background worker logs yet)"
    try:
        content = BG_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as err:
        return f"(failed to read log: {err})"
    if not content:
        return "(log file is empty)"
    return "\n".join(content[-lines:])


def collect_snapshot(
    client: PredatorSenseClient | None,
    monitor: SystemMonitor,
    cpu_tracker: CpuTelemetryTracker | None = None,
) -> dict[str, Any]:
    """Collect a single read-only telemetry snapshot (safe to call off the UI thread)."""
    metrics = client.get_system_metrics() if client else monitor.snapshot()
    temps = client.get_temps() if client else {}
    fans = client.get_fans() if client else {}
    battery = dict(client.get_battery_info()) if client else {}
    if battery.get("device"):
        battery.update(read_battery_extras(battery.get("device")))
    profile = client.get_power_profile() if client else None
    choices = client.get_power_profile_choices() if client else []
    policy = client.get_power_policy() if client else {}
    on_ac = client.on_ac_power() if client else None
    lb_present = client.lightbar_present() if client else False
    lightbar = client.get_lightbar() if lb_present else {}
    gaming = read_gaming_misc()
    backlight = read_backlight_info()
    cpu_detail = cpu_tracker.read() if cpu_tracker is not None else {}
    bg_status = read_bg_status()
    return {
        "metrics": metrics,
        "temps": temps,
        "fans": fans,
        "battery": battery,
        "profile": profile,
        "choices": choices,
        "policy": policy,
        "on_ac": on_ac,
        "lightbar_present": lb_present,
        "lightbar": lightbar,
        "gaming": gaming,
        "backlight": backlight,
        "cpu_detail": cpu_detail,
        "bg_status": bg_status,
    }


__all__ = [
    "POWER_LABELS",
    "CpuTelemetryTracker",
    "PredatorSenseClient",
    "SystemMonitor",
    "ThermalAlert",
    "collect_capabilities",
    "collect_doctor",
    "collect_snapshot",
    "detect_power_managers",
    "format_battery_capacity",
    "format_bytes",
    "format_doctor",
    "parse_color",
    "parse_cpu_list",
    "read_app_version",
    "read_backlight_info",
    "read_battery_extras",
    "read_bg_log",
    "read_bg_status",
    "read_gaming_misc",
    "set_backlight_percent",
]
