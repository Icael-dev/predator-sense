# SPDX-License-Identifier: GPL-2.0-only
"""Heartbeat: double-beat crimson brightness pulse on the rear lightbar."""

import math

NAME = "heartbeat_bar"
DESCRIPTION = "double-beat crimson pulse on the rear lightbar"
FPS = 12
PERIOD_S = 1.4


def step(t: float) -> dict:
    p = (t % PERIOD_S) / PERIOD_S
    b1 = math.exp(-((p - 0.14) / 0.055) ** 2)
    b2 = 0.72 * math.exp(-((p - 0.30) / 0.065) ** 2)
    level = min(1.0, max(b1, b2))
    bright = int(28 + 227 * level)
    return {
        "mode": "static",
        "color": "ff1230",
        "brightness": bright,
    }
