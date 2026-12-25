# SPDX-License-Identifier: GPL-2.0-only
"""Explosion: auto-firing radial bursts expanding from random keys."""

import math
import random

NAME = "explosion"
DESCRIPTION = "Auto-firing radial bursts expanding from random keys"
FPS = 30

COLOR = (255, 110, 0)
BASE = (6, 4, 2)
BURST_RATE = 1.6      # bursts per second at 1.0x speed
RING_WIDTH = 0.13
MAX_RADIUS = 0.56
SUPPORTS_COLOR = True

_last_t = None
_spawn_timer = 0.0
_bursts: list[list[float]] = []  # [cx, cy, age_seconds]


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 26), max(0, g // 26), max(0, b // 26))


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
    global _last_t, _spawn_timer
    if _last_t is None or t < _last_t:
        dt = 1.0 / FPS
    else:
        dt = min(0.25, max(0.0, t - _last_t))
    _last_t = t

    _spawn_timer -= dt
    if _spawn_timer <= 0.0 or not _bursts:
        _spawn_timer = random.uniform(0.45, 0.85) / BURST_RATE
        _bursts.append([random.uniform(0.10, 0.90), random.uniform(0.14, 0.86), 0.0])

    alive: list[list[float]] = []
    for b in _bursts:
        b[2] += dt
        if b[2] < 0.95:
            alive.append(b)
    _bursts[:] = alive

    buf = bytearray(num_cells * 3)
    cr, cg, cb = COLOR
    br, bg, bb = BASE
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        energy = 0.0
        for bx, by, age in _bursts:
            u = age / 0.95
            rad = u * MAX_RADIUS
            fade = (1.0 - u) ** 1.35
            d = math.hypot(nx - bx, (ny - by) * 0.55)
            ring = max(0.0, 1.0 - abs(d - rad) / RING_WIDTH)
            energy = max(energy, (ring ** 1.75) * fade)
        hot = 1.0 if energy > 0.72 else 0.0
        buf[i * 3 + 0] = min(255, int(br + (cr - br) * energy + 65 * hot))
        buf[i * 3 + 1] = min(255, int(bg + (cg - bg) * energy + 65 * hot))
        buf[i * 3 + 2] = min(255, int(bb + (cb - bb) * energy + 65 * hot))
    return bytes(buf)
