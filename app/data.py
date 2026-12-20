# SPDX-License-Identifier: GPL-2.0-only
"""Backend bridge connecting the desktop app to PredatorSenseClient and Linux telemetry."""
from __future__ import annotations

import os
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
BG_LOG_PATH = Path(os.path.expanduser("~")) / ".cache" / "predatorsense" / "background.log"


def read_app_version() -> str:
    for cand in (
        PROJECT_ROOT / "VERSION",
        Path("/usr/local/share/predatorsense/VERSION"),
        Path("/usr/share/predatorsense/VERSION"),
    ):
        try:
            text = cand.read_text(encoding="utf-8").strip()
            if text:
                return text
        except OSError:
            continue
    return "unknown"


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
        try:
            out[attr] = int(p.read_text().strip())
        except (OSError, ValueError):
            out[attr] = None
    return out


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


def collect_snapshot(client: PredatorSenseClient | None, monitor: SystemMonitor) -> dict[str, Any]:
    """Collect a single read-only telemetry snapshot (safe to call off the UI thread)."""
    metrics = client.get_system_metrics() if client else monitor.snapshot()
    temps = client.get_temps() if client else {}
    fans = client.get_fans() if client else {}
    battery = client.get_battery_info() if client else {}
    profile = client.get_power_profile() if client else None
    choices = client.get_power_profile_choices() if client else []
    policy = client.get_power_policy() if client else {}
    on_ac = client.on_ac_power() if client else None
    lb_present = client.lightbar_present() if client else False
    lightbar = client.get_lightbar() if lb_present else {}
    gaming = read_gaming_misc()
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
    }


__all__ = [
    "POWER_LABELS",
    "PredatorSenseClient",
    "SystemMonitor",
    "ThermalAlert",
    "collect_capabilities",
    "collect_doctor",
    "collect_snapshot",
    "format_battery_capacity",
    "format_bytes",
    "format_doctor",
    "parse_color",
    "read_app_version",
    "read_bg_log",
    "read_gaming_misc",
]
