# SPDX-License-Identifier: GPL-2.0-only
"""Ice Bar: crisp glacier white, cyan, and deep arctic blue shimmer."""

import math

NAME = "ice_bar"
DESCRIPTION = "crisp glacier white / cyan / deep blue shimmer"
FPS = 10
PERIOD_S = 4.0


def step(t: float) -> dict:
    u = 0.5 + 0.5 * math.sin((t % PERIOD_S) / PERIOD_S * 2.0 * math.pi)
    r = int(15 + 195 * u)
    g = int(120 + 135 * u)
    b = 255
    return {"mode": "static", "color": f"{r:02x}{g:02x}{b:02x}", "brightness": int(90 + 165 * u)}
