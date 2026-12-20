# SPDX-License-Identifier: GPL-2.0-only
"""PredatorSense × predator-sense2 dark faceted theme with dynamic mode accents."""
from __future__ import annotations

# Accent palettes matching predator-sense2/src/ui/brand_theme.rs
PROFILE_ACCENTS: dict[str, dict[str, str]] = {
    "default": {
        "hex": "#00cce6",
        "dark": "#008899",
        "rgb": "0, 204, 230",
        "bright": "#00e6ff",
    },
    "quiet": {
        "hex": "#56f2ce",
        "dark": "#39a189",
        "rgb": "86, 242, 206",
        "bright": "#6ff4d5",
    },
    "low-power": {
        "hex": "#6fcf52",
        "dark": "#4a8a37",
        "rgb": "111, 207, 82",
        "bright": "#80ee5e",
    },
    "balanced": {
        "hex": "#148bf9",
        "dark": "#0d5da6",
        "rgb": "20, 139, 249",
        "bright": "#379cfa",
    },
    "balanced-performance": {
        "hex": "#fa6616",
        "dark": "#a7440f",
        "rgb": "250, 102, 22",
        "bright": "#ff8542",
    },
    "performance": {
        "hex": "#fd164c",
        "dark": "#a80f33",
        "rgb": "253, 22, 76",
        "bright": "#ff4570",
    },
}


def accent_hex_for(profile: str | None) -> str:
    return PROFILE_ACCENTS.get(profile or "default", PROFILE_ACCENTS["default"])["hex"]


def accent_rgb_tuple(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.8, 0.9)
    try:
        return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
    except ValueError:
        return (0.0, 0.8, 0.9)


