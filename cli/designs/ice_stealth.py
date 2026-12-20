# SPDX-License-Identifier: GPL-2.0-only
"""Ice Stealth: low-glare slate blue base with crisp ice-white key accents."""

NAME = "ice_stealth"
DESCRIPTION = "Low-glare slate blue base with crisp ice-white accents for night typing"

BASE = (26, 42, 58)
ACCENT = (165, 218, 255)
HIGHLIGHT = (235, 246, 255)
PRIMARY_KEYS = ("up", "down", "left", "right", "space")
SPECIAL_KEYS = ("predator", "esc", "return", "enter", "backspace")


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
