# SPDX-License-Identifier: GPL-2.0-only
"""Warm sunset color rotation (orange -> rose -> violet -> amber)."""

NAME = "sunset_cycle"
DESCRIPTION = "warm sunset fade across orange, rose, violet, and amber"
FPS = 8
PERIOD_S = 14.0

STOPS = [
    (0.00, (255, 110,   0)),
    (0.32, (255,  45, 105)),
    (0.66, (145,  35, 210)),
    (1.00, (255, 110,   0)),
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
    return {
        "mode": "static",
        "color": f"{r:02x}{g:02x}{b:02x}",
    }
