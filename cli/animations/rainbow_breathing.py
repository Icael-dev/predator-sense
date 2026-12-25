# SPDX-License-Identifier: GPL-2.0-only
"""Rainbow Breathing: full-keyboard rainbow wave gently breathing in and out."""

import colorsys
import math

NAME = "rainbow_breathing"
DESCRIPTION = "Rainbow wave gently breathing in and out"
FPS = 30

BREATH_PERIOD = 3.2
HUE_SCROLL = 0.22


def _cell_nx(num_cells, keymap):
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
    return [((cell // rows) if col_major else (cell % n_cols)) / dx for cell in range(num_cells)]


def render(t, num_cells, keymap):
    wave = 0.5 - 0.5 * math.cos((t / BREATH_PERIOD) * 2.0 * math.pi)
    level = 0.10 + 0.90 * (wave ** 1.35)
    buf = bytearray(num_cells * 3)
    for i, nx in enumerate(_cell_nx(num_cells, keymap)):
        hue = (nx - t * HUE_SCROLL) % 1.0
        r, g, b = colorsys.hsv_to_rgb(hue, 1.0, level)
        buf[i * 3 + 0] = int(r * 255)
        buf[i * 3 + 1] = int(g * 255)
        buf[i * 3 + 2] = int(b * 255)
    return bytes(buf)
