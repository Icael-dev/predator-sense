# SPDX-License-Identifier: GPL-2.0-only
"""Custom Cairo gauges, live Mission-Center-style charts, and card helpers."""
from __future__ import annotations

import math
from collections.abc import Sequence

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.85, 1.0, alpha)
    try:
        return (
            int(h[0:2], 16) / 255.0,
            int(h[2:4], 16) / 255.0,
            int(h[4:6], 16) / 255.0,
            alpha,
        )
    except ValueError:
        return (0.0, 0.85, 1.0, alpha)


def ramp_color(fraction: float, warn: float = 0.65, crit: float = 0.85) -> str:
    """Return a PredatorSense accent hex for a 0..1 load/temp fraction."""
    if fraction >= crit:
        return "#ff2d55"
    if fraction >= warn:
        return "#fbbf24"
    return "#00d9ff"


def make_label(text: str, css_class: str = "", *, wrap: bool = False, xalign: float = 0.0) -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.set_xalign(xalign)
    lbl.set_wrap(wrap)
    if css_class:
        for cls in css_class.split():
            lbl.add_css_class(cls)
    return lbl


def make_card(css_class: str = "ps-card", *, spacing: int = 8) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for cls in css_class.split():
        box.add_css_class(cls)
    return box


def make_pill(text: str, variant: str = "muted") -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.add_css_class("ps-pill")
    lbl.add_css_class(f"ps-pill-{variant}")
    lbl.set_valign(Gtk.Align.CENTER)
    return lbl


def set_pill(pill: Gtk.Label, text: str, variant: str) -> None:
    pill.set_text(text)
    for v in ("cyan", "green", "amber", "red", "muted"):
        pill.remove_css_class(f"ps-pill-{v}")
    pill.add_css_class(f"ps-pill-{variant}")


class CircularGauge(Gtk.DrawingArea):
    """PredatorSense-style glowing circular arc gauge drawn with Cairo."""

    def __init__(
        self,
        title: str,
        unit: str = "%",
        *,
        min_val: float = 0.0,
        max_val: float = 100.0,
        accent: str | None = None,
        warn_frac: float = 0.65,
        crit_frac: float = 0.85,
        size: int = 152,
    ):
        super().__init__()
        self.title = title
        self.unit = unit
        self.min_val = min_val
        self.max_val = max_val
        self.accent_override = accent
        self.warn_frac = warn_frac
        self.crit_frac = crit_frac
        self._value: float | None = None
        self._subtitle = ""
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def set_value(self, value: float | None, subtitle: str = "", *, unit: str | None = None) -> None:
        self._value = value
        self._subtitle = subtitle
        if unit is not None:
            self.unit = unit
        self.queue_draw()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0
        radius = max(16.0, min(width, height) * 0.40)
        line_w = max(7.0, radius * 0.16)

        start = math.radians(135)
        span = math.radians(270)
        end = start + span

        # Background track
        cr.set_line_width(line_w)
        cr.set_line_cap(1)  # ROUND
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.16)
        cr.arc(cx, cy, radius, start, end)
        cr.stroke()

        # Subtle inner ring
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.12)
        cr.arc(cx, cy, radius - line_w * 0.85, start, end)
        cr.stroke()

        frac = 0.0
        has_val = self._value is not None
        if has_val and self.max_val > self.min_val:
            frac = max(0.0, min(1.0, (self._value - self.min_val) / (self.max_val - self.min_val)))

        color_hex = self.accent_override or ramp_color(frac, self.warn_frac, self.crit_frac)
        if has_val and frac > 0.0:
            # Soft outer glow
            cr.set_line_width(line_w + 5.0)
            cr.set_line_cap(1)
            cr.set_source_rgba(*hex_to_rgba(color_hex, 0.18))
            cr.arc(cx, cy, radius, start, start + span * frac)
            cr.stroke()

            # Active arc
            cr.set_line_width(line_w)
            cr.set_source_rgba(*hex_to_rgba(color_hex, 0.96))
            cr.arc(cx, cy, radius, start, start + span * frac)
            cr.stroke()

        # Value text
        val_text = "—" if not has_val else (
            f"{self._value:.0f}" if self.max_val >= 20 or float(self._value).is_integer() else f"{self._value:.1f}"
        )
        cr.select_font_face("Sans", 0, 1)  # normal, bold
        cr.set_font_size(max(16.0, radius * 0.44))
        ext = cr.text_extents(val_text)
        cr.set_source_rgba(0.97, 0.98, 0.99, 0.98 if has_val else 0.45)
        cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy + ext.height * 0.25)
        cr.show_text(val_text)

        # Unit text above/below value
        if self.unit:
            cr.set_font_size(max(10.0, radius * 0.20))
            uext = cr.text_extents(self.unit)
            cr.set_source_rgba(*hex_to_rgba(color_hex, 0.90))
            cr.move_to(cx - uext.width / 2.0 - uext.x_bearing, cy + radius * 0.42)
            cr.show_text(self.unit)

        # Title at bottom gap
        cr.set_font_size(max(10.0, radius * 0.19))
        text = self.title.upper()
        text_ext = cr.text_extents(text)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.92)
        cr.move_to(cx - text_ext.width / 2.0 - text_ext.x_bearing, cy + radius * 0.88)
        cr.show_text(text)

        if self._subtitle:
            cr.set_font_size(max(9.0, radius * 0.16))
            sext = cr.text_extents(self._subtitle)
            cr.set_source_rgba(0.55, 0.62, 0.72, 0.78)
            cr.move_to(cx - sext.width / 2.0 - sext.x_bearing, cy + radius * 1.12)
            cr.show_text(self._subtitle)


