# SPDX-License-Identifier: GPL-2.0-only
"""Wave Bar: smooth rolling brightness crest across the rear lightbar."""

import math

NAME = "wave_bar"
DESCRIPTION = "smooth rolling brightness wave on the rear lightbar (speed & color)"
FPS = 12
PERIOD_S = 2.6
SUPPORTS_COLOR = True
COLOR = "00b0ff"


def set_color(rgb):
    global COLOR
    COLOR = f"{int(rgb[0]):02x}{int(rgb[1]):02x}{int(rgb[2]):02x}"


def step(t: float) -> dict:
    u = (t % PERIOD_S) / PERIOD_S
    crest = (0.5 + 0.5 * math.sin(u * 2.0 * math.pi)) ** 1.8
    bright = int(28 + 227 * crest)
    return {"mode": "static", "color": COLOR, "brightness": bright}
