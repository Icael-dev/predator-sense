# SPDX-License-Identifier: GPL-2.0-only
"""Fire Bar: lively campfire flicker with red/orange/yellow peaks and dark dips."""

import random

NAME = "fire_bar"
DESCRIPTION = "vivid campfire flicker (red / orange / yellow / dark dips)"
FPS = 12

_level = 0.55


def step(t: float) -> dict:
    global _level
    _level = max(0.05, min(1.0, _level * 0.68 + random.random() * 0.48))
    if _level > 0.78:
        col = "ffdd44"
    elif _level > 0.48:
        col = "ff6600"
    else:
        col = "cc1800"
    return {"mode": "static", "color": col, "brightness": int(35 + 220 * _level)}
