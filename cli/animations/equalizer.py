# SPDX-License-Identifier: GPL-2.0-only
"""Equalizer: punchy per-column spectrum analyzer with gravity decay and peak-hold caps."""

import random

NAME = "equalizer"
DESCRIPTION = "Spectrum equalizer with fast beats, gravity fall, and peak-hold caps"
FPS = 30

COLOR = (0, 210, 255)
MID = (0, 255, 160)
PEAK = (255, 80, 140)
BASE = (4, 8, 16)
SUPPORTS_COLOR = True

_last_t = None
_bars: list[float] = []
_peaks: list[float] = []
_peak_hold: list[float] = []
_targets: list[float] = []
_beat_timer = 0.0


def set_color(rgb):
    global COLOR, MID, PEAK, BASE
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    COLOR = (r, g, b)
    MID = (min(255, int(r * 0.75 + 75)), min(255, int(g * 0.75 + 75)), min(255, int(b * 0.75 + 75)))
    PEAK = (min(255, int(r + (255 - r) * 0.65)), min(255, int(g + (255 - g) * 0.65)), min(255, int(b + (255 - b) * 0.65)))
    BASE = (max(0, r // 26), max(0, g // 26), max(0, b // 26))


def _cell_col_row(num_cells, keymap):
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
    out = []
    for cell in range(num_cells):
        if col_major:
            col = cell // rows
            row_idx = cell % rows  # 0 bottom .. rows-1 top
        else:
            col = cell % n_cols
            row_idx = (rows - 1) - (cell // n_cols)
        out.append((col, row_idx, rows, n_cols))
    return out


def _ensure_state(n_cols: int) -> None:
    global _bars, _peaks, _peak_hold, _targets
    if len(_bars) != n_cols:
        _bars = [random.uniform(0.15, 0.55) for _ in range(n_cols)]
        _peaks = list(_bars)
        _peak_hold = [0.2 for _ in range(n_cols)]
        _targets = list(_bars)


def render(t, num_cells, keymap):
    global _last_t, _beat_timer
    layout = _cell_col_row(num_cells, keymap)
    n_cols = layout[0][3] if layout else 1
    _ensure_state(n_cols)

    if _last_t is None or t < _last_t:
        dt = 1.0 / FPS
    else:
        dt = min(0.25, max(0.0, t - _last_t))
    _last_t = t

    # Trigger fresh rhythmic energy bursts across columns
    _beat_timer -= dt
    if _beat_timer <= 0.0:
        _beat_timer = random.uniform(0.12, 0.28)
        bass = random.uniform(0.45, 1.0)
        for c in range(n_cols):
            # Bass columns on left punch slightly higher, treble adds sparkle on right
            center_bias = 1.0 - 0.35 * abs((c / max(1, n_cols - 1)) - 0.35)
            spike = random.uniform(0.15, 1.0) * (0.6 + 0.4 * bass) * center_bias
            _targets[c] = max(_bars[c], min(1.0, spike))

    # Smooth fast rise, gravity fall, and lingering peak-hold dot
    for c in range(n_cols):
        if _bars[c] < _targets[c]:
            _bars[c] = min(_targets[c], _bars[c] + dt * 7.5)
        else:
            _targets[c] = max(0.08, _targets[c] - dt * 1.9)
            _bars[c] = max(0.08, _bars[c] - dt * 1.65)

        if _bars[c] >= _peaks[c]:
            _peaks[c] = _bars[c]
            _peak_hold[c] = 0.22
        elif _peak_hold[c] > 0.0:
            _peak_hold[c] = max(0.0, _peak_hold[c] - dt)
        else:
            _peaks[c] = max(_bars[c], _peaks[c] - dt * 0.78)

    buf = bytearray(num_cells * 3)
    cr, cg, cb = COLOR
    mr, mg, mb = MID
    pr, pg, pb = PEAK
    br, bg, bb = BASE

    for i, (col, row_idx, rows, _nc) in enumerate(layout):
        level = _bars[col] * rows
        peak_row = min(rows - 1, max(0, int(round(_peaks[col] * (rows - 1)))))
        row_norm = row_idx / max(1, rows - 1)
        if row_idx < level:
            # Smooth bottom -> mid -> top gradient along each active bar
            if row_norm < 0.65:
                u = row_norm / 0.65
                r = cr + (mr - cr) * u
                g = cg + (mg - cg) * u
                b = cb + (mb - cb) * u
            else:
                u = (row_norm - 0.65) / 0.35
                r = mr + (pr - mr) * u
                g = mg + (pg - mg) * u
                b = mb + (pb - mb) * u
            frac = min(1.0, max(0.28, level - row_idx))
            buf[i * 3 + 0] = min(255, int(br + (r - br) * frac))
            buf[i * 3 + 1] = min(255, int(bg + (g - bg) * frac))
            buf[i * 3 + 2] = min(255, int(bb + (b - bb) * frac))
        elif row_idx == peak_row and _peaks[col] > 0.22:
            # Crisp peak-hold cap hovering above the falling bar
            buf[i * 3 + 0] = pr
            buf[i * 3 + 1] = pg
            buf[i * 3 + 2] = pb
        else:
            buf[i * 3 + 0] = br
            buf[i * 3 + 1] = bg
            buf[i * 3 + 2] = bb
    return bytes(buf)
