# SPDX-License-Identifier: GPL-2.0-only
"""Scanner: Cylon / Knight Rider red beam sweeping back and forth."""

import math

NAME = "scanner"
DESCRIPTION = "Sweeping red scanner beam bouncing back and forth"
FPS = 30

COLOR = (255, 24, 32)
BASE = (12, 0, 2)
SPEED = 0.55      # full round-trips per second
WIDTH = 0.14      # beam half-width (fraction of keyboard)


def render(t, num_cells, keymap):
    head = 0.5 + 0.5 * math.sin(t * SPEED * 2.0 * math.pi)
    last = max(1, num_cells - 1)
    buf = bytearray(num_cells * 3)
    for i in range(num_cells):
        d = abs((i / last) - head)
        f = max(0.0, 1.0 - d / WIDTH) ** 2.2
        buf[i * 3 + 0] = int(BASE[0] * (1.0 - f) + COLOR[0] * f)
        buf[i * 3 + 1] = int(BASE[1] * (1.0 - f) + COLOR[1] * f)
        buf[i * 3 + 2] = int(BASE[2] * (1.0 - f) + COLOR[2] * f)
    return bytes(buf)
