# SPDX-License-Identifier: GPL-2.0-only
"""Lava: slow glowing magma and warm ember waves."""

import math

NAME = "lava"
DESCRIPTION = "Slow glowing magma waves (crimson / orange / amber)"
FPS = 24

STOPS = [
    (0.00, ( 38,   4,   2)),
    (0.35, (165,  14,   4)),
    (0.68, (255,  72,   0)),
    (0.90, (255, 168,  18)),
    (1.00, (255, 220,  75)),
]


def _sample(f):
    f = max(0.0, min(1.0, f))
    for s in range(len(STOPS) - 1):
        p0, c0 = STOPS[s]
        p1, c1 = STOPS[s + 1]
        if p0 <= f <= p1:
            u = (f - p0) / max(1e-9, (p1 - p0))
            return (
                c0[0] * (1.0 - u) + c1[0] * u,
                c0[1] * (1.0 - u) + c1[1] * u,
                c0[2] * (1.0 - u) + c1[2] * u,
            )
    return STOPS[-1][1]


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
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        v = (
            math.sin(nx * 5.2 + t * 0.72)
            + math.cos(ny * 4.1 - t * 0.56)
            + 0.75 * math.sin((nx + ny) * 6.0 - t * 0.90)
        )
        heat = (v + 2.75) / 5.50
        r, g, b = _sample(heat ** 1.15)
        buf[i * 3 + 0] = int(r)
        buf[i * 3 + 1] = int(g)
        buf[i * 3 + 2] = int(b)
    return bytes(buf)
