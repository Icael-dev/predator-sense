# SPDX-License-Identifier: GPL-2.0-only
"""Lighting Studio page inspired by predator-sense2: live backlit keyboard + lightbar
preview, clickable effect tile grid, circular color swatches, and unified scenes."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk

from app.data import POWER_LABELS, PredatorSenseClient, parse_color
from app.theme import PROFILE_ACCENTS
from app.widgets import FacetedCard, KeyboardPreview, make_card, make_label, make_pill, set_pill

_EFFECT_ICONS: dict[str, str] = {
    "off": "⏻",
    "static": "◆",
    "breathing": "◉",
    "breath": "◉",
    "wave": "≈",
    "neon": "◈",
    "rainbow": "✦",
    "shifting": "⇄",
    "zoom": "◎",
    "aura": "✧",
}

_SWATCH_COLORS: tuple[str, ...] = (
    "#00cce6",
    "#148bf9",
    "#56f2ce",
    "#6fcf52",
    "#facc15",
    "#fa6616",
    "#fd164c",
    "#a855f7",
    "#f8fafc",
)

_MODE_ORDER: tuple[str, ...] = (
    "low-power",
    "quiet",
    "balanced",
    "balanced-performance",
    "performance",
)


def _rgba_to_hex(rgba: Gdk.RGBA) -> str:
    return (
        f"#{int(round(rgba.red * 255)):02x}"
        f"{int(round(rgba.green * 255)):02x}"
        f"{int(round(rgba.blue * 255)):02x}"
    )


def _apply_swatch_css(widget: Gtk.Widget, hex_color: str) -> None:
    provider = Gtk.CssProvider()
    css = f"button.ps-swatch {{ background-color: {hex_color}; background-image: none; }}"
    provider.load_from_data(css.encode("utf-8"))
    widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def _make_color_picker(
    initial_hex: str,
    on_change: Callable[[str], None] | None = None,
) -> tuple[Gtk.Box, Gtk.Entry, Gtk.ColorDialogButton | None]:
    """Return a row containing a synced native color button (GTK 4.10+) and hex Entry."""
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    entry = Gtk.Entry()
    entry.set_text(initial_hex)
    entry.set_placeholder_text("#RRGGBB")
    entry.set_hexpand(True)

    btn = None
    syncing = {"active": False}

    if hasattr(Gtk, "ColorDialogButton") and hasattr(Gtk, "ColorDialog"):
        dialog = Gtk.ColorDialog(with_alpha=False)
        btn = Gtk.ColorDialogButton(dialog=dialog)
        rgba = Gdk.RGBA()
        if rgba.parse(initial_hex):
            btn.set_rgba(rgba)

        def _on_rgba(_w, _p) -> None:
            if syncing["active"]:
                return
            syncing["active"] = True
            try:
                hx = _rgba_to_hex(btn.get_rgba())
                entry.set_text(hx)
                if on_change is not None:
                    on_change(hx)
            finally:
                syncing["active"] = False

        btn.connect("notify::rgba", _on_rgba)
        row.append(btn)

    def _on_entry(_w) -> None:
        if syncing["active"]:
            return
        norm = parse_color(entry.get_text())
        if norm:
            if btn is not None:
                parsed = Gdk.RGBA()
                if parsed.parse(norm):
                    syncing["active"] = True
                    try:
                        btn.set_rgba(parsed)
                    finally:
                        syncing["active"] = False
            if on_change is not None:
                on_change(norm)

    entry.connect("changed", _on_entry)
    row.append(entry)
    return row, entry, btn


class LightingPage(Gtk.ScrolledWindow):
    def __init__(
        self,
        client: PredatorSenseClient | None,
        run_action: Callable[[str, Callable[[], Any]], None],
        notify: Callable[[str], None],
    ):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self.client = client
        self._run_action = run_action
        self._notify = notify
        self._accent = "#00cce6"
        self._faceted_cards: list[FacetedCard] = []
        self._effect_btns: dict[str, Gtk.Button] = {}
        self._anim_btns: dict[str, Gtk.Button] = {}
        self._mode_pills: dict[str, Gtk.Label] = {}

        self.kb_modes = (
            self.client.available_modes()
            if self.client
            else ["off", "static", "breathing", "rainbow"]
        )
        if not self.kb_modes:
            self.kb_modes = ["off", "static", "breathing", "rainbow"]
        cur_mode = (self.client.get_mode() if self.client else "") or self.kb_modes[0]
        self._selected_kb_mode = cur_mode if cur_mode in self.kb_modes else self.kb_modes[0]

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(18)
        root.set_margin_bottom(24)
        root.set_margin_start(22)
        root.set_margin_end(22)
        self.set_child(root)

        # ---- Title + inline power-mode indicator strip (psense-5.png vibe)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hleft.set_hexpand(True)
        hleft.append(make_label("LIGHTING STUDIO", "ps-eyebrow"))
        hleft.append(make_label("Keyboard RGB & Rear Lightbar", "ps-hero-title"))
        head.append(hleft)

        strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        strip.set_valign(Gtk.Align.CENTER)
        for pkey in _MODE_ORDER:
            pal = PROFILE_ACCENTS.get(pkey, PROFILE_ACCENTS["default"])
            lbl = make_label(f"● {POWER_LABELS.get(pkey, pkey)}", "ps-muted")
            prov = Gtk.CssProvider()
            prov.load_from_data(f"label {{ color: {pal['hex']}; font-size: 11px; }}".encode("utf-8"))
            lbl.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            lbl.set_opacity(0.42)
            strip.append(lbl)
            self._mode_pills[pkey] = lbl
        head.append(strip)
        root.append(head)

        # ---- Main row: wide glowing preview (left) + Effects & Color panel (right)
        main_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        main_row.set_hexpand(True)

        preview_card = self._build_preview_card()
        preview_card.set_hexpand(True)
        main_row.append(preview_card)

        controls_card = self._build_effects_card()
        controls_card.set_size_request(356, -1)
        main_row.append(controls_card)
        root.append(main_row)

        # ---- Rear lightbar card
        root.append(self._build_lightbar_card())

        # ---- Unified scenes & keyboard designs/animations
        if self.client is not None:
            root.append(self._build_scenes_card())
            root.append(self._build_presets_card())

        self._sync_preview()

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        for card in self._faceted_cards:
            card.set_accent(hex_color)

    def _control_row(self, parent: Gtk.Box, label_text: str, widget: Gtk.Widget) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lbl = make_label(label_text, "ps-muted")
        lbl.set_size_request(112, -1)
        widget.set_hexpand(True)
        row.append(lbl)
        row.append(widget)
        parent.append(row)

    def _build_preview_card(self) -> FacetedCard:
        card = FacetedCard("KEYBOARD & REAR LIGHTBAR PREVIEW", accent=self._accent, spacing=12)
        self._faceted_cards.append(card)

        self.preview = KeyboardPreview(height=188)
        card.content.append(self.preview)

        self.kb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.kb_brightness.set_draw_value(True)
        self.kb_brightness.set_value(self.client.get_brightness() if self.client else 180)
        self.kb_brightness.connect("value-changed", lambda _s: self._sync_preview())

        self.kb_timeout = Gtk.SpinButton.new_with_range(0, 60, 5)
        self.kb_timeout.set_tooltip_text("Inactivity timeout in seconds (0 = disabled)")

        self._control_row(card.content, "Keyboard Brightness", self.kb_brightness)
        self._control_row(card.content, "Idle Timeout (s)", self.kb_timeout)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.kb_apply_btn = Gtk.Button(label="Apply Keyboard")
        self.kb_apply_btn.add_css_class("ps-btn-primary")
        self.kb_apply_btn.connect("clicked", self._on_apply_keyboard)
        self.kb_off_btn = Gtk.Button(label="LEDs Off")
        self.kb_off_btn.add_css_class("ps-btn-danger")
        self.kb_off_btn.connect(
            "clicked",
            lambda _b: self._run_action("keyboard off", self.client.rgb_off) if self.client else None,
        )
        self.kb_stop_btn = Gtk.Button(label="Stop Anim")
        self.kb_stop_btn.add_css_class("ps-btn-chip")
        self.kb_stop_btn.connect(
            "clicked",
            lambda _b: self._run_action("stop animation", lambda: self.client._run("bg", "stop"))
            if self.client else None,
        )
        for btn in (self.kb_apply_btn, self.kb_off_btn, self.kb_stop_btn):
            btn.set_sensitive(self.client is not None)
            actions.append(btn)
        card.content.append(actions)
        return card

    def _build_effects_card(self) -> Gtk.Box:
        card = make_card("ps-card-flat", spacing=12)

        card.append(make_label("EFFECT", "ps-section-title"))
        eflow = Gtk.FlowBox()
        eflow.set_selection_mode(Gtk.SelectionMode.NONE)
        eflow.set_row_spacing(8)
        eflow.set_column_spacing(8)
        eflow.set_max_children_per_line(3)
        eflow.set_homogeneous(True)

        for mode in self.kb_modes:
            btn = Gtk.Button()
            btn.add_css_class("ps-effect-tile")
            if mode == self._selected_kb_mode:
                btn.add_css_class("active")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            inner.set_halign(Gtk.Align.CENTER)
            inner.set_valign(Gtk.Align.CENTER)
            icon_lbl = make_label(_EFFECT_ICONS.get(mode.lower(), "◈"), "", xalign=0.5)
            txt_lbl = make_label(mode.replace("_", " ").title(), "ps-muted", xalign=0.5)
            inner.append(icon_lbl)
            inner.append(txt_lbl)
            btn.set_child(inner)
            btn.connect("clicked", self._on_effect_clicked, mode)
            eflow.append(btn)
            self._effect_btns[mode] = btn
        card.append(eflow)

        card.append(make_label("COLOR PALETTE", "ps-section-title"))
        swatch_row = Gtk.FlowBox()
        swatch_row.set_selection_mode(Gtk.SelectionMode.NONE)
        swatch_row.set_row_spacing(6)
        swatch_row.set_column_spacing(6)
        swatch_row.set_max_children_per_line(9)
        for hx in _SWATCH_COLORS:
            sw = Gtk.Button()
            sw.add_css_class("ps-swatch")
            sw.set_tooltip_text(hx)
            _apply_swatch_css(sw, hx)
            sw.connect("clicked", self._on_swatch_clicked, hx)
            swatch_row.append(sw)
        card.append(swatch_row)

        cur_color = (self.client.get_color() if self.client else "") or "#00cce6"
        color_row, self.kb_color_entry, _ = _make_color_picker(
            cur_color, on_change=lambda _c: self._sync_preview()
        )
        card.append(color_row)

        card.append(make_label(
            "Settings apply only when you press Apply or select a scene.",
            "ps-muted", wrap=True,
        ))
        return card

    def _build_lightbar_card(self) -> Gtk.Box:
        card = make_card("ps-card-flat", spacing=10)
        card.append(make_label("REAR LIGHTBAR", "ps-section-title"))

        self.lb_modes = list(PredatorSenseClient.LIGHTBAR_MODES)
        self.lb_mode_dd = Gtk.DropDown.new_from_strings(self.lb_modes)
        cur_lb = self.client.get_lightbar() if self.client and self.client.lightbar_present() else {}
        if cur_lb.get("mode") in self.lb_modes:
            self.lb_mode_dd.set_selected(self.lb_modes.index(cur_lb["mode"]))
        self.lb_mode_dd.connect("notify::selected", lambda _w, _p: self._sync_preview())

        raw_col = str(cur_lb.get("color", "")).lstrip("#")
        init_col = f"#{raw_col}" if len(raw_col) == 6 else "#00cce6"
        lb_color_row, self.lb_color_entry, _ = _make_color_picker(
            init_col, on_change=lambda _c: self._sync_preview()
        )

        self.lb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.lb_brightness.set_draw_value(True)
        try:
            self.lb_brightness.set_value(max(0, min(255, int(cur_lb.get("brightness", 180)))))
        except (TypeError, ValueError):
            self.lb_brightness.set_value(180)
        self.lb_brightness.connect("value-changed", lambda _s: self._sync_preview())

        self.lb_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.lb_speed.set_draw_value(True)
        try:
            self.lb_speed.set_value(max(0, min(255, int(cur_lb.get("speed", 5)))))
        except (TypeError, ValueError):
            self.lb_speed.set_value(5)

        grid = Gtk.Grid(column_spacing=16, row_spacing=8)
        grid.set_column_homogeneous(True)
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._control_row(left_col, "Mode", self.lb_mode_dd)
        self._control_row(left_col, "Color", lb_color_row)
        self._control_row(right_col, "Brightness", self.lb_brightness)
        self._control_row(right_col, "Speed", self.lb_speed)
        grid.attach(left_col, 0, 0, 1, 1)
        grid.attach(right_col, 1, 0, 1, 1)
        card.append(grid)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.lb_apply_btn = Gtk.Button(label="Apply Lightbar")
        self.lb_apply_btn.add_css_class("ps-btn-primary")
        self.lb_apply_btn.connect("clicked", self._on_apply_lightbar)
        self.lb_off_btn = Gtk.Button(label="Off")
        self.lb_off_btn.add_css_class("ps-btn-danger")
        self.lb_off_btn.connect(
            "clicked",
            lambda _b: self._run_action("lightbar off", self.client.lightbar_off) if self.client else None,
        )
        self.lb_state_label = make_label("State: waiting…", "ps-muted", wrap=True)
        self.lb_state_label.set_hexpand(True)
        self.lb_state_label.set_xalign(1.0)
        actions.append(self.lb_apply_btn)
        actions.append(self.lb_off_btn)
        actions.append(self.lb_state_label)
        card.append(actions)
        return card

    def _build_scenes_card(self) -> Gtk.Box:
        card = make_card("ps-card-flat", spacing=10)
        card.append(make_label("UNIFIED SCENES (KEYBOARD + LIGHTBAR)", "ps-section-title"))
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_row_spacing(8)
        flow.set_column_spacing(8)
        flow.set_max_children_per_line(6)
        themes = self.client.list_unified_themes() if self.client else {}
        if not themes:
            flow.append(make_label("No unified themes found.", "ps-muted"))
        for name in sorted(themes):
            btn = Gtk.Button(label=name.replace("-", " ").title())
            btn.add_css_class("ps-btn-chip")
            btn.connect(
                "clicked",
                lambda _b, n=name: self._run_action(f"scene {n}", lambda: self.client.unified_apply(n)),
            )
            flow.append(btn)
        card.append(flow)
        return card

    def _build_presets_card(self) -> Gtk.Grid:
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_column_homogeneous(True)

        designs_card = make_card("ps-card-flat", spacing=10)
        designs_card.append(make_label("KEYBOARD DESIGNS", "ps-section-title"))
        dflow = Gtk.FlowBox()
        dflow.set_selection_mode(Gtk.SelectionMode.NONE)
        dflow.set_row_spacing(8)
        dflow.set_column_spacing(8)
        dflow.set_max_children_per_line(4)
        for name in sorted(self.client.list_designs() if self.client else {}):
            btn = Gtk.Button(label=name.replace("_", " ").title())
            btn.add_css_class("ps-btn-chip")
            btn.connect(
                "clicked",
                lambda _b, n=name: self._run_action(
                    f"design {n}",
                    lambda: self.client.rgb_design(
                        n,
                        brightness=int(self.kb_brightness.get_value()),
                        timeout=int(self.kb_timeout.get_value()),
                    ),
                ),
            )
            dflow.append(btn)
        designs_card.append(dflow)
        grid.attach(designs_card, 0, 0, 1, 1)

        anims_card = make_card("ps-card-flat", spacing=10)
        anim_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        anim_title = make_label("KEYBOARD ANIMATIONS", "ps-section-title")
        anim_title.set_hexpand(True)
        self.anim_status_pill = make_pill("○ IDLE", "muted")
        anim_hdr.append(anim_title)
        anim_hdr.append(self.anim_status_pill)
        anims_card.append(anim_hdr)

        aflow = Gtk.FlowBox()
        aflow.set_selection_mode(Gtk.SelectionMode.NONE)
        aflow.set_row_spacing(8)
        aflow.set_column_spacing(8)
        aflow.set_max_children_per_line(4)
        for name in sorted(self.client.list_animations() if self.client else {}):
            btn = Gtk.Button(label=name.replace("_", " ").title())
            btn.add_css_class("ps-btn-chip")
            btn.connect(
                "clicked",
                lambda _b, n=name: self._run_action(
                    f"animation {n}",
                    lambda: self.client.rgb_animate(
                        n,
                        brightness=int(self.kb_brightness.get_value()),
                        timeout=int(self.kb_timeout.get_value()),
                    ),
                ),
            )
            aflow.append(btn)
            self._anim_btns[name] = btn
        anims_card.append(aflow)
        self.anim_err_label = make_label("", "ps-muted", wrap=True)
        self.anim_err_label.set_visible(False)
        anims_card.append(self.anim_err_label)
        grid.attach(anims_card, 1, 0, 1, 1)
        return grid

    def _on_effect_clicked(self, _btn, mode: str) -> None:
        self._selected_kb_mode = mode
        for m, b in self._effect_btns.items():
            (b.add_css_class if m == mode else b.remove_css_class)("active")
        self._sync_preview()

    def _on_swatch_clicked(self, _btn, hex_color: str) -> None:
        self.kb_color_entry.set_text(hex_color)
        self._sync_preview()

    def _sync_preview(self) -> None:
        kb_col = parse_color(self.kb_color_entry.get_text()) or self._accent
        lb_col = parse_color(self.lb_color_entry.get_text()) or self._accent
        lb_mode = self.lb_modes[self.lb_mode_dd.get_selected()] if self.lb_modes else "static"
        self.preview.set_state(
            kb_mode=self._selected_kb_mode,
            kb_color=kb_col,
            kb_bright=int(self.kb_brightness.get_value()),
            lb_mode=lb_mode,
            lb_color=lb_col,
            lb_bright=int(self.lb_brightness.get_value()),
        )

    def _on_apply_keyboard(self, _btn) -> None:
        if self.client is None:
            return
        mode = self._selected_kb_mode
        bright = int(self.kb_brightness.get_value())
        timeout = int(self.kb_timeout.get_value())
        if mode == "off":
            self._run_action("keyboard off", self.client.rgb_off)
            return
        color = parse_color(self.kb_color_entry.get_text())
        if color is None:
            self._notify("Enter a valid hex color like #00cce6")
            return
        if mode == "static":
            self._run_action(
                "keyboard lighting",
                lambda: self.client.rgb_static(color, brightness=bright, timeout=timeout),
            )
        else:
            self._run_action(
                "keyboard effect",
                lambda: self.client.rgb_effect(mode, hex_color=color, brightness=bright, timeout=timeout),
            )

    def _on_apply_lightbar(self, _btn) -> None:
        if self.client is None or not self.client.lightbar_present():
            self._notify("Lightbar interface unavailable")
            return
        mode = self.lb_modes[self.lb_mode_dd.get_selected()]
        color = None
        if mode != "off":
            color = parse_color(self.lb_color_entry.get_text())
            if color is None:
                self._notify("Enter a valid hex color like #00cce6")
                return
        self._run_action(
            "lightbar lighting",
            lambda: self.client.set_lightbar(
                mode=mode,
                hex_color=color,
                brightness=int(self.lb_brightness.get_value()),
                speed=int(self.lb_speed.get_value()),
            ),
        )

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        profile = snap.get("profile")
        for pkey, lbl in self._mode_pills.items():
            lbl.set_opacity(1.0 if pkey == profile else 0.36)

        bg = snap.get("bg_status") or {}
        running = bool(bg.get("running"))
        active_anim = bg.get("anim_name") if running else None
        last_err = bg.get("last_error")
        if hasattr(self, "anim_status_pill"):
            if running and active_anim:
                set_pill(self.anim_status_pill, f"● {active_anim.replace('_', ' ').upper()}", "green")
            elif running:
                set_pill(self.anim_status_pill, "● KEEPALIVE", "cyan")
            elif last_err:
                set_pill(self.anim_status_pill, "⚠ WORKER ERROR", "red")
            else:
                set_pill(self.anim_status_pill, "○ IDLE", "muted")
            for name, btn in self._anim_btns.items():
                (btn.add_css_class if name == active_anim else btn.remove_css_class)("active")
            if last_err:
                self.anim_err_label.set_text(f"Last log error: {last_err}")
                self.anim_err_label.set_visible(True)
            else:
                self.anim_err_label.set_visible(False)

        available = self.client is not None and snap["lightbar_present"]
        self.lb_apply_btn.set_sensitive(available)
        self.lb_off_btn.set_sensitive(available)
        if available and snap["lightbar"]:
            lb = snap["lightbar"]
            self.lb_state_label.set_text(
                "Current: " + " · ".join(f"{k}={v}" for k, v in lb.items())
            )
        elif available:
            self.lb_state_label.set_text("Lightbar ready")
        else:
            self.lb_state_label.set_text("Lightbar interface unavailable")
