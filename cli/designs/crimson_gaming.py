# SPDX-License-Identifier: GPL-2.0-only
"""Crimson Gaming: dark obsidian red base with glowing crimson gaming cluster."""

NAME = "crimson_gaming"
DESCRIPTION = "Dark red base with bright crimson WASD, modifiers & crisp white accents"

BASE = (36, 4, 8)
ACCENT = (255, 24, 52)
HIGHLIGHT = (245, 235, 238)
PRIMARY_KEYS = ("w", "a", "s", "d", "up", "down", "left", "right", "space", "lshift", "ctrl")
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
