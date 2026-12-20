# SPDX-License-Identifier: GPL-2.0-only
"""Smoothly drifting gradient wave between COLOR_A and COLOR_B."""

import math

NAME = "gradient"
DESCRIPTION = "Drifting red <-> blue gradient wave across the keyboard"
FPS = 20

COLOR_A = (255, 20, 40)
COLOR_B = (0, 140, 255)
SPEED   = 0.35   # full cycles per second


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    last = max(1, num_cells - 1)
    for i in range(num_cells):
        phase = (i / last) * math.pi * 2.0 - t * SPEED * math.pi * 2.0
        f = 0.5 + 0.5 * math.sin(phase)
        buf[i * 3 + 0] = int(COLOR_A[0] * (1.0 - f) + COLOR_B[0] * f)
        buf[i * 3 + 1] = int(COLOR_A[1] * (1.0 - f) + COLOR_B[1] * f)
        buf[i * 3 + 2] = int(COLOR_A[2] * (1.0 - f) + COLOR_B[2] * f)
    return bytes(buf)
