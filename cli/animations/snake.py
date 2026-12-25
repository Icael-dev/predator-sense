# SPDX-License-Identifier: GPL-2.0-only
"""Snake: serpentine glowing ribbon traveling row-by-row with a fading tail."""

NAME = "snake"
DESCRIPTION = "Serpentine glowing ribbon traveling row-by-row"
FPS = 30

COLOR = (255, 110, 0)
BASE = (10, 5, 2)
CYCLE_SECONDS = 3.2
TAIL_LEN = 0.24
SUPPORTS_COLOR = True


def set_color(rgb):
    global COLOR, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    BASE = (max(0, r // 22), max(0, g // 22), max(0, b // 22))


def _cell_xy(num_cells, keymap):
    keys = keymap.get("keys", {}) if isinstance(keymap, dict) else {}
    comment = str(keymap.get("_comment", "")) if isinstance(keymap, dict) else ""
    col_major = (
        keymap.get("cell_order") == "column-major-bottom-up"
        or "cell = col * 6 + row" in comment
        or (
            keys.get("Ctrl") == 0
            and keys.get("LShift") == 1
            and keys.get("CapsLock") == 2
            and keys.get("Tab") == 3
            and keys.get("Esc") == 5
        )
    )
    rows = 6 if col_major else min(6, max(1, num_cells))
    n_cols = max(1, (num_cells + rows - 1) // rows)
    dx = max(1, n_cols - 1)
    coords = []
    for cell in range(num_cells):
        if col_major:
            col = cell // rows
            row = (rows - 1) - (cell % rows)
        else:
            col = cell % n_cols
            row = cell // n_cols
        coords.append((col / dx, row, rows))
    return coords


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    cr, cg, cb = COLOR
    br, bg, bb = BASE
    head = (t / CYCLE_SECONDS) % 1.0
    for i, (nx, row, rows) in enumerate(_cell_xy(num_cells, keymap)):
        pos_x = nx if row % 2 == 0 else (1.0 - nx)
        lin = (row + pos_x) / float(max(1, rows))
        delta = (head - lin) % 1.0
        trail = (max(0.0, 1.0 - delta / TAIL_LEN) ** 1.5) if delta < TAIL_LEN else 0.0
        hot = 1.0 if delta < 0.025 else 0.0
        buf[i * 3 + 0] = min(255, int(br + (cr - br) * trail + 60 * hot))
        buf[i * 3 + 1] = min(255, int(bg + (cg - bg) * trail + 60 * hot))
        buf[i * 3 + 2] = min(255, int(bb + (cb - bb) * trail + 60 * hot))
    return bytes(buf)
