# SPDX-License-Identifier: GPL-2.0-only
"""Ocean Bar: calm deep-blue to turquoise tide across the rear lightbar."""

import math

NAME = "ocean_bar"
DESCRIPTION = "calm deep-blue to turquoise wave across the rear bar"
FPS = 8
PERIOD_S = 10.0


def step(t: float) -> dict:
    u = 0.5 + 0.5 * math.sin((t % PERIOD_S) / PERIOD_S * 2.0 * math.pi)
    r = int(0 + 20 * u)
    g = int(45 + 195 * u)
    b = int(155 + 100 * u)
    bright = int(110 + 135 * (0.5 + 0.5 * math.cos(t * 1.4)))
    return {"mode": "static", "color": f"{r:02x}{g:02x}{b:02x}", "brightness": bright}
