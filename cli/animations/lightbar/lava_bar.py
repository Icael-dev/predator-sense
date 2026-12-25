# SPDX-License-Identifier: GPL-2.0-only
"""Lava Bar: warm glowing magma pulse (crimson / orange / amber)."""

import math

NAME = "lava_bar"
DESCRIPTION = "warm glowing magma pulse across the rear bar"
FPS = 10
PERIOD_S = 8.0

STOPS = [
    (0.00, (120,  10,   2)),
    (0.45, (255,  65,   0)),
    (0.75, (255, 175,  20)),
    (1.00, (120,  10,   2)),
]


def _sample(f: float) -> tuple[int, int, int]:
    f = f % 1.0
    for i in range(len(STOPS) - 1):
        p0, c0 = STOPS[i]
        p1, c1 = STOPS[i + 1]
        if p0 <= f <= p1:
            u = (f - p0) / max(1e-9, p1 - p0)
            return (
                int(c0[0] * (1.0 - u) + c1[0] * u),
                int(c0[1] * (1.0 - u) + c1[1] * u),
                int(c0[2] * (1.0 - u) + c1[2] * u),
            )
    return STOPS[0][1]


def step(t: float) -> dict:
    r, g, b = _sample((t % PERIOD_S) / PERIOD_S)
    bright = int(100 + 155 * (0.5 + 0.5 * math.sin(t * 1.9)))
    return {"mode": "static", "color": f"{r:02x}{g:02x}{b:02x}", "brightness": bright}
