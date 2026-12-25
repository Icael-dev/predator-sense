# SPDX-License-Identifier: GPL-2.0-only
"""Starter template for custom rear lightbar animations.

Copy this file to ~/.config/predatorsense/animations/lightbar/<your_name>.py,
edit NAME, DESCRIPTION, FPS, and step(t), then run:

    predatorsense lightbar anim <your_name>
"""

import math

NAME = "custom_template"
DESCRIPTION = "Starter template for custom lightbar animations"
FPS = 8
PERIOD_S = 6.0


def step(t: float) -> dict:
    """Return a dict with any subset of: mode, brightness (0..255), speed (0..255), color ('RRGGBB')."""
    wave = 0.5 + 0.5 * math.sin((t % PERIOD_S) / PERIOD_S * 2.0 * math.pi)
    bright = int(60 + 195 * wave)
    return {
        "mode": "static",
        "color": "00d4ff",
        "brightness": bright,
    }
