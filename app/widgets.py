# SPDX-License-Identifier: GPL-2.0-only
"""predator-sense2 inspired Cairo widgets: FacetedCard, LED CircularGauge,
AeroBladeFan, live KeyboardPreview, and Mission-Center SparkChart."""
from __future__ import annotations

import math
import time
import weakref
from collections.abc import Sequence
from pathlib import Path

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.69, 0.78, alpha)
    try:
        return (
            int(h[0:2], 16) / 255.0,
            int(h[2:4], 16) / 255.0,
            int(h[4:6], 16) / 255.0,
            alpha,
        )
    except ValueError:
        return (0.0, 0.69, 0.78, alpha)


def ramp_color(fraction: float, default_hex: str = "#00b0c8",
               warn: float = 0.68, crit: float = 0.85) -> str:
    if fraction >= crit:
        return "#f43f5e"
    if fraction >= warn:
        return "#fb923c"
    return default_hex


def make_label(text: str, css_class: str = "", *, wrap: bool = False, xalign: float = 0.0) -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.set_xalign(xalign)
    lbl.set_wrap(wrap)
    if css_class:
        for cls in css_class.split():
            lbl.add_css_class(cls)
    return lbl


_GLOBAL_CARD_ACCENT = "#00b0c8"
_AUTO_ACCENT_CARDS: weakref.WeakSet[FacetedCard] = weakref.WeakSet()


def set_global_card_accent(hex_color: str) -> None:
    """Update the outline accent of every chamfered make_card() container."""
    global _GLOBAL_CARD_ACCENT
    _GLOBAL_CARD_ACCENT = hex_color
    for card in list(_AUTO_ACCENT_CARDS):
        card.set_accent(hex_color)


def make_card(css_class: str = "ps-card", *, spacing: int = 8) -> ChamferedCard:
    classes = css_class.split()
    compact = any(c in ("ps-card-ok", "ps-card-alert", "ps-sidebar-footer") for c in classes)
    card = ChamferedCard(
        accent=_GLOBAL_CARD_ACCENT,
        spacing=spacing,
        compact=compact,
        css_classes=classes,
    )
    _AUTO_ACCENT_CARDS.add(card)
    return card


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


