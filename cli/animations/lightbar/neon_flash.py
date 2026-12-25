# SPDX-License-Identifier: GPL-2.0-only
"""Neon Flash: crisp rotating neon palette flashes across the rear bar."""

NAME = "neon_flash"
DESCRIPTION = "crisp rotating neon color flashes on the rear lightbar"
FPS = 10
PERIOD_S = 2.4

COLORS = ("00e5ff", "ff00aa", "7cff00", "ffaa00", "8c52ff", "ff1e42")


def step(t: float) -> dict:
    idx = int((t / (PERIOD_S / len(COLORS)))) % len(COLORS)
    phase = (t % (PERIOD_S / len(COLORS))) / (PERIOD_S / len(COLORS))
    bright = 255 if phase < 0.65 else 60
    return {"mode": "static", "color": COLORS[idx], "brightness": bright}
