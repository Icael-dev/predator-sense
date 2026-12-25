# SPDX-License-Identifier: GPL-2.0-only
"""Heartbeat: double-beat brightness pulse on the rear lightbar."""

import math

NAME = "heartbeat_bar"
DESCRIPTION = "double-beat pulse on the rear lightbar (speed & color adjustable)"
FPS = 12
PERIOD_S = 1.4
SUPPORTS_COLOR = True
COLOR = "ff1230"


def set_color(rgb):
    global COLOR
    COLOR = f"{int(rgb[0]):02x}{int(rgb[1]):02x}{int(rgb[2]):02x}"


def step(t: float) -> dict:
    p = (t % PERIOD_S) / PERIOD_S
    b1 = math.exp(-((p - 0.14) / 0.055) ** 2)
    b2 = 0.72 * math.exp(-((p - 0.30) / 0.065) ** 2)
    level = min(1.0, max(b1, b2))
    bright = int(28 + 227 * level)
    return {
        "mode": "static",
        "color": COLOR,
        "brightness": bright,
    }
