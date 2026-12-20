# SPDX-License-Identifier: GPL-2.0-only
"""Ripple: concentric expanding waves radiating from the keyboard center."""

import math

NAME = "ripple"
DESCRIPTION = "Concentric ripple waves expanding smoothly across the keyboard"
FPS = 30

COLOR = (0, 200, 255)
BASE = (4, 12, 22)
WAVE_SPEED = 2.6        # radians per second
SPATIAL_FREQ = 0.85     # ring density
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 18), max(0, g // 18), max(0, b // 18))


def _cell_coords(num_cells, keymap):
    """Map each cell index to normalized (x, y) coordinates on the keyboard."""
    keys = keymap.get("keys", {}) if isinstance(keymap, dict) else {}
    comment = str(keymap.get("_comment", "")) if isinstance(keymap, dict) else ""
    col_major_bottom_up = (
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
    rows = 6 if col_major_bottom_up else min(6, max(1, num_cells))
    n_cols = max(1, (num_cells + rows - 1) // rows)
    coords = []
    for cell in range(num_cells):
        if col_major_bottom_up:
            col = cell // rows
            row = rows - 1 - (cell % rows)
        else:
            row, col = divmod(cell, n_cols)
        coords.append((col, row))
    cx = (n_cols - 1) * 0.5
    cy = (rows - 1) * 0.5
    return coords, cx, cy


def render(t, num_cells, keymap):
    coords, cx, cy = _cell_coords(num_cells, keymap)
    buf = bytearray(num_cells * 3)
    cr, cg, cb = COLOR
    br, bg, bb = BASE
    for i, (col, row) in enumerate(coords):
        dist = math.hypot(col - cx, (row - cy) * 1.45)
        ring = 0.5 + 0.5 * math.sin(dist * SPATIAL_FREQ - t * WAVE_SPEED)
        f = ring ** 2.1
        buf[i * 3 + 0] = int(br * (1.0 - f) + cr * f)
        buf[i * 3 + 1] = int(bg * (1.0 - f) + cg * f)
        buf[i * 3 + 2] = int(bb * (1.0 - f) + cb * f)
    return bytes(buf)
