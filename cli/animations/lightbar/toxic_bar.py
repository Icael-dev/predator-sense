# SPDX-License-Identifier: GPL-2.0-only
"""Toxic Bar: vivid acid green and electric lime pulse with dark drop-outs."""

import math

NAME = "toxic_bar"
DESCRIPTION = "acid green / electric lime pulse with dark drop-outs"
FPS = 12
PERIOD_S = 1.8


def step(t: float) -> dict:
    p = (t % PERIOD_S) / PERIOD_S
    if p > 0.84:
        return {"mode": "static", "color": "000000", "brightness": 0}
    u = 0.5 + 0.5 * math.sin(p / 0.84 * 2.0 * math.pi)
    r = int(20 + 135 * u)
    g = int(200 + 55 * u)
    b = int(0 + 18 * u)
    return {"mode": "static", "color": f"{r:02x}{g:02x}{b:02x}", "brightness": int(80 + 175 * u)}
