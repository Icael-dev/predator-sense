# SPDX-License-Identifier: GPL-2.0-only
"""Breathing: smooth single-color pulse across the entire keyboard."""

import math

NAME = "breathing"
DESCRIPTION = "Smooth single-color breathing across the whole keyboard"
FPS = 30

COLOR = (0, 190, 255)
PERIOD = 3.2          # seconds per full inhale/exhale cycle
MIN_LEVEL = 0.06
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR
    COLOR = (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def render(t, num_cells, keymap):
    wave = 0.5 - 0.5 * math.cos((t / PERIOD) * 2.0 * math.pi)
    level = MIN_LEVEL + (1.0 - MIN_LEVEL) * (wave ** 1.35)
    r = min(255, int(COLOR[0] * level))
    g = min(255, int(COLOR[1] * level))
    b = min(255, int(COLOR[2] * level))
    return bytes((r, g, b)) * num_cells