class SparkChart(Gtk.DrawingArea):
    """Mission-Center-style live scrolling area chart with gridlines."""

    def __init__(
        self,
        title: str = "",
        *,
        accent: str = "#00d9ff",
        min_val: float = 0.0,
        max_val: float = 100.0,
        auto_scale: bool = False,
        unit: str = "%",
        height: int = 150,
    ):
        super().__init__()
        self.title = title
        self.accent = accent
        self.min_val = min_val
        self.max_val = max_val
        self.auto_scale = auto_scale
        self.unit = unit
        self._values: list[float] = []
        self._secondary: list[float] = []
        self.secondary_accent = "#ff2d55"
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_draw_func(self._draw)

    def set_data(
        self,
        values: Sequence[float],
        *,
        secondary: Sequence[float] | None = None,
        accent: str | None = None,
        unit: str | None = None,
    ) -> None:
        self._values = list(values)
        self._secondary = list(secondary) if secondary is not None else []
        if accent is not None:
            self.accent = accent
        if unit is not None:
            self.unit = unit
        self.queue_draw()

    def _draw_series(self, cr, pts: Sequence[float], x0: float, y0: float,
                     w: float, h: float, lo: float, hi: float,
                     color_hex: str, fill_alpha: float) -> None:
        if len(pts) < 2 or hi <= lo:
            return
        step = w / max(1, len(pts) - 1)
        coords = [
            (x0 + i * step, y0 + h - max(0.0, min(1.0, (v - lo) / (hi - lo))) * h)
            for i, v in enumerate(pts)
        ]

        # Filled area
        cr.new_path()
        cr.move_to(coords[0][0], y0 + h)
        for px, py in coords:
            cr.line_to(px, py)
        cr.line_to(coords[-1][0], y0 + h)
        cr.close_path()
        cr.set_source_rgba(*hex_to_rgba(color_hex, fill_alpha))
        cr.fill()

        # Crisp line
        cr.new_path()
        cr.move_to(*coords[0])
        for px, py in coords[1:]:
            cr.line_to(px, py)
        cr.set_line_width(2.0)
        cr.set_source_rgba(*hex_to_rgba(color_hex, 0.96))
        cr.stroke()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        pad_l, pad_r, pad_t, pad_b = 10.0, 10.0, 22.0, 10.0
        w = max(10.0, width - pad_l - pad_r)
        h = max(10.0, height - pad_t - pad_b)

        # Rounded dark plot background
        cr.set_source_rgba(0.04, 0.055, 0.085, 0.95)
        cr.rectangle(pad_l, pad_t, w, h)
        cr.fill()

        # Grid lines
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.12)
        for i in range(5):
            gy = pad_t + h * (i / 4.0)
            cr.move_to(pad_l, gy)
            cr.line_to(pad_l + w, gy)
        for i in range(7):
            gx = pad_l + w * (i / 6.0)
            cr.move_to(gx, pad_t)
            cr.line_to(gx, pad_t + h)
        cr.stroke()

        all_vals = [*self._values, *self._secondary]
        lo = self.min_val
        hi = self.max_val
        if self.auto_scale and all_vals:
            lo = 0.0
            peak = max(all_vals)
            hi = peak * 1.15 if peak > 0 else 1.0

        self._draw_series(cr, self._values, pad_l, pad_t, w, h, lo, hi, self.accent, 0.18)
        if self._secondary:
            self._draw_series(
                cr, self._secondary, pad_l, pad_t, w, h, lo, hi,
                self.secondary_accent, 0.10,
            )

        # Frame border
        cr.set_line_width(1.0)
        cr.set_source_rgba(*hex_to_rgba(self.accent, 0.28))
        cr.rectangle(pad_l, pad_t, w, h)
        cr.stroke()

        # Header text
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(10.5)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.90)
        cr.move_to(pad_l, 14.0)
        cr.show_text(self.title.upper())

        if self._values:
            cur = self._values[-1]
            cur_text = f"{cur:.1f} {self.unit}".strip()
            ext = cr.text_extents(cur_text)
            cr.set_source_rgba(*hex_to_rgba(self.accent, 0.98))
            cr.move_to(pad_l + w - ext.width - ext.x_bearing, 14.0)
            cr.show_text(cur_text)
