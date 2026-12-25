# SPDX-License-Identifier: GPL-2.0-only
"""Vortex Drift: multicolor circular wheel whose center glides smoothly between random targets."""

import colorsys
import math
import random

NAME = "vortex_drift"
DESCRIPTION = "Multicolor wheel gliding smoothly to random points across the keyboard"
FPS = 30

SPIN_SPEED = 0.34       # full rotations per second
SWIRL = 0.55            # spiral twist around the wandering center
MOVE_SPEED = 0.42       # normalized board units per second

_last_t = None
_sx, _sy = 0.50, 0.50   # current segment start
_tx, _ty = 0.50, 0.50   # current segment target
_prog = 1.0             # 0..1 progress along segment
_dur = 1.0              # seconds for current segment


def _pick_target(cx, cy):
    for _ in range(12):
        nx = random.uniform(0.08, 0.92)
        ny = random.uniform(0.10, 0.90)
        if math.hypot(nx - cx, ny - cy) >= 0.32:
            return nx, ny
    return random.uniform(0.08, 0.92), random.uniform(0.10, 0.90)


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
    global _last_t, _sx, _sy, _tx, _ty, _prog, _dur
    if _last_t is None or t < _last_t:
        dt = 1.0 / FPS
    else:
        dt = min(0.5, max(0.0, t - _last_t))
    _last_t = t

    _prog += dt / max(0.1, _dur)
    if _prog >= 1.0:
        _sx, _sy = _tx, _ty
        _tx, _ty = _pick_target(_sx, _sy)
        dist = math.hypot(_tx - _sx, _ty - _sy)
        _dur = max(0.45, dist / MOVE_SPEED)
        _prog = 0.0

    # Smoothstep ease-in-out for natural gliding motion
    u = _prog * _prog * (3.0 - 2.0 * _prog)
    cx = _sx + (_tx - _sx) * u
    cy = _sy + (_ty - _sy) * u

    buf = bytearray(num_cells * 3)
    for i, (nx, ny) in enumerate(_cell_xy(num_cells, keymap)):
        vx = nx - cx
        vy = (ny - cy) * 0.65
        ang = (math.atan2(vy, vx) + math.pi) / (2.0 * math.pi)
        dist = math.hypot(vx, vy)
        hue = (ang - t * SPIN_SPEED + dist * SWIRL) % 1.0
        r, g, b = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
        buf[i * 3 + 0] = int(r * 255)
        buf[i * 3 + 1] = int(g * 255)
        buf[i * 3 + 2] = int(b * 255)
    return bytes(buf)
