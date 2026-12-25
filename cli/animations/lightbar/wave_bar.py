# SPDX-License-Identifier: GPL-2.0-only
"""Wave Bar: smooth rolling brightness crest across the rear lightbar."""

import math

NAME = "wave_bar"
DESCRIPTION = "smooth rolling brightness wave on the rear lightbar"
FPS = 12
PERIOD_S = 2.6


def step(t: float) -> dict:
    u = (t % PERIOD_S) / PERIOD_S
    crest = (0.5 + 0.5 * math.sin(u * 2.0 * math.pi)) ** 1.8
    bright = int(28 + 227 * crest)
    return {"mode": "static", "color": "00b0ff", "brightness": bright}
