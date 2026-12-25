# SPDX-License-Identifier: GPL-2.0-only
"""Charcoal-obsidian & cyan PredatorSense theme inspired by predator-sense1."""
from __future__ import annotations

PROFILE_ACCENTS: dict[str, dict[str, str]] = {
    "default": {
        "hex": "#00b0c8",
        "dark": "#0a1f22",
        "rgb": "0, 176, 200",
        "bright": "#00d4ff",
    },
    "quiet": {
        "hex": "#56f2ce",
        "dark": "#0c2520",
        "rgb": "86, 242, 206",
        "bright": "#6ff4d5",
    },
    "low-power": {
        "hex": "#4ade80",
        "dark": "#0c2416",
        "rgb": "74, 222, 128",
        "bright": "#86efac",
    },
    "balanced": {
        "hex": "#38bdf8",
        "dark": "#0a1e2e",
        "rgb": "56, 189, 248",
        "bright": "#7dd3fc",
    },
    "balanced-performance": {
        "hex": "#fb923c",
        "dark": "#291708",
        "rgb": "251, 146, 60",
        "bright": "#fdba74",
    },
    "performance": {
        "hex": "#f43f5e",
        "dark": "#2a1118",
        "rgb": "244, 63, 94",
        "bright": "#fb7185",
    },
}


def accent_hex_for(profile: str | None) -> str:
    return PROFILE_ACCENTS.get(profile or "default", PROFILE_ACCENTS["default"])["hex"]


def accent_rgb_tuple(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.69, 0.78)
    try:
        return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
    except ValueError:
        return (0.0, 0.69, 0.78)


