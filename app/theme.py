# SPDX-License-Identifier: GPL-2.0-only
"""Dark PredatorSense × Mission Center CSS theme for GTK 4 + libadwaita."""

APP_CSS = """
window.ps-window {
    background-color: #090b10;
    color: #e6ecf5;
}

.ps-sidebar {
    background-color: #0d1018;
    border-right: 1px solid rgba(148, 163, 184, 0.14);
}

.ps-brand {
    padding: 16px 18px 10px 18px;
}

.ps-brand-title {
    font-size: 16px;
    font-weight: 800;
    letter-spacing: 0.14em;
    color: #f8fafc;
}

.ps-brand-sub {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.18em;
    color: #00d9ff;
}

.ps-nav-list {
    background: transparent;
    padding: 4px 10px;
}

.ps-nav-list row {
    border-radius: 10px;
    padding: 2px 6px;
    margin: 2px 0;
    min-height: 40px;
    color: #94a3b8;
    transition: background-color 140ms ease, color 140ms ease;
}

.ps-nav-list row:hover {
    background-color: rgba(0, 217, 255, 0.08);
    color: #e2e8f0;
}

.ps-nav-list row:selected {
    background: linear-gradient(90deg, rgba(0, 217, 255, 0.20), rgba(37, 99, 235, 0.10));
    color: #f8fafc;
    box-shadow: inset 3px 0 0 #00d9ff;
}

.ps-sidebar-footer {
    padding: 12px 16px;
    border-top: 1px solid rgba(148, 163, 184, 0.10);
}

headerbar.ps-headerbar {
    background-color: #0b0e16;
    border-bottom: 1px solid rgba(148, 163, 184, 0.12);
    box-shadow: none;
}

.ps-page {
    background-color: #090b10;
}

.ps-card {
    background-color: #111520;
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 14px;
    padding: 16px 18px;
}

.ps-card-hero {
    background: linear-gradient(135deg, #131a29 0%, #0e131e 65%, #111c2b 100%);
    border: 1px solid rgba(0, 217, 255, 0.25);
    border-radius: 16px;
    padding: 18px 22px;
}

.ps-card-alert {
    background: linear-gradient(135deg, rgba(255, 45, 85, 0.18), rgba(17, 21, 32, 0.96));
    border: 1px solid rgba(255, 45, 85, 0.50);
    border-radius: 12px;
    padding: 12px 16px;
}

.ps-card-ok {
    background: rgba(16, 185, 129, 0.08);
    border: 1px solid rgba(16, 185, 129, 0.30);
    border-radius: 12px;
    padding: 10px 16px;
}

.ps-eyebrow {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.16em;
    color: #00d9ff;
}

.ps-section-title {
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.10em;
    color: #94a3b8;
}

.ps-hero-title {
    font-size: 24px;
    font-weight: 800;
    color: #f8fafc;
}

.ps-metric-value {
    font-size: 22px;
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
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.05em;
}

.ps-pill-cyan {
    background-color: rgba(0, 217, 255, 0.15);
    color: #38e8ff;
    border: 1px solid rgba(0, 217, 255, 0.35);
}

.ps-pill-green {
    background-color: rgba(16, 185, 129, 0.15);
    color: #34d399;
    border: 1px solid rgba(16, 185, 129, 0.35);
}

.ps-pill-amber {
    background-color: rgba(245, 158, 11, 0.15);
    color: #fbbf24;
    border: 1px solid rgba(245, 158, 11, 0.35);
}

.ps-pill-red {
    background-color: rgba(255, 45, 85, 0.18);
    color: #ff6b81;
    border: 1px solid rgba(255, 45, 85, 0.45);
}

.ps-pill-muted {
    background-color: rgba(148, 163, 184, 0.12);
    color: #94a3b8;
    border: 1px solid rgba(148, 163, 184, 0.22);
}

button.ps-btn-primary {
    background: linear-gradient(135deg, #00c4eb, #2563eb);
    color: #04101d;
    font-weight: 700;
    border-radius: 10px;
    padding: 8px 16px;
}

button.ps-btn-primary:hover {
    filter: brightness(1.08);
}

button.ps-btn-danger {
    background-color: rgba(255, 45, 85, 0.16);
    color: #ff6b81;
    border: 1px solid rgba(255, 45, 85, 0.40);
    font-weight: 700;
    border-radius: 10px;
    padding: 8px 14px;
}

button.ps-btn-chip {
    background-color: #171d2c;
    color: #dbe4f3;
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 10px;
    padding: 7px 12px;
    font-weight: 600;
}

button.ps-btn-chip:hover {
    border-color: rgba(0, 217, 255, 0.45);
    background-color: #1b2436;
}

button.ps-btn-chip.active {
    background: rgba(0, 217, 255, 0.18);
    border-color: #00d9ff;
    color: #f8fafc;
}

.ps-perf-list {
    background-color: transparent;
}

.ps-perf-list row {
    border-radius: 12px;
    padding: 8px 10px;
    margin: 3px 0;
    background-color: #111520;
    border: 1px solid rgba(148, 163, 184, 0.10);
}

.ps-perf-list row:selected {
    background-color: #162033;
    border-color: rgba(0, 217, 255, 0.50);
}

textview.ps-log-view {
    background-color: #07090e;
    color: #cbd5e1;
    font-family: monospace;
    font-size: 12px;
    padding: 10px;
    border-radius: 10px;
    border: 1px solid rgba(148, 163, 184, 0.14);
}
"""
