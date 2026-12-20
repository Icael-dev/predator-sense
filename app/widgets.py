# SPDX-License-Identifier: GPL-2.0-only
"""predator-sense2 inspired Cairo widgets: FacetedCard, LED CircularGauge,
AeroBladeFan, live KeyboardPreview, and Mission-Center SparkChart."""
from __future__ import annotations

import math
from collections.abc import Sequence

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.80, 0.90, alpha)
    try:
        return (
            int(h[0:2], 16) / 255.0,
            int(h[2:4], 16) / 255.0,
            int(h[4:6], 16) / 255.0,
            alpha,
        )
    except ValueError:
        return (0.0, 0.80, 0.90, alpha)


def ramp_color(fraction: float, default_hex: str = "#00cce6",
               warn: float = 0.68, crit: float = 0.85) -> str:
    if fraction >= crit:
        return "#fd164c"
    if fraction >= warn:
        return "#fa6616"
    return default_hex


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


class FacetedCard(Gtk.Overlay):
    """Cut-corner chamfered PredatorSense tech panel inspired by predator-sense2."""

    def __init__(
        self,
        title: str | None = None,
        *,
        accent: str = "#00cce6",
        simple: bool = False,
        spacing: int = 10,
        orientation: Gtk.Orientation = Gtk.Orientation.VERTICAL,
    ):
        super().__init__()
        self._accent = accent
        self._simple = simple
        self._bg = Gtk.DrawingArea()
        self._bg.set_hexpand(True)
        self._bg.set_vexpand(True)
        self._bg.set_draw_func(self._draw_bg)
        self.set_child(self._bg)

        self.content = Gtk.Box(orientation=orientation, spacing=spacing)
        self.content.set_hexpand(True)
        self.content.set_vexpand(True)
        if simple:
            self.content.set_margin_top(24 if title else 14)
            self.content.set_margin_bottom(14)
            self.content.set_margin_start(14)
            self.content.set_margin_end(16)
        else:
            self.content.set_margin_top(28 if title else 18)
            self.content.set_margin_bottom(18)
            self.content.set_margin_start(20)
            self.content.set_margin_end(20)
        self.add_overlay(self.content)
        self.set_measure_overlay(self.content, True)

        if title:
            lbl = make_label(title.upper(), "ps-facet-title")
            lbl.set_halign(Gtk.Align.START)
            lbl.set_valign(Gtk.Align.START)
            lbl.set_margin_start(16 if not simple else 14)
            lbl.set_margin_top(7)
            lbl.set_can_target(False)
            self.add_overlay(lbl)
            self._title_lbl = lbl
        else:
            self._title_lbl = None

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self._bg.queue_draw()

    def _draw_bg(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        if w < 24 or h < 24:
            return
        r, g, b, _ = hex_to_rgba(self._accent)
        cut_tl = 11.0 if self._simple else 14.0
        cut_br = 16.0 if self._simple else 20.0

        def trace_silhouette(inset: float = 0.5) -> None:
            cr.new_path()
            cr.move_to(cut_tl + inset, inset)
            cr.line_to(w - inset, inset)
            cr.line_to(w - inset, h - cut_br - inset)
            cr.line_to(w - cut_br - inset, h - inset)
            cr.line_to(inset, h - inset)
            cr.line_to(inset, cut_tl + inset)
            cr.close_path()

        # Fill dark translucent gradient
        trace_silhouette(0.5)
        cr.set_source_rgba(0.032, 0.052, 0.078, 0.96)
        cr.fill_preserve()

        # Subtle top-right accent glow wash
        cr.set_source_rgba(r, g, b, 0.045)
        cr.fill_preserve()

        # Crisp frame stroke
        cr.set_line_width(1.2)
        cr.set_source_rgba(r, g, b, 0.36)
        cr.stroke()

        # Signature bright corner brackets (TL + BR)
        cr.set_line_width(2.0)
        cr.set_source_rgba(r, g, b, 0.88)
        cr.new_path()
        cr.move_to(0.5, cut_tl + 14.0)
        cr.line_to(0.5, cut_tl + 0.5)
        cr.line_to(cut_tl + 0.5, 0.5)
        cr.line_to(cut_tl + 24.0, 0.5)
        cr.stroke()

        cr.new_path()
        cr.move_to(w - 0.5, h - cut_br - 14.0)
        cr.line_to(w - 0.5, h - cut_br - 0.5)
        cr.line_to(w - cut_br - 0.5, h - 0.5)
        cr.line_to(w - cut_br - 24.0, h - 0.5)
        cr.stroke()

        # Tech chevron vent ticks along top-right edge for full tech panels
        if not self._simple and w > 180:
            cr.set_line_width(2.0)
            cr.set_source_rgba(r, g, b, 0.32)
            base_x = w - 64.0
            for i in range(5):
                x = base_x + i * 8.0
                cr.move_to(x, 6.0)
                cr.line_to(x + 4.0, 2.0)
            cr.stroke()


class CircularGauge(Gtk.DrawingArea):
    """Segmented radial LED arc gauge matching predator-sense2's tech gauges."""

    SEGMENTS = 36

    def __init__(
        self,
        title: str,
        unit: str = "%",
        *,
        min_val: float = 0.0,
        max_val: float = 100.0,
        accent: str | None = None,
        warn_frac: float = 0.68,
        crit_frac: float = 0.85,
        size: int = 148,
        show_center_text: bool = True,
    ):
        super().__init__()
        self.title = title
        self.unit = unit
        self.min_val = min_val
        self.max_val = max_val
        self.accent_override = accent
        self._base_accent = accent or "#00cce6"
        self.warn_frac = warn_frac
        self.crit_frac = crit_frac
        self._value: float | None = None
        self._subtitle = ""
        self._show_center_text = show_center_text
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def set_accent(self, hex_color: str) -> None:
        self._base_accent = hex_color
        self.queue_draw()

    def set_value(self, value: float | None, subtitle: str = "", *, unit: str | None = None) -> None:
        self._value = value
        self._subtitle = subtitle
        if unit is not None:
            self.unit = unit
        self.queue_draw()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0
        radius = max(18.0, min(width, height) * 0.41)
        inner_r = radius * 0.78
        tick_w = max(2.8, radius * 0.072)

        start_deg = 135.0
        span_deg = 270.0
        if not self._show_center_text:
            start_deg = -90.0
            span_deg = 360.0

        frac = 0.0
        has_val = self._value is not None
        if has_val and self.max_val > self.min_val:
            frac = max(0.0, min(1.0, (self._value - self.min_val) / (self.max_val - self.min_val)))
        lit_count = int(round(frac * self.SEGMENTS)) if has_val else 0
        color_hex = self.accent_override or ramp_color(frac, self._base_accent, self.warn_frac, self.crit_frac)
        r, g, b, _ = hex_to_rgba(color_hex)

        # Draw discrete LED radial ticks
        cr.set_line_cap(0)  # BUTT
        for i in range(self.SEGMENTS):
            ang = math.radians(start_deg + (i / self.SEGMENTS) * span_deg)
            cos_a, sin_a = math.cos(ang), math.sin(ang)
            x1, y1 = cx + cos_a * inner_r, cy + sin_a * inner_r
            x2, y2 = cx + cos_a * radius, cy + sin_a * radius
            if i < lit_count:
                cr.set_line_width(tick_w + 2.2)
                cr.set_source_rgba(r, g, b, 0.16)
                cr.move_to(x1, y1)
                cr.line_to(x2, y2)
                cr.stroke()
                cr.set_line_width(tick_w)
                cr.set_source_rgba(r, g, b, 0.96)
            else:
                cr.set_line_width(tick_w)
                cr.set_source_rgba(0.58, 0.64, 0.72, 0.14)
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.stroke()

        # Subtle inner hair ring
        cr.set_line_width(1.0)
        cr.set_source_rgba(r, g, b, 0.18)
        cr.arc(cx, cy, inner_r - 5.0, 0, 2 * math.pi)
        cr.stroke()

        if self._show_center_text:
            val_text = "—" if not has_val else (
                f"{self._value:.0f}" if self.max_val >= 20 or float(self._value).is_integer() else f"{self._value:.1f}"
            )
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(max(15.0, radius * 0.42))
            ext = cr.text_extents(val_text)
            cr.set_source_rgba(0.97, 0.98, 0.99, 0.98 if has_val else 0.45)
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy + ext.height * 0.22)
            cr.show_text(val_text)

            if self.unit:
                cr.set_font_size(max(9.5, radius * 0.19))
                uext = cr.text_extents(self.unit)
                cr.set_source_rgba(r, g, b, 0.92)
                cr.move_to(cx - uext.width / 2.0 - uext.x_bearing, cy + radius * 0.42)
                cr.show_text(self.unit)

            if self.title:
                cr.set_font_size(max(9.5, radius * 0.175))
                text = self.title.upper()
                text_ext = cr.text_extents(text)
                cr.set_source_rgba(0.58, 0.64, 0.72, 0.92)
                cr.move_to(cx - text_ext.width / 2.0 - text_ext.x_bearing, cy + radius * 0.86)
                cr.show_text(text)

            if self._subtitle:
                cr.set_font_size(max(8.5, radius * 0.145))
                sext = cr.text_extents(self._subtitle)
                cr.set_source_rgba(0.55, 0.62, 0.72, 0.80)
                cr.move_to(cx - sext.width / 2.0 - sext.x_bearing, cy + radius * 1.09)
                cr.show_text(self._subtitle)


