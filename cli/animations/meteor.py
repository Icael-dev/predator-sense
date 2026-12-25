# SPDX-License-Identifier: GPL-2.0-only
"""Meteor: diagonal glowing fireball with hot head and fading tail."""

import math

NAME = "meteor"
DESCRIPTION = "Diagonal meteor streak with bright head and fading tail"
FPS = 30

COLOR = (0, 200, 255)
BASE = (4, 10, 18)
PERIOD = 1.6          # seconds per diagonal pass
TAIL_LEN = 0.36
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 24), max(0, g // 24), max(0, b // 24))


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
    u = (t / PERIOD) % 1.0
    mx = -0.18 + u * 1.42
    my = 0.14 + u * 0.72
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        dx = mx - nx
        dy = (my - ny) * 0.55
        dist_line = math.hypot(dx, dy)
        glow = 0.0
        head = 0.0
        if -0.04 <= dx <= TAIL_LEN and abs(dy) < 0.24:
            trail = max(0.0, 1.0 - max(0.0, dx) / TAIL_LEN)
            cross = max(0.0, 1.0 - abs(dy) / 0.24)
            glow = (trail ** 1.55) * (cross ** 1.25)
            head = 1.0 if dist_line < 0.09 else 0.0
        k = min(1.0, glow + 0.45 * head)
        buf[i * 3 + 0] = min(255, int(br + (cr - br) * k + 95 * head))
        buf[i * 3 + 1] = min(255, int(bg + (cg - bg) * k + 95 * head))
        buf[i * 3 + 2] = min(255, int(bb + (cb - bb) * k + 95 * head))
    return bytes(buf)
