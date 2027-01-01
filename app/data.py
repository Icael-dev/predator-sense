# SPDX-License-Identifier: GPL-2.0-only
"""Backend bridge connecting the desktop app to PredatorSenseClient and Linux telemetry."""
from __future__ import annotations

import os
import ast
import json
import re
import shutil
import subprocess
import sys
import time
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
KEYBOARD_SYSFS = Path("/sys/class/predatorsense/keyboard0")
BACKLIGHT_SYSFS = Path("/sys/class/backlight")
KEYMAP_PATH = Path(os.path.expanduser("~")) / ".config" / "predatorsense" / "keymap.json"
DEFAULT_PROFILE_PATH = Path(os.path.expanduser("~")) / ".config" / "predatorsense" / "profiles" / "default.json"
POWER_RGB_CONFIG_PATH = Path(os.path.expanduser("~")) / ".config" / "predatorsense" / "power-rgb.json"
BG_LOG_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "background.log"
BG_PID_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "background.pid"
ANIM_SPEED_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "anim_speed"
ANIM_COLOR_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "anim_color"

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


def read_loadavg(proc_root: Path = Path("/proc")) -> dict[str, Any]:
    """Read /proc/loadavg."""
    raw = _read_text(proc_root / "loadavg")
    if not raw:
        return {}
    parts = raw.split()
    if len(parts) < 4:
        return {}
    try:
        l1, l5, l15 = float(parts[0]), float(parts[1]), float(parts[2])
        run_s, _, tot_s = parts[3].partition("/")
        return {
            "load_1m": l1,
            "load_5m": l5,
            "load_15m": l15,
            "running": int(run_s),
            "tasks": int(tot_s),
        }
    except ValueError:
        return {}


def read_memory_details(
    *,
    proc_root: Path = Path("/proc"),
    sys_root: Path = Path("/sys"),
) -> dict[str, Any]:
    """Read detailed RAM, virtual committed memory, cache/buffers, swaps, and ZRAM stats."""
    kv: dict[str, int] = {}
    mem_text = _read_text(proc_root / "meminfo")
    if mem_text:
        for line in mem_text.splitlines():
            key, sep, rest = line.partition(":")
            if not sep:
                continue
            fields = rest.split()
            if not fields:
                continue
            try:
                val = int(fields[0])
            except ValueError:
                continue
            unit = fields[1].lower() if len(fields) > 1 else ""
            kv[key.strip()] = val * 1024 if unit == "kb" else val

    total = kv.get("MemTotal")
    avail = kv.get("MemAvailable")
    used = max(0, total - avail) if total is not None and avail is not None else None
    swap_total = kv.get("SwapTotal")
    swap_free = kv.get("SwapFree")
    swap_used = max(0, swap_total - swap_free) if swap_total is not None and swap_free is not None else None
    swap_pct = round(100.0 * swap_used / swap_total, 1) if swap_total and swap_used is not None else 0.0

    swaps: list[dict[str, Any]] = []
    swaps_text = _read_text(proc_root / "swaps")
    if swaps_text:
        for line in swaps_text.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 5:
                continue
            try:
                swaps.append({
                    "name": parts[0],
                    "type": parts[1],
                    "size_bytes": int(parts[2]) * 1024,
                    "used_bytes": int(parts[3]) * 1024,
                    "priority": int(parts[4]),
                })
            except ValueError:
                continue

    zram: dict[str, Any] | None = None
    zdir = sys_root / "block/zram0"
    if zdir.is_dir():
        alg_raw = _read_text(zdir / "comp_algorithm") or ""
        alg_match = re.search(r"\[([^\]]+)\]", alg_raw)
        alg = alg_match.group(1) if alg_match else (alg_raw.split()[0] if alg_raw else "unknown")
        mm_raw = _read_text(zdir / "mm_stat") or ""
        mm_parts = mm_raw.split()
        orig_b = compr_b = mem_used_b = None
        if len(mm_parts) >= 3:
            try:
                orig_b, compr_b, mem_used_b = int(mm_parts[0]), int(mm_parts[1]), int(mm_parts[2])
            except ValueError:
                pass
        ratio = round(orig_b / compr_b, 2) if orig_b and compr_b and compr_b > 0 else None
        zram = {
            "algorithm": alg,
            "orig_bytes": orig_b,
            "compr_bytes": compr_b,
            "mem_used_bytes": mem_used_b,
            "ratio": ratio,
        }

    return {
        "total_bytes": total,
        "available_bytes": avail,
        "used_bytes": used,
        "used_percent": round(100.0 * used / total, 1) if total and used is not None else None,
        "cached_bytes": kv.get("Cached"),
        "buffers_bytes": kv.get("Buffers"),
        "shmem_bytes": kv.get("Shmem"),
        "reclaimable_bytes": kv.get("SReclaimable"),
        "dirty_bytes": kv.get("Dirty"),
        "committed_bytes": kv.get("Committed_AS"),
        "swap_total_bytes": swap_total,
        "swap_used_bytes": swap_used,
        "swap_percent": swap_pct,
        "swaps": swaps,
        "zram": zram,
    }


