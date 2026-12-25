# SPDX-License-Identifier: GPL-2.0-only
"""Breathing Bar: smooth single-color inhale/exhale fade on the rear lightbar."""

import math

NAME = "breathing_bar"
DESCRIPTION = "smooth breathing fade on the rear lightbar (speed-adjustable)"
FPS = 12
PERIOD_S = 3.2


def step(t: float) -> dict:
    wave = 0.5 - 0.5 * math.cos((t % PERIOD_S) / PERIOD_S * 2.0 * math.pi)
    bright = int(16 + 239 * (wave ** 1.35))
    return {"mode": "static", "color": "00c8ff", "brightness": bright}
