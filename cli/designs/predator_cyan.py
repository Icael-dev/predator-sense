# SPDX-License-Identifier: GPL-2.0-only
"""Predator Cyan: dark ice-blue base with glowing cyan WASD/arrows/Predator key."""

NAME = "predator_cyan"
DESCRIPTION = "Predator ice-blue base with bright cyan WASD, arrows & Predator key"

BASE = (0, 26, 46)
ACCENT = (0, 225, 255)
HIGHLIGHT = (180, 250, 255)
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