def _query_nvidia_smi() -> list[dict[str, Any]]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return []
    try:
        res = subprocess.run(
            [
                smi,
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.gr,clocks.mem",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if res.returncode != 0:
        return []
    out: list[dict[str, Any]] = []
    for line in res.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 8:
            continue
        def _f(v: str) -> float | None:
            try:
                return float(v)
            except ValueError:
                return None
        mu, mt = _f(parts[2]), _f(parts[3])
        out.append({
            "name": parts[0],
            "utilization_percent": _f(parts[1]),
            "vram_used_bytes": int(mu * 1024 * 1024) if mu is not None else None,
            "vram_total_bytes": int(mt * 1024 * 1024) if mt is not None else None,
            "temp_c": _f(parts[4]),
            "power_watts": _f(parts[5]),
            "clock_mhz": _f(parts[6]),
            "mem_clock_mhz": _f(parts[7]),
        })
    return out


_VENDOR_NAMES = {"0x10de": "NVIDIA", "0x8086": "Intel", "0x1002": "AMD"}
_RC6_PREV: dict[str, tuple[float, int]] = {}


def _intel_rc6_utilization(card: Path, sys_root: Path) -> float | None:
    """Estimate Intel i915 GT0 activity from gt/gt0/rc6_residency_ms deltas."""
    rc6_enable = _read_int(card / "gt/gt0/rc6_enable")
    if rc6_enable == 0:
        return None
    rc6_ms = _read_int(card / "gt/gt0/rc6_residency_ms")
    if rc6_ms is None or rc6_ms < 0:
        return None
    key = f"{sys_root}:{card.name}"
    now = time.monotonic()
    prev = _RC6_PREV.get(key)
    _RC6_PREV[key] = (now, rc6_ms)
    if prev is None:
        return None
    elapsed_ms = (now - prev[0]) * 1000.0
    idle_delta = rc6_ms - prev[1]
    if elapsed_ms <= 0 or idle_delta < 0:
        return None
    active = 100.0 * (1.0 - (idle_delta / elapsed_ms))
    return round(max(0.0, min(100.0, active)), 1)


def read_all_gpus(sys_root: Path = Path("/sys"), *, allow_nvidia_smi: bool = True) -> list[dict[str, Any]]:
    """Read telemetry for all DRM GPUs without waking a suspended dGPU."""
    drm = sys_root / "class/drm"
    if not drm.is_dir():
        return []
    gpus: list[dict[str, Any]] = []
    nv_cache: list[dict[str, Any]] | None = None
    nv_idx = 0

    for card in sorted(drm.glob("card[0-9]*")):
        if not re.fullmatch(r"card\d+", card.name):
            continue
        dev = card / "device"
        vendor_id = (_read_text(dev / "vendor") or "").lower()
        if not vendor_id:
            continue
        try:
            driver = (dev / "driver").resolve(strict=True).name
        except OSError:
            driver = None
        rt_status = _read_text(dev / "power/runtime_status") or "unknown"
        entry: dict[str, Any] = {
            "card": card.name,
            "vendor_id": vendor_id,
            "vendor": _VENDOR_NAMES.get(vendor_id, vendor_id),
            "device_id": _read_text(dev / "device"),
            "driver": driver,
            "runtime_status": rt_status,
            "name": f"{_VENDOR_NAMES.get(vendor_id, 'GPU')} ({driver or card.name})",
            "utilization_percent": None,
            "vram_used_bytes": None,
            "vram_total_bytes": None,
            "temp_c": None,
            "power_watts": None,
            "clock_mhz": None,
            "mem_clock_mhz": None,
            "max_clock_mhz": None,
        }

        busy = _read_int(dev / "gpu_busy_percent")
        if busy is not None and 0 <= busy <= 100:
            entry["utilization_percent"] = float(busy)
        v_used = _read_int(dev / "mem_info_vram_used")
        v_tot = _read_int(dev / "mem_info_vram_total")
        if v_used is not None and v_used >= 0:
            entry["vram_used_bytes"] = v_used
        if v_tot is not None and v_tot > 0:
            entry["vram_total_bytes"] = v_tot

        # Intel i915/xe frequency readback
        for fpath in (card / "gt/gt0/rps_cur_freq_mhz", dev / "gt_cur_freq_mhz"):
            fval = _read_int(fpath)
            if fval is not None and fval > 0:
                entry["clock_mhz"] = float(fval)
                break
        for fpath in (card / "gt/gt0/rps_max_freq_mhz", dev / "gt_max_freq_mhz"):
            fval = _read_int(fpath)
            if fval is not None and fval > 0:
                entry["max_clock_mhz"] = float(fval)
                break

        # NVIDIA: ONLY call nvidia-smi if dGPU is already active (never wake suspended dGPU!)
        if vendor_id == "0x10de" and driver == "nvidia" and rt_status == "active" and allow_nvidia_smi:
            if nv_cache is None:
                nv_cache = _query_nvidia_smi()
            if nv_idx < len(nv_cache):
                nv = nv_cache[nv_idx]
                nv_idx += 1
                for k, v in nv.items():
                    if v is not None:
                        entry[k] = v

        # Intel i915: estimate GT0 activity from rc6_residency_ms deltas
        if entry["utilization_percent"] is None:
            rc6_util = _intel_rc6_utilization(card, sys_root)
            if rc6_util is not None:
                entry["utilization_percent"] = rc6_util

        gpus.append(entry)
    return gpus


def _unescape_mount_path(raw: str) -> str:
    """Decode Linux /proc/mounts octal escapes such as \\040 (space)."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), raw)


def _parent_block_name(source: str, disk_names: set[str]) -> str | None:
    """Map a /dev/sdX1 or /dev/nvme0n1p2 path to its parent disk name in /sys/block."""
    dev = Path(source).name
    if dev in disk_names:
        return dev
    for d in sorted(disk_names, key=len, reverse=True):
        if dev.startswith(d) and len(dev) > len(d):
            tail = dev[len(d):]
            if tail.isdigit() or (tail.startswith("p") and tail[1:].isdigit()):
                return d
    return None


def _is_usb_block(entry: Path) -> bool:
    try:
        resolved = str(entry.resolve())
    except OSError:
        resolved = ""
    return "/usb" in resolved.lower()


class StorageTracker:
    """Tracks physical/removable disk I/O (/proc/diskstats) and hot-plugged mounts."""

    _SKIP_FSTYPES = frozenset({
        "squashfs", "devtmpfs", "tmpfs", "proc", "sysfs",
        "cgroup", "cgroup2", "overlay", "autofs", "efivarfs",
    })

    def __init__(self, *, proc_root: Path = Path("/proc"), sys_root: Path = Path("/sys")):
        self.proc_root = Path(proc_root)
        self.sys_root = Path(sys_root)
        self._prev: tuple[float, dict[str, tuple[int, int]]] | None = None

    def read(self) -> dict[str, Any]:
        disks: dict[str, dict[str, Any]] = {}
        block_dir = self.sys_root / "block"
        if block_dir.is_dir():
            for entry in sorted(block_dir.iterdir()):
                if entry.name.startswith(("loop", "ram", "zram", "dm-")):
                    continue
                sz = _read_int(entry / "size")
                # Skip empty card readers / uninserted removable slots
                if sz is not None and sz <= 0:
                    continue
                vendor = (_read_text(entry / "device/vendor") or "").strip()
                model_raw = (_read_text(entry / "device/model") or "").strip()
                model = " ".join(p for p in (vendor, model_raw) if p) or entry.name
                removable_flag = _read_int(entry / "removable") == 1
                is_usb = _is_usb_block(entry)
                is_removable = removable_flag or is_usb
                disks[entry.name] = {
                    "name": entry.name,
                    "model": model,
                    "size_bytes": sz * 512 if sz else None,
                    "removable": is_removable,
                    "transport": "usb" if is_usb else ("removable" if removable_flag else "internal"),
                    "read_bps": None,
                    "write_bps": None,
                }

        cur_sectors: dict[str, tuple[int, int]] = {}
        dstat = _read_text(self.proc_root / "diskstats")
        if dstat:
            for line in dstat.splitlines():
                parts = line.split()
                if len(parts) < 10:
                    continue
                name = parts[2]
                if name in disks:
                    try:
                        cur_sectors[name] = (int(parts[5]), int(parts[9]))
                    except ValueError:
                        continue

        now = time.monotonic()
        total_r = total_w = 0.0
        has_rate = False
        if self._prev is not None:
            prev_t, prev_s = self._prev
            dt = now - prev_t
            if dt > 0:
                for name, (rd, wr) in cur_sectors.items():
                    if name in prev_s:
                        prd, pwr = prev_s[name]
                        if rd >= prd and wr >= pwr:
                            rbps = (rd - prd) * 512.0 / dt
                            wbps = (wr - pwr) * 512.0 / dt
                            disks[name]["read_bps"] = rbps
                            disks[name]["write_bps"] = wbps
                            total_r += rbps
                            total_w += wbps
                            has_rate = True
        self._prev = (now, cur_sectors)

        disk_names = set(disks.keys())
        mounts: list[dict[str, Any]] = []
        seen_src: set[str] = set()
        mnt_text = _read_text(self.proc_root / "mounts")
        if mnt_text:
            for line in mnt_text.splitlines():
                parts = line.split()
                if len(parts) < 3:
                    continue
                src = _unescape_mount_path(parts[0])
                target = _unescape_mount_path(parts[1])
                fstype = parts[2]
                if not src.startswith("/dev/") or src.startswith(("/dev/loop", "/dev/zram", "/dev/ram")):
                    continue
                if fstype in self._SKIP_FSTYPES:
                    continue
                is_user_media = target.startswith(("/run/media/", "/media/", "/mnt/"))
                if target in ("/boot", "/efi", "/boot/efi"):
                    continue
                if src in seen_src and target != "/" and not is_user_media:
                    continue
                if src in seen_src:
                    continue
                try:
                    u = shutil.disk_usage(target)
                except OSError:
                    continue
                if u.total <= 0:
                    continue
                seen_src.add(src)
                parent = _parent_block_name(src, disk_names)
                parent_info = disks.get(parent) if parent else None
                is_rem = bool(
                    (parent_info and parent_info["removable"])
                    or is_user_media
                    or fstype in ("vfat", "exfat", "ntfs", "ntfs3", "fuseblk", "iso9660")
                )
                mounts.append({
                    "mount": target,
                    "source": src,
                    "fstype": fstype,
                    "disk": parent,
                    "removable": is_rem,
                    "transport": (parent_info["transport"] if parent_info else ("usb" if is_user_media else "internal")),
                    "total_bytes": u.total,
                    "used_bytes": u.used,
                    "free_bytes": u.free,
                    "used_percent": round(100.0 * u.used / u.total, 1),
                })

        mounts.sort(key=lambda m: (0 if m["mount"] == "/" else (2 if m["removable"] else 1), m["mount"]))
        ordered_disks = sorted(disks.values(), key=lambda d: (1 if d["removable"] else 0, d["name"]))

        return {
            "disks": ordered_disks,
            "mounts": mounts,
            "read_bps": total_r if has_rate else None,
            "write_bps": total_w if has_rate else None,
        }


class NetworkDetailsTracker:
    """Tracks per-interface RX/TX rates, cumulative bytes, operstate, and Wi-Fi signal."""

    def __init__(self, *, proc_root: Path = Path("/proc"), sys_root: Path = Path("/sys")):
        self.proc_root = Path(proc_root)
        self.sys_root = Path(sys_root)
        self._prev: tuple[float, dict[str, tuple[int, int]]] | None = None

    def read(self) -> list[dict[str, Any]]:
        signals: dict[str, int] = {}
        wtext = _read_text(self.proc_root / "net/wireless")
        if wtext:
            for line in wtext.splitlines()[2:]:
                iface, sep, rest = line.partition(":")
                if not sep:
                    continue
                parts = rest.split()
                if len(parts) >= 3:
                    try:
                        signals[iface.strip()] = int(float(parts[2].rstrip(".")))
                    except ValueError:
                        pass

        cur: dict[str, tuple[int, int]] = {}
        net_text = _read_text(self.proc_root / "net/dev")
        if net_text:
            for line in net_text.splitlines()[2:]:
                iface, sep, rest = line.partition(":")
                if not sep:
                    continue
                name = iface.strip()
                if name == "lo":
                    continue
                parts = rest.split()
                if len(parts) >= 9:
                    try:
                        cur[name] = (int(parts[0]), int(parts[8]))
                    except ValueError:
                        continue

        now = time.monotonic()
        out: list[dict[str, Any]] = []
        for name in sorted(cur):
            rx, tx = cur[name]
            rx_bps = tx_bps = None
            if self._prev is not None:
                pt, pmap = self._prev
                dt = now - pt
                if dt > 0 and name in pmap:
                    prx, ptx = pmap[name]
                    if rx >= prx and tx >= ptx:
                        rx_bps = (rx - prx) / dt
                        tx_bps = (tx - ptx) / dt
            state = _read_text(self.sys_root / f"class/net/{name}/operstate") or "unknown"
            out.append({
                "name": name,
                "state": state,
                "rx_bytes": rx,
                "tx_bytes": tx,
                "rx_bps": rx_bps,
                "tx_bps": tx_bps,
                "signal_dbm": signals.get(name),
            })
        self._prev = (now, cur)
        return out


def read_all_hwmon_temps(sys_root: Path = Path("/sys")) -> list[dict[str, Any]]:
    """Read all hwmon temperature inputs cleanly grouped with chip name and label."""
    hwmon_dir = sys_root / "class/hwmon"
    if not hwmon_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for h in sorted(hwmon_dir.iterdir()):
        chip = _read_text(h / "name") or h.name
        core_vals: list[float] = []
        for inp in sorted(h.glob("temp*_input")):
            raw = _read_int(inp)
            if raw is None or raw <= -10000 or raw >= 200000:
                continue
            temp_c = round(raw / 1000.0, 1)
            lbl_path = inp.with_name(inp.name.replace("_input", "_label"))
            label = _read_text(lbl_path) or inp.stem.replace("_input", "")
            if chip == "coretemp" and label.lower().startswith("core "):
                core_vals.append(temp_c)
                continue
            out.append({"chip": chip, "label": label, "temp_c": temp_c})
        if core_vals:
            out.append({
                "chip": "coretemp",
                "label": f"Peak Core ({len(core_vals)} cores)",
                "temp_c": max(core_vals),
            })
    return out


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


def read_keymap(path: Path = KEYMAP_PATH) -> dict[str, int]:
    """Read key-name -> cell-index mapping (lowercased keys) from keymap.json."""
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    raw_keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(raw_keys, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in raw_keys.items():
        if isinstance(k, str):
            try:
                out[k.lower()] = int(v)
            except (TypeError, ValueError):
                continue
    return out


def read_kb_live_state(kb_sysfs: Path = KEYBOARD_SYSFS) -> dict[str, Any]:
    """Read live keyboard mode, color, brightness, and raw per-key frame bytes."""
    if not kb_sysfs.is_dir():
        return {}
    mode = _read_text(kb_sysfs / "mode")
    color = _read_text(kb_sysfs / "color")
    bright = _read_int(kb_sysfs / "brightness")
    frame: bytes | None = None
    if mode == "perkey":
        try:
            raw = (kb_sysfs / "frame").read_bytes()
            if len(raw) >= 3 and len(raw) % 3 == 0:
                frame = raw
        except OSError:
            pass
    return {
        "mode": mode,
        "color": color,
        "brightness": bright,
        "frame": frame,
    }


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


def read_anim_speed(path: Path = ANIM_SPEED_PATH) -> float:
    """Read persisted per-key animation speed multiplier (0.25..10.0, default 1.0)."""
    if path.is_symlink() or not path.is_file():
        return 1.0
    try:
        v = float(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 1.0
    if not (0.25 <= v <= 3.0):
        return max(0.25, min(3.0, v)) if v == v else 1.0
    return round(v, 2)


def write_anim_speed(value: float, path: Path = ANIM_SPEED_PATH) -> float:
    """Atomically persist per-key animation speed multiplier (symlink-safe)."""
    clamped = max(0.25, min(10.0, round(float(value), 2)))
    if path.is_symlink():
        return clamped
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"{clamped:.2f}\n", encoding="utf-8")
    os.replace(tmp, path)
    return clamped


def apply_led_gamma(hex_color: str, gamma: float = 2.2) -> str:
    """Convert perceptual sRGB #rrggbb to linear LED output using power-law gamma.

    Keyboard SMD LEDs respond linearly while human eyes perceive brightness
    logarithmically, so raw sRGB values make dark shades (e.g. #800000 vs
    #ff0000) look nearly identical and drown out minor color channels.
    """
    norm = parse_color(hex_color)
    if norm is None:
        return hex_color
    if gamma <= 0 or gamma == 1.0:
        return norm
    r = int(norm[1:3], 16)
    g = int(norm[3:5], 16)
    b = int(norm[5:7], 16)

    def _corr(v: int) -> int:
        if v <= 0:
            return 0
        if v >= 255:
            return 255
        return max(1, min(255, int(round((v / 255.0) ** gamma * 255.0))))

    return f"#{_corr(r):02x}{_corr(g):02x}{_corr(b):02x}"


def read_anim_color(path: Path = ANIM_COLOR_PATH) -> str | None:
    """Read persisted custom color (#rrggbb) for single-color animations."""
    if path.is_symlink() or not path.is_file():
        return None
    try:
        return parse_color(path.read_text(encoding="utf-8").strip())
    except OSError:
        return None


def write_anim_color(value: str, path: Path = ANIM_COLOR_PATH) -> str | None:
    """Atomically persist custom color (#rrggbb) for single-color animations."""
    norm = parse_color(value)
    if norm is None or path.is_symlink():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"{norm}\n", encoding="utf-8")
    os.replace(tmp, path)
    return norm


def animation_supports_color(path: Path) -> bool:
    """Inspect a plugin .py file with ast (no exec) for SUPPORTS_COLOR = True."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, ValueError):
        return False
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "SUPPORTS_COLOR"
                    and isinstance(node.value, ast.Constant)
                    and node.value.value is True
                ):
                    return True
    return False


def read_power_rgb_config(path: Path = POWER_RGB_CONFIG_PATH) -> dict[str, Any]:
    """Read ~/.config/predatorsense/power-rgb.json (symlink-safe)."""
    if path.is_symlink() or not path.is_file():
        return {"enabled": False, "mappings": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"enabled": False, "mappings": {}}
    if not isinstance(data, dict):
        return {"enabled": False, "mappings": {}}
    mappings = data.get("mappings")
    return {
        "enabled": bool(data.get("enabled", False)),
        "mappings": mappings if isinstance(mappings, dict) else {},
    }


def read_saved_timeout(path: Path = DEFAULT_PROFILE_PATH) -> int:
    """Return saved keyboard idle timeout (0 = never off) from default profile."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        val = int(data.get("timeout", 0))
        return max(0, min(60, val))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return 0


def read_active_design(path: Path = DEFAULT_PROFILE_PATH) -> str | None:
    """Read last-applied per-key design name from default profile (symlink-safe)."""
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("mode") != "perkey" or data.get("animation_name"):
        return None
    name = data.get("design_name")
    return name if isinstance(name, str) and name else None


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


_LINUWU_FAN_PATHS = (
    Path("/sys/module/linuwu_sense/drivers/platform:acer-wmi/acer-wmi/predator_sense/fan_speed"),
    Path("/sys/module/linuwu_sense/drivers/platform:acer-wmi/acer-wmi/nitro_sense/fan_speed"),
)


def _write_sysfs_values(
    pairs: list[tuple[Path, str]],
    *,
    runner=None,
) -> subprocess.CompletedProcess[str]:
    """Write one or more sysfs files directly when writable, else via pkexec + sh -c."""
    if not pairs:
        return subprocess.CompletedProcess([], 1, "", "No sysfs fan targets available")
    if all(os.access(p, os.W_OK) for p, _ in pairs):
        for p, val in pairs:
            try:
                p.write_text(val + "\n", encoding="utf-8")
            except OSError as exc:
                return subprocess.CompletedProcess([], 1, "", str(exc))
        return subprocess.CompletedProcess([], 0, "ok", "")

    pkexec = shutil.which("pkexec")
    if not pkexec:
        return subprocess.CompletedProcess([], 1, "", "Fan sysfs requires root privileges (pkexec not found)")
    # Strictly validate path & value tokens before invoking pkexec.
    script_parts: list[str] = []
    args: list[str] = []
    for idx, (p, val) in enumerate(pairs, start=1):
        ps = str(p)
        if not ps.startswith("/sys/") or ".." in Path(ps).parts:
            return subprocess.CompletedProcess([], 1, "", f"Refusing unexpected path: {ps}")
        if not re.fullmatch(r"(auto|max|manual|[0-9,]{1,12})", val):
            return subprocess.CompletedProcess([], 1, "", f"Invalid fan value: {val!r}")
        script_parts.append(f'printf "%s\\n" "${{{idx * 2 - 1}}}" > "${{{idx * 2}}}"')
        args.extend([val, ps])
    cmd = [pkexec, "/bin/sh", "-euc", "; ".join(script_parts), "--", *args]
    run_fn = runner or subprocess.run
    try:
        return run_fn(cmd, shell=False, capture_output=True, text=True, timeout=15.0, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))


def detect_fan_control(
    *,
    sys_root: Path = Path("/sys"),
    gaming_sysfs: Path = GAMING_SYSFS,
    linuwu_paths: tuple[Path, ...] = _LINUWU_FAN_PATHS,
) -> dict[str, Any]:
    """Detect real, writable manual fan control (predatorsense WMBH, hwmon PWM, or linuwu_sense)."""
    gm_mode = gaming_sysfs / "fan_mode"
    gm_speed = gaming_sysfs / "fan_speed"
    if gm_mode.exists() and gm_speed.exists():
        raw_mode = (_read_text(gm_mode) or "auto").lower()
        mode = raw_mode if raw_mode in ("auto", "max", "manual") else "auto"
        raw_spd = _read_text(gm_speed) or ""
        cpu_pct = gpu_pct = 0
        m = re.match(r"^\s*(\d+)\s*,\s*(\d+)\s*$", raw_spd)
        if m:
            cpu_pct, gpu_pct = int(m.group(1)), int(m.group(2))
        return {
            "available": True,
            "backend": "predatorsense-wmbh",
            "hwmon_name": "gaming0",
            "mode": mode,
            "cpu_pct": cpu_pct,
            "gpu_pct": gpu_pct,
            "has_gpu_pwm": True,
            "paths": {
                "fan_mode": str(gm_mode),
                "fan_speed": str(gm_speed),
            },
            "reason": None,
        }

    hwmon_dir = sys_root / "class/hwmon"
    if hwmon_dir.is_dir():
        for h in sorted(hwmon_dir.iterdir()):
            name = (_read_text(h / "name") or "").lower()
            if name not in ("acer", "facer"):
                continue
            p1, e1 = h / "pwm1", h / "pwm1_enable"
            p2, e2 = h / "pwm2", h / "pwm2_enable"
            if p1.exists() and e1.exists():
                raw_e1 = _read_int(e1)
                raw_p1 = _read_int(p1)
                raw_p2 = _read_int(p2) if p2.exists() else None
                mode = (
                    "auto" if raw_e1 == 2
                    else "manual" if raw_e1 == 1
                    else "max" if raw_e1 == 0
                    else "unknown"
                )
                return {
                    "available": True,
                    "backend": "hwmon-pwm",
                    "hwmon_name": name,
                    "mode": mode,
                    "cpu_pct": round(raw_p1 * 100.0 / 255.0) if raw_p1 is not None else 50,
                    "gpu_pct": round(raw_p2 * 100.0 / 255.0) if raw_p2 is not None else (
                        round(raw_p1 * 100.0 / 255.0) if raw_p1 is not None else 50
                    ),
                    "has_gpu_pwm": p2.exists() and e2.exists(),
                    "paths": {
                        "pwm1": str(p1),
                        "pwm1_enable": str(e1),
                        "pwm2": str(p2) if p2.exists() else None,
                        "pwm2_enable": str(e2) if e2.exists() else None,
                    },
                    "reason": None,
                }

    for lp in linuwu_paths:
        if lp.exists():
            raw = _read_text(lp) or ""
            cpu_pct = gpu_pct = 0
            m = re.match(r"^\s*(\d+)\s*,\s*(\d+)\s*$", raw)
            if m:
                cpu_pct, gpu_pct = int(m.group(1)), int(m.group(2))
            mode = "auto" if (cpu_pct == 0 and gpu_pct == 0) else (
                "max" if (cpu_pct >= 100 and gpu_pct >= 100) else "manual"
            )
            return {
                "available": True,
                "backend": "linuwu-sense",
                "hwmon_name": "linuwu-sense",
                "mode": mode,
                "cpu_pct": cpu_pct,
                "gpu_pct": gpu_pct,
                "has_gpu_pwm": True,
                "paths": {"fan_speed": str(lp)},
                "reason": None,
            }

    return {
        "available": False,
        "backend": None,
        "hwmon_name": None,
        "mode": "readonly",
        "cpu_pct": None,
        "gpu_pct": None,
        "has_gpu_pwm": False,
        "paths": {},
        "reason": (
            "No fan control sysfs exposed yet. Rebuild/install the updated predatorsense kernel module "
            "(sudo make module-install) and reboot to activate WMBH fan control."
        ),
    }


def set_fan_control_mode(
    mode: str,
    fan_info: dict[str, Any],
    *,
    cpu_pct: int = 60,
    gpu_pct: int = 60,
    runner=None,
) -> subprocess.CompletedProcess[str]:
    """Apply auto / max / manual fan control using a verified sysfs backend."""
    if not fan_info.get("available"):
        return subprocess.CompletedProcess([], 1, "", fan_info.get("reason") or "Fan PWM unavailable")
    backend = fan_info.get("backend")
    paths = fan_info.get("paths") or {}
    c = max(0, min(100, int(round(cpu_pct))))
    g = max(0, min(100, int(round(gpu_pct))))

    if backend == "predatorsense-wmbh":
        if mode in ("auto", "max"):
            return _write_sysfs_values([(Path(paths["fan_mode"]), mode)], runner=runner)
        if mode == "manual":
            return _write_sysfs_values([(Path(paths["fan_speed"]), f"{c},{g}")], runner=runner)
        return subprocess.CompletedProcess([], 1, "", f"Unknown fan mode: {mode!r}")

    if backend == "hwmon-pwm":
        pairs: list[tuple[Path, str]] = []
        if mode == "auto":
            pairs.append((Path(paths["pwm1_enable"]), "2"))
            if paths.get("pwm2_enable"):
                pairs.append((Path(paths["pwm2_enable"]), "2"))
        elif mode == "max":
            pairs.append((Path(paths["pwm1_enable"]), "0"))
            if paths.get("pwm2_enable"):
                pairs.append((Path(paths["pwm2_enable"]), "0"))
        elif mode == "manual":
            p1_raw = str(int(round(c * 255.0 / 100.0)))
            p2_raw = str(int(round(g * 255.0 / 100.0)))
            pairs.append((Path(paths["pwm1_enable"]), "1"))
            pairs.append((Path(paths["pwm1"]), p1_raw))
            if paths.get("pwm2_enable") and paths.get("pwm2"):
                pairs.append((Path(paths["pwm2_enable"]), "1"))
                pairs.append((Path(paths["pwm2"]), p2_raw))
        else:
            return subprocess.CompletedProcess([], 1, "", f"Unknown fan mode: {mode!r}")
        return _write_sysfs_values(pairs, runner=runner)

    if backend == "linuwu-sense":
        lp = Path(paths["fan_speed"])
        if mode == "auto":
            val = "0,0"
        elif mode == "max":
            val = "100,100"
        elif mode == "manual":
            val = f"{c},{g}"
        else:
            return subprocess.CompletedProcess([], 1, "", f"Unknown fan mode: {mode!r}")
        return _write_sysfs_values([(lp, val)], runner=runner)

    return subprocess.CompletedProcess([], 1, "", "Unsupported fan backend")


FAN_CURVE_PATH = Path.home() / ".config" / "predatorsense" / "fan-curve.json"
FAN_CURVE_CRITICAL_TEMP_C = 90.0
DEFAULT_FAN_CURVE_TEMPS = (40, 55, 70, 85)
DEFAULT_FAN_CURVE: dict[str, Any] = {
    "enabled": False,
    "cpu": [[40, 25], [55, 40], [70, 65], [85, 100]],
    "gpu": [[40, 25], [55, 40], [70, 65], [85, 100]],
}


def _normalize_curve_points(raw: Any, fallback: list[list[int]]) -> list[list[int]]:
    if not isinstance(raw, list) or len(raw) < 2:
        return [list(pt) for pt in fallback]
    pts: list[list[int]] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        try:
            t = max(20, min(105, int(round(float(item[0])))))
            p = max(0, min(100, int(round(float(item[1])))))
        except (TypeError, ValueError):
            continue
        pts.append([t, p])
    if len(pts) < 2:
        return [list(pt) for pt in fallback]
    pts.sort(key=lambda pair: pair[0])
    return pts


def interpolate_fan_curve(points: list[list[int]] | tuple[tuple[int, int], ...], temp_c: float | None) -> int:
    """Linearly interpolate fan duty % (0–100) from sorted [temp, pct] points.

    Enforces a 100% safety override at or above FAN_CURVE_CRITICAL_TEMP_C.
    """
    if temp_c is None:
        return 50
    if temp_c >= FAN_CURVE_CRITICAL_TEMP_C:
        return 100
    pts = sorted(((float(t), float(p)) for t, p in points), key=lambda pair: pair[0])
    if not pts:
        return 50
    if temp_c <= pts[0][0]:
        return max(0, min(100, int(round(pts[0][1]))))
    if temp_c >= pts[-1][0]:
        return max(0, min(100, int(round(pts[-1][1]))))
    for (t0, p0), (t1, p1) in zip(pts, pts[1:]):
        if t0 <= temp_c <= t1:
            if t1 <= t0:
                return max(0, min(100, int(round(p1))))
            frac = (temp_c - t0) / (t1 - t0)
            return max(0, min(100, int(round(p0 + frac * (p1 - p0)))))
    return max(0, min(100, int(round(pts[-1][1]))))


def load_fan_curve(path: Path = FAN_CURVE_PATH) -> dict[str, Any]:
    """Load persisted custom fan curve configuration with safe defaults."""
    default = {
        "enabled": bool(DEFAULT_FAN_CURVE["enabled"]),
        "cpu": [list(pt) for pt in DEFAULT_FAN_CURVE["cpu"]],
        "gpu": [list(pt) for pt in DEFAULT_FAN_CURVE["gpu"]],
    }
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    if not isinstance(raw, dict):
        return default
    return {
        "enabled": bool(raw.get("enabled", False)),
        "cpu": _normalize_curve_points(raw.get("cpu"), DEFAULT_FAN_CURVE["cpu"]),
        "gpu": _normalize_curve_points(raw.get("gpu"), DEFAULT_FAN_CURVE["gpu"]),
    }


def save_fan_curve(curve: dict[str, Any], path: Path = FAN_CURVE_PATH) -> None:
    """Atomically save custom fan curve configuration."""
    clean = {
        "enabled": bool(curve.get("enabled", False)),
        "cpu": _normalize_curve_points(curve.get("cpu"), DEFAULT_FAN_CURVE["cpu"]),
        "gpu": _normalize_curve_points(curve.get("gpu"), DEFAULT_FAN_CURVE["gpu"]),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


GAME_SYNC_PATH = Path.home() / ".config" / "predatorsense" / "game-sync.json"


def _normalize_game_rule(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    process = str(raw.get("process") or "").strip()
    if not process:
        return None
    name = str(raw.get("name") or "").strip() or process
    profile = str(raw.get("profile") or "").strip()
    scene = str(raw.get("scene") or "").strip()
    fan_mode = str(raw.get("fan_mode") or "").strip().lower()
    if fan_mode not in ("", "auto", "max"):
        fan_mode = ""
    if not profile and not scene and not fan_mode:
        return None
    return {
        "name": name,
        "process": process,
        "profile": profile,
        "scene": scene,
        "fan_mode": fan_mode,
        "enabled": bool(raw.get("enabled", True)),
        "restore_on_exit": bool(raw.get("restore_on_exit", True)),
    }


def load_game_sync(path: Path = GAME_SYNC_PATH) -> dict[str, Any]:
    """Load Game Sync rules from JSON with safe defaults."""
    default: dict[str, Any] = {"enabled": False, "rules": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    if not isinstance(raw, dict):
        return default
    rules_raw = raw.get("rules")
    rules: list[dict[str, Any]] = []
    if isinstance(rules_raw, list):
        for item in rules_raw:
            norm = _normalize_game_rule(item)
            if norm is not None:
                rules.append(norm)
    return {"enabled": bool(raw.get("enabled", False)), "rules": rules}


def save_game_sync(cfg: dict[str, Any], path: Path = GAME_SYNC_PATH) -> None:
    """Atomically persist Game Sync configuration."""
    rules: list[dict[str, Any]] = []
    for item in cfg.get("rules") or []:
        norm = _normalize_game_rule(item)
        if norm is not None:
            rules.append(norm)
    clean = {"enabled": bool(cfg.get("enabled", False)), "rules": rules}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def list_running_processes(
    proc_root: Path = Path("/proc"),
    *,
    limit: int = 24,
    only_current_uid: bool = True,
) -> list[str]:
    """Return sorted unique user-launched process names (excluding kernel threads/daemons)."""
    skip = {
        "systemd", "dbus-daemon", "dbus-broker", "kworker", "ksoftirqd",
        "migration", "rcu_", "irq/", "cpuhp", "idle_inject", "kswapd",
        "jbd2", "ext4", "pipewire", "wireplumber", "xdg-", "gvfs",
        "at-spi", "gnome-keyring", "bash", "zsh", "sh", "python3",
        "predatorsense", "predatorsense-b", "predatorsense-a", "ps",
        "(sd-pam)", "dconf-service", "fusermount3", "cat", "sleep",
        "gitstatusd", "ssh-agent", "gpg-agent", "fcitx", "ibus-",
        "mpris-proxy", "nmcli", "notify-send", "wl-paste", "wl-copy",
        "polkit-gnome", "start-hyprland", "hyprland", "xwayland",
        "trash-empty", "kitten", "yay", "paru", "qs", "caelestia",
    }
    my_uid = os.getuid() if only_current_uid else None
    found: set[str] = set()
    try:
        entries = [p for p in proc_root.iterdir() if p.name.isdecimal()]
    except OSError:
        return []
    for entry in entries:
        try:
            if my_uid is not None and entry.stat().st_uid != my_uid:
                continue
            cmdline = (entry / "cmdline").read_bytes()
            if not cmdline:
                continue
            comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            continue
        if not comm or len(comm) < 2:
            continue
        low = comm.lower()
        if any(low == s or low.startswith(s) for s in skip) or "crashpad" in low:
            continue
        found.add(comm)
    return sorted(found, key=str.lower)[:limit]


def _desktop_app_index(
    desktop_dirs: tuple[Path, ...] | None = None,
) -> dict[str, str]:
    """Map executable basenames (lowercase) -> display Name from .desktop files."""
    if desktop_dirs is None:
        desktop_dirs = (
            Path("/usr/share/applications"),
            Path("/usr/local/share/applications"),
            Path.home() / ".local/share/applications",
        )
    index: dict[str, str] = {}
    for d in desktop_dirs:
        if not d.is_dir():
            continue
        for fpath in d.glob("*.desktop"):
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            name = ""
            exec_cmd = ""
            no_display = False
            in_main = False
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("["):
                    in_main = s == "[Desktop Entry]"
                    continue
                if not in_main:
                    continue
                if s.startswith("Name=") and not name:
                    name = s[5:].strip()
                elif s.startswith("Exec=") and not exec_cmd:
                    exec_cmd = s[5:].strip()
                elif s.startswith("NoDisplay=true"):
                    no_display = True
            if no_display or not name or not exec_cmd:
                continue
            tokens = exec_cmd.split()
            exe = ""
            for tok in tokens:
                if tok == "env" or ("=" in tok and not tok.startswith("/")):
                    continue
                exe = Path(tok.strip('"\'')).name.lower()
                break
            if exe and exe not in index and exe not in ("sh", "bash", "zsh", "python", "python3", "flatpak"):
                index[exe] = name
    return index


def _walk_i3_tree(node: Any, out: list[tuple[str, int | None]]) -> None:
    if not isinstance(node, dict):
        return
    if node.get("type") in ("con", "floating_con") and not node.get("nodes") and node.get("name"):
        app_id = str(node.get("app_id") or "").strip()
        wp = node.get("window_properties")
        if not app_id and isinstance(wp, dict):
            app_id = str(wp.get("class") or "").strip()
        pid = node.get("pid")
        if app_id:
            out.append((app_id, pid if isinstance(pid, int) and pid > 0 else None))
    for key in ("nodes", "floating_nodes"):
        for child in node.get(key) or []:
            _walk_i3_tree(child, out)


def list_running_apps(
    proc_root: Path = Path("/proc"),
    *,
    limit: int = 24,
    desktop_dirs: tuple[Path, ...] | None = None,
) -> list[dict[str, str]]:
    """Return real open GUI applications across Hyprland, Sway/i3, Niri, X11, KDE & GNOME.

    Each item is ``{"label": display_name, "process": process_matcher}``.
    """
    apps: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(label: str, process: str) -> None:
        proc = process.strip()
        lbl = label.strip() or proc
        if not proc:
            return
        key = proc.lower()
        if (
            key in seen
            or key in ("predatorsense", "predatorsense-app", "io.github.predatorsense.app")
            or key.endswith(".tmp")
        ):
            return
        seen.add(key)
        apps.append({"label": lbl, "process": proc})

    def _proc_comm(pid: int | None, fallback: str) -> str:
        # Wine/Proton games report internal thread names in /proc/<pid>/comm
        # (e.g. "Game Master", "GameThread"), while the window class is the real .exe.
        if fallback.lower().endswith(".exe"):
            return fallback
        if isinstance(pid, int) and pid > 0:
            try:
                comm = (proc_root / str(pid) / "comm").read_text(
                    encoding="utf-8", errors="ignore"
                ).strip()
                if comm and comm.lower() not in ("python", "python3"):
                    return comm
            except OSError:
                pass
        return fallback

    # 1. Hyprland
    hyprctl = shutil.which("hyprctl")
    if hyprctl and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            res = subprocess.run(
                [hyprctl, "clients", "-j"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=1.5, check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                clients = json.loads(res.stdout)
                if isinstance(clients, list):
                    for c in clients:
                        if not isinstance(c, dict) or not c.get("mapped", True):
                            continue
                        cls = str(c.get("class") or c.get("initialClass") or "").strip()
                        if cls and cls.lower() not in ("io.github.predatorsense.app", "predatorsense"):
                            label = cls
                            if re.match(r"^(chrome|chromium|brave)-[a-p]{32}-", cls, re.IGNORECASE):
                                title = str(c.get("title") or "").strip()
                                if title:
                                    label = title.split(" - ")[-1].strip()[:28] or title[:28]
                                else:
                                    label = cls.split("-", 1)[0].capitalize()
                            _add(label, _proc_comm(c.get("pid"), cls))
                    if apps:
                        return sorted(apps, key=lambda a: a["label"].lower())[:limit]
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            pass

    # 2. Niri (Wayland)
    niri = shutil.which("niri")
    if niri and os.environ.get("NIRI_SOCKET"):
        try:
            res = subprocess.run(
                [niri, "msg", "--json", "windows"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=1.5, check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                wins = json.loads(res.stdout)
                if isinstance(wins, list):
                    for w in wins:
                        if not isinstance(w, dict):
                            continue
                        app_id = str(w.get("app_id") or "").strip()
                        if app_id and app_id.lower() not in ("io.github.predatorsense.app", "predatorsense"):
                            _add(app_id, _proc_comm(w.get("pid"), app_id))
                    if apps:
                        return sorted(apps, key=lambda a: a["label"].lower())[:limit]
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            pass

    # 3. Sway / i3
    for tool, env_key in (("swaymsg", "SWAYSOCK"), ("i3-msg", "I3SOCK")):
        exe = shutil.which(tool)
        if exe and os.environ.get(env_key):
            try:
                res = subprocess.run(
                    [exe, "-t", "get_tree"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, timeout=1.5, check=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    found_i3: list[tuple[str, int | None]] = []
                    _walk_i3_tree(json.loads(res.stdout), found_i3)
                    for app_id, pid in found_i3:
                        if app_id.lower() not in ("io.github.predatorsense.app", "predatorsense"):
                            _add(app_id, _proc_comm(pid, app_id))
                    if apps:
                        return sorted(apps, key=lambda a: a["label"].lower())[:limit]
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
                pass

    # 4. X11 (KDE X11, XFCE, Openbox, Awesome, etc.) via wmctrl
    wmctrl = shutil.which("wmctrl")
    if wmctrl and os.environ.get("DISPLAY"):
        try:
            res = subprocess.run(
                [wmctrl, "-lxp"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=1.5, check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                for line in res.stdout.splitlines():
                    parts = line.split(None, 4)
                    if len(parts) < 4:
                        continue
                    try:
                        pid = int(parts[2])
                    except ValueError:
                        pid = None
                    wm_cls = parts[3].split(".", 1)[-1].strip()
                    if wm_cls and wm_cls.lower() not in ("io.github.predatorsense.app", "predatorsense"):
                        _add(wm_cls, _proc_comm(pid, wm_cls))
                if apps:
                    return sorted(apps, key=lambda a: a["label"].lower())[:limit]
        except (OSError, subprocess.TimeoutExpired):
            pass

    # 5. Universal Wayland/desktop fallback (GNOME Wayland, KDE Plasma Wayland):
    #    intersect current user's running processes with installed .desktop GUI apps.
    desktop_idx = _desktop_app_index(desktop_dirs)
    if desktop_idx:
        for pname in list_running_processes(proc_root=proc_root, limit=200):
            low = pname.lower()
            if low in desktop_idx:
                _add(desktop_idx[low], pname)
        if apps:
            return sorted(apps, key=lambda a: a["label"].lower())[:limit]

    # 6. Last-resort fallback: filtered running user processes
    for pname in list_running_processes(proc_root=proc_root, limit=limit):
        _add(pname, pname)
    return apps


def find_matching_game_rule(
    rules: list[dict[str, Any]],
    proc_root: Path = Path("/proc"),
) -> dict[str, Any] | None:
    """Return the first enabled Game Sync rule matching a running process under /proc."""
    if not rules:
        return None
    needles = [
        (r, str(r.get("process") or "").strip().lower())
        for r in rules
        if r.get("enabled", True) and str(r.get("process") or "").strip()
    ]
    if not needles:
        return None
    try:
        entries = [p for p in proc_root.iterdir() if p.name.isdecimal()]
    except OSError:
        return None
    for entry in entries:
        haystack_parts: list[str] = []
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip().lower()
            if comm:
                haystack_parts.append(comm)
        except OSError:
            pass
        try:
            raw_cmd = (entry / "cmdline").read_bytes()
            if raw_cmd:
                # Skip our own tools so rules never self-match.
                decoded = raw_cmd.decode("utf-8", errors="ignore").lower()
                if "gamesyncd.py" in decoded:
                    continue
                # Check all argv elements and normalize Windows backslashes so
                # Wine / Proton / Lutris .exe games match reliably.
                args = [a for a in decoded.split("\x00") if a]
                for arg in args[:6]:
                    norm = arg.replace("\\", "/")
                    base = norm.rsplit("/", 1)[-1]
                    if base:
                        haystack_parts.append(base)
                    haystack_parts.append(norm)
        except OSError:
            pass
        if not haystack_parts:
            continue
        for rule, needle in needles:
            if any(needle == part or needle in part for part in haystack_parts):
                return rule
    return None


def collect_snapshot(
    client: PredatorSenseClient | None,
    monitor: SystemMonitor,
    cpu_tracker: CpuTelemetryTracker | None = None,
    storage_tracker: StorageTracker | None = None,
    net_tracker: NetworkDetailsTracker | None = None,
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
        "loadavg": read_loadavg(),
        "mem_detail": read_memory_details(),
        "gpus_detail": read_all_gpus(),
        "storage_detail": storage_tracker.read() if storage_tracker is not None else {},
        "net_detail": net_tracker.read() if net_tracker is not None else [],
        "hwmon_temps": read_all_hwmon_temps(),
        "kb_live": read_kb_live_state(),
        "fan_control": detect_fan_control(),
    }


__all__ = [
    "DEFAULT_FAN_CURVE",
    "DEFAULT_FAN_CURVE_TEMPS",
    "FAN_CURVE_CRITICAL_TEMP_C",
    "FAN_CURVE_PATH",
    "GAME_SYNC_PATH",
    "POWER_LABELS",
    "CpuTelemetryTracker",
    "NetworkDetailsTracker",
    "PredatorSenseClient",
    "StorageTracker",
    "SystemMonitor",
    "ThermalAlert",
    "animation_supports_color",
    "collect_capabilities",
    "collect_doctor",
    "collect_snapshot",
    "detect_fan_control",
    "detect_power_managers",
    "find_matching_game_rule",
    "format_battery_capacity",
    "format_bytes",
    "format_doctor",
    "interpolate_fan_curve",
    "list_running_apps",
    "list_running_processes",
    "load_fan_curve",
    "load_game_sync",
    "parse_color",
    "apply_led_gamma",
    "parse_cpu_list",
    "read_active_design",
    "read_all_gpus",
    "read_all_hwmon_temps",
    "read_anim_color",
    "read_anim_speed",
    "read_app_version",
    "read_backlight_info",
    "read_battery_extras",
    "read_bg_log",
    "read_bg_status",
    "read_gaming_misc",
    "read_kb_live_state",
    "read_keymap",
    "read_loadavg",
    "read_memory_details",
    "read_power_rgb_config",
    "read_saved_timeout",
    "save_fan_curve",
    "save_game_sync",
    "set_backlight_percent",
    "set_fan_control_mode",
    "write_anim_color",
    "write_anim_speed",
]
