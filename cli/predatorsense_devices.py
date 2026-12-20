# SPDX-License-Identifier: GPL-2.0-only
"""Capability discovery helpers for PredatorSense keyboard devices."""
from __future__ import annotations

import re
from pathlib import Path


def device_usb_id(device: Path) -> str | None:
    """Return the normalized vendor:product ID exposed by the driver."""
    info = Path(device) / "info"
    try:
        vendor = (info / "dev_vendor").read_text().strip().lower()
        product = (info / "dev_product").read_text().strip().lower()
    except OSError:
        return None
    if not re.fullmatch(r"[0-9a-f]{1,4}", vendor):
        return None
    if not re.fullmatch(r"[0-9a-f]{1,4}", product):
        return None
    return f"{int(vendor, 16):04x}:{int(product, 16):04x}"


def device_num_cells(device: Path) -> int | None:
    """Read the cell count advertised by the detected keyboard driver."""
    try:
        num_cells = int((Path(device) / "info" / "num_cells").read_text().strip())
    except (OSError, ValueError):
        return None
    return num_cells if num_cells > 0 else None


def device_display_name(device: Path) -> str:
    """Return a model-neutral label for a detected keyboard controller."""
    usb_id = device_usb_id(device)
    return f"USB keyboard {usb_id}" if usb_id else "Keyboard controller"


def device_profile_path(device: Path, keymaps_dir: Path) -> Path | None:
    """Find a bundled keymap for the detected USB controller, if present."""
    usb_id = device_usb_id(device)
    if usb_id is None:
        return None
    candidate = Path(keymaps_dir) / f"{usb_id.replace(':', '-')}.json"
    return candidate if candidate.is_file() else None