class AeroBladeFan(Gtk.DrawingArea):
    """Animated swirling turbine fan graphic inspired by predator-sense2's Fan Control."""

    BLADES = 14

    def __init__(self, *, size: int = 128, accent: str = "#00cce6"):
        super().__init__()
        self._accent = accent
        self._rpm = 0.0
        self._phase = 0.0
        self._timer_id = 0
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.queue_draw()

    def set_rpm(self, rpm: float) -> None:
        self._rpm = max(0.0, float(rpm))
        self.queue_draw()

    def _on_map(self, _w) -> None:
        if self._timer_id == 0:
            self._timer_id = GLib.timeout_add(66, self._tick)

    def _on_unmap(self, _w) -> None:
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        if self._rpm > 0:
            speed = min(0.55, self._rpm / 6500.0 * 0.42 + 0.05)
            self._phase = (self._phase + speed) % (2.0 * math.pi)
            self.queue_draw()
        return True

    def _draw(self, _area, cr, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0
        radius = min(width, height) * 0.44
        r, g, b, _ = hex_to_rgba(self._accent)

        # Outer shroud ring
        cr.set_line_width(1.5)
        cr.set_source_rgba(r, g, b, 0.24)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.stroke()

        # Curved AeroBlade fins
        for i in range(self.BLADES):
            a0 = self._phase + (i / self.BLADES) * 2.0 * math.pi
            a1 = a0 + 0.55
            cr.new_path()
            cr.move_to(cx + math.cos(a0) * radius * 0.24, cy + math.sin(a0) * radius * 0.24)
            cr.curve_to(
                cx + math.cos(a0 + 0.22) * radius * 0.56,
                cy + math.sin(a0 + 0.22) * radius * 0.56,
                cx + math.cos(a1 - 0.10) * radius * 0.78,
                cy + math.sin(a1 - 0.10) * radius * 0.78,
                cx + math.cos(a1) * radius * 0.94,
                cy + math.sin(a1) * radius * 0.94,
            )
            cr.set_line_width(3.0 if self._rpm > 0 else 2.2)
            cr.set_source_rgba(r, g, b, 0.78 if self._rpm > 0 else 0.26)
            cr.stroke()

        # Center hub
        cr.arc(cx, cy, radius * 0.22, 0, 2 * math.pi)
        cr.set_source_rgba(0.05, 0.08, 0.12, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.6)
        cr.set_source_rgba(r, g, b, 0.65)
        cr.stroke()


class KeyboardPreview(Gtk.DrawingArea):
    """Stylized glowing backlit keyboard + rear lightbar preview (predator-sense2 vibe)."""

    def __init__(self, *, height: int = 178):
        super().__init__()
        self._kb_mode = "static"
        self._kb_color = "#00cce6"
        self._kb_bright = 200
        self._lb_mode = "static"
        self._lb_color = "#00cce6"
        self._lb_bright = 180
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_draw_func(self._draw)

    def set_state(
        self,
        *,
        kb_mode: str | None = None,
        kb_color: str | None = None,
        kb_bright: int | None = None,
        lb_mode: str | None = None,
        lb_color: str | None = None,
        lb_bright: int | None = None,
    ) -> None:
        if kb_mode is not None:
            self._kb_mode = kb_mode
        if kb_color is not None:
            self._kb_color = kb_color
        if kb_bright is not None:
            self._kb_bright = max(0, min(255, kb_bright))
        if lb_mode is not None:
            self._lb_mode = lb_mode
        if lb_color is not None:
            self._lb_color = lb_color
        if lb_bright is not None:
            self._lb_bright = max(0, min(255, lb_bright))
        self.queue_draw()

    def _draw_rounded(self, cr, x: float, y: float, w: float, h: float, rad: float) -> None:
        cr.new_path()
        cr.arc(x + w - rad, y + rad, rad, -math.pi / 2, 0)
        cr.arc(x + w - rad, y + h - rad, rad, 0, math.pi / 2)
        cr.arc(x + rad, y + h - rad, rad, math.pi / 2, math.pi)
        cr.arc(x + rad, y + rad, rad, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        pad = 12.0
        kb_h = h - 52.0
        kb_w = w - pad * 2.0
        if kb_w < 120 or kb_h < 60:
            return

        # Chassis tray
        self._draw_rounded(cr, pad, 10.0, kb_w, kb_h, 10.0)
        cr.set_source_rgba(0.03, 0.045, 0.07, 0.98)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.20)
        cr.stroke()

        # Key rows layout (relative widths)
        rows = [
            [1.0] * 15,
            [1.0] * 13 + [2.0],
            [1.4] + [1.0] * 12 + [1.6],
            [1.7] + [1.0] * 11 + [2.2],
            [2.2] + [1.0] * 10 + [2.8],
            [1.2, 1.2, 1.2, 6.2, 1.2, 1.2, 1.2, 1.6],
        ]
        kr, kg, kb, _ = hex_to_rgba(self._kb_color)
        intensity = 0.0 if self._kb_mode == "off" else max(0.08, self._kb_bright / 255.0)
        is_rainbow = self._kb_mode in ("rainbow", "neon", "aura")

        inner_x, inner_y = pad + 14.0, 20.0
        inner_w, inner_h = kb_w - 28.0, kb_h - 20.0
        gap = 4.0
        row_h = (inner_h - gap * (len(rows) - 1)) / len(rows)

        for r_idx, row in enumerate(rows):
            total_units = sum(row)
            avail_w = inner_w - gap * (len(row) - 1)
            x = inner_x
            y = inner_y + r_idx * (row_h + gap)
            for c_idx, unit in enumerate(row):
                kw = avail_w * (unit / total_units)
                if is_rainbow:
                    t = (x - inner_x) / max(1.0, inner_w)
                    tr = 0.5 + 0.5 * math.sin(2 * math.pi * t)
                    tg = 0.5 + 0.5 * math.sin(2 * math.pi * (t + 0.33))
                    tb = 0.5 + 0.5 * math.sin(2 * math.pi * (t + 0.66))
                    cr_c, cg_c, cb_c = tr, tg, tb
                else:
                    cr_c, cg_c, cb_c = kr, kg, kb

                # Under-glow
                self._draw_rounded(cr, x - 1.0, y - 1.0, kw + 2.0, row_h + 2.0, 3.0)
                cr.set_source_rgba(cr_c, cg_c, cb_c, 0.20 * intensity)
                cr.fill()

                # Key cap
                self._draw_rounded(cr, x, y, kw, row_h, 3.0)
                cr.set_source_rgba(0.07, 0.09, 0.13, 0.96)
                cr.fill_preserve()
                cr.set_line_width(1.1)
                cr.set_source_rgba(cr_c, cg_c, cb_c, 0.22 + 0.68 * intensity)
                cr.stroke()

                x += kw + gap

        # Glowing rear lightbar strip right underneath
        lb_y = 10.0 + kb_h + 18.0
        lb_h = 8.0
        lr, lg, lb, _ = hex_to_rgba(self._lb_color)
        lb_int = 0.0 if self._lb_mode == "off" else max(0.08, self._lb_bright / 255.0)
        self._draw_rounded(cr, pad + 36.0, lb_y - 3.0, kb_w - 72.0, lb_h + 6.0, 6.0)
        cr.set_source_rgba(lr, lg, lb, 0.22 * lb_int)
        cr.fill()
        self._draw_rounded(cr, pad + 40.0, lb_y, kb_w - 80.0, lb_h, 4.0)
        cr.set_source_rgba(lr, lg, lb, 0.16 + 0.84 * lb_int)
        cr.fill()


class SparkChart(Gtk.DrawingArea):
    """Mission-Center-style live scrolling area chart with crisp gridlines."""

    def __init__(
        self,
        title: str = "",
        *,
        accent: str = "#00cce6",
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
        self.secondary_accent = "#fd164c"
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

        cr.new_path()
        cr.move_to(coords[0][0], y0 + h)
        for px, py in coords:
            cr.line_to(px, py)
        cr.line_to(coords[-1][0], y0 + h)
        cr.close_path()
        cr.set_source_rgba(*hex_to_rgba(color_hex, fill_alpha))
        cr.fill()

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

        cr.set_source_rgba(0.025, 0.04, 0.062, 0.96)
        cr.rectangle(pad_l, pad_t, w, h)
        cr.fill()

        cr.set_line_width(1.0)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.10)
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
                self.secondary_accent, 0.12,
            )

        cr.set_line_width(1.0)
        cr.set_source_rgba(*hex_to_rgba(self.accent, 0.30))
        cr.rectangle(pad_l, pad_t, w, h)
        cr.stroke()

        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(10.0)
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
