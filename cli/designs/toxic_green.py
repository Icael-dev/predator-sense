# SPDX-License-Identifier: GPL-2.0-only
"""Toxic Green: dark emerald base with bright acid-green gaming keys."""

NAME = "toxic_green"
DESCRIPTION = "Dark emerald base with neon acid-green WASD, arrows & action keys"

BASE = (6, 28, 10)
ACCENT = (57, 255, 20)
HIGHLIGHT = (190, 255, 160)
PRIMARY_KEYS = ("w", "a", "s", "d", "up", "down", "left", "right", "space")
SPECIAL_KEYS = ("predator", "esc", "return", "enter")


def render(t, num_cells, keymap):
    buf = bytearray(BASE) * num_cells
    keys = keymap.get("keys", {}) if isinstance(keymap, dict) else {}
    lower_map = {str(k).lower(): int(v) for k, v in keys.items()}

    for name in PRIMARY_KEYS:
        idx = lower_map.get(name)
        if idx is not None and 0 <= idx < num_cells:
            buf[idx * 3 : idx * 3 + 3] = bytes(ACCENT)
    for name in SPECIAL_KEYS:
        idx = lower_map.get(name)
        if idx is not None and 0 <= idx < num_cells:
            buf[idx * 3 : idx * 3 + 3] = bytes(HIGHLIGHT)
    return bytes(buf)
