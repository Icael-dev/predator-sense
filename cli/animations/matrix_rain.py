# SPDX-License-Identifier: GPL-2.0-only
"""Matrix-style green rain falling down columns in the detected cell grid.

Each column has its own drop. The drop's head is the bright white-green
leading edge; a fading green trail follows behind it. When the head
passes the bottom row by TRAIL_LENGTH cells, the drop is retired and a
new one spawns on that column after a short delay.

Grid dimensions and cell order come from the matching keymap when available.
Without layout metadata, the effect uses a generic grid and does not imply a
physical key arrangement.
"""

import random

NAME = "matrix_rain"
DESCRIPTION = "Green rain pouring top-to-bottom along keyboard columns"
FPS = 20

DROP_SPEED   = 5.5    # rows per second
TRAIL_LENGTH = 4      # cells of trail behind the head
SPAWN_PROB   = 0.05   # per empty column per frame
HEAD_COLOR   = (180, 255, 180)
TRAIL_COLOR  = (  0, 220,   0)
SUPPORTS_COLOR = True


def set_color(rgb):
    global HEAD_COLOR, TRAIL_COLOR
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    TRAIL_COLOR = (r, g, b)
    HEAD_COLOR = (
        min(255, int(r + (255 - r) * 0.65)),
        min(255, int(g + (255 - g) * 0.65)),
        min(255, int(b + (255 - b) * 0.65)),
    )

_drops: dict[int, float] = {}   # col_idx -> head position (0 = top row, increasing downward)
_last_t: list[float | None] = [None]


def _column_layout(num_cells: int, keymap: dict
                   ) -> tuple[list[list[int | None]], int]:
    """Group cells into columns using keymap metadata or detected vertical layout."""
    if num_cells <= 0:
        return [], 1

    keys = keymap.get("keys", {}) if isinstance(keymap, dict) else {}
    comment = str(keymap.get("_comment", "")) if isinstance(keymap, dict) else ""
    inferred_col_major_bottom_up = (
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
    default_rows = 6 if inferred_col_major_bottom_up else min(8, num_cells)
    rows = max(1, min(int(keymap.get("rows", default_rows)), num_cells))
    n_cols = (num_cells + rows - 1) // rows
    out: list[list[int | None]] = [[None] * rows for _ in range(n_cols)]
    if inferred_col_major_bottom_up:
        for cell in range(num_cells):
            col = cell // rows
            row = rows - 1 - (cell % rows)
            out[col][row] = cell
    else:
        for cell in range(num_cells):
            row, col = divmod(cell, n_cols)
            out[col][row] = cell
    return out, rows


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    cols, rows = _column_layout(num_cells, keymap)
    n_cols = len(cols)

    # Seed initial drops on first frame so frame 0 is immediately visible.
    if _last_t[0] is None and n_cols > 0:
        _drops.clear()
        for col_idx in range(n_cols):
            if random.random() < 0.35:
                _drops[col_idx] = random.uniform(0.0, float(rows))

    # Frame delta. Reset cleanly if the animator was paused
    # (wake-on-keypress resume drops `last_tick` so `t` jumps forward).
    last = _last_t[0]
    dt = (t - last) if last is not None else 0.0
    _last_t[0] = t
    if dt < 0 or dt > 1.0:
        dt = 1.0 / FPS

    # Spawn new drops on idle columns.
    for col_idx in range(n_cols):
        if col_idx not in _drops and random.random() < SPAWN_PROB:
            # Start just above the top row so the head fades in cleanly.
            _drops[col_idx] = -1.0

    # Advance and render.
    retired: list[int] = []
    for col_idx, pos in list(_drops.items()):
        pos += DROP_SPEED * dt
        _drops[col_idx] = pos

        # head_row floor; head + trail occupy [head, head-TRAIL_LENGTH]
        head_row = int(pos)
        for i in range(TRAIL_LENGTH + 1):     # 0 = head, 1..N = trail
            row = head_row - i
            if not (0 <= row < rows):
                continue
            cell = cols[col_idx][row]
            if cell is None or not (0 <= cell < num_cells):
                continue
            if i == 0:
                r, g, b = HEAD_COLOR
            else:
                f = 1.0 - i / (TRAIL_LENGTH + 1)
                r = int(TRAIL_COLOR[0] * f)
                g = int(TRAIL_COLOR[1] * f)
                b = int(TRAIL_COLOR[2] * f)
            buf[cell * 3 + 0] = r
            buf[cell * 3 + 1] = g
            buf[cell * 3 + 2] = b

        # Retire once head + trail are entirely off the bottom edge.
        if pos - TRAIL_LENGTH > rows:
            retired.append(col_idx)
    for col_idx in retired:
        del _drops[col_idx]

    return bytes(buf)
