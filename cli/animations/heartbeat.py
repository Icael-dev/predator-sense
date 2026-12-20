# SPDX-License-Identifier: GPL-2.0-only
"""Heartbeat: realistic double-pulse glow across the keyboard."""

import math

NAME = "heartbeat"
DESCRIPTION = "Realistic double-pulse heartbeat glow (crimson red)"
FPS = 30

COLOR = (255, 18, 48)
BASE = (18, 2, 6)
PERIOD = 1.15     # seconds per beat cycle
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 14), max(0, g // 14), max(0, b // 14))


def render(t, num_cells, keymap):
    u = (t % PERIOD) / PERIOD
    # Two Gaussian peaks (lub-dub)
    p1 = math.exp(-((u - 0.18) / 0.055) ** 2)
    p2 = 0.72 * math.exp(-((u - 0.34) / 0.065) ** 2)
    f = min(1.0, max(p1, p2))
    r = int(BASE[0] * (1.0 - f) + COLOR[0] * f)
    g = int(BASE[1] * (1.0 - f) + COLOR[1] * f)
    b = int(BASE[2] * (1.0 - f) + COLOR[2] * f)
    return bytes([r, g, b]) * num_cells
