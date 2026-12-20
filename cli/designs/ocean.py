# SPDX-License-Identifier: GPL-2.0-only
"""Ocean gradient: deep abyss blue -> royal blue -> turquoise -> seafoam."""

NAME = "ocean"
DESCRIPTION = "Ocean depth gradient (deep blue / turquoise / seafoam)"

STOPS = [
    (0.00, (  2,  18,  72)),
    (0.40, (  0,  96, 196)),
    (0.75, (  0, 200, 210)),
    (1.00, (140, 250, 235)),
]


def render(t, num_cells, keymap):
    buf = bytearray(num_cells * 3)
    last = max(1, num_cells - 1)
    for i in range(num_cells):
        f = i / last
        for s in range(len(STOPS) - 1):
            p0, c0 = STOPS[s]
            p1, c1 = STOPS[s + 1]
            if p0 <= f <= p1:
                u = (f - p0) / max(1e-9, (p1 - p0))
                buf[i * 3 + 0] = int(c0[0] * (1.0 - u) + c1[0] * u)
                buf[i * 3 + 1] = int(c0[1] * (1.0 - u) + c1[1] * u)
                buf[i * 3 + 2] = int(c0[2] * (1.0 - u) + c1[2] * u)
                break
    return bytes(buf)
