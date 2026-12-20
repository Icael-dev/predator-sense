# SPDX-License-Identifier: GPL-2.0-only
"""Lighting Studio page: Keyboard RGB, Designs, Animations, Lightbar, and Unified Scenes."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk

from app.data import PredatorSenseClient, parse_color
from app.widgets import make_card, make_label


def _rgba_to_hex(rgba: Gdk.RGBA) -> str:
    return f"#{int(round(rgba.red * 255)):02x}{int(round(rgba.green * 255)):02x}{int(round(rgba.blue * 255)):02x}"


def _make_color_picker(initial_hex: str) -> tuple[Gtk.Box, Gtk.Entry, Gtk.ColorDialogButton | None]:
    """Return a row containing a synced native color button (GTK 4.10+) and hex Entry."""
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    entry = Gtk.Entry()
    entry.set_text(initial_hex)
    entry.set_placeholder_text("#RRGGBB")
    entry.set_hexpand(True)

    btn = None
    if hasattr(Gtk, "ColorDialogButton") and hasattr(Gtk, "ColorDialog"):
        dialog = Gtk.ColorDialog(with_alpha=False)
        btn = Gtk.ColorDialogButton(dialog=dialog)
        rgba = Gdk.RGBA()
        if rgba.parse(initial_hex):
            btn.set_rgba(rgba)

        syncing = {"active": False}

        def _on_rgba(_w, _p) -> None:
            if syncing["active"]:
                return
            syncing["active"] = True
            try:
                entry.set_text(_rgba_to_hex(btn.get_rgba()))
            finally:
                syncing["active"] = False

        def _on_entry(_w) -> None:
            if syncing["active"]:
                return
            norm = parse_color(entry.get_text())
            if norm:
                parsed = Gdk.RGBA()
                if parsed.parse(norm):
                    syncing["active"] = True
                    try:
                        btn.set_rgba(parsed)
                    finally:
                        syncing["active"] = False

        btn.connect("notify::rgba", _on_rgba)
        entry.connect("changed", _on_entry)
        row.append(btn)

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

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(20)
        root.set_margin_bottom(24)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        root.append(make_label("LIGHTING STUDIO", "ps-eyebrow"))
        root.append(make_label("Keyboard RGB & Rear Lightbar", "ps-hero-title"))
        root.append(make_label(
            "Hardware settings change only when you press an Apply button or select a scene.",
            "ps-muted", wrap=True,
        ))

        top_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        top_grid.set_column_homogeneous(True)
        top_grid.attach(self._build_keyboard_card(), 0, 0, 1, 1)
        top_grid.attach(self._build_lightbar_card(), 1, 0, 1, 1)
        root.append(top_grid)

        if self.client is not None:
            root.append(self._build_scenes_card())
            root.append(self._build_presets_card())

    def _control_row(self, parent: Gtk.Box, label_text: str, widget: Gtk.Widget) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl = make_label(label_text, "ps-muted")
        lbl.set_size_request(90, -1)
        widget.set_hexpand(True)
        row.append(lbl)
        row.append(widget)
        parent.append(row)

    def _build_keyboard_card(self) -> Gtk.Box:
        card = make_card("ps-card", spacing=12)
        card.append(make_label("KEYBOARD RGB", "ps-section-title"))

        self.kb_modes = self.client.available_modes() if self.client else ["off", "static", "breathing", "rainbow"]
        if not self.kb_modes:
            self.kb_modes = ["off", "static", "breathing", "rainbow"]
        self.kb_mode_dd = Gtk.DropDown.new_from_strings(self.kb_modes)
        cur_mode = self.client.get_mode() if self.client else ""
        if cur_mode in self.kb_modes:
            self.kb_mode_dd.set_selected(self.kb_modes.index(cur_mode))

        cur_color = (self.client.get_color() if self.client else "") or "#00d9ff"
        color_row, self.kb_color_entry, _ = _make_color_picker(cur_color)

        self.kb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.kb_brightness.set_draw_value(True)
        self.kb_brightness.set_value(self.client.get_brightness() if self.client else 180)

        self.kb_timeout = Gtk.SpinButton.new_with_range(0, 60, 5)
        self.kb_timeout.set_tooltip_text("Inactivity timeout in seconds (0 = disabled)")

        self._control_row(card, "Mode", self.kb_mode_dd)
        self._control_row(card, "Color", color_row)
        self._control_row(card, "Brightness", self.kb_brightness)
        self._control_row(card, "Timeout (s)", self.kb_timeout)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.kb_apply_btn = Gtk.Button(label="Apply Keyboard")
        self.kb_apply_btn.add_css_class("ps-btn-primary")
        self.kb_apply_btn.connect("clicked", self._on_apply_keyboard)
        self.kb_off_btn = Gtk.Button(label="LEDs Off")
        self.kb_off_btn.add_css_class("ps-btn-danger")
        self.kb_off_btn.connect("clicked", lambda _b: self._run_action("keyboard off", self.client.rgb_off) if self.client else None)
        self.kb_stop_btn = Gtk.Button(label="Stop Anim")
        self.kb_stop_btn.add_css_class("ps-btn-chip")
        self.kb_stop_btn.connect("clicked", lambda _b: self._run_action("stop animation", lambda: self.client._run("bg", "stop")) if self.client else None)
        actions.append(self.kb_apply_btn)
        actions.append(self.kb_off_btn)
        actions.append(self.kb_stop_btn)
        card.append(actions)

        for btn in (self.kb_apply_btn, self.kb_off_btn, self.kb_stop_btn):
            btn.set_sensitive(self.client is not None)
        return card

    def _build_lightbar_card(self) -> Gtk.Box:
        card = make_card("ps-card", spacing=12)
        card.append(make_label("REAR LIGHTBAR", "ps-section-title"))

        self.lb_modes = list(PredatorSenseClient.LIGHTBAR_MODES)
        self.lb_mode_dd = Gtk.DropDown.new_from_strings(self.lb_modes)
        cur_lb = self.client.get_lightbar() if self.client and self.client.lightbar_present() else {}
        if cur_lb.get("mode") in self.lb_modes:
            self.lb_mode_dd.set_selected(self.lb_modes.index(cur_lb["mode"]))

        raw_col = str(cur_lb.get("color", "")).lstrip("#")
        init_col = f"#{raw_col}" if len(raw_col) == 6 else "#00d9ff"
        color_row, self.lb_color_entry, _ = _make_color_picker(init_col)

        self.lb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.lb_brightness.set_draw_value(True)
        try:
            self.lb_brightness.set_value(max(0, min(255, int(cur_lb.get("brightness", 180)))))
        except (TypeError, ValueError):
            self.lb_brightness.set_value(180)

        self.lb_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.lb_speed.set_draw_value(True)
        try:
            self.lb_speed.set_value(max(0, min(255, int(cur_lb.get("speed", 5)))))
        except (TypeError, ValueError):
            self.lb_speed.set_value(5)

        self._control_row(card, "Mode", self.lb_mode_dd)
        self._control_row(card, "Color", color_row)
        self._control_row(card, "Brightness", self.lb_brightness)
        self._control_row(card, "Speed", self.lb_speed)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lb_apply_btn = Gtk.Button(label="Apply Lightbar")
        self.lb_apply_btn.add_css_class("ps-btn-primary")
        self.lb_apply_btn.connect("clicked", self._on_apply_lightbar)
        self.lb_off_btn = Gtk.Button(label="Off")
        self.lb_off_btn.add_css_class("ps-btn-danger")
        self.lb_off_btn.connect("clicked", lambda _b: self._run_action("lightbar off", self.client.lightbar_off) if self.client else None)
        actions.append(self.lb_apply_btn)
        actions.append(self.lb_off_btn)
        card.append(actions)

        self.lb_state_label = make_label("State: waiting…", "ps-muted", wrap=True)
        card.append(self.lb_state_label)
        return card

    def _build_scenes_card(self) -> Gtk.Box:
        card = make_card("ps-card", spacing=10)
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
            btn.connect("clicked", lambda _b, n=name: self._run_action(f"scene {n}", lambda: self.client.unified_apply(n)))
            flow.append(btn)
        card.append(flow)
        return card

    def _build_presets_card(self) -> Gtk.Box:
        grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        grid.set_column_homogeneous(True)

        designs_card = make_card("ps-card", spacing=10)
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

        anims_card = make_card("ps-card", spacing=10)
        anims_card.append(make_label("KEYBOARD ANIMATIONS", "ps-section-title"))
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
        anims_card.append(aflow)
        grid.attach(anims_card, 1, 0, 1, 1)
        return grid

    def _on_apply_keyboard(self, _btn) -> None:
        if self.client is None:
            return
        mode = self.kb_modes[self.kb_mode_dd.get_selected()]
        bright = int(self.kb_brightness.get_value())
        timeout = int(self.kb_timeout.get_value())
        if mode == "off":
            self._run_action("keyboard off", self.client.rgb_off)
            return
        color = parse_color(self.kb_color_entry.get_text())
        if color is None:
            self._notify("Enter a valid hex color like #00d9ff")
            return
        if mode == "static":
            self._run_action("keyboard lighting", lambda: self.client.rgb_static(color, brightness=bright, timeout=timeout))
        else:
            self._run_action("keyboard effect", lambda: self.client.rgb_effect(mode, hex_color=color, brightness=bright, timeout=timeout))

    def _on_apply_lightbar(self, _btn) -> None:
        if self.client is None or not self.client.lightbar_present():
            self._notify("Lightbar interface unavailable")
            return
        mode = self.lb_modes[self.lb_mode_dd.get_selected()]
        color = None
        if mode != "off":
            color = parse_color(self.lb_color_entry.get_text())
            if color is None:
                self._notify("Enter a valid hex color like #00d9ff")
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
