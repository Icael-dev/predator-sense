# SPDX-License-Identifier: GPL-2.0-only
"""Aurora Bar: smooth northern lights fade across the rear lightbar."""

NAME = "aurora_bar"
DESCRIPTION = "smooth northern lights fade (emerald / cyan / violet)"
FPS = 8
PERIOD_S = 14.0

STOPS = [
    (0.00, ( 12, 180, 120)),
    (0.34, (  0, 210, 255)),
    (0.68, (145,  45, 240)),
    (1.00, ( 12, 180, 120)),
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
    return {"mode": "static", "color": f"{r:02x}{g:02x}{b:02x}"}