class PredatorTopBanner(Gtk.Overlay):
    """predator-sense1 iconic inverted-trapezoid chassis header with split-color title."""

    def __init__(self, *, accent: str = "#00b0c8"):
        super().__init__()
        self._accent = accent
        self._page_label = ""
        self._logo_surface = None
        for cand in (
            Path(__file__).resolve().parent.parent / "assets" / "predatorsense-logo.png",
            Path("/usr/local/share/predatorsense/assets/predatorsense-logo.png"),
            Path("/usr/share/predatorsense/assets/predatorsense-logo.png"),
        ):
            if cand.is_file():
                try:
                    self._logo_surface = cairo.ImageSurface.create_from_png(str(cand))
                    break
                except Exception:
                    pass
        self.set_size_request(-1, 66)

        self._bg = Gtk.DrawingArea()
        self._bg.set_hexpand(True)
        self._bg.set_content_height(66)
        self._bg.set_draw_func(self._draw)
        self.set_child(self._bg)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.set_margin_start(16)
        bar.set_margin_end(14)
        bar.set_valign(Gtk.Align.CENTER)
        bar.set_hexpand(True)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self.right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.right_box.set_valign(Gtk.Align.CENTER)
        bar.append(self.right_box)

        self.add_overlay(bar)
        self.set_measure_overlay(bar, True)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self._bg.queue_draw()

    def set_page_title(self, title: str) -> None:
        self._page_label = title.upper()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        if w < 100 or h < 30:
            return
        r, g, b, _ = hex_to_rgba(self._accent)

        # Chassis background #191919
        cr.set_source_rgba(0.098, 0.098, 0.098, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        # Subtle bottom divider line
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.141, 0.141, 0.141, 1.0)
        cr.move_to(0, h - 0.5)
        cr.line_to(w, h - 0.5)
        cr.stroke()

        # Inverted trapezoid center plaque
        cx = w / 2.0
        top_half = min(200.0, w * 0.24)
        bot_half = min(148.0, top_half * 0.74)
        trap_h = min(60.0, h - 4.0)

        cr.new_path()
        cr.move_to(cx - top_half, 0.0)
        cr.line_to(cx + top_half, 0.0)
        cr.line_to(cx + bot_half, trap_h)
        cr.line_to(cx - bot_half, trap_h)
        cr.close_path()
        cr.set_source_rgba(0.094, 0.094, 0.094, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(0.18, 0.18, 0.18, 1.0)
        cr.stroke()

        # Accent highlight bar along bottom of trapezoid
        cr.set_line_width(2.0)
        cr.set_source_rgba(r, g, b, 0.95)
        cr.move_to(cx - bot_half + 16.0, trap_h)
        cr.line_to(cx + bot_half - 16.0, trap_h)
        cr.stroke()

        # Centered official PredatorSense 3 logo (fallback to split-color text)
        if self._logo_surface is not None:
            lw = float(self._logo_surface.get_width())
            lh = float(self._logo_surface.get_height())
            if lw > 0 and lh > 0:
                target_h = min(32.0, trap_h * 0.56)
                scale = target_h / lh
                draw_w = lw * scale
                draw_h = lh * scale
                max_w = (bot_half - 20.0) * 2.0
                if draw_w > max_w:
                    scale = max_w / lw
                    draw_w = lw * scale
                    draw_h = lh * scale
                cr.save()
                cr.translate(cx - draw_w / 2.0, (trap_h - draw_h) / 2.0 - 1.0)
                cr.scale(scale, scale)
                cr.set_source_surface(self._logo_surface, 0.0, 0.0)
                cr.paint()
                cr.restore()
                return

        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(22.0)
        ext_p = cr.text_extents("Predator")
        ext_s = cr.text_extents("Sense")
        total_w = ext_p.x_advance + ext_s.x_advance
        tx = cx - total_w / 2.0
        ty = trap_h / 2.0 + ext_p.height / 2.0 - 2.0
        cr.set_source_rgba(0.847, 0.847, 0.847, 1.0)
        cr.move_to(tx, ty)
        cr.show_text("Predator")
        cr.set_source_rgba(0.675, 0.675, 0.675, 1.0)
        cr.move_to(tx + ext_p.x_advance, ty)
        cr.show_text("Sense")


class PredatorSensePanel(Gtk.Overlay):
    """Iconic notched chamfered content panel inspired by predator-sense1."""

    def __init__(self, *, accent: str = "#00b0c8"):
        super().__init__()
        self._accent = accent
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._bg = Gtk.DrawingArea()
        self._bg.set_hexpand(True)
        self._bg.set_vexpand(True)
        self._bg.set_draw_func(self._draw)
        self.set_child(self._bg)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.content.set_hexpand(True)
        self.content.set_vexpand(True)
        self.content.set_margin_top(6)
        self.content.set_margin_bottom(6)
        self.content.set_margin_start(16)
        self.content.set_margin_end(8)
        self.add_overlay(self.content)
        self.set_measure_overlay(self.content, True)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self._bg.queue_draw()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        if w < 80 or h < 80:
            return
        r, g, b, _ = hex_to_rgba(self._accent)

        # Outer chassis background #191919
        cr.set_source_rgba(0.098, 0.098, 0.098, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        m = 2.0
        ch_tr = max(14.0, min(26.0, min(w, h) * 0.032))
        ch_bl = max(14.0, min(26.0, min(w, h) * 0.032))
        notch_x = max(8.0, min(14.0, w * 0.012))
        ny1, ny2 = h * 0.19, h * 0.24
        ny3, ny4 = h * 0.76, h * 0.81

        cr.new_path()
        cr.move_to(m, m)
        cr.line_to(w - ch_tr - m, m)
        cr.line_to(w - m, ch_tr + m)
        cr.line_to(w - m, h - m)
        cr.line_to(ch_bl + m, h - m)
        cr.line_to(m, h - ch_bl - m)
        cr.line_to(m, ny4)
        cr.line_to(notch_x, ny3)
        cr.line_to(notch_x, ny2)
        cr.line_to(m, ny1)
        cr.close_path()

        # Inner obsidian canvas #121212
        cr.set_source_rgba(0.071, 0.071, 0.071, 1.0)
        cr.fill_preserve()

        # Crisp hairline cyan/accent border
        cr.set_line_width(2.0)
        cr.set_source_rgba(r, g, b, 0.90)
        cr.stroke()


class FacetedCard(Gtk.Overlay):
    """Refined chamfered PredatorPanel matching predator-sense1's sleek obsidian style."""

    def __init__(
        self,
        title: str | None = None,
        *,
        accent: str = "#00b0c8",
        simple: bool = False,
        spacing: int = 10,
        orientation: Gtk.Orientation = Gtk.Orientation.VERTICAL,
    ):
        super().__init__()
        self._accent = accent
        self._simple = simple
        self._bg = Gtk.DrawingArea()
        self._bg.set_hexpand(True)
        self._bg.set_vexpand(False)
        self._bg.set_draw_func(self._draw_bg)
        self.set_child(self._bg)

        self.content = Gtk.Box(orientation=orientation, spacing=spacing)
        self.content.set_hexpand(True)
        self.content.set_vexpand(False)
        if simple:
            self.content.set_margin_top(24 if title else 12)
            self.content.set_margin_bottom(12)
            self.content.set_margin_start(14)
            self.content.set_margin_end(14)
        else:
            self.content.set_margin_top(28 if title else 14)
            self.content.set_margin_bottom(14)
            self.content.set_margin_start(16)
            self.content.set_margin_end(16)
        self.add_overlay(self.content)
        self.set_measure_overlay(self.content, True)

        if title:
            lbl = make_label(title.upper(), "ps-facet-title")
            lbl.set_halign(Gtk.Align.START)
            lbl.set_valign(Gtk.Align.START)
            lbl.set_margin_start(16 if not simple else 14)
            lbl.set_margin_top(8)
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
        cut = 12.0 if self._simple else 16.0

        cr.new_path()
        cr.move_to(0.8, 0.8)
        cr.line_to(w - cut - 0.8, 0.8)
        cr.line_to(w - 0.8, cut + 0.8)
        cr.line_to(w - 0.8, h - 0.8)
        cr.line_to(cut + 0.8, h - 0.8)
        cr.line_to(0.8, h - cut - 0.8)
        cr.close_path()

        # Charcoal-obsidian fill (#171717)
        cr.set_source_rgba(0.090, 0.090, 0.090, 1.0)
        cr.fill_preserve()

        # Clean hairline accent border
        cr.set_line_width(1.3)
        cr.set_source_rgba(r, g, b, 0.72)
        cr.stroke()


class ChamferedCard(FacetedCard):
    """Box-compatible chamfered container matching FacetedCard's exact shape."""

    def __init__(
        self,
        *,
        accent: str = "#00b0c8",
        spacing: int = 8,
        compact: bool = False,
        css_classes: Sequence[str] = (),
    ):
        self._compact = compact
        super().__init__(title=None, accent=accent, simple=True, spacing=spacing)
        self.set_vexpand(False)
        if compact:
            self.content.set_margin_top(8)
            self.content.set_margin_bottom(8)
            self.content.set_margin_start(12)
            self.content.set_margin_end(12)
        else:
            self.content.set_margin_top(12)
            self.content.set_margin_bottom(12)
            self.content.set_margin_start(14)
            self.content.set_margin_end(14)
        for cls in css_classes:
            super().add_css_class(cls)

    def append(self, child: Gtk.Widget) -> None:
        self.content.append(child)

    def remove(self, child: Gtk.Widget) -> None:
        self.content.remove(child)

    def get_first_child(self) -> Gtk.Widget | None:
        return self.content.get_first_child()

    def set_spacing(self, spacing: int) -> None:
        self.content.set_spacing(spacing)

    def add_css_class(self, css_class: str) -> None:
        super().add_css_class(css_class)
        if css_class in ("ps-card-ok", "ps-card-alert"):
            self._bg.queue_draw()

    def remove_css_class(self, css_class: str) -> None:
        super().remove_css_class(css_class)
        if css_class in ("ps-card-ok", "ps-card-alert"):
            self._bg.queue_draw()

    def _draw_bg(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        if w < 24 or h < 24:
            return
        if self.has_css_class("ps-card-alert"):
            fill = (0.165, 0.067, 0.078, 1.0)     # #2a1114
            stroke = (0.863, 0.149, 0.149, 0.85)  # #dc2626
        elif self.has_css_class("ps-card-ok"):
            fill = (0.047, 0.141, 0.086, 1.0)     # #0c2416
            stroke = (0.133, 0.773, 0.369, 0.75)  # #22c55e
        else:
            r, g, b, _ = hex_to_rgba(self._accent)
            fill = (0.090, 0.090, 0.090, 1.0)     # #171717
            stroke = (r, g, b, 0.72)

        cut = 9.0 if self._compact else 12.0
        cr.new_path()
        cr.move_to(0.8, 0.8)
        cr.line_to(w - cut - 0.8, 0.8)
        cr.line_to(w - 0.8, cut + 0.8)
        cr.line_to(w - 0.8, h - 0.8)
        cr.line_to(cut + 0.8, h - 0.8)
        cr.line_to(0.8, h - cut - 0.8)
        cr.close_path()

        cr.set_source_rgba(*fill)
        cr.fill_preserve()

        cr.set_line_width(1.3)
        cr.set_source_rgba(*stroke)
        cr.stroke()


class ChamferedNavItem(Gtk.Overlay):
    """Chamfered sidebar item matching PredatorSensePanel's cut-corner geometry."""

    def __init__(self, child: Gtk.Widget, *, accent: str | None = None, cut: float = 7.0):
        super().__init__()
        self._accent = accent or _GLOBAL_CARD_ACCENT
        self._cut = cut
        self._selected = False
        self._hovered = False
        self.set_hexpand(True)
        self.set_vexpand(False)

        self._bg = Gtk.DrawingArea()
        self._bg.set_hexpand(True)
        self._bg.set_vexpand(False)
        self._bg.set_draw_func(self._draw_bg)
        self.set_child(self._bg)

        child.set_hexpand(True)
        child.set_margin_top(18)
        child.set_margin_bottom(18)
        child.set_margin_start(13)
        child.set_margin_end(12)
        self.content_box = child
        self.add_overlay(child)
        self.set_measure_overlay(child, True)

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_enter)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)
        _AUTO_ACCENT_CARDS.add(self)  # type: ignore[arg-type]

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self._bg.queue_draw()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self._bg.queue_draw()

    def _on_enter(self, *_args) -> None:
        self._hovered = True
        self._bg.queue_draw()

    def _on_leave(self, *_args) -> None:
        self._hovered = False
        self._bg.queue_draw()

    def _draw_bg(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        if w < 20 or h < 18:
            return
        r, g, b, _ = hex_to_rgba(self._accent)
        cut = min(self._cut, h * 0.35)

        cr.new_path()
        cr.move_to(0.8, 0.8)
        cr.line_to(w - cut - 0.8, 0.8)
        cr.line_to(w - 0.8, cut + 0.8)
        cr.line_to(w - 0.8, h - 0.8)
        cr.line_to(cut + 0.8, h - 0.8)
        cr.line_to(0.8, h - cut - 0.8)
        cr.close_path()

        if self._selected:
            cr.set_source_rgba(r * 0.18 + 0.04, g * 0.18 + 0.04, b * 0.18 + 0.04, 1.0)
        elif self._hovered:
            cr.set_source_rgba(0.110, 0.122, 0.141, 1.0)
        else:
            cr.set_source_rgba(0.090, 0.090, 0.090, 1.0)
        cr.fill_preserve()

        if self._selected:
            cr.set_line_width(1.3)
            cr.set_source_rgba(r, g, b, 0.88)
        elif self._hovered:
            cr.set_line_width(1.1)
            cr.set_source_rgba(r, g, b, 0.65)
        else:
            cr.set_line_width(1.0)
            cr.set_source_rgba(0.15, 0.16, 0.18, 1.0)
        cr.stroke()

        if self._selected:
            cr.set_line_width(3.0)
            cr.set_source_rgba(r, g, b, 1.0)
            cr.move_to(2.0, 2.0)
            cr.line_to(2.0, h - cut - 1.0)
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
        # Default accent #00b0c8 in widgets
        self._base_accent = accent or "#00b0c8"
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

    def __init__(self, *, size: int = 128, accent: str = "#00b0c8"):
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
            self._timer_id = GLib.timeout_add(33, self._tick)

    def _on_unmap(self, _w) -> None:
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        if self._rpm > 0:
            # Keep per-frame step strictly below half a blade pitch (pi / BLADES)
            # to prevent wagon-wheel aliasing / apparent slowdown at 6000+ RPM.
            ratio = min(1.0, self._rpm / 6500.0)
            max_step = (math.pi / self.BLADES) * 0.80
            speed = 0.015 + ratio * (max_step - 0.015)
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


def _build_predator_layout() -> list[tuple[str, float, float, float, float]]:
    """Physical Predator PH16-71 ANSI + Numpad layout as (label, x, y, w, h) in key units.

    Exact sums: main block = 15.0u wide, gap = 0.35u, numpad = 4.0u wide (total 19.35u).
    Row heights: row 0 (function/media) = 0.72u, rows 1-5 = 1.0u (total 5.72u).
    """
    keys: list[tuple[str, float, float, float, float]] = []
    np_x = 15.35

    def add_row(y: float, h: float, items: list[tuple[str, float]], x0: float = 0.0) -> None:
        x = x0
        for label, w in items:
            keys.append((label, x, y, w, h))
            x += w

    # Row 0: Function row (16 keys spanning 15.0u) + media/power above numpad
    fn_w = 15.0 / 16.0
    add_row(0.0, 0.72, [(lbl, fn_w) for lbl in (
        "Esc", "F1", "F2", "F3", "F4", "F5", "F6", "F7",
        "F8", "F9", "F10", "F11", "F12", "PrtSc", "Ins", "Del",
    )])
    add_row(0.0, 0.72, [("⏮", 1.0), ("⏯", 1.0), ("⏭", 1.0), ("⏻", 1.0)], x0=np_x)

    # Row 1: Number row + Predator key / Num / / / *
    y1 = 0.78
    add_row(y1, 1.0, [
        ("`", 1.0), ("1", 1.0), ("2", 1.0), ("3", 1.0), ("4", 1.0),
        ("5", 1.0), ("6", 1.0), ("7", 1.0), ("8", 1.0), ("9", 1.0),
        ("0", 1.0), ("-", 1.0), ("=", 1.0), ("Bksp", 2.0),
    ])
    add_row(y1, 1.0, [("⟠", 1.0), ("Num", 1.0), ("/", 1.0), ("*", 1.0)], x0=np_x)

    # Row 2: Tab/QWERTY + Numpad 7 8 9 -
    y2 = y1 + 1.0
    add_row(y2, 1.0, [
        ("Tab", 1.5), ("Q", 1.0), ("W", 1.0), ("E", 1.0), ("R", 1.0),
        ("T", 1.0), ("Y", 1.0), ("U", 1.0), ("I", 1.0), ("O", 1.0),
        ("P", 1.0), ("[", 1.0), ("]", 1.0), ("\\", 1.5),
    ])
    add_row(y2, 1.0, [("7", 1.0), ("8", 1.0), ("9", 1.0), ("-", 1.0)], x0=np_x)

    # Row 3: Caps/ASDF + Numpad 4 5 6 +
    y3 = y2 + 1.0
    add_row(y3, 1.0, [
        ("Caps", 1.75), ("A", 1.0), ("S", 1.0), ("D", 1.0), ("F", 1.0),
        ("G", 1.0), ("H", 1.0), ("J", 1.0), ("K", 1.0), ("L", 1.0),
        (";", 1.0), ("'", 1.0), ("Enter", 2.25),
    ])
    add_row(y3, 1.0, [("4", 1.0), ("5", 1.0), ("6", 1.0), ("+", 1.0)], x0=np_x)

    # Row 4: Shift/ZXCV/Up + Numpad 1 2 3 + tall Enter (rows 4-5)
    y4 = y3 + 1.0
    add_row(y4, 1.0, [
        ("Shift", 2.25), ("Z", 1.0), ("X", 1.0), ("C", 1.0), ("V", 1.0),
        ("B", 1.0), ("N", 1.0), ("M", 1.0), (",", 1.0), (".", 1.0),
        ("/", 1.0), ("Shift", 1.75), ("↑", 1.0),
    ])
    add_row(y4, 1.0, [("1", 1.0), ("2", 1.0), ("3", 1.0)], x0=np_x)
    keys.append(("Ent", np_x + 3.0, y4, 1.0, 2.0))

    # Row 5: Bottom modifiers / Space / Arrows + Numpad 0 (2u) / .
    y5 = y4 + 1.0
    add_row(y5, 1.0, [
        ("Ctrl", 1.25), ("Fn", 1.0), ("Win", 1.0), ("Alt", 1.0),
        ("", 4.75), ("Alt", 1.0), ("Menu", 1.0), ("Ctrl", 1.0),
        ("←", 1.0), ("↓", 1.0), ("→", 1.0),
    ])
    add_row(y5, 1.0, [("0", 2.0), (".", 1.0)], x0=np_x)
    return keys


_PREDATOR_KEYS = _build_predator_layout()
_PREDATOR_LAYOUT_W = 19.35
_PREDATOR_LAYOUT_H = 5.78


_KEY_LABEL_TO_KEYMAP: dict[str, tuple[str, ...]] = {
    "Bksp": ("backspace",),
    "Caps": ("capslock",),
    "Enter": ("return", "enter"),
    "Ent": ("numenter", "enter"),
    "Num": ("numlk", "numlock"),
    "⏮": ("backward",),
    "⏯": ("playpause",),
    "⏭": ("forward",),
    "⏻": ("power",),
    "⟠": ("predator",),
    "Win": ("windows", "super"),
    "Menu": ("options", "menu"),
    "↑": ("up",),
    "↓": ("down",),
    "←": ("left",),
    "→": ("right",),
    "": ("space",),
}


def _resolve_key_cell(label: str, ku_x: float, keymap: dict[str, int]) -> int | None:
    """Map a drawn key label + horizontal position to its keymap cell index."""
    if not keymap:
        return None
    # Disambiguate left/right modifiers and numpad keys by horizontal position.
    if label == "Shift":
        return keymap.get("rshift" if ku_x > 8.0 else "lshift")
    if label == "Alt":
        return keymap.get("ralt" if ku_x > 6.0 else "lalt")
    if label == "Ctrl":
        return keymap.get("rctrl" if ku_x > 6.0 else "ctrl")
    if ku_x >= 15.0:
        num_map = {
            "/": "num/", ".": "num.", "0": "num0", "1": "num1", "2": "num2",
            "3": "num3", "4": "num4", "5": "num5", "6": "num6", "7": "num7",
            "8": "num8", "9": "num9", "*": "*", "-": "-", "+": "+",
        }
        cand = num_map.get(label)
        if cand and cand in keymap:
            return keymap[cand]
    low = label.lower()
    if low in keymap:
        return keymap[low]
    for alias in _KEY_LABEL_TO_KEYMAP.get(label, ()):
        if alias in keymap:
            return keymap[alias]
    return None


class KeyboardPreview(Gtk.DrawingArea):
    """Live animated backlit keyboard preview using the real Predator PH16-71 layout."""

    def __init__(self, *, height: int = 224, show_lightbar: bool = True, frame_reader=None):
        super().__init__()
        self._kb_mode = "static"
        self._kb_color = "#00b0c8"
        self._kb_bright = 200
        self._lb_mode = "static"
        self._lb_color = "#00b0c8"
        self._lb_bright = 180
        self._show_lightbar = show_lightbar
        self._frame_reader = frame_reader
        self._live_follow = False
        self._perkey_frame: bytes | None = None
        self._keymap: dict[str, int] = {}
        self._phase = 0.0
        self._playing = True
        self._timer_id = 0
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_draw_func(self._draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, _w) -> None:
        if self._timer_id == 0:
            self._timer_id = GLib.timeout_add(66, self._tick)

    def _on_unmap(self, _w) -> None:
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        if not self._playing:
            return True
        if self._kb_mode == "perkey":
            if self._live_follow and self._frame_reader is not None:
                raw = self._frame_reader()
                if raw is not None and raw != self._perkey_frame:
                    self._perkey_frame = raw
                    self.queue_draw()
            return True
        if self._kb_mode not in ("off", "static"):
            self._phase = (self._phase + 0.09) % (2.0 * math.pi)
            self.queue_draw()
        return True

    def set_live_follow(self, enabled: bool) -> None:
        self._live_follow = bool(enabled)

    def set_playing(self, playing: bool) -> None:
        self._playing = playing

    def set_perkey_frame(self, frame: bytes | None, keymap: dict[str, int] | None = None) -> None:
        self._perkey_frame = frame
        if keymap is not None:
            self._keymap = keymap
        self.queue_draw()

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
        rad = min(rad, w * 0.45, h * 0.45)
        cr.new_path()
        cr.arc(x + w - rad, y + rad, rad, -math.pi / 2, 0)
        cr.arc(x + w - rad, y + h - rad, rad, 0, math.pi / 2)
        cr.arc(x + rad, y + h - rad, rad, math.pi / 2, math.pi)
        cr.arc(x + rad, y + rad, rad, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        pad = 10.0
        reserve_lb = 34.0 if self._show_lightbar else 8.0
        tray_w = w - pad * 2.0
        tray_h = h - reserve_lb - 8.0
        if tray_w < 180 or tray_h < 70:
            return

        # Chassis tray (#0f1116)
        self._draw_rounded(cr, pad, 6.0, tray_w, tray_h, 3.0)
        cr.set_source_rgba(0.059, 0.067, 0.086, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(0.145, 0.169, 0.212, 1.0)
        cr.stroke()

        # Preserve exact aspect ratio of the physical PH16-71 keyboard centered in tray
        inner_pad_x = 18.0
        inner_pad_y = 14.0
        avail_w = max(80.0, tray_w - inner_pad_x * 2.0)
        avail_h = max(40.0, tray_h - inner_pad_y * 2.0)
        unit = min(avail_w / _PREDATOR_LAYOUT_W, avail_h / _PREDATOR_LAYOUT_H)
        kb_w = _PREDATOR_LAYOUT_W * unit
        kb_h = _PREDATOR_LAYOUT_H * unit
        ox = pad + (tray_w - kb_w) * 0.5
        oy = 6.0 + (tray_h - kb_h) * 0.5
        gap = max(2.2, unit * 0.10)

        kr, kg, kb, _ = hex_to_rgba(self._kb_color)
        base_int = 0.0 if (self._kb_mode == "off" or self._kb_bright <= 0) else (self._kb_bright / 255.0)
        mode = self._kb_mode.lower()
        is_rainbow = mode == "rainbow"
        is_breath = mode in ("breathing", "breath")

        # Precompute deterministic simulated key-press pulses for `pulse`
        # (hardware EFF_PULSE = low-brightness baseline; key press flares bright).
        pulse_spots = (
            (0.20, 0.42), (0.46, 0.56), (0.72, 0.36),
            (0.32, 0.70), (0.60, 0.68), (0.84, 0.52),
        )
        pulses: list[tuple[float, float, float]] = []
        if mode == "pulse":
            t_norm = self._phase / (2.0 * math.pi)
            for k in range(3):
                raw = t_norm * 2.4 + k * 0.37
                age = raw % 1.0
                idx = int(raw)
                px, py = pulse_spots[(idx * 3 + k) % len(pulse_spots)]
                # Fast bright attack, smooth exponential fade back to baseline
                if age < 0.08:
                    energy = age / 0.08
                else:
                    energy = math.exp(-(age - 0.08) * 4.2)
                pulses.append((px, py, max(0.0, min(1.0, energy))))

        # Precompute neon uniform hue so every key shares the exact same color.
        neon_r = 0.5 + 0.5 * math.sin(self._phase * 0.55)
        neon_g = 0.5 + 0.5 * math.sin(self._phase * 0.55 + 2.094)
        neon_b = 0.5 + 0.5 * math.sin(self._phase * 0.55 + 4.188)

        # Precompute deterministic explosion burst centers & radii (3 staggered waves).
        burst_spots = (
            (0.24, 0.50), (0.58, 0.38), (0.82, 0.62), (0.40, 0.68), (0.16, 0.30),
        )
        bursts: list[tuple[float, float, float, float]] = []
        if mode == "explosion":
            t_norm = self._phase / (2.0 * math.pi)  # 0..1 continuous cycle
            for k in range(3):
                age = (t_norm * 2.0 + k * 0.333) % 1.0
                cycle_idx = int((t_norm * 2.0 + k * 0.333))
                bx, by = burst_spots[(cycle_idx * 2 + k) % len(burst_spots)]
                radius = age * 0.52
                fade = (1.0 - age) ** 1.35
                bursts.append((bx, by, radius, fade))

        # Precompute meteor fireball position (streaking diagonally across the board).
        meteor_t = (self._phase / (2.0 * math.pi) * 2.4) % 1.0
        meteor_x = -0.15 + meteor_t * 1.35
        meteor_y = 0.18 + meteor_t * 0.64

        # Precompute aura sticky keypress halos (hardware EFF_AURA = reactive
        # area around a keypress, held steady then smoothly fading out).
        aura_spots = (
            (0.24, 0.46), (0.64, 0.50), (0.42, 0.66), (0.78, 0.42), (0.36, 0.34),
        )
        auras: list[tuple[float, float, float]] = []
        if mode == "aura":
            t_norm = self._phase / (2.0 * math.pi)
            for k in range(2):
                raw = t_norm * 1.15 + k * 0.5
                age = raw % 1.0
                idx = int(raw)
                ax, ay = aura_spots[(idx * 2 + k) % len(aura_spots)]
                if age < 0.12:
                    strength = age / 0.12          # soft bloom in
                elif age < 0.52:
                    strength = 1.0                 # sticky hold while pressed
                else:
                    strength = max(0.0, (1.0 - (age - 0.52) / 0.48) ** 1.5)
                auras.append((ax, ay, strength))

        cr.select_font_face("Sans", 0, 0)
        cx_u = _PREDATOR_LAYOUT_W * 0.5
        cy_u = _PREDATOR_LAYOUT_H * 0.5

        for label, ku_x, ku_y, ku_w, ku_h in _PREDATOR_KEYS:
            x = ox + ku_x * unit + gap * 0.5
            y = oy + ku_y * unit + gap * 0.5
            kw = ku_w * unit - gap
            kh = ku_h * unit - gap
            nx = (ku_x + ku_w * 0.5) / _PREDATOR_LAYOUT_W
            ny = (ku_y + ku_h * 0.5) / _PREDATOR_LAYOUT_H

            if mode == "perkey" and self._perkey_frame is not None:
                n_cells = len(self._perkey_frame) // 3
                cell = _resolve_key_cell(label, ku_x, self._keymap)
                if cell is None:
                    cell = min(n_cells - 1, max(0, int(round(nx * (n_cells - 1)))))
                if 0 <= cell < n_cells:
                    cr_c = self._perkey_frame[cell * 3 + 0] / 255.0
                    cg_c = self._perkey_frame[cell * 3 + 1] / 255.0
                    cb_c = self._perkey_frame[cell * 3 + 2] / 255.0
                else:
                    cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int * max(0.0, max(cr_c, cg_c, cb_c))
            elif is_rainbow:
                ph = nx * 2.0 * math.pi - self._phase
                cr_c = 0.5 + 0.5 * math.sin(ph)
                cg_c = 0.5 + 0.5 * math.sin(ph + 2.094)
                cb_c = 0.5 + 0.5 * math.sin(ph + 4.188)
                intensity = base_int
            elif mode == "neon":
                cr_c, cg_c, cb_c = neon_r, neon_g, neon_b
                intensity = base_int
            elif mode == "meteor":
                # Directional fireball: bright hot head + fading trailing tail along same line.
                dx = meteor_x - nx
                dy = (meteor_y - ny) * 0.55
                dist_line = math.hypot(dx, dy)
                if -0.02 <= dx <= 0.34 and abs(dy) < 0.22:
                    trail = max(0.0, 1.0 - max(0.0, dx) / 0.34)
                    cross = max(0.0, 1.0 - abs(dy) / 0.22)
                    head_boost = 1.0 if dist_line < 0.08 else 0.0
                    glow = (trail ** 1.6) * (cross ** 1.3)
                    cr_c = min(1.0, kr + 0.45 * head_boost)
                    cg_c = min(1.0, kg + 0.45 * head_boost)
                    cb_c = min(1.0, kb + 0.45 * head_boost)
                    intensity = base_int * (0.08 + 0.92 * min(1.0, glow + 0.45 * head_boost))
                else:
                    cr_c, cg_c, cb_c = kr, kg, kb
                    intensity = base_int * 0.08
            elif mode == "explosion":
                # Expanding radial burst rings from auto-firing key centers.
                energy = 0.0
                for bx, by, rad, fade in bursts:
                    d = math.hypot(nx - bx, (ny - by) * 0.55)
                    ring = max(0.0, 1.0 - abs(d - rad) / 0.10)
                    energy = max(energy, (ring ** 1.8) * fade)
                cr_c = min(1.0, kr + 0.35 * energy)
                cg_c = min(1.0, kg + 0.35 * energy)
                cb_c = min(1.0, kb + 0.35 * energy)
                intensity = base_int * (0.08 + 0.92 * min(1.0, energy))
            elif mode == "aura":
                # Sticky glowing radial aura around simulated held keypresses.
                glow = 0.0
                for ax, ay, strength in auras:
                    d = math.hypot(nx - ax, (ny - ay) * 0.55)
                    pool = max(0.0, 1.0 - d / 0.26) ** 1.55
                    glow = max(glow, pool * strength)
                cr_c = min(1.0, kr + 0.18 * glow)
                cg_c = min(1.0, kg + 0.18 * glow)
                cb_c = min(1.0, kb + 0.18 * glow)
                intensity = base_int * (0.08 + 0.92 * min(1.0, glow))
            elif mode == "snake":
                # Single-color traveling wave row-by-row (serpentine order).
                row_idx = int(min(5, max(0, ku_y)))
                pos_x = nx if row_idx % 2 == 0 else (1.0 - nx)
                linear_pos = (row_idx + pos_x) / 6.0
                head_pos = (self._phase / (2.0 * math.pi)) % 1.0
                delta = (head_pos - linear_pos) % 1.0
                trail = max(0.0, 1.0 - delta / 0.24) if delta < 0.24 else 0.0
                cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int * (0.08 + 0.92 * (trail ** 1.5))
            elif mode == "ripple":
                dist = math.hypot((ku_x + ku_w * 0.5) - cx_u, (ku_y + ku_h * 0.5) - cy_u)
                ring = 0.5 + 0.5 * math.sin(dist * 0.9 - self._phase * 2.2)
                cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int * (0.14 + 0.86 * (ring ** 2))
            elif mode == "rain":
                drop = 0.5 + 0.5 * math.sin(ny * 5.0 - self._phase * 2.4 + math.sin(nx * 19.0) * 6.0)
                cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int * (0.10 + 0.90 * (drop ** 3))
            elif mode == "stars":
                twinkle = 0.5 + 0.5 * math.sin(self._phase * 2.5 + nx * 37.0 + ny * 53.0)
                cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int * (0.10 + 0.90 * (twinkle ** 4))
            elif mode == "pulse":
                # Low-brightness baseline; simulated keypresses flare bright then fade.
                flare = 0.0
                for px, py, energy in pulses:
                    d = math.hypot(nx - px, (ny - py) * 0.55)
                    key_hit = max(0.0, 1.0 - d / 0.13) ** 2.2
                    flare = max(flare, key_hit * energy)
                cr_c = min(1.0, kr + 0.30 * flare)
                cg_c = min(1.0, kg + 0.30 * flare)
                cb_c = min(1.0, kb + 0.30 * flare)
                intensity = base_int * (0.18 + 0.82 * flare)
            elif is_breath:
                wave = 0.22 + 0.78 * (0.5 + 0.5 * math.sin(self._phase * 1.3))
                cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int * wave
            else:
                cr_c, cg_c, cb_c = kr, kg, kb
                intensity = base_int

            # Under-key glow halo
            if intensity > 0.01:
                self._draw_rounded(cr, x - 1.2, y - 1.2, kw + 2.4, kh + 2.4, 3.8)
                cr.set_source_rgba(cr_c, cg_c, cb_c, 0.22 * intensity)
                cr.fill()

            # Keycap body + backlit edge
            self._draw_rounded(cr, x, y, kw, kh, 3.4)
            cr.set_source_rgba(0.078, 0.088, 0.114, 0.98)
            cr.fill_preserve()
            cr.set_line_width(1.05)
            cr.set_source_rgba(cr_c, cg_c, cb_c, 0.16 + 0.78 * intensity)
            cr.stroke()

            # Crisp key legend (matching predator-sense2 style)
            if label and kw >= 14.0 and kh >= 12.0:
                font_sz = max(6.8, min(9.8, unit * (0.21 if len(label) > 2 else 0.26)))
                cr.set_font_size(font_sz)
                ext = cr.text_extents(label)
                if intensity > 0.05:
                    cr.set_source_rgba(
                        0.52 + 0.48 * cr_c,
                        0.52 + 0.48 * cg_c,
                        0.52 + 0.48 * cb_c,
                        0.38 + 0.62 * intensity,
                    )
                else:
                    cr.set_source_rgba(0.55, 0.60, 0.68, 0.55)
                tx = x + (kw - ext.width) * 0.5 - ext.x_bearing
                ty = y + (kh + ext.height) * 0.5 - 0.5
                cr.move_to(tx, ty)
                cr.show_text(label)

        if self._show_lightbar:
            lb_y = 6.0 + tray_h + 12.0
            lb_h = 8.0
            lr, lg, lb, _ = hex_to_rgba(self._lb_color)
            lb_int = 0.0 if self._lb_mode == "off" else max(0.08, self._lb_bright / 255.0)
            self._draw_rounded(cr, pad + 36.0, lb_y - 3.0, tray_w - 72.0, lb_h + 6.0, 6.0)
            cr.set_source_rgba(lr, lg, lb, 0.24 * lb_int)
            cr.fill()
            self._draw_rounded(cr, pad + 40.0, lb_y, tray_w - 80.0, lb_h, 4.0)
            cr.set_source_rgba(lr, lg, lb, 0.16 + 0.84 * lb_int)
            cr.fill()


class LightbarPreview(Gtk.DrawingArea):
    """Stylized glowing rear exhaust lightbar strip inspired by predator-sense1."""

    def __init__(self, *, height: int = 86):
        super().__init__()
        self._mode = "static"
        self._color = "#00b0c8"
        self._bright = 200
        self._speed = 5
        self._phase = 0.0
        self._playing = True
        self._timer_id = 0
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_draw_func(self._draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, _w) -> None:
        if self._timer_id == 0:
            self._timer_id = GLib.timeout_add(50, self._tick)

    def _on_unmap(self, _w) -> None:
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        if self._playing and self._mode not in ("off", "static"):
            step = 0.02 + (max(1, min(10, self._speed)) / 10.0) * 0.22
            self._phase = (self._phase + step) % (2.0 * math.pi)
            self.queue_draw()
        return True

    def set_playing(self, playing: bool) -> None:
        self._playing = playing

    def set_state(
        self,
        *,
        mode: str | None = None,
        color: str | None = None,
        brightness: int | None = None,
        speed: int | None = None,
    ) -> None:
        if mode is not None:
            self._mode = mode
        if color is not None:
            self._color = color
        if brightness is not None:
            self._bright = max(0, min(255, brightness))
        if speed is not None:
            self._speed = max(1, min(10, int(speed)))
        self.queue_draw()

    def _draw(self, _area, cr, width: int, height: int) -> None:
        w = float(width)
        h = float(height)
        if w < 120 or h < 44:
            return
        pad = 6.0
        rad = 3.0
        x0, y0, cw, ch = pad, pad, w - pad * 2, h - pad * 2

        # Outer dark exhaust bay (#0b0c0f)
        cr.new_path()
        cr.arc(x0 + cw - rad, y0 + rad, rad, -math.pi / 2, 0)
        cr.arc(x0 + cw - rad, y0 + ch - rad, rad, 0, math.pi / 2)
        cr.arc(x0 + rad, y0 + ch - rad, rad, math.pi / 2, math.pi)
        cr.arc(x0 + rad, y0 + rad, rad, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.043, 0.047, 0.059, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(0.145, 0.169, 0.212, 1.0)
        cr.stroke()

        bar_l = x0 + 28.0
        bar_r = x0 + cw - 28.0
        cy = y0 + ch / 2.0
        bar_h = min(18.0, ch * 0.28)
        mode = self._mode.lower()
        base_int = 0.0 if (mode == "off" or self._bright <= 0) else (self._bright / 255.0)
        rr, gg, bb, _ = hex_to_rgba(self._color)
        segs = 28
        seg_w = (bar_r - bar_l) / segs

        # Precompute shared uniform hue for neon
        neon_r = 0.5 + 0.5 * math.sin(self._phase * 0.65)
        neon_g = 0.5 + 0.5 * math.sin(self._phase * 0.65 + 2.094)
        neon_b = 0.5 + 0.5 * math.sin(self._phase * 0.65 + 4.188)

        # Precompute bouncing beam position for scanner (0..1..0)
        scan_pos = 0.5 + 0.5 * math.sin(self._phase * 1.15)

        # Precompute two symmetric outward pulses for ripple
        u1 = (self._phase / (2.0 * math.pi)) % 1.0
        u2 = (u1 + 0.5) % 1.0
        front1, fade1 = u1 * 1.18, 1.0 - u1 * 0.72
        front2, fade2 = u2 * 1.18, 1.0 - u2 * 0.72

        # Precompute strobe gate (crisp double flash)
        st = (self._phase / (2.0 * math.pi)) % 1.0
        strobe_on = 1.0 if (st < 0.18 or 0.30 <= st < 0.44) else 0.06

        # Helper to sample a multi-stop RGB gradient (0..1)
        def _grad(f: float, stops: tuple[tuple[float, tuple[float, float, float]], ...]) -> tuple[float, float, float]:
            u = f % 1.0
            for j in range(len(stops) - 1):
                p0, c0 = stops[j]
                p1, c1 = stops[j + 1]
                if p0 <= u <= p1:
                    k = (u - p0) / max(1e-9, p1 - p0)
                    return (
                        c0[0] + (c1[0] - c0[0]) * k,
                        c0[1] + (c1[1] - c0[1]) * k,
                        c0[2] + (c1[2] - c0[2]) * k,
                    )
            return stops[0][1]

        # Precompute whole-strip custom animation color/luminance when active
        custom_col: tuple[float, float, float] | None = None
        custom_lum: float = base_int
        ph_norm = (self._phase / (2.0 * math.pi)) % 1.0
        if mode == "police_strobe":
            if st < 0.18 or 0.24 <= st < 0.40:
                custom_col, custom_lum = (1.0, 0.0, 0.13), base_int
            elif 0.50 <= st < 0.68 or 0.74 <= st < 0.90:
                custom_col, custom_lum = (0.0, 0.40, 1.0), base_int
            else:
                custom_col, custom_lum = (0.0, 0.0, 0.0), 0.0
        elif mode == "rgb_blackout":
            pal = ((1.0, 0.0, 0.19), (0.0, 1.0, 0.40), (0.0, 0.53, 1.0), (0.0, 0.90, 1.0), (1.0, 0.0, 0.83), (1.0, 0.80, 0.0))
            pos = (self._phase * 0.65) % len(pal)
            sub = pos % 1.0
            custom_col = pal[int(pos)] if sub < 0.62 else (0.0, 0.0, 0.0)
            custom_lum = base_int if sub < 0.62 else 0.0
        elif mode == "club_strobe":
            pal = ((1.0, 0.0, 0.67), (0.0, 0.94, 1.0), (0.66, 1.0, 0.0), (1.0, 0.60, 0.0), (0.55, 0.32, 1.0), (1.0, 0.12, 0.26))
            pos = (self._phase * 0.75) % len(pal)
            sub = pos % 1.0
            on = sub < 0.16 or 0.28 <= sub < 0.44
            custom_col = pal[int(pos)] if on else (0.0, 0.0, 0.0)
            custom_lum = base_int if on else 0.0
        elif mode == "neon_flash":
            pal = ((0.0, 0.90, 1.0), (1.0, 0.0, 0.67), (0.49, 1.0, 0.0), (1.0, 0.67, 0.0), (0.55, 0.32, 1.0), (1.0, 0.12, 0.26))
            pos = (self._phase * 0.55) % len(pal)
            custom_col = pal[int(pos)]
            custom_lum = base_int if (pos % 1.0) < 0.65 else base_int * 0.24
        elif mode == "cyberpunk_pulse":
            custom_col = _grad(ph_norm, ((0.0, (0.0, 0.92, 1.0)), (0.35, (0.47, 0.16, 1.0)), (0.70, (1.0, 0.0, 0.69)), (1.0, (0.0, 0.92, 1.0))))
            custom_lum = base_int * (0.47 + 0.53 * (0.5 + 0.5 * math.sin(self._phase * 1.4)))
        elif mode == "sunset_cycle":
            custom_col = _grad(ph_norm, ((0.0, (1.0, 0.43, 0.0)), (0.32, (1.0, 0.18, 0.41)), (0.66, (0.57, 0.14, 0.82)), (1.0, (1.0, 0.43, 0.0))))
        elif mode == "aurora_bar":
            custom_col = _grad(ph_norm, ((0.0, (0.05, 0.71, 0.47)), (0.34, (0.0, 0.82, 1.0)), (0.68, (0.57, 0.18, 0.94)), (1.0, (0.05, 0.71, 0.47))))
        elif mode == "lava_bar":
            custom_col = _grad(ph_norm, ((0.0, (0.47, 0.04, 0.01)), (0.45, (1.0, 0.25, 0.0)), (0.75, (1.0, 0.69, 0.08)), (1.0, (0.47, 0.04, 0.01))))
            custom_lum = base_int * (0.40 + 0.60 * (0.5 + 0.5 * math.sin(self._phase * 1.2)))
        elif mode == "ocean_bar":
            u = 0.5 + 0.5 * math.sin(self._phase * 0.9)
            custom_col = (0.08 * u, 0.18 + 0.76 * u, 0.61 + 0.39 * u)
            custom_lum = base_int * (0.45 + 0.55 * (0.5 + 0.5 * math.cos(self._phase * 0.7)))
        elif mode == "fire_bar":
            f = 0.5 + 0.5 * math.sin(self._phase * 5.2 + math.sin(self._phase * 9.7))
            custom_col = (1.0, 0.86, 0.27) if f > 0.78 else ((1.0, 0.40, 0.0) if f > 0.48 else (0.80, 0.09, 0.0))
            custom_lum = base_int * (0.18 + 0.82 * f)
        elif mode == "toxic_bar":
            if st > 0.84:
                custom_col, custom_lum = (0.0, 0.0, 0.0), 0.0
            else:
                u = 0.5 + 0.5 * math.sin((st / 0.84) * 2.0 * math.pi)
                custom_col = (0.08 + 0.53 * u, 0.78 + 0.22 * u, 0.07 * u)
                custom_lum = base_int * (0.31 + 0.69 * u)
        elif mode == "gold_pulse":
            u = 0.5 - 0.5 * math.cos(self._phase)
            custom_col = (1.0, 0.51 + 0.37 * u, 0.19 * u)
            custom_lum = base_int * (0.18 + 0.82 * u)
        elif mode == "ice_bar":
            u = 0.5 + 0.5 * math.sin(self._phase * 0.85)
            custom_col = (0.06 + 0.76 * u, 0.47 + 0.53 * u, 1.0)
            custom_lum = base_int * (0.35 + 0.65 * u)
        elif mode == "heartbeat_bar":
            b1 = math.exp(-((st - 0.14) / 0.055) ** 2)
            b2 = 0.72 * math.exp(-((st - 0.30) / 0.065) ** 2)
            custom_col = (rr, gg, bb)
            custom_lum = base_int * (0.11 + 0.89 * min(1.0, max(b1, b2)))
        elif mode == "rainbow_cycle":
            custom_col = (neon_r, neon_g, neon_b)
        elif mode == "breathing_rotate":
            custom_col = (neon_r, neon_g, neon_b)
            custom_lum = base_int * (0.18 + 0.82 * (0.5 + 0.5 * math.sin(self._phase * 1.4)))
        elif mode == "breathing_bar":
            wave = 0.5 - 0.5 * math.cos(self._phase)
            custom_col = (rr, gg, bb)
            custom_lum = base_int * (0.06 + 0.94 * (wave ** 1.35))
        elif mode == "strobe_bar":
            custom_col = (rr, gg, bb) if strobe_on > 0.5 else (0.0, 0.0, 0.0)
            custom_lum = base_int if strobe_on > 0.5 else 0.0
        elif mode == "wave_bar":
            crest = (0.5 + 0.5 * math.sin(self._phase * 1.3)) ** 1.8
            custom_col = (rr, gg, bb)
            custom_lum = base_int * (0.11 + 0.89 * crest)

        for i in range(segs):
            t = i / max(1, segs - 1)
            sx = bar_l + i * seg_w
            if custom_col is not None:
                cr_c, cg_c, cb_c = custom_col
                lum = custom_lum
            elif mode == "rainbow":
                ph = t * 2.0 * math.pi - self._phase
                cr_c = 0.5 + 0.5 * math.sin(ph)
                cg_c = 0.5 + 0.5 * math.sin(ph + 2.094)
                cb_c = 0.5 + 0.5 * math.sin(ph + 4.188)
                lum = base_int
            elif mode == "wave":
                # Smooth flowing directional wave using selected color + bright travelling crest
                crest = 0.14 + 0.86 * ((0.5 + 0.5 * math.sin(t * 2.0 * math.pi - self._phase * 1.4)) ** 1.7)
                cr_c, cg_c, cb_c = rr, gg, bb
                lum = base_int * crest
            elif mode == "neon":
                cr_c, cg_c, cb_c = neon_r, neon_g, neon_b
                lum = base_int
            elif mode == "ripple":
                dist = abs(t - 0.5) * 2.0
                p1 = math.exp(-((dist - front1) / 0.26) ** 2) * fade1
                p2 = math.exp(-((dist - front2) / 0.26) ** 2) * fade2
                cr_c, cg_c, cb_c = rr, gg, bb
                lum = base_int * (0.08 + 0.92 * min(1.0, max(p1, p2)))
            elif mode == "scanner":
                d = abs(t - scan_pos)
                beam = max(0.0, 1.0 - d / 0.20) ** 2.1
                cr_c, cg_c, cb_c = rr, gg, bb
                lum = base_int * (0.07 + 0.93 * beam)
            elif mode == "strobe":
                cr_c, cg_c, cb_c = rr, gg, bb
                lum = base_int * strobe_on
            elif mode in ("breathing", "breath", "pulse"):
                wave = 0.20 + 0.80 * (0.5 + 0.5 * math.sin(self._phase * 1.25))
                cr_c, cg_c, cb_c = rr, gg, bb
                lum = base_int * wave
            else:
                cr_c, cg_c, cb_c = rr, gg, bb
                lum = base_int

            # Soft outer bloom
            cr.set_source_rgba(cr_c, cg_c, cb_c, 0.26 * lum)
            cr.rectangle(sx - 1.0, cy - bar_h * 0.9, seg_w + 2.0, bar_h * 1.8)
            cr.fill()
            # Bright core strip
            cr.set_source_rgba(cr_c, cg_c, cb_c, 0.14 + 0.86 * lum)
            cr.rectangle(sx, cy - bar_h * 0.42, seg_w + 0.5, bar_h * 0.84)
            cr.fill()

        # Subtle center exhaust notch accents
        mid = (bar_l + bar_r) * 0.5
        cr.set_line_width(2.4)
        cr.set_source_rgba(0.043, 0.047, 0.059, 1.0)
        cr.move_to(mid - 16.0, cy - bar_h * 0.55)
        cr.line_to(mid - 12.0, cy + bar_h * 0.55)
        cr.move_to(mid + 16.0, cy - bar_h * 0.55)
        cr.line_to(mid + 12.0, cy + bar_h * 0.55)
        cr.stroke()


class SparkChart(Gtk.DrawingArea):
    """TMOG / Mission-Center style continuous strip chart with smooth 30 FPS
    sub-pixel leftward scrolling, Bezier curves, scrolling grid, and hover readout."""

    def __init__(
        self,
        title: str = "",
        *,
        accent: str = "#00b0c8",
        secondary_accent: str = "#f43f5e",
        primary_label: str = "",
        secondary_label: str = "",
        min_val: float = 0.0,
        max_val: float = 100.0,
        auto_scale: bool = False,
        unit: str = "%",
        height: int = 160,
        max_points: int = 60,
        sample_interval: float = 2.0,
    ):
        super().__init__()
        self.title = title
        self.accent = accent
        self.secondary_accent = secondary_accent
        self.primary_label = primary_label
        self.secondary_label = secondary_label
        self.min_val = min_val
        self.max_val = max_val
        self.auto_scale = auto_scale
        self.unit = unit
        self._max_points = max(10, int(max_points))
        self._sample_interval = max(0.5, float(sample_interval))
        self._values: list[float] = []
        self._secondary: list[float] = []
        self._last_sample_ts = time.monotonic()
        self._scroll_phase = 0.0
        self._disp_hi: float | None = None
        self._timer_id = 0
        self._hover_x: float | None = None
        self._last_drawn_c1: list[tuple[float, float]] = []
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_draw_func(self._draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def _on_map(self, _w) -> None:
        if self._timer_id == 0:
            self._timer_id = GLib.timeout_add(33, self._tick)

    def _on_unmap(self, _w) -> None:
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        dirty = False
        if len(self._values) >= 2:
            now = time.monotonic()
            new_phase = min(1.0, max(0.0, (now - self._last_sample_ts) / self._sample_interval))
            if abs(new_phase - self._scroll_phase) > 0.002:
                self._scroll_phase = new_phase
                dirty = True
        if self.auto_scale:
            all_vals = [*self._values, *self._secondary]
            if all_vals:
                peak = max(all_vals)
                target_hi = peak * 1.18 if peak > 0 else 10.0
                if self._disp_hi is None:
                    self._disp_hi = target_hi
                else:
                    diff = target_hi - self._disp_hi
                    if abs(diff) > max(0.05, target_hi * 0.003):
                        self._disp_hi += diff * 0.16
                        dirty = True
                    elif diff != 0.0:
                        self._disp_hi = target_hi
                        dirty = True
        if dirty:
            self.queue_draw()
        return True

    def _on_motion(self, _ctrl, x: float, _y: float) -> None:
        self._hover_x = x
        self.queue_draw()

    def _on_leave(self, _ctrl) -> None:
        self._hover_x = None
        self.queue_draw()

    def set_data(
        self,
        values: Sequence[float],
        *,
        secondary: Sequence[float] | None = None,
        accent: str | None = None,
        unit: str | None = None,
    ) -> None:
        new_vals = [float(v) for v in values]
        new_sec = [float(v) for v in secondary] if secondary is not None else []
        changed = (new_vals != self._values) or (new_sec != self._secondary)
        if changed and self._values:
            now = time.monotonic()
            dt = now - self._last_sample_ts
            if 0.3 <= dt <= 10.0:
                self._sample_interval = self._sample_interval * 0.7 + dt * 0.3
            self._last_sample_ts = now
            self._scroll_phase = 0.0
        elif not self._values and new_vals:
            self._last_sample_ts = time.monotonic()
            self._scroll_phase = 0.0
        self._values = new_vals
        self._secondary = new_sec
        if accent is not None:
            self.accent = accent
        if unit is not None:
            self.unit = unit
        self.queue_draw()

    def _trace_smooth_curve(self, cr, coords: Sequence[tuple[float, float]]) -> None:
        cr.move_to(*coords[0])
        if len(coords) == 2:
            cr.line_to(*coords[1])
            return
        for i in range(len(coords) - 1):
            x1, y1 = coords[i]
            x2, y2 = coords[i + 1]
            cx = (x1 + x2) * 0.5
            cr.curve_to(cx, y1, cx, y2, x2, y2)

    def _draw_series(self, cr, pts: Sequence[float], x0: float, y0: float,
                     w: float, h: float, lo: float, hi: float,
                     color_hex: str, fill_alpha: float) -> list[tuple[float, float]]:
        if len(pts) < 2 or hi <= lo:
            return []
        # Right-anchored strip-chart spacing scrolling continuously leftward
        slots = max(1, self._max_points - 1)
        step = w / slots
        scroll_px = self._scroll_phase * step
        right_x = x0 + w - scroll_px
        n = len(pts)
        coords = [
            (
                right_x - (n - 1 - i) * step,
                y0 + h - max(0.0, min(1.0, (v - lo) / (hi - lo))) * h,
            )
            for i, v in enumerate(pts)
        ]
        # Hold the flat live edge to the right border as the history scrolls left
        if scroll_px > 0.2:
            coords.append((x0 + w, coords[-1][1]))
        r, g, b, _ = hex_to_rgba(color_hex)

        # Smooth multi-stop vertical area gradient
        cr.new_path()
        cr.move_to(coords[0][0], y0 + h)
        cr.line_to(*coords[0])
        if len(coords) == 2:
            cr.line_to(*coords[1])
        else:
            for i in range(len(coords) - 1):
                x1, y1 = coords[i]
                x2, y2 = coords[i + 1]
                cx = (x1 + x2) * 0.5
                cr.curve_to(cx, y1, cx, y2, x2, y2)
        cr.line_to(coords[-1][0], y0 + h)
        cr.close_path()

        grad = cairo.LinearGradient(0.0, y0, 0.0, y0 + h)
        grad.add_color_stop_rgba(0.0, r, g, b, fill_alpha * 1.45)
        grad.add_color_stop_rgba(0.55, r, g, b, fill_alpha * 0.55)
        grad.add_color_stop_rgba(1.0, r, g, b, 0.01)
        cr.set_source(grad)
        cr.fill()

        # Soft outer glow stroke
        cr.new_path()
        self._trace_smooth_curve(cr, coords)
        cr.set_line_width(4.5)
        cr.set_source_rgba(r, g, b, 0.16)
        cr.stroke()

        # Crisp core line
        cr.new_path()
        self._trace_smooth_curve(cr, coords)
        cr.set_line_width(2.0)
        cr.set_source_rgba(r, g, b, 0.98)
        cr.stroke()

        # Live glowing endpoint ring pinned at right border
        lx, ly = coords[-1]
        cr.arc(lx, ly, 5.2, 0, 2 * math.pi)
        cr.set_source_rgba(r, g, b, 0.25)
        cr.fill()
        cr.arc(lx, ly, 2.7, 0, 2 * math.pi)
        cr.set_source_rgba(min(1.0, r + 0.25), min(1.0, g + 0.25), min(1.0, b + 0.25), 1.0)
        cr.fill()
        return coords[:n]

    def _draw(self, _area, cr, width: int, height: int) -> None:
        pad_l, pad_r, pad_t, pad_b = 34.0, 10.0, 26.0, 10.0
        w = max(20.0, width - pad_l - pad_r)
        h = max(20.0, height - pad_t - pad_b)

        all_vals = [*self._values, *self._secondary]
        lo = self.min_val
        hi = self.max_val
        if self.auto_scale and all_vals:
            lo = 0.0
            if self._disp_hi is not None and self._disp_hi > 0:
                hi = self._disp_hi
            else:
                peak = max(all_vals)
                hi = peak * 1.18 if peak > 0 else 10.0

        # Chart plot area
        cr.set_source_rgba(0.055, 0.063, 0.082, 1.0)
        cr.rectangle(pad_l, pad_t, w, h)
        cr.fill()

        # Horizontal + vertical grid & Y-axis ticks
        cr.set_line_width(1.0)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(8.5)
        for i in range(5):
            frac = i / 4.0
            gy = pad_t + h * frac
            cr.set_source_rgba(0.58, 0.64, 0.72, 0.08)
            cr.move_to(pad_l, gy)
            cr.line_to(pad_l + w, gy)
            cr.stroke()
            if i in (0, 2, 4):
                tick_val = hi - (hi - lo) * frac
                tstr = f"{tick_val:.0f}" if hi >= 10 else f"{tick_val:.1f}"
                ext = cr.text_extents(tstr)
                cr.set_source_rgba(0.50, 0.57, 0.67, 0.72)
                cr.move_to(pad_l - ext.width - 6.0, gy + 3.0)
                cr.show_text(tstr)
        # Scrolling vertical grid lines in lockstep with the curve (TMOG style)
        grid_cols = 6
        grid_spacing = w / grid_cols
        grid_scroll = ((len(self._values) + self._scroll_phase) * (w / max(1, self._max_points - 1))) % grid_spacing
        cr.save()
        cr.rectangle(pad_l, pad_t, w, h)
        cr.clip()
        for i in range(grid_cols + 2):
            gx = pad_l + w - grid_scroll - (i - 1) * grid_spacing
            if pad_l <= gx <= pad_l + w:
                cr.set_source_rgba(0.58, 0.64, 0.72, 0.07)
                cr.move_to(gx, pad_t)
                cr.line_to(gx, pad_t + h)
                cr.stroke()

        c1 = self._draw_series(cr, self._values, pad_l, pad_t, w, h, lo, hi, self.accent, 0.22)
        if self._secondary:
            self._draw_series(
                cr, self._secondary, pad_l, pad_t, w, h, lo, hi,
                self.secondary_accent, 0.14,
            )
        cr.restore()

        # Hover vertical crosshair + value readout snapped to nearest scrolled point
        if self._hover_x is not None and pad_l <= self._hover_x <= pad_l + w and c1:
            idx = min(range(len(c1)), key=lambda j: abs(c1[j][0] - self._hover_x))
            hx, hy = c1[idx]
            cr.set_line_width(1.0)
            cr.set_source_rgba(0.88, 0.92, 0.98, 0.28)
            cr.move_to(hx, pad_t)
            cr.line_to(hx, pad_t + h)
            cr.stroke()
            cr.arc(hx, hy, 4.0, 0, 2 * math.pi)
            cr.set_source_rgba(*hex_to_rgba(self.accent, 1.0))
            cr.fill()

            unit_s = f" {self.unit}" if self.unit else ""
            tip = f"{self._values[idx]:.1f}{unit_s}"
            if self._secondary and idx < len(self._secondary):
                tip += f"  /  {self._secondary[idx]:.1f}{unit_s}"
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(9.5)
            te = cr.text_extents(tip)
            tx = min(pad_l + w - te.width - 10.0, max(pad_l + 6.0, hx + 8.0))
            ty = max(pad_t + 16.0, hy - 8.0)
            cr.set_source_rgba(0.08, 0.10, 0.13, 0.92)
            cr.rectangle(tx - 4.0, ty - 11.0, te.width + 8.0, 15.0)
            cr.fill()
            cr.set_source_rgba(0.95, 0.97, 0.99, 0.98)
            cr.move_to(tx, ty)
            cr.show_text(tip)

        # Subtle plot border
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.58, 0.64, 0.72, 0.16)
        cr.rectangle(pad_l, pad_t, w, h)
        cr.stroke()

        # Header title + optional legend pills
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(10.0)
        cr.set_source_rgba(0.62, 0.68, 0.76, 0.95)
        cr.move_to(pad_l, 15.5)
        title_s = self.title.upper()
        cr.show_text(title_s)
        tx_leg = pad_l + cr.text_extents(title_s).x_advance + 14.0
        for lbl, col in ((self.primary_label, self.accent), (self.secondary_label, self.secondary_accent)):
            if not lbl:
                continue
            cr.set_source_rgba(*hex_to_rgba(col, 0.95))
            cr.arc(tx_leg + 4.0, 12.0, 3.2, 0, 2 * math.pi)
            cr.fill()
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(9.0)
            cr.set_source_rgba(0.75, 0.80, 0.88, 0.88)
            cr.move_to(tx_leg + 11.0, 15.0)
            cr.show_text(lbl)
            tx_leg += cr.text_extents(lbl).x_advance + 22.0

        # Right-aligned current value & min/avg/max summary
        if self._values:
            cur = self._values[-1]
            mn = min(self._values)
            mx = max(self._values)
            avg = sum(self._values) / len(self._values)
            unit_s = f" {self.unit}" if self.unit else ""
            stats_text = f"min {mn:.0f}  avg {avg:.0f}  max {mx:.0f}{unit_s}"
            cur_text = f"{cur:.1f}{unit_s}"

            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(10.5)
            ext = cr.text_extents(cur_text)
            cr.set_source_rgba(*hex_to_rgba(self.accent, 0.98))
            cur_x = pad_l + w - ext.width - ext.x_bearing
            cr.move_to(cur_x, 15.5)
            cr.show_text(cur_text)

            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(9.0)
            sext = cr.text_extents(stats_text)
            if cur_x - sext.width - 14.0 > tx_leg + 6.0:
                cr.set_source_rgba(0.52, 0.59, 0.69, 0.78)
                cr.move_to(cur_x - sext.width - 14.0, 15.0)
                cr.show_text(stats_text)


class CpuCoreBars(Gtk.DrawingArea):
    """Dynamic smooth-animated vertical per-logical-CPU bar chart with hybrid P/E topology."""

    def __init__(self, *, height: int = 196):
        super().__init__()
        self._targets: list[float] = []
        self._display: list[float] = []
        self._peaks: list[float] = []
        self._p_cores: set[int] = set()
        self._e_cores: set[int] = set()
        self._is_hybrid = False
        self._freqs_mhz: dict[int, float] = {}
        self._accent = "#00b0c8"
        self._hovered_idx: int | None = None
        self._timer_id = 0
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self._on_query_tooltip)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.set_draw_func(self._draw)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def _on_map(self, _w) -> None:
        if self._timer_id == 0:
            self._timer_id = GLib.timeout_add(33, self._tick)

    def _on_unmap(self, _w) -> None:
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        dirty = False
        for i, target in enumerate(self._targets):
            diff = target - self._display[i]
            if abs(diff) > 0.15:
                self._display[i] += diff * 0.22
                dirty = True
            elif abs(diff) > 0.0:
                self._display[i] = target
                dirty = True
            # Smooth decaying peak-hold cap
            floor = max(target, self._display[i])
            if self._peaks[i] > floor + 0.1:
                self._peaks[i] = max(floor, self._peaks[i] - 0.35)
                dirty = True
        if dirty:
            self.queue_draw()
        return True

    def _hit_index(self, x: float) -> int | None:
        n = len(self._targets)
        if n == 0:
            return None
        width = max(1, self.get_width())
        pad_l, pad_r = 30.0, 10.0
        plot_w = max(1.0, width - pad_l - pad_r)
        rel = (x - pad_l) / plot_w
        if rel < 0.0 or rel >= 1.0:
            return None
        return min(n - 1, int(rel * n))

    def _on_motion(self, _ctrl, x: float, _y: float) -> None:
        idx = self._hit_index(x)
        if idx != self._hovered_idx:
            self._hovered_idx = idx
            self.queue_draw()

    def _on_leave(self, _ctrl) -> None:
        if self._hovered_idx is not None:
            self._hovered_idx = None
            self.queue_draw()

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.queue_draw()

    def set_data(
        self,
        per_core_usage: Sequence[float],
        *,
        is_hybrid: bool = False,
        p_cores: Sequence[int] = (),
        e_cores: Sequence[int] = (),
        freqs_mhz: dict[int, float] | None = None,
    ) -> None:
        vals = [max(0.0, min(100.0, float(v))) for v in per_core_usage]
        if len(vals) != len(self._targets):
            self._targets = list(vals)
            self._display = list(vals)
            self._peaks = list(vals)
        else:
            self._targets = vals
            for i, v in enumerate(vals):
                if v > self._peaks[i]:
                    self._peaks[i] = v
        self._is_hybrid = bool(is_hybrid and p_cores and e_cores)
        self._p_cores = set(p_cores) if self._is_hybrid else set()
        self._e_cores = set(e_cores) if self._is_hybrid else set()
        self._freqs_mhz = dict(freqs_mhz) if freqs_mhz else {}
        self.queue_draw()

    def _on_query_tooltip(self, _w, x: int, _y: int, _kbd: bool, tooltip: Gtk.Tooltip) -> bool:
        idx = self._hit_index(float(x))
        if idx is None:
            return False
        kind = "P-core" if idx in self._p_cores else "E-core" if idx in self._e_cores else "Core"
        freq = self._freqs_mhz.get(idx)
        freq_s = f" · {freq:.0f} MHz" if freq is not None else ""
        tooltip.set_text(f"CPU {idx} ({kind}): {self._targets[idx]:.1f}%{freq_s}")
        return True

    def _draw(self, _area, cr, width: int, height: int) -> None:
        pad_l, pad_r, pad_t, pad_b = 30.0, 10.0, 24.0, 20.0
        w = max(20.0, width - pad_l - pad_r)
        h = max(20.0, height - pad_t - pad_b)

        # Header + legend
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(10.0)
        cr.set_source_rgba(0.62, 0.68, 0.76, 0.95)
        cr.move_to(pad_l, 15.0)
        cr.show_text(f"LOGICAL CORES ({len(self._targets)})" if self._targets else "LOGICAL CORES")

        if self._is_hybrid:
            lx = pad_l + w - 134.0
            for label, hx in (("P-CORE", self._accent), ("E-CORE", "#60a5fa")):
                cr.set_source_rgba(*hex_to_rgba(hx, 0.95))
                cr.rectangle(lx, 7.0, 8.0, 8.0)
                cr.fill()
                cr.select_font_face("Sans", 0, 0)
                cr.set_source_rgba(0.75, 0.80, 0.87, 0.88)
                cr.set_font_size(9.0)
                cr.move_to(lx + 12.0, 14.5)
                cr.show_text(label)
                lx += 68.0

        # Background grid
        cr.set_source_rgba(0.055, 0.063, 0.082, 1.0)
        cr.rectangle(pad_l, pad_t, w, h)
        cr.fill()

        cr.set_line_width(1.0)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(8.5)
        for pct in (0, 50, 100):
            gy = pad_t + h * (1.0 - pct / 100.0)
            cr.set_source_rgba(0.58, 0.64, 0.72, 0.09)
            cr.move_to(pad_l, gy)
            cr.line_to(pad_l + w, gy)
            cr.stroke()
            cr.set_source_rgba(0.50, 0.57, 0.67, 0.75)
            cr.move_to(2.0, gy + 3.0)
            cr.show_text(f"{pct}")

        n = len(self._display)
        if n == 0:
            cr.set_font_size(11.0)
            cr.set_source_rgba(0.55, 0.62, 0.72, 0.70)
            cr.move_to(pad_l + 12.0, pad_t + h / 2.0)
            cr.show_text("Collecting per-core sample…")
            return

        slot = w / n
        gap = max(2.0, min(5.0, slot * 0.24))
        bar_w = max(2.0, slot - gap)

        for i, val in enumerate(self._display):
            x = pad_l + i * slot + gap / 2.0
            bh = h * (val / 100.0)
            y = pad_t + h - bh
            is_hov = (i == self._hovered_idx)

            if self._is_hybrid and i in self._e_cores:
                col_hex = "#60a5fa"
            else:
                col_hex = ramp_color(val / 100.0, self._accent, 0.76, 0.90)
            r, g, b, _ = hex_to_rgba(col_hex)

            # Bar background track
            cr.set_source_rgba(0.58, 0.64, 0.72, 0.11 if is_hov else 0.05)
            cr.rectangle(x, pad_t, bar_w, h)
            cr.fill()

            # Rounded-top vertical gradient bar
            if bh > 1.0:
                rad = min(3.0, bar_w * 0.4, bh * 0.45)
                cr.new_path()
                cr.move_to(x, pad_t + h)
                cr.line_to(x, y + rad)
                cr.arc(x + rad, y + rad, rad, math.pi, 1.5 * math.pi)
                cr.arc(x + bar_w - rad, y + rad, rad, 1.5 * math.pi, 2.0 * math.pi)
                cr.line_to(x + bar_w, pad_t + h)
                cr.close_path()

                grad = cairo.LinearGradient(0.0, y, 0.0, pad_t + h)
                bright = 1.0 if is_hov else 0.92
                grad.add_color_stop_rgba(0.0, min(1.0, r + 0.18), min(1.0, g + 0.18), min(1.0, b + 0.18), bright)
                grad.add_color_stop_rgba(1.0, r * 0.45, g * 0.45, b * 0.45, 0.78)
                cr.set_source(grad)
                cr.fill()

            # Smooth decaying peak-hold cap
            peak_y = pad_t + h - h * (self._peaks[i] / 100.0)
            cr.set_source_rgba(min(1.0, r + 0.25), min(1.0, g + 0.25), min(1.0, b + 0.25), 0.98)
            cr.rectangle(x, max(pad_t, peak_y - 1.8), bar_w, 2.2)
            cr.fill()

            # Sparse index labels
            if n <= 16 or i % 2 == 0 or is_hov:
                cr.set_font_size(8.0)
                cr.set_source_rgba(0.95, 0.97, 1.0, 0.98) if is_hov else cr.set_source_rgba(0.55, 0.62, 0.72, 0.78)
                lbl = str(i)
                ext = cr.text_extents(lbl)
                cr.move_to(x + bar_w / 2.0 - ext.width / 2.0 - ext.x_bearing, pad_t + h + 13.0)
                cr.show_text(lbl)


class ColorWheel(Gtk.DrawingArea):
    """Interactive Venator-style HSV color wheel with draggable crosshair dot.

    Outer ring is full-saturation hue (S=1.0, V=1.0), smoothly fading to white
    at the center. Emits `on_change(hex_color)` while dragging and optional
    `on_commit(hex_color)` on pointer release.
    """

    def __init__(
        self,
        initial_hex: str = "#00b0c8",
        size: int = 148,
        on_change: Callable[[str], None] | None = None,
        on_commit: Callable[[str], None] | None = None,
    ):
        super().__init__()
        self._size = int(size)
        self._on_change = on_change
        self._on_commit = on_commit
        self._hue = 0.52
        self._sat = 1.0
        self._drag_origin: tuple[float, float] = (0.0, 0.0)
        self._surface: cairo.ImageSurface | None = None
        self._surface_dim = 0

        self.set_content_width(self._size)
        self.set_content_height(self._size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.set_hexpand(False)
        self.set_vexpand(False)
        self.set_cursor_from_name("crosshair")
        self.set_draw_func(self._draw)
        self.set_hex(initial_hex)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

    def _current_hex(self) -> str:
        import colorsys

        r, g, b = colorsys.hsv_to_rgb(self._hue, self._sat, 1.0)
        return (
            f"#{int(round(r * 255)):02x}"
            f"{int(round(g * 255)):02x}"
            f"{int(round(b * 255)):02x}"
        )

    def set_hex(self, hex_color: str) -> None:
        import colorsys

        r, g, b, _ = hex_to_rgba(hex_color)
        h, s, _v = colorsys.rgb_to_hsv(r, g, b)
        self._hue = h
        self._sat = max(0.0, min(1.0, s))
        self.queue_draw()

    def _pick_at(self, x: float, y: float, *, commit: bool = False) -> None:
        w = max(1.0, float(self.get_width() or self._size))
        h = max(1.0, float(self.get_height() or self._size))
        cx, cy = w * 0.5, h * 0.5
        radius = max(1.0, min(cx, cy) - 8.0)
        dx = x - cx
        dy = y - cy
        dist = math.hypot(dx, dy)
        self._sat = max(0.0, min(1.0, dist / radius))
        angle = math.atan2(dy, dx)
        if angle < 0:
            angle += 2.0 * math.pi
        self._hue = angle / (2.0 * math.pi)
        self.queue_draw()
        hx = self._current_hex()
        if self._on_change is not None:
            self._on_change(hx)
        if commit and self._on_commit is not None:
            self._on_commit(hx)

    def _on_drag_begin(self, _g, start_x: float, start_y: float) -> None:
        self._drag_origin = (start_x, start_y)
        self._pick_at(start_x, start_y, commit=False)

    def _on_drag_update(self, _g, offset_x: float, offset_y: float) -> None:
        self._pick_at(self._drag_origin[0] + offset_x, self._drag_origin[1] + offset_y, commit=False)

    def _on_drag_end(self, _g, offset_x: float, offset_y: float) -> None:
        self._pick_at(self._drag_origin[0] + offset_x, self._drag_origin[1] + offset_y, commit=True)

    def _ensure_surface(self, dim: int) -> cairo.ImageSurface:
        if self._surface is not None and self._surface_dim == dim:
            return self._surface
        import colorsys

        buf = bytearray(dim * dim * 4)
        cx = cy = dim * 0.5
        radius = max(1.0, dim * 0.5 - 8.0)
        r_outer = radius + 1.2
        two_pi = 2.0 * math.pi
        for py in range(dim):
            dy = py + 0.5 - cy
            row_off = py * dim * 4
            for px in range(dim):
                dx = px + 0.5 - cx
                dist = math.hypot(dx, dy)
                if dist > r_outer:
                    continue
                alpha = 1.0 if dist <= radius else max(0.0, 1.0 - (dist - radius) / 1.2)
                sat = min(1.0, dist / radius)
                angle = math.atan2(dy, dx)
                if angle < 0:
                    angle += two_pi
                rf, gf, bf = colorsys.hsv_to_rgb(angle / two_pi, sat, 1.0)
                a = int(round(alpha * 255.0))
                off = row_off + px * 4
                # CAIRO_FORMAT_ARGB32 is premultiplied BGRA on little-endian
                buf[off + 0] = int(round(bf * a))
                buf[off + 1] = int(round(gf * a))
                buf[off + 2] = int(round(rf * a))
                buf[off + 3] = a
        self._surface = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, dim, dim, dim * 4)
        self._surface_dim = dim
        return self._surface

    def _draw(self, _area, cr, width: int, height: int) -> None:
        dim = max(32, min(width, height))
        ox = (width - dim) * 0.5
        oy = (height - dim) * 0.5
        cx = width * 0.5
        cy = height * 0.5
        radius = max(1.0, dim * 0.5 - 8.0)

        # Subtle dark bezel ring
        cr.arc(cx, cy, radius + 3.0, 0, 2.0 * math.pi)
        cr.set_source_rgba(0.08, 0.10, 0.14, 0.92)
        cr.fill()
        cr.arc(cx, cy, radius + 3.0, 0, 2.0 * math.pi)
        cr.set_line_width(1.2)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.stroke()

        # Cached HSV color wheel image
        surf = self._ensure_surface(dim)
        cr.set_source_surface(surf, ox, oy)
        cr.paint()

        # Selected crosshair dot
        angle = self._hue * 2.0 * math.pi
        px = cx + math.cos(angle) * (self._sat * radius)
        py = cy + math.sin(angle) * (self._sat * radius)
        r, g, b, _ = hex_to_rgba(self._current_hex())

        cr.arc(px, py, 8.0, 0, 2.0 * math.pi)
        cr.set_line_width(2.4)
        cr.set_source_rgba(0.05, 0.06, 0.09, 0.92)
        cr.stroke()

        cr.arc(px, py, 6.2, 0, 2.0 * math.pi)
        cr.set_source_rgba(r, g, b, 1.0)
        cr.fill_preserve()
        cr.set_line_width(2.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.stroke()

