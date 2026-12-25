# SPDX-License-Identifier: GPL-2.0-only
"""Radar: rotating circular sonar sweep centered on the keyboard."""

import math

NAME = "radar"
DESCRIPTION = "Rotating sonar beam sweeping around the center"
FPS = 30

COLOR = (0, 255, 136)
BASE = (4, 16, 10)
SWEEP_RATE = 1.65      # radians per second
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 20), max(0, g // 20), max(0, b // 20))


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
    cr, cg, cb = COLOR
    br, bg, bb = BASE
    beam = (t * SWEEP_RATE) % (2.0 * math.pi)
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        vx = nx - 0.5
        vy = (ny - 0.5) * 0.65
        ang = math.atan2(vy, vx) % (2.0 * math.pi)
        # Trailing angular distance behind the rotating sweep line
        delta = (beam - ang) % (2.0 * math.pi)
        trail = max(0.0, 1.0 - delta / 1.85) ** 2.2
        head = 1.0 if delta < 0.18 else 0.0
        glow = min(1.0, trail + head * 0.55)
        buf[i * 3 + 0] = min(255, int(br + (cr - br) * glow + 40 * head))
        buf[i * 3 + 1] = min(255, int(bg + (cg - bg) * glow + 40 * head))
        buf[i * 3 + 2] = min(255, int(bb + (cb - bb) * glow + 40 * head))
    return bytes(buf)
