# SPDX-License-Identifier: GPL-2.0-only
"""Club Strobe: energetic multicolor double-flashes with sharp black gaps."""

NAME = "club_strobe"
DESCRIPTION = "high-energy multicolor double-flashes with sharp blackouts"
FPS = 15
STEP_S = 0.50

COLORS = ("ff00aa", "00f0ff", "a8ff00", "ff9900", "8c52ff", "ff1e42")


def step(t: float) -> dict:
    idx = int(t / STEP_S) % len(COLORS)
    p = (t % STEP_S) / STEP_S
    if p < 0.16 or 0.28 <= p < 0.44:
        return {"mode": "static", "color": COLORS[idx], "brightness": 255}
    return {"mode": "static", "color": "000000", "brightness": 0}
