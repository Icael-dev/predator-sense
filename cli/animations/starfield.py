# SPDX-License-Identifier: GPL-2.0-only
"""Starfield: gentle blue-white twinkling stars over a deep night sky."""

import math

NAME = "starfield"
DESCRIPTION = "Soft blue-white twinkling stars on a deep night sky"
FPS = 24

BASE = (4, 8, 22)
STAR = (205, 232, 255)


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    for i in range(num_cells):
        # Deterministic per-cell phase & rate so no global state is required.
        freq = 0.9 + ((i * 37) % 13) * 0.14
        phase = (i * 2.399963) % (2.0 * math.pi)
        twinkle = 0.5 + 0.5 * math.sin(t * freq + phase)
        spark = twinkle ** 7
        buf[i * 3 + 0] = int(BASE[0] * (1.0 - spark) + STAR[0] * spark)
        buf[i * 3 + 1] = int(BASE[1] * (1.0 - spark) + STAR[1] * spark)
        buf[i * 3 + 2] = int(BASE[2] * (1.0 - spark) + STAR[2] * spark)
    return bytes(buf)
