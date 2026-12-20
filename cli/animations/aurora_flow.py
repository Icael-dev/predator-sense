# SPDX-License-Identifier: GPL-2.0-only
"""Aurora Flow: gently drifting northern lights ribbons (emerald / cyan / violet)."""

import math

NAME = "aurora_flow"
DESCRIPTION = "Drifting northern lights ribbons (emerald / cyan / violet)"
FPS = 24

STOPS = [
    (0.00, ( 10,  70,  40)),
    (0.30, ( 20, 235, 145)),
    (0.60, ( 30, 150, 255)),
    (0.85, (145,  40, 235)),
    (1.00, ( 10,  70,  40)),
]


def _sample(f):
    f = f % 1.0
    for s in range(len(STOPS) - 1):
        p0, c0 = STOPS[s]
        p1, c1 = STOPS[s + 1]
        if p0 <= f <= p1:
            u = (f - p0) / max(1e-9, (p1 - p0))
            return (
                c0[0] * (1.0 - u) + c1[0] * u,
                c0[1] * (1.0 - u) + c1[1] * u,
                c0[2] * (1.0 - u) + c1[2] * u,
            )
    return STOPS[0][1]


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    last = max(1, num_cells - 1)
    for i in range(num_cells):
        x = i / last
        drift = x * 0.85 + t * 0.14 + 0.12 * math.sin(x * 5.0 - t * 0.9)
        r, g, b = _sample(drift)
        shimmer = 0.72 + 0.28 * math.sin(x * 9.0 + t * 1.4)
        buf[i * 3 + 0] = int(r * shimmer)
        buf[i * 3 + 1] = int(g * shimmer)
        buf[i * 3 + 2] = int(b * shimmer)
    return bytes(buf)
