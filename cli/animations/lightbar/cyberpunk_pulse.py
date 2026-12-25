# SPDX-License-Identifier: GPL-2.0-only
"""Smooth cyberpunk pulse blending electric cyan, violet, and magenta."""

import math

NAME = "cyberpunk_pulse"
DESCRIPTION = "smooth cyan / violet / magenta pulse across the rear bar"
FPS = 10
PERIOD_S = 6.0

STOPS = [
    (0.00, (  0, 235, 255)),
    (0.35, (120,  40, 255)),
    (0.70, (255,   0, 175)),
    (1.00, (  0, 235, 255)),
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
    bright = int(120 + 135 * (0.5 + 0.5 * math.sin(t * 2.2)))
    return {
        "mode": "static",
        "color": f"{r:02x}{g:02x}{b:02x}",
        "brightness": bright,
    }
