# SPDX-License-Identifier: GPL-2.0-only
"""Vortex Drift: multicolor circular wheel whose center wanders smoothly around the keyboard."""

import colorsys
import math

NAME = "vortex_drift"
DESCRIPTION = "Multicolor wheel with a wandering center moving in all directions"
FPS = 30

SPIN_SPEED = 0.34       # full rotations per second
SWIRL = 0.55            # spiral twist around the wandering center


def _cell_xy(num_cells, keymap):
    keys = keymap.get("keys", {}) if isinstance(keymap, dict) else {}
    comment = str(keymap.get("_comment", "")) if isinstance(keymap, dict) else ""
    col_major = (
        keymap.get("cell_order") == "column-major-bottom-up"
        or "cell = col * 6 + row" in comment
        or (
            keys.get("Ctrl") == 0
            and keys.get("LShift") == 1
            and keys.get("CapsLock") == 2
            and keys.get("Tab") == 3
            and keys.get("Esc") == 5
        )
    )
    rows = 6 if col_major else min(6, max(1, num_cells))
    n_cols = max(1, (num_cells + rows - 1) // rows)
    dx = max(1, n_cols - 1)
    dy = max(1, rows - 1)
    coords = []
    for cell in range(num_cells):
        if col_major:
            col = cell // rows
            row = (rows - 1) - (cell % rows)
        else:
            col = cell % n_cols
            row = cell // n_cols
        coords.append((col / dx, row / dy))
    return coords


def render(t, num_cells, keymap):
    # Incommensurate frequencies create smooth, non-repeating wandering in all directions.
    cx = 0.50 + 0.26 * math.sin(t * 0.73) + 0.14 * math.sin(t * 1.91 + 0.8)
    cy = 0.50 + 0.24 * math.cos(t * 0.61 + 1.3) + 0.12 * math.sin(t * 1.47 + 2.4)
    buf = bytearray(num_cells * 3)
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        vx = nx - cx
        vy = (ny - cy) * 0.65
        ang = (math.atan2(vy, vx) + math.pi) / (2.0 * math.pi)
        dist = math.hypot(vx, vy)
        hue = (ang - t * SPIN_SPEED + dist * SWIRL) % 1.0
        r, g, b = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
        buf[i * 3 + 0] = int(r * 255)
        buf[i * 3 + 1] = int(g * 255)
        buf[i * 3 + 2] = int(b * 255)
    return bytes(buf)
