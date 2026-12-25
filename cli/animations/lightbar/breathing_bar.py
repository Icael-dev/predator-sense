# SPDX-License-Identifier: GPL-2.0-only
"""Breathing Bar: smooth single-color inhale/exhale fade on the rear lightbar."""

import math

NAME = "breathing_bar"
DESCRIPTION = "smooth breathing fade on the rear lightbar (speed & color adjustable)"
FPS = 12
PERIOD_S = 3.2
SUPPORTS_COLOR = True
COLOR = "00c8ff"


def set_color(rgb):
    global COLOR
    COLOR = f"{int(rgb[0]):02x}{int(rgb[1]):02x}{int(rgb[2]):02x}"


def step(t: float) -> dict:
    wave = 0.5 - 0.5 * math.cos((t % PERIOD_S) / PERIOD_S * 2.0 * math.pi)
    bright = int(16 + 239 * (wave ** 1.35))
    return {"mode": "static", "color": COLOR, "brightness": bright}
