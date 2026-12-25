# SPDX-License-Identifier: GPL-2.0-only
"""Strobe Bar: crisp high-contrast strobe flashes on the rear lightbar."""

NAME = "strobe_bar"
DESCRIPTION = "crisp strobe flashes on the rear lightbar (speed & color adjustable)"
FPS = 15
PERIOD_S = 0.8
SUPPORTS_COLOR = True
COLOR = "ffffff"


def set_color(rgb):
    global COLOR
    COLOR = f"{int(rgb[0]):02x}{int(rgb[1]):02x}{int(rgb[2]):02x}"


def step(t: float) -> dict:
    p = (t % PERIOD_S) / PERIOD_S
    on = p < 0.16 or 0.28 <= p < 0.44
    return {
        "mode": "static",
        "color": COLOR if on else "000000",
        "brightness": 255 if on else 0,
    }