_BASE_CSS = """
window.ps-window {
    background-color: #06090e;
    color: #e6ecf5;
}

headerbar.ps-headerbar {
    background-color: #070b11;
    border-bottom: 1px solid rgba(148, 163, 184, 0.10);
    box-shadow: none;
    min-height: 46px;
}

.ps-brand-bar {
    font-size: 14px;
    font-weight: 800;
    letter-spacing: 0.20em;
    color: #f8fafc;
}

.ps-header-pred {
    font-size: 14px;
    font-weight: 800;
    color: #f8fafc;
}

.ps-header-sense {
    font-size: 14px;
    font-weight: 400;
    color: #94a3b8;
}

.ps-sidebar {
    background-color: #090d14;
    border-right: 1px solid rgba(#ACCENT_RGB#, 0.16);
}

.ps-nav-list {
    background: transparent;
    padding: 8px 8px 4px 8px;
}

.ps-nav-list row {
    border-radius: 3px;
    padding: 2px 10px;
    margin: 3px 0;
    min-height: 38px;
    color: #94a3b8;
    background-color: rgba(255, 255, 255, 0.02);
    border: 1px solid rgba(148, 163, 184, 0.07);
    transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.ps-nav-list row:hover {
    background-color: rgba(#ACCENT_RGB#, 0.09);
    border-color: rgba(#ACCENT_RGB#, 0.30);
    color: #e2e8f0;
}

.ps-nav-list row:selected {
    background: linear-gradient(90deg, #ACCENT_HEX# 0%, #ACCENT_DARK# 100%);
    color: #041016;
    font-weight: 800;
    border-color: #ACCENT_BRIGHT#;
}

.ps-sidebar-footer {
    padding: 12px 14px;
    border-top: 1px solid rgba(148, 163, 184, 0.10);
}

.ps-status-dot-ok {
    color: #34d399;
    font-size: 11px;
    font-weight: 600;
}

.ps-status-dot-warn {
    color: #fbbf24;
    font-size: 11px;
    font-weight: 600;
}

.ps-page {
    background-color: #06090e;
}

.ps-card-flat {
    background-color: #0b1119;
    border: 1px solid rgba(148, 163, 184, 0.12);
    border-radius: 10px;
    padding: 16px 18px;
}

.ps-kv-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #64748b;
}

.ps-kv-value {
    font-family: monospace;
    font-size: 12px;
    color: #e2e8f0;
}

.ps-divider {
    background-color: rgba(148, 163, 184, 0.10);
    min-height: 1px;
}

.ps-card {
    background-color: #0b1119;
    border: 1px solid rgba(#ACCENT_RGB#, 0.18);
    border-radius: 8px;
    padding: 16px 18px;
}

.ps-card-hero {
    background: linear-gradient(135deg, #0d1622 0%, #090e16 70%, #0c1724 100%);
    border: 1px solid rgba(#ACCENT_RGB#, 0.36);
    border-radius: 6px;
    padding: 18px 22px;
}

.ps-card-alert {
    background: linear-gradient(135deg, rgba(253, 22, 76, 0.20), rgba(11, 17, 25, 0.96));
    border: 1px solid rgba(253, 22, 76, 0.65);
    border-radius: 6px;
    padding: 10px 16px;
}

.ps-card-ok {
    background: rgba(86, 242, 206, 0.06);
    border: 1px solid rgba(86, 242, 206, 0.28);
    border-radius: 6px;
    padding: 10px 16px;
}

.ps-eyebrow {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.16em;
    color: #ACCENT_HEX#;
}

.ps-section-title {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.12em;
    color: #94a3b8;
}

.ps-facet-title {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: #ACCENT_HEX#;
}

.ps-hero-title {
    font-size: 23px;
    font-weight: 800;
    color: #f8fafc;
}

.ps-big-readout {
    font-size: 32px;
    font-weight: 800;
    color: #ACCENT_BRIGHT#;
}

.ps-metric-value {
    font-size: 20px;
    font-weight: 800;
    color: #f8fafc;
}

.ps-muted {
    color: #8b9bb4;
    font-size: 12px;
}

.ps-mono {
    font-family: monospace;
    font-size: 12px;
    color: #cbd5e1;
}

.ps-pill {
    border-radius: 4px;
    padding: 3px 10px;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.08em;
}

.ps-pill-cyan {
    background-color: rgba(#ACCENT_RGB#, 0.16);
    color: #ACCENT_BRIGHT#;
    border: 1px solid rgba(#ACCENT_RGB#, 0.45);
}

.ps-pill-green {
    background-color: rgba(111, 207, 82, 0.16);
    color: #80ee5e;
    border: 1px solid rgba(111, 207, 82, 0.40);
}

.ps-pill-amber {
    background-color: rgba(250, 102, 22, 0.18);
    color: #ff9a5c;
    border: 1px solid rgba(250, 102, 22, 0.45);
}

.ps-pill-red {
    background-color: rgba(253, 22, 76, 0.20);
    color: #ff6b8b;
    border: 1px solid rgba(253, 22, 76, 0.55);
}

.ps-pill-muted {
    background-color: rgba(148, 163, 184, 0.12);
    color: #94a3b8;
    border: 1px solid rgba(148, 163, 184, 0.22);
}

button.ps-btn-primary {
    background: linear-gradient(90deg, #ACCENT_HEX#, #ACCENT_DARK#);
    color: #031016;
    font-weight: 800;
    border-radius: 4px;
    padding: 7px 16px;
    border: 1px solid #ACCENT_BRIGHT#;
}

button.ps-btn-primary:hover {
    filter: brightness(1.10);
}

button.ps-btn-danger {
    background-color: rgba(253, 22, 76, 0.16);
    color: #ff6b8b;
    border: 1px solid rgba(253, 22, 76, 0.45);
    font-weight: 700;
    border-radius: 4px;
    padding: 7px 14px;
}

button.ps-btn-chip {
    background-color: #0f1622;
    color: #dbe4f3;
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 4px;
    padding: 7px 12px;
    font-weight: 600;
}

button.ps-btn-chip:hover {
    border-color: rgba(#ACCENT_RGB#, 0.55);
    background-color: #131e2e;
}

button.ps-btn-chip.active {
    background: rgba(#ACCENT_RGB#, 0.20);
    border-color: #ACCENT_HEX#;
    color: #f8fafc;
}

button.ps-effect-tile {
    background-color: #0d131d;
    color: #cbd5e1;
    border: 1px solid rgba(148, 163, 184, 0.16);
    border-radius: 6px;
    padding: 10px 8px;
    min-width: 82px;
    min-height: 62px;
    font-weight: 600;
}

button.ps-effect-tile:hover {
    border-color: rgba(#ACCENT_RGB#, 0.55);
    background-color: #121c2c;
}

button.ps-effect-tile.active {
    background: rgba(#ACCENT_RGB#, 0.16);
    border-color: #ACCENT_BRIGHT#;
    color: #f8fafc;
}

button.ps-swatch {
    min-width: 26px;
    min-height: 26px;
    padding: 0;
    border-radius: 999px;
    border: 2px solid rgba(255, 255, 255, 0.18);
}

button.ps-swatch:hover {
    border-color: #f8fafc;
}

.ps-perf-list {
    background-color: transparent;
}

.ps-perf-list row {
    border-radius: 4px;
    padding: 8px 10px;
    margin: 3px 0;
    background-color: #0b1119;
    border: 1px solid rgba(148, 163, 184, 0.10);
}

.ps-perf-list row:selected {
    background-color: #101b29;
    border-color: rgba(#ACCENT_RGB#, 0.60);
    box-shadow: inset 3px 0 0 #ACCENT_HEX#;
}

textview.ps-log-view {
    background-color: #05080d;
    color: #cbd5e1;
    font-family: monospace;
    font-size: 12px;
    padding: 10px;
    border-radius: 4px;
    border: 1px solid rgba(#ACCENT_RGB#, 0.18);
}
"""


def build_css(profile: str | None = None) -> str:
    pal = PROFILE_ACCENTS.get(profile or "default", PROFILE_ACCENTS["default"])
    return (
        _BASE_CSS
        .replace("#ACCENT_HEX#", pal["hex"])
        .replace("#ACCENT_DARK#", pal["dark"])
        .replace("#ACCENT_RGB#", pal["rgb"])
        .replace("#ACCENT_BRIGHT#", pal["bright"])
    )


APP_CSS = build_css(None)
