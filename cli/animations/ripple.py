# SPDX-License-Identifier: GPL-2.0-only
"""Ripple: symmetric lightbar-style wave radiating from center to both edges."""

import math

NAME = "ripple"
DESCRIPTION = "Symmetric lightbar-style ripple sweeping from center to both edges"
FPS = 30

COLOR = (0, 200, 255)
BASE = (4, 12, 22)
PERIOD = 1.6          # seconds per outward ripple cycle
BAND_WIDTH = 0.24     # width of the glowing wave front (normalized 0..1)
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 18), max(0, g // 18), max(0, b // 18))


def _cell_nx(num_cells, keymap):
    """Map each cell index to normalized horizontal position (0.0 left .. 1.0 right)."""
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
    denom = max(1, n_cols - 1)
    xs = []
    for cell in range(num_cells):
        col = (cell // rows) if col_major_bottom_up else (cell % n_cols)
        xs.append(col / denom)
    return xs


def render(t, num_cells, keymap):
    xs = _cell_nx(num_cells, keymap)
    buf = bytearray(num_cells * 3)
    cr, cg, cb = COLOR
    br, bg, bb = BASE

    # Two slightly staggered symmetric outward pulses like the rear lightbar ripple.
    u1 = (t / PERIOD) % 1.0
    front1 = u1 * 1.18
    fade1 = (1.0 - u1 * 0.72)

    u2 = (t / PERIOD + 0.5) % 1.0
    front2 = u2 * 1.18
    fade2 = (1.0 - u2 * 0.72)

    for i, nx in enumerate(xs):
        dist = abs(nx - 0.5) * 2.0  # 0.0 at center, 1.0 at left/right edges
        p1 = math.exp(-((dist - front1) / BAND_WIDTH) ** 2) * fade1
        p2 = math.exp(-((dist - front2) / BAND_WIDTH) ** 2) * fade2
        f = max(0.0, min(1.0, max(p1, p2)))
        buf[i * 3 + 0] = int(br * (1.0 - f) + cr * f)
        buf[i * 3 + 1] = int(bg * (1.0 - f) + cg * f)
        buf[i * 3 + 2] = int(bb * (1.0 - f) + cb * f)
    return bytes(buf)
