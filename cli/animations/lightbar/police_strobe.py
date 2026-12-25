# SPDX-License-Identifier: GPL-2.0-only
"""Alternating red / blue strobe flashes across the rear lightbar."""

NAME = "police_strobe"
DESCRIPTION = "alternating red and blue emergency strobe flashes"
FPS = 10
PERIOD_S = 0.8


def step(t: float) -> dict:
    p = (t % PERIOD_S) / PERIOD_S
    if p < 0.18 or 0.24 <= p < 0.40:
        return {"mode": "static", "color": "ff0022", "brightness": 255}
    if 0.50 <= p < 0.68 or 0.74 <= p < 0.90:
        return {"mode": "static", "color": "0066ff", "brightness": 255}
    return {"mode": "static", "color": "000000", "brightness": 0}
