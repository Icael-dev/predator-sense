# SPDX-License-Identifier: GPL-2.0-only
"""RGB Blackout: vivid primary colors separated by crisp dark blackouts."""

NAME = "rgb_blackout"
DESCRIPTION = "vivid red/green/blue/cyan/magenta flashes with crisp blackouts"
FPS = 12
STEP_S = 0.45

COLORS = ("ff0030", "00ff66", "0088ff", "00e5ff", "ff00d4", "ffcc00")


def step(t: float) -> dict:
    idx = int(t / STEP_S) % len(COLORS)
    phase = (t % STEP_S) / STEP_S
    if phase < 0.62:
        return {"mode": "static", "color": COLORS[idx], "brightness": 255}
    return {"mode": "static", "color": "000000", "brightness": 0}