_BASE_CSS = """
window.ps-window {
    background-color: #14161b;
    background-image: none;
    color: #eaeff5;
}

headerbar.ps-headerbar {
    background-color: #14161b;
    background-image: none;
    border-bottom: none;
    box-shadow: none;
    min-height: 44px;
}

.ps-brand-bar {
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: #d8d8d8;
}

.ps-header-pred {
    font-size: 15px;
    font-weight: 800;
    color: #d8d8d8;
}

.ps-header-sense {
    font-size: 15px;
    font-weight: 400;
    color: #acacac;
}

.ps-sidebar {
    background-color: #101216;
    background-image: none;
    border-right: 1px solid #232732;
}

.ps-sidebar-header {
    padding: 16px 16px 12px 16px;
    border-bottom: 1px solid #222222;
}

.ps-nav-section {
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: #5b6472;
    padding: 12px 18px 4px 18px;
}

.ps-nav-list {
    background: transparent;
    padding: 4px 10px 8px 10px;
}

.ps-nav-list row {
    border-radius: 0;
    padding: 0;
    margin: 4px 0;
    min-height: 64px;
    color: #9aa4b2;
    background-color: transparent;
    border: none;
    box-shadow: none;
    font-weight: 600;
}

.ps-nav-list row:hover {
    background-color: transparent;
    border: none;
    color: #f1f5f9;
}

.ps-nav-list row:selected {
    background-color: transparent;
    color: #ACCENT_BRIGHT#;
    font-weight: 700;
    border: none;
    box-shadow: none;
}

.ps-nav-list row.ps-nav-header-row {
    min-height: 22px;
    padding: 10px 10px 2px 10px;
    margin: 0;
    background-color: transparent;
    border: none;
    box-shadow: none;
}

.ps-nav-list row.ps-nav-header-row:hover {
    background-color: transparent;
}

.ps-sidebar-footer {
    margin: 10px 12px 14px 12px;
    padding: 0;
    background-color: transparent;
    border: none;
    border-radius: 0;
}

.ps-status-dot-ok {
    color: #4ade80;
    font-size: 11px;
    font-weight: 700;
}

.ps-status-dot-warn {
    color: #fbbf24;
    font-size: 11px;
    font-weight: 700;
}

.ps-page {
    background-color: transparent;
}

.ps-card-flat {
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    box-shadow: none;
}

.ps-card {
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
}

.ps-card-alert {
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    color: #f87171;
}

.ps-card-ok {
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    color: #86efac;
}

.ps-eyebrow {
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: #ACCENT_HEX#;
}

.ps-section-title {
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.10em;
    color: #ACCENT_HEX#;
}

.ps-facet-title {
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.12em;
    color: #ACCENT_HEX#;
}

.ps-hero-title {
    font-size: 22px;
    font-weight: 800;
    letter-spacing: 0.01em;
    color: #f8fafc;
}

.ps-big-readout {
    font-size: 30px;
    font-weight: 800;
    color: #ACCENT_BRIGHT#;
}

.ps-metric-value {
    font-size: 18px;
    font-weight: 800;
    color: #f8fafc;
}

.ps-kv-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #7e8796;
}

.ps-kv-value {
    font-family: monospace;
    font-size: 12px;
    font-weight: 600;
    color: #eaeff5;
}

.ps-divider {
    background-color: #242424;
    min-height: 1px;
}

.ps-muted {
    color: #848e9e;
    font-size: 12px;
}

.ps-mono {
    font-family: monospace;
    font-size: 12px;
    color: #dbe4f3;
}

.ps-pill {
    border-radius: 3px;
    padding: 4px 10px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.06em;
    min-height: 22px;
}

.ps-pill-fixed {
    min-width: 64px;
}

.ps-pill-cyan {
    background-color: #ACCENT_DARK#;
    color: #ACCENT_BRIGHT#;
    border: 1px solid #ACCENT_HEX#;
}

.ps-pill-green {
    background-color: #0c2416;
    color: #4ade80;
    border: 1px solid #166534;
}

.ps-pill-amber {
    background-color: #291d08;
    color: #fbbf24;
    border: 1px solid #92400e;
}

.ps-pill-red {
    background-color: #2a1114;
    color: #f87171;
    border: 1px solid #991b1b;
}

.ps-pill-muted {
    background-color: #181b21;
    color: #94a3b8;
    border: 1px solid #2d333e;
}

button.ps-btn-primary {
    background-color: #ACCENT_HEX#;
    background-image: none;
    color: #050d12;
    font-weight: 700;
    border-radius: 3px;
    padding: 7px 18px;
    min-height: 34px;
    border: 1px solid #ACCENT_BRIGHT#;
}

button.ps-btn-primary:hover {
    filter: brightness(1.10);
}

button.ps-btn-danger {
    background-color: #2a1114;
    background-image: none;
    color: #f87171;
    border: 1px solid #991b1b;
    font-weight: 700;
    border-radius: 3px;
    padding: 7px 14px;
    min-height: 34px;
}

button.ps-btn-danger:hover {
    background-color: #3a171c;
    border-color: #f87171;
}

button.ps-btn-chip {
    background-color: #171717;
    background-image: none;
    color: #e5ebf2;
    border: 1px solid #2a3140;
    border-radius: 3px;
    padding: 6px 13px;
    min-height: 32px;
    font-weight: 600;
}

button.ps-btn-chip:hover {
    background-color: #212734;
    border-color: #ACCENT_HEX#;
}

button.ps-btn-chip.active {
    background-color: #ACCENT_DARK#;
    border-color: #ACCENT_HEX#;
    color: #ACCENT_BRIGHT#;
}

button.ps-effect-tile {
    background-color: #171717;
    background-image: none;
    color: #cbd5e1;
    border: 1px solid #2a3140;
    border-radius: 3px;
    padding: 10px 8px;
    min-width: 82px;
    min-height: 62px;
    font-weight: 600;
}

button.ps-effect-tile:hover {
    border-color: #ACCENT_HEX#;
    background-color: #212734;
}

button.ps-effect-tile.active {
    background-color: #ACCENT_DARK#;
    border-color: #ACCENT_BRIGHT#;
    color: #f8fafc;
}

button.ps-swatch {
    min-width: 26px;
    min-height: 26px;
    padding: 0;
    border-radius: 999px;
    border: 2px solid rgba(255, 255, 255, 0.22);
}

button.ps-swatch:hover {
    border-color: #f8fafc;
}

button.ps-top-icon {
    background-color: transparent;
    background-image: none;
    color: #acacac;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
}

button.ps-top-icon:hover {
    color: #ACCENT_BRIGHT#;
    background-color: #222222;
    border-color: #2a2a2a;
}

button.ps-subtab {
    background-color: #171717;
    background-image: none;
    color: #9aa0a6;
    border: 1px solid #2a2a2a;
    border-radius: 3px;
    padding: 8px 18px;
    font-weight: 600;
    font-size: 12px;
}

button.ps-subtab:hover {
    border-color: #ACCENT_HEX#;
    color: #eaeff5;
}

button.ps-subtab.active {
    background-color: #ACCENT_DARK#;
    color: #ACCENT_BRIGHT#;
    border: 1px solid #ACCENT_HEX#;
    font-weight: 700;
}

button.ps-perf-tab {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 0;
    margin: 0;
}

.ps-perf-list {
    background-color: transparent;
}

.ps-perf-list row {
    border-radius: 0;
    padding: 0;
    margin: 4px 0;
    min-height: 76px;
    color: #9aa4b2;
    background-color: transparent;
    border: none;
    box-shadow: none;
    font-weight: 600;
}

.ps-perf-list row:hover {
    background-color: transparent;
    border: none;
    color: #f1f5f9;
}

.ps-perf-list row:selected {
    background-color: transparent;
    border: none;
    color: #ACCENT_BRIGHT#;
    font-weight: 700;
    box-shadow: none;
}

scale trough {
    background-color: #222731;
    border-radius: 4px;
    min-height: 6px;
}

scale highlight {
    background-color: #ACCENT_HEX#;
    border-radius: 4px;
}

scale slider {
    background-color: #f8fafc;
    border: 2px solid #ACCENT_HEX#;
    border-radius: 999px;
    min-width: 14px;
    min-height: 14px;
}

switch {
    background-color: #222731;
    border: 1px solid #2e3544;
    border-radius: 999px;
}

switch:checked {
    background-color: #ACCENT_HEX#;
    border-color: #ACCENT_BRIGHT#;
}

entry,
spinbutton,
dropdown > button {
    background-color: #161920;
    background-image: none;
    color: #f1f5f9;
    border: 1px solid #2a3140;
    border-radius: 7px;
    min-height: 32px;
}

entry:focus-within,
spinbutton:focus-within,
dropdown > button:hover {
    border-color: #ACCENT_HEX#;
}

scrollbar {
    background-color: transparent;
    border: none;
    min-width: 0;
    min-height: 0;
    opacity: 0;
}

scrollbar slider {
    background-color: transparent;
    min-width: 0;
    min-height: 0;
    margin: 0;
    padding: 0;
    opacity: 0;
}

scrollbar slider:hover {
    background-color: transparent;
}

progressbar trough {
    background-color: #222731;
    border-radius: 5px;
    min-height: 7px;
}

progressbar progress {
    background-color: #ACCENT_HEX#;
    border-radius: 5px;
    min-height: 7px;
}

textview.ps-log-view {
    background-color: #0f1116;
    color: #dbe4f3;
    font-family: monospace;
    font-size: 12px;
    padding: 10px;
    border-radius: 8px;
    border: 1px solid #222731;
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
