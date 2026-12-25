# SPDX-License-Identifier: GPL-2.0-only
"""Lightning: dim cool background with occasional bright flashes."""

import random

NAME = "lightning"
DESCRIPTION = "Dim cool background; occasional bright multi-key flashes"
FPS = 30

STRIKE_CHANCE = 0.06      # per frame, chance to spawn a new strike
STRIKE_CELLS  = (3, 12)   # how many cells light up per strike
STRIKE_FRAMES = (2, 6)    # how long a struck cell stays bright
BASE  = (5, 5, 18)
BOLT  = (235, 235, 255)
SUPPORTS_COLOR = True


def set_color(rgb):
    global BOLT, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    BOLT = (min(255, int(r + (255 - r) * 0.45)),
            min(255, int(g + (255 - g) * 0.45)),
            min(255, int(b + (255 - b) * 0.45)))
    BASE = (max(0, r // 16), max(0, g // 16), max(0, b // 16))

_active: list[list[float]] = []   # [cell_idx, remaining_seconds]
_last_t: float | None = None


def render(t, num_cells, keymap):
    global _last_t
    if _last_t is None or t < _last_t:
        dt = 1.0 / FPS
    else:
        dt = min(0.5, max(0.0, t - _last_t))
    _last_t = t

    strike_prob = min(1.0, STRIKE_CHANCE * dt * FPS)
    if random.random() < strike_prob:
        k = random.randint(*STRIKE_CELLS)
        for c in random.sample(range(num_cells), k=min(k, num_cells)):
            dur = random.randint(*STRIKE_FRAMES) / float(FPS)
            _active.append([float(c), dur])

    buf = bytearray(BASE) * num_cells
    surviving: list[list[float]] = []
    for entry in _active:
        c = int(entry[0])
        n = entry[1]
        if n <= 0.0:
            continue
        buf[c * 3 + 0] = BOLT[0]
        buf[c * 3 + 1] = BOLT[1]
        buf[c * 3 + 2] = BOLT[2]
        entry[1] = n - dt
        if entry[1] > 0.0:
            surviving.append(entry)
    _active[:] = surviving
    return bytes(buf)
