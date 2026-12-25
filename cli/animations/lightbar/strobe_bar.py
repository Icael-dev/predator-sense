# SPDX-License-Identifier: GPL-2.0-only
"""Strobe Bar: crisp high-contrast strobe flashes on the rear lightbar."""

NAME = "strobe_bar"
DESCRIPTION = "crisp strobe flashes on the rear lightbar (speed-adjustable)"
FPS = 15
PERIOD_S = 0.8


def step(t: float) -> dict:
    p = (t % PERIOD_S) / PERIOD_S
    on = p < 0.16 or 0.28 <= p < 0.44
    return {
        "mode": "static",
        "color": "ffffff" if on else "000000",
        "brightness": 255 if on else 0,
    }
