# SPDX-License-Identifier: GPL-2.0-only
"""Neon: uniform smooth RGB spectrum cycle across the entire keyboard."""

import colorsys

NAME = "neon"
DESCRIPTION = "Uniform smooth RGB color cycle across the whole keyboard"
FPS = 30

CYCLE_SECONDS = 8.0


def render(t, num_cells, keymap):
    hue = (t / CYCLE_SECONDS) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
    return bytes((int(r * 255), int(g * 255), int(b * 255))) * num_cells
