# SPDX-License-Identifier: GPL-2.0-only
"""Cyberpunk: diagonal vaporwave drift between electric cyan, violet, and magenta."""

import math

NAME = "cyberpunk"
DESCRIPTION = "Diagonal vaporwave gradient (cyan / violet / magenta)"
FPS = 24

STOPS = [
    (0.00, (  0, 235, 255)),
    (0.35, (110,  40, 255)),
    (0.68, (255,   0, 175)),
    (0.88, (255,  70, 220)),
    (1.00, (  0, 235, 255)),
]


def _sample(f):
    f = f % 1.0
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
    return STOPS[0][1]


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
    coords = _cell_xy(num_cells, keymap)
    for i, (nx, ny) in enumerate(coords):
        phase = nx * 0.72 + ny * 0.38 - t * 0.28
        r, g, b = _sample(phase)
        pulse = 0.78 + 0.22 * math.sin(nx * 6.0 - ny * 3.0 + t * 1.8)
        buf[i * 3 + 0] = min(255, int(r * pulse))
        buf[i * 3 + 1] = min(255, int(g * pulse))
        buf[i * 3 + 2] = min(255, int(b * pulse))
    return bytes(buf)
