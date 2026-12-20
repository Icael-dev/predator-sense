# SPDX-License-Identifier: GPL-2.0-only
"""Ocean Wave: rolling turquoise swells across a deep blue base."""

import math

NAME = "ocean_wave"
DESCRIPTION = "Rolling turquoise ocean waves over deep blue"
FPS = 24

DEEP = (0, 20, 72)
MID = (0, 128, 210)
FOAM = (150, 250, 245)


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    last = max(1, num_cells - 1)
    for i in range(num_cells):
        x = i / last
        w1 = 0.5 + 0.5 * math.sin(x * 2.0 * math.pi * 1.5 - t * 2.1)
        w2 = 0.5 + 0.5 * math.sin(x * 2.0 * math.pi * 0.7 + t * 1.1)
        v = 0.65 * w1 + 0.35 * w2
        if v < 0.70:
            u = v / 0.70
            r = DEEP[0] * (1.0 - u) + MID[0] * u
            g = DEEP[1] * (1.0 - u) + MID[1] * u
            b = DEEP[2] * (1.0 - u) + MID[2] * u
        else:
            u = (v - 0.70) / 0.30
            r = MID[0] * (1.0 - u) + FOAM[0] * u
            g = MID[1] * (1.0 - u) + FOAM[1] * u
            b = MID[2] * (1.0 - u) + FOAM[2] * u
        buf[i * 3 + 0] = int(r)
        buf[i * 3 + 1] = int(g)
        buf[i * 3 + 2] = int(b)
    return bytes(buf)
