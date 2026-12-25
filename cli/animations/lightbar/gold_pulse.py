# SPDX-License-Identifier: GPL-2.0-only
"""Gold Pulse: warm metallic gold and amber breathing pulse."""

import math

NAME = "gold_pulse"
DESCRIPTION = "warm metallic gold and amber breathing pulse"
FPS = 10
PERIOD_S = 3.2


def step(t: float) -> dict:
    u = 0.5 - 0.5 * math.cos((t % PERIOD_S) / PERIOD_S * 2.0 * math.pi)
    r = 255
    g = int(130 + 95 * u)
    b = int(0 + 48 * u)
    return {"mode": "static", "color": f"{r:02x}{g:02x}{b:02x}", "brightness": int(45 + 210 * u)}
