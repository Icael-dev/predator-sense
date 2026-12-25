# SPDX-License-Identifier: GPL-2.0-only
"""Dual Vortex: two counter-rotating multicolor wheels, left and right."""

import colorsys
import math

NAME = "dual_vortex"
DESCRIPTION = "Two counter-rotating multicolor wheels (left and right)"
FPS = 30

SPIN_SPEED = 0.30       # full rotations per second
SWIRL = 0.42            # subtle radial spiral twist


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
    buf = bytearray(num_cells * 3)
    lx, ly = 0.25, 0.50
    rx, ry = 0.75, 0.50
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        # Left vortex (clockwise)
        vlx, vly = nx - lx, (ny - ly) * 0.65
        al = (math.atan2(vly, vlx) + math.pi) / (2.0 * math.pi)
        dl = math.hypot(vlx, vly)
        hl = (al - t * SPIN_SPEED + dl * SWIRL) % 1.0
        rl, gl, bl = colorsys.hsv_to_rgb(hl, 1.0, 1.0)

        # Right vortex (counter-clockwise)
        vrx, vry = nx - rx, (ny - ry) * 0.65
        ar = (math.atan2(vry, vrx) + math.pi) / (2.0 * math.pi)
        dr = math.hypot(vrx, vry)
        hr = (ar + t * SPIN_SPEED - dr * SWIRL + 0.5) % 1.0
        rr, gr, br = colorsys.hsv_to_rgb(hr, 1.0, 1.0)

        # Smooth blend weighted by inverse distance squared
        wl = 1.0 / (dl * dl + 0.04)
        wr = 1.0 / (dr * dr + 0.04)
        wt = wl + wr
        r = (rl * wl + rr * wr) / wt
        g = (gl * wl + gr * wr) / wt
        b = (bl * wl + br * wr) / wt
        buf[i * 3 + 0] = min(255, int(r * 255))
        buf[i * 3 + 1] = min(255, int(g * 255))
        buf[i * 3 + 2] = min(255, int(b * 255))
    return bytes(buf)
