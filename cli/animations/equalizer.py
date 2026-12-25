# SPDX-License-Identifier: GPL-2.0-only
"""Equalizer: rhythmic vertical VU-meter bars rising and falling by column."""

import math

NAME = "equalizer"
DESCRIPTION = "Dynamic vertical VU-meter bars across keyboard columns"
FPS = 30

COLOR = (0, 210, 255)
PEAK = (255, 70, 120)
BASE = (4, 10, 18)
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, PEAK, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    PEAK = (min(255, r + 90), min(255, g + 90), min(255, b + 90))
    BASE = (max(0, r // 24), max(0, g // 24), max(0, b // 24))


def _cell_col_row(num_cells, keymap):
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
    out = []
    for cell in range(num_cells):
        if col_major:
            col = cell // rows
            # 0.0 at bottom row, 1.0 at top row
            row_up = (cell % rows) / max(1, rows - 1)
        else:
            col = cell % n_cols
            row_up = 1.0 - (cell // n_cols) / max(1, rows - 1)
        out.append((col, row_up, n_cols))
    return out


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    cr, cg, cb = COLOR
    pr, pg, pb = PEAK
    br, bg, bb = BASE
    for i, (col, row_up, _n_cols) in enumerate(_cell_col_row(num_cells, keymap)):
        # Layered deterministic harmonics give a lively musical bar profile
        h = (
            0.50
            + 0.28 * math.sin(t * 3.1 + col * 0.95)
            + 0.16 * math.sin(t * 5.7 - col * 1.72)
            + 0.10 * math.cos(t * 2.1 + col * 2.35)
        )
        level = max(0.08, min(1.0, h))
        if row_up <= level:
            edge = 1.0 - min(1.0, (level - row_up) / 0.22)
            r = cr + (pr - cr) * edge
            g = cg + (pg - cg) * edge
            b = cb + (pb - cb) * edge
            buf[i * 3 + 0] = min(255, int(r))
            buf[i * 3 + 1] = min(255, int(g))
            buf[i * 3 + 2] = min(255, int(b))
        else:
            buf[i * 3 + 0] = br
            buf[i * 3 + 1] = bg
            buf[i * 3 + 2] = bb
    return bytes(buf)
