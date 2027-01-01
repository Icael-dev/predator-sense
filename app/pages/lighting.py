# SPDX-License-Identifier: GPL-2.0-only
"""Lighting Studio inspired by predator-sense1: status banner, sleek sub-tabs
(Keyboard RGB, Rear Lightbar, Unified Scenes), live animated Cairo previews,
and real hardware controls backed by PredatorSenseClient."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

from app.data import (
    PredatorSenseClient,
    animation_supports_color,
    apply_led_gamma,
    parse_color,
    read_active_design,
    read_anim_color,
    read_anim_speed,
    read_keymap,
    read_saved_timeout,
    write_anim_color,
    write_anim_speed,
)
from app.widgets import (
    ColorWheel,
    FacetedCard,
    KeyboardPreview,
    LightbarPreview,
    make_card,
    make_label,
    make_pill,
    set_pill,
)

_HIDDEN_EFFECTS = frozenset({"off", "perkey"})
_MULTICOLOR_EFFECTS = frozenset({"rainbow", "neon"})
_LB_NO_COLOR_MODES = frozenset({"off", "rainbow", "neon"})

_EFFECT_ICONS: dict[str, str] = {
    "off": "⏻",
    "static": "◆",
    "breathing": "◉",
    "breath": "◉",
    "wave": "≈",
    "neon": "◈",
    "rainbow": "✦",
    "snake": "∿",
    "ripple": "◎",
    "scanner": "⇄",
    "strobe": "⚡",
    "rain": "⋮",
    "explosion": "✺",
    "pulse": "◉",
    "stars": "⋆",
    "meteor": "☄",
    "aura": "✧",
    "perkey": "⊞",
}

_SWATCH_COLORS: tuple[tuple[str, str], ...] = (
    ("Predator Cyan", "#00b0c8"),
    ("Sky Blue", "#38bdf8"),
    ("Mint Teal", "#56f2ce"),
    ("Emerald Volt", "#4ade80"),
    ("Solar Amber", "#facc15"),
    ("Sunset Orange", "#fb923c"),
    ("Crimson Pulse", "#f43f5e"),
    ("Hyper Violet", "#a855f7"),
    ("Arctic White", "#f1f5f9"),
)


_BRIGHTNESS_GAMMA = 1.7
_COLOR_GAMMA = 1.8


def _pct_to_preview_byte(pct: float) -> int:
    """Linear 0..100% -> 0..255 for on-screen Cairo previews."""
    return max(0, min(255, int(round(float(pct) * 255.0 / 100.0))))


def _pct_to_byte(pct: float) -> int:
    """Perceptual 0..100% -> gamma-corrected 0..255 for linear LED hardware.

    SMD RGB LEDs on both the keyboard and rear lightbar respond linearly to
    PWM duty cycle, so raw linear mapping crams almost all visible dimming into
    the bottom 0..10%. Gamma 1.7 spreads perceived brightness evenly across
    the full 0..100% slider range.
    """
    p = max(0.0, min(100.0, float(pct)))
    if p <= 0.0:
        return 0
    if p >= 100.0:
        return 255
    return max(1, min(255, int(round(((p / 100.0) ** _BRIGHTNESS_GAMMA) * 255.0))))


def _byte_to_pct(val: float) -> int:
    """Inverse perceptual mapping: hardware 0..255 -> slider 0..100%."""
    v = max(0.0, min(255.0, float(val)))
    if v <= 0.0:
        return 0
    if v >= 255.0:
        return 100
    return max(0, min(100, int(round(((v / 255.0) ** (1.0 / _BRIGHTNESS_GAMMA)) * 100.0))))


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


def _apply_chip_css(widget: Gtk.Widget, hex_color: str) -> None:
    provider = Gtk.CssProvider()
    css = (
        f"button.ps-color-chip, button.ps-color-chip:hover, button.ps-color-chip:active {{ "
        f"background-color: {hex_color}; background-image: none; box-shadow: none; "
        f"border: 1px solid rgba(255,255,255,0.32); border-radius: 4px; "
        f"padding: 0; min-width: 48px; min-height: 30px; }}"
    )
    provider.load_from_data(css.encode("utf-8"))
    widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def _make_wheel_color_picker(
    initial_hex: str,
    on_change: Callable[[str], None] | None = None,
    on_commit: Callable[[str], None] | None = None,
    wheel_size: int = 280,
) -> tuple[Gtk.Box, Gtk.Entry, ColorWheel]:
    """Compact [solid color square] [#RRGGBB entry] row; clicking the square
    opens a larger centered modal dialog with the interactive HSV ColorWheel."""
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    syncing = {"active": False}

    entry = Gtk.Entry()
    entry.set_text(initial_hex)
    entry.set_placeholder_text("#RRGGBB")
    entry.set_max_length(7)
    entry.set_hexpand(True)

    chip_btn = Gtk.Button()
    chip_btn.add_css_class("ps-color-chip")
    chip_btn.set_valign(Gtk.Align.CENTER)
    chip_btn.set_tooltip_text("Click to open the HSV color wheel")
    _apply_chip_css(chip_btn, initial_hex)

    # Holder kept synced for entry -> wheel updates even while dialog is closed.
    wheel_ref: list[ColorWheel] = [ColorWheel(initial_hex=initial_hex, size=wheel_size)]

    def _set_all(hx: str, *, emit_change: bool = False) -> None:
        if syncing["active"]:
            return
        syncing["active"] = True
        try:
            entry.set_text(hx)
            _apply_chip_css(chip_btn, hx)
            wheel_ref[0].set_hex(hx)
        finally:
            syncing["active"] = False
        if emit_change and on_change is not None:
            on_change(hx)

    def _open_dialog(_btn: Gtk.Button) -> None:
        start_hex = parse_color(entry.get_text()) or initial_hex
        root_win = chip_btn.get_root()
        dlg = Gtk.Window(title="Choose Color", modal=True, resizable=False)
        dlg_css = Gtk.CssProvider()
        dlg_css.load_from_data(
            b"window.ps-color-dlg { background-color: #14161b; background-image: none; "
            b"border: 1px solid rgba(255, 255, 255, 0.16); }"
        )
        dlg.add_css_class("ps-color-dlg")
        dlg.get_style_context().add_provider(dlg_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if isinstance(root_win, Gtk.Window):
            dlg.set_transient_for(root_win)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(22)
        box.set_margin_bottom(20)
        box.set_margin_start(26)
        box.set_margin_end(26)

        dlg_entry = Gtk.Entry()
        dlg_entry.set_text(start_hex)
        dlg_entry.set_max_length(7)
        dlg_entry.set_hexpand(True)

        preview_btn = Gtk.Button()
        preview_btn.add_css_class("ps-color-chip")
        preview_btn.set_sensitive(False)
        _apply_chip_css(preview_btn, start_hex)

        dlg_sync = {"active": False}

        def _on_wheel_change(hx: str) -> None:
            if dlg_sync["active"]:
                return
            dlg_sync["active"] = True
            try:
                dlg_entry.set_text(hx)
                _apply_chip_css(preview_btn, hx)
            finally:
                dlg_sync["active"] = False
            _set_all(hx, emit_change=True)

        wheel = ColorWheel(
            initial_hex=start_hex,
            size=wheel_size,
            on_change=_on_wheel_change,
        )
        wheel_ref[0] = wheel

        def _on_dlg_entry(_e) -> None:
            if dlg_sync["active"]:
                return
            norm = parse_color(dlg_entry.get_text())
            if norm:
                dlg_sync["active"] = True
                try:
                    wheel.set_hex(norm)
                    _apply_chip_css(preview_btn, norm)
                finally:
                    dlg_sync["active"] = False
                _set_all(norm, emit_change=True)

        dlg_entry.connect("changed", _on_dlg_entry)

        box.append(make_label("SELECT EXACT COLOR", "ps-eyebrow", xalign=0.5))
        box.append(wheel)
        box.append(make_label("Outer ring = 100% saturation · Click or drag the dot", "ps-muted", xalign=0.5))

        hex_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hex_row.append(preview_btn)
        hex_row.append(dlg_entry)
        box.append(hex_row)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btns.set_halign(Gtk.Align.END)
        btns.set_margin_top(4)
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("ps-btn-chip")
        select_btn = Gtk.Button(label="Select")
        select_btn.add_css_class("ps-btn-primary")

        def _cancel(_b) -> None:
            _set_all(start_hex, emit_change=True)
            dlg.close()

        def _select(_b) -> None:
            chosen = parse_color(dlg_entry.get_text()) or start_hex
            _set_all(chosen, emit_change=True)
            dlg.close()
            if on_commit is not None:
                on_commit(chosen)

        cancel_btn.connect("clicked", _cancel)
        select_btn.connect("clicked", _select)
        btns.append(cancel_btn)
        btns.append(select_btn)
        box.append(btns)

        dlg.set_child(box)
        dlg.present()

    chip_btn.connect("clicked", _open_dialog)

    def _on_entry(_w) -> None:
        if syncing["active"]:
            return
        norm = parse_color(entry.get_text())
        if norm:
            syncing["active"] = True
            try:
                wheel_ref[0].set_hex(norm)
                _apply_chip_css(chip_btn, norm)
            finally:
                syncing["active"] = False
            if on_change is not None:
                on_change(norm)

    entry.connect("changed", _on_entry)
    row.append(chip_btn)
    row.append(entry)
    return row, entry, wheel_ref[0]


def _read_scene_meta(path: Any) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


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
        self._accent = "#00b0c8"
        self._playing = True
        self._effect_btns: dict[str, Gtk.Button] = {}
        self._lb_mode_btns: dict[str, Gtk.Button] = {}
        self._selected_lb_mode = "static"
        self._design_btns: dict[str, Gtk.Button] = {}
        self._active_design: str | None = read_active_design()
        self._scene_btns: dict[str, Gtk.Button] = {}
        self._active_scene: str | None = None
        self._anim_btns: dict[str, Gtk.Button] = {}
        self._colorable_anims: set[str] = set()
        self._selected_anim: str | None = None
        self._kb_cat_btns: dict[str, Gtk.Button] = {}
        self._tab_btns: dict[str, Gtk.Button] = {}
        self._anim_running = False
        self._syncing_kb_bright = False
        self._timeout_debounce_id = 0
        self._lb_anim_proc: Any = None
        self._active_lb_anim: str | None = None
        self._kb_bright_debounce_id = 0
        self._lb_bright_debounce_id = 0
        self._lb_speed_debounce_id = 0
        self._destroyed = False
        self._keymap = read_keymap()
        self._preview_follow_live = True
        self.connect("destroy", self._on_destroy)

        raw_modes = (
            self.client.available_modes()
            if self.client
            else ["static", "breathing", "rainbow"]
        )
        self.kb_modes = [m for m in raw_modes if m.lower() not in _HIDDEN_EFFECTS]
        if not self.kb_modes:
            self.kb_modes = ["static", "breathing", "rainbow"]
        cur_mode = ((self.client.get_mode() if self.client else "") or self.kb_modes[0]).strip().lower()
        self._synced_initial_tab = False
        self._init_kb_hw_mode = cur_mode
        self._selected_kb_mode = cur_mode if cur_mode in self.kb_modes else self.kb_modes[0]

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(16)
        root.set_margin_bottom(24)
        root.set_margin_start(22)
        root.set_margin_end(22)
        self.set_child(root)

        # ---- Compact unified header: sub-tabs (left) + live status pills (right)
        self.status_banner = FacetedCard(
            None, accent=self._accent, simple=True, spacing=10,
            orientation=Gtk.Orientation.HORIZONTAL,
        )
        tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tab_bar.set_valign(Gtk.Align.CENTER)
        for key, label in (
            ("keyboard", "Keyboard RGB"),
            ("lightbar", "Rear Lightbar"),
            ("unified", "Unified Scenes"),
        ):
            btn = Gtk.Button(label=label)
            btn.add_css_class("ps-subtab")
            btn.connect("clicked", self._on_tab_clicked, key)
            tab_bar.append(btn)
            self._tab_btns[key] = btn
        self.status_banner.content.append(tab_bar)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.status_banner.content.append(spacer)

        badge_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        badge_row.set_valign(Gtk.Align.CENTER)
        self.badge_kb = make_pill(
            "● KB READY" if self.client is not None else "○ MONITOR ONLY",
            "green" if self.client is not None else "amber",
        )
        self.badge_lb = make_pill("○ LIGHTBAR", "muted")
        self.anim_status_pill = make_pill("○ ANIM IDLE", "muted")
        badge_row.append(self.badge_kb)
        badge_row.append(self.badge_lb)
        badge_row.append(self.anim_status_pill)
        self.status_banner.content.append(badge_row)
        root.append(self.status_banner)

        # ---- Sub-tab stack
        self.tab_stack = Gtk.Stack()
        self.tab_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.tab_stack.set_transition_duration(120)
        root.append(self.tab_stack)

        self.tab_stack.add_named(self._build_keyboard_tab(), "keyboard")
        self.tab_stack.add_named(self._build_lightbar_tab(), "lightbar")
        self.tab_stack.add_named(self._build_unified_tab(), "unified")

        self._select_tab("keyboard")
        self._sync_preview()

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.status_banner.set_accent(hex_color)

    def _select_tab(self, key: str) -> None:
        self.tab_stack.set_visible_child_name(key)
        for k, b in self._tab_btns.items():
            (b.add_css_class if k == key else b.remove_css_class)("active")

    def _on_tab_clicked(self, _btn, key: str) -> None:
        self._select_tab(key)

    def _toggle_play(self, _btn) -> None:
        self._playing = not self._playing
        label = "Pause Preview" if self._playing else "Resume Preview"
        for b in self._play_buttons:
            b.set_label(label)
        self.kb_preview.set_playing(self._playing)
        self.lb_preview.set_playing(self._playing)
        self.uni_kb_preview.set_playing(self._playing)
        self.uni_lb_preview.set_playing(self._playing)

    def _control_row(self, parent: Gtk.Box, label_text: str, widget: Gtk.Widget) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lbl = make_label(label_text, "ps-kv-label")
        lbl.set_size_request(108, -1)
        widget.set_hexpand(True)
        row.append(lbl)
        row.append(widget)
        parent.append(row)

    def _make_swatch_bar(self, on_pick: Callable[[str], None]) -> Gtk.FlowBox:
        swatch_row = Gtk.FlowBox()
        swatch_row.set_selection_mode(Gtk.SelectionMode.NONE)
        swatch_row.set_row_spacing(6)
        swatch_row.set_column_spacing(6)
        swatch_row.set_max_children_per_line(9)
        for name, hx in _SWATCH_COLORS:
            sw = Gtk.Button()
            sw.add_css_class("ps-swatch")
            sw.set_tooltip_text(f"{name} ({hx})")
            _apply_swatch_css(sw, hx)
            sw.connect("clicked", lambda _b, c=hx: on_pick(c))
            swatch_row.append(sw)
        return swatch_row

    # -------------------------------------------------------------- Tab 1: Keyboard RGB
    def _select_kb_cat(self, key: str) -> None:
        self.kb_cat_stack.set_visible_child_name(key)
        for k, b in self._kb_cat_btns.items():
            (b.add_css_class if k == key else b.remove_css_class)("active")

    def _build_keyboard_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._play_buttons: list[Gtk.Button] = []

        # 1. Compact Live Preview (left) + Preview/Off/Timeout controls (right)
        prev_card = make_card("ps-card-flat", spacing=10)
        plbl = make_label("KEYBOARD PREVIEW", "ps-section-title")
        prev_card.append(plbl)

        top_split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.kb_preview = KeyboardPreview(
            height=210, show_lightbar=False, frame_reader=self._read_live_frame
        )
        self.kb_preview.set_hexpand(True)
        top_split.append(self.kb_preview)

        side_ctrl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        side_ctrl.set_size_request(192, -1)
        side_ctrl.set_valign(Gtk.Align.CENTER)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_homogeneous(True)
        play_btn = Gtk.Button(label="Pause Preview")
        play_btn.add_css_class("ps-btn-chip")
        play_btn.connect("clicked", self._toggle_play)
        self._play_buttons.append(play_btn)
        self.kb_off_btn = Gtk.Button(label="LEDs Off")
        self.kb_off_btn.add_css_class("ps-btn-danger")
        self.kb_off_btn.set_sensitive(self.client is not None)
        self.kb_off_btn.connect(
            "clicked",
            lambda _b: (
                self._set_active_design(None),
                self._run_action("keyboard off", self.client.rgb_off),
            ) if self.client else None,
        )
        btn_row.append(play_btn)
        btn_row.append(self.kb_off_btn)
        side_ctrl.append(btn_row)

        self._syncing_timeout = False
        self._timeout_debounce_id = 0
        self._saved_timeout = read_saved_timeout()
        self._keymap_keys: dict[str, int] = dict(read_keymap().get("keys") or {})

        never_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        never_lbl = make_label("Never off", "ps-kv-label")
        never_lbl.set_hexpand(True)
        self.kb_never_off_switch = Gtk.Switch()
        self.kb_never_off_switch.set_active(self._saved_timeout == 0)
        self.kb_never_off_switch.set_valign(Gtk.Align.CENTER)
        self.kb_never_off_switch.set_tooltip_text(
            "When enabled (timeout=0), keeps keyboard backlight permanently on."
        )
        self.kb_never_off_switch.connect("notify::active", self._on_never_off_toggled)
        never_row.append(never_lbl)
        never_row.append(self.kb_never_off_switch)
        side_ctrl.append(never_row)

        timeout_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        timeout_lbl = make_label("Timeout", "ps-kv-label")
        timeout_lbl.set_hexpand(True)
        self.kb_timeout = Gtk.SpinButton.new_with_range(5, 60, 5)
        self.kb_timeout.set_value(self._saved_timeout if self._saved_timeout > 0 else 30)
        self.kb_timeout.set_sensitive(self._saved_timeout > 0)
        self.kb_timeout.set_tooltip_text(
            "Inactivity timeout in seconds (when Never off is disabled). Takes effect immediately."
        )
        self.kb_timeout.connect("value-changed", self._on_timeout_value_changed)
        timeout_row.append(timeout_lbl)
        timeout_row.append(self.kb_timeout)
        timeout_row.append(make_label("s", "ps-muted"))
        side_ctrl.append(timeout_row)

        gamma_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        gamma_lbl = make_label("LED Gamma", "ps-kv-label")
        gamma_lbl.set_hexpand(True)
        self.kb_gamma_switch = Gtk.Switch()
        self.kb_gamma_switch.set_active(True)
        self.kb_gamma_switch.set_valign(Gtk.Align.CENTER)
        self.kb_gamma_switch.set_tooltip_text(
            "Applies perceptual gamma correction when sending colors to the keyboard & lightbar LEDs "
            "so dark reds, deep blues, and mixed shades look distinct instead of washing out."
        )
        gamma_row.append(gamma_lbl)
        gamma_row.append(self.kb_gamma_switch)
        side_ctrl.append(gamma_row)

        self.kb_gamma_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1.0, 3.0, 0.1)
        self.kb_gamma_scale.set_draw_value(True)
        self.kb_gamma_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.kb_gamma_scale.set_digits(1)
        self.kb_gamma_scale.set_value(_COLOR_GAMMA)
        self.kb_gamma_scale.set_tooltip_text(
            "Color gamma curve (1.0 = raw linear, 1.8 = balanced vivid, 2.2+ = deeper darks)."
        )
        self.kb_gamma_switch.connect(
            "notify::active", lambda sw, _p: self.kb_gamma_scale.set_sensitive(sw.get_active())
        )
        side_ctrl.append(self.kb_gamma_scale)

        top_split.append(side_ctrl)
        prev_card.append(top_split)

        # Single-line brightness strip affecting Effects, Designs & Animations
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        bar.set_hexpand(True)

        blbl = make_label("Brightness", "ps-kv-label")
        self.kb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 0.5)
        self.kb_brightness.set_increments(0.5, 2)
        self.kb_brightness.set_draw_value(True)
        self.kb_brightness.set_value_pos(Gtk.PositionType.RIGHT)
        self.kb_brightness.set_digits(0)
        self.kb_brightness.set_format_value_func(lambda _s, v: f"{int(round(v))}%")
        self.kb_brightness.set_hexpand(True)
        init_kb_raw = self.client.get_brightness() if self.client else 180
        self.kb_brightness.set_value(_byte_to_pct(init_kb_raw if init_kb_raw is not None else 180))
        self.kb_brightness.connect("value-changed", self._on_kb_brightness_changed)
        bar.append(blbl)
        bar.append(self.kb_brightness)
        prev_card.append(bar)
        box.append(prev_card)

        # 2. Focused Mode Panel directly below preview (no scrolling away from preview!)
        mode_card = make_card("ps-card-flat", spacing=12)
        cat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for ckey, clabel in (
            ("effects", "Hardware Effects (EC)"),
            ("designs", "Per-Key Designs"),
            ("anims", "Per-Key Animations"),
            ("custom", "Custom Keys"),
        ):
            cbtn = Gtk.Button(label=clabel)
            cbtn.add_css_class("ps-btn-chip")
            cbtn.connect("clicked", lambda _b, k=ckey: self._select_kb_cat(k))
            cat_row.append(cbtn)
            self._kb_cat_btns[ckey] = cbtn
        mode_card.append(cat_row)

        div = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        div.add_css_class("ps-divider")
        mode_card.append(div)

        self.kb_cat_stack = Gtk.Stack()
        self.kb_cat_stack.set_vhomogeneous(False)
        self.kb_cat_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.kb_cat_stack.set_transition_duration(100)
        mode_card.append(self.kb_cat_stack)

        # ---- Sub-view A: Hardware Effects (EC) — select then Apply
        ec_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        ctrl_grid = Gtk.Grid(column_spacing=20, row_spacing=12)
        ctrl_grid.set_column_homogeneous(True)

        eff_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        eff_col.append(make_label("EFFECT MODE", "ps-kv-label"))
        eflow = Gtk.FlowBox()
        eflow.set_selection_mode(Gtk.SelectionMode.NONE)
        eflow.set_row_spacing(8)
        eflow.set_column_spacing(8)
        eflow.set_max_children_per_line(4)
        eflow.set_homogeneous(True)
        for mode in self.kb_modes:
            btn = Gtk.Button()
            btn.add_css_class("ps-effect-tile")
            if mode == self._selected_kb_mode and self._init_kb_hw_mode != "perkey":
                btn.add_css_class("active")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            inner.set_halign(Gtk.Align.CENTER)
            inner.set_valign(Gtk.Align.CENTER)
            inner.append(make_label(_EFFECT_ICONS.get(mode.lower(), "◈"), "", xalign=0.5))
            inner.append(make_label(mode.replace("_", " ").title(), "ps-muted", xalign=0.5))
            btn.set_child(inner)
            btn.connect("clicked", self._on_effect_clicked, mode)
            eflow.append(btn)
            self._effect_btns[mode] = btn
        eff_col.append(eflow)
        ctrl_grid.attach(eff_col, 0, 0, 1, 1)

        self.kb_color_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.kb_color_card.append(make_label("COLOR", "ps-kv-label"))
        self.kb_swatch_box = self._make_swatch_bar(self._on_kb_swatch)
        self.kb_color_card.append(self.kb_swatch_box)

        cur_color = (self.client.get_color() if self.client else "") or "#00b0c8"
        self.kb_color_picker_row, self.kb_color_entry, self.kb_color_wheel = _make_wheel_color_picker(
            cur_color, on_change=lambda _c: self._sync_preview(), wheel_size=196,
        )
        self.kb_color_card.append(self.kb_color_picker_row)
        self.kb_color_hint = make_label("", "ps-muted", wrap=True)
        self.kb_color_card.append(self.kb_color_hint)
        ctrl_grid.attach(self.kb_color_card, 1, 0, 1, 1)
        ec_view.append(ctrl_grid)

        ec_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sync_btn = Gtk.Button(label="Copy Color → Lightbar")
        sync_btn.add_css_class("ps-btn-chip")
        sync_btn.connect("clicked", self._on_copy_to_lightbar)
        ec_actions.append(sync_btn)
        ec_note = make_label(
            "EC effects have no hardware speed knob (speed 1–10 is in Rear Lightbar).",
            "ps-muted", wrap=True, xalign=0.5,
        )
        ec_note.set_hexpand(True)
        ec_actions.append(ec_note)
        self.kb_apply_btn = Gtk.Button(label="Apply Keyboard")
        self.kb_apply_btn.add_css_class("ps-btn-primary")
        self.kb_apply_btn.set_sensitive(self.client is not None)
        self.kb_apply_btn.connect("clicked", self._on_apply_keyboard)
        ec_actions.append(self.kb_apply_btn)
        ec_view.append(ec_actions)
        self.kb_cat_stack.add_named(ec_view, "effects")

        # ---- Sub-view B: Per-Key Designs (static, instant click)
        des_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        des_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dh_lbl = make_label(
            "Click a design to apply it immediately with Brightness & Never off above.",
            "ps-muted", wrap=True,
        )
        dh_lbl.set_hexpand(True)
        self.design_card_pill = make_pill("○ NONE", "muted")
        des_hdr.append(dh_lbl)
        des_hdr.append(self.design_card_pill)
        des_hdr.append(make_pill("INSTANT", "cyan"))
        des_view.append(des_hdr)

        dflow = Gtk.FlowBox()
        dflow.set_selection_mode(Gtk.SelectionMode.NONE)
        dflow.set_row_spacing(8)
        dflow.set_column_spacing(8)
        dflow.set_max_children_per_line(5)
        dflow.set_homogeneous(True)
        designs = sorted(self.client.list_designs() if self.client else {})
        if not designs:
            des_view.append(make_label("No static designs available (module offline).", "ps-muted"))
        for name in designs:
            btn = Gtk.Button(label=name.replace("_", " ").title())
            btn.add_css_class("ps-btn-chip")
            btn.connect(
                "clicked",
                lambda _b, n=name: self._launch_design(n),
            )
            dflow.append(btn)
            self._design_btns[name] = btn
        if designs:
            des_view.append(dflow)
        self._sync_design_buttons()
        self.kb_cat_stack.add_named(des_view, "designs")

        # ---- Sub-view C: Per-Key Animations (live background worker, instant click)
        anim_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        anim_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ah_lbl = make_label(
            "Click an animation to start it live in the background (Brightness updates live).",
            "ps-muted", wrap=True,
        )
        ah_lbl.set_hexpand(True)
        self.anim_card_pill = make_pill("○ IDLE", "muted")
        self.kb_stop_btn = Gtk.Button(label="Stop Anim")
        self.kb_stop_btn.add_css_class("ps-btn-danger")
        self.kb_stop_btn.set_sensitive(False)
        self.kb_stop_btn.connect(
            "clicked",
            lambda _b: self._run_action("stop animation", lambda: self.client._run("bg", "stop"))
            if self.client else None,
        )
        anim_hdr.append(ah_lbl)
        anim_hdr.append(self.anim_card_pill)
        anim_hdr.append(self.kb_stop_btn)
        anim_view.append(anim_hdr)

        # Live software animation speed multiplier (persisted & polled by worker)
        spd_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        spd_lbl = make_label("Speed", "ps-kv-label")
        spd_lbl.set_size_request(54, -1)
        self.kb_anim_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.25, 10.0, 0.05)
        self.kb_anim_speed.set_hexpand(True)
        self.kb_anim_speed.set_draw_value(True)
        self.kb_anim_speed.set_value_pos(Gtk.PositionType.RIGHT)
        self.kb_anim_speed.set_digits(2)
        self.kb_anim_speed.set_format_value_func(lambda _s, v: f"{v:.2f}×")
        self.kb_anim_speed.set_value(read_anim_speed())
        self.kb_anim_speed.connect("value-changed", self._on_anim_speed_changed)
        self.kb_anim_speed.set_tooltip_text(
            "Adjusts per-key animation speed live (0.25× slow – 10.00× fast)."
        )
        spd_row.append(spd_lbl)
        spd_row.append(self.kb_anim_speed)
        anim_view.append(spd_row)

        # Live color picker for single-color per-key animations (SUPPORTS_COLOR = True)
        anim_col_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        acol_lbl = make_label("Color", "ps-kv-label")
        acol_lbl.set_size_request(54, -1)
        init_acol = read_anim_color() or self._accent
        self.anim_swatch_box = self._make_swatch_bar(self._on_anim_swatch)
        self.anim_color_row, self.anim_color_entry, _ = _make_wheel_color_picker(
            init_acol, on_change=self._on_anim_color_changed, wheel_size=196,
        )
        anim_col_hdr.append(acol_lbl)
        anim_col_hdr.append(self.anim_swatch_box)
        anim_col_hdr.append(self.anim_color_row)
        anim_view.append(anim_col_hdr)
        self.anim_color_hint = make_label("", "ps-muted", wrap=True)
        anim_view.append(self.anim_color_hint)

        aflow = Gtk.FlowBox()
        aflow.set_selection_mode(Gtk.SelectionMode.NONE)
        aflow.set_row_spacing(8)
        aflow.set_column_spacing(8)
        aflow.set_max_children_per_line(5)
        aflow.set_homogeneous(True)
        anim_map = self.client.list_animations() if self.client else {}
        anims = sorted(anim_map)
        self._colorable_anims = {
            name for name, path in anim_map.items() if animation_supports_color(path)
        }
        if not anims:
            anim_view.append(make_label("No live animations available (module offline).", "ps-muted"))
        for name in anims:
            btn = Gtk.Button(label=name.replace("_", " ").title())
            btn.add_css_class("ps-btn-chip")
            if name in self._colorable_anims:
                btn.set_tooltip_text("Supports live custom color")
            btn.connect(
                "clicked",
                lambda _b, n=name: self._launch_animation(n),
            )
            aflow.append(btn)
            self._anim_btns[name] = btn
        if anims:
            anim_scroll = Gtk.ScrolledWindow()
            anim_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            anim_scroll.set_vexpand(True)
            anim_scroll.set_propagate_natural_height(True)
            anim_scroll.set_min_content_height(220)
            anim_scroll.set_max_content_height(340)
            anim_scroll.set_child(aflow)
            anim_view.append(anim_scroll)
        self.anim_err_label = make_label("", "ps-muted", wrap=True)
        self.anim_err_label.set_visible(False)
        anim_view.append(self.anim_err_label)
        self._update_anim_color_sensitivity()
        self.kb_cat_stack.add_named(anim_view, "anims")

        # ---- Sub-view D: Custom Keys (paint individual keys / groups)
        cust_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        chdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ch_lbl = make_label(
            "Pick one or more keys (comma-separated) or a preset group, choose a color, then apply.",
            "ps-muted", wrap=True,
        )
        ch_lbl.set_hexpand(True)
        chdr.append(ch_lbl)
        chdr.append(make_pill(f"{len(self._keymap_keys)} KEYS MAPPED", "cyan" if self._keymap_keys else "amber"))
        cust_view.append(chdr)

        cgrid = Gtk.Grid(column_spacing=20, row_spacing=12)
        cgrid.set_column_homogeneous(True)

        keys_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ks_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ks_lbl = make_label("KEY SELECTION", "ps-kv-label")
        ks_lbl.set_hexpand(True)
        self.custom_capture_btn = Gtk.ToggleButton(label="Capture Keys")
        self.custom_capture_btn.add_css_class("ps-btn-chip")
        self.custom_capture_btn.set_tooltip_text(
            "Toggle on, then press physical keys on your keyboard to add them automatically."
        )
        self.custom_capture_btn.connect(
            "toggled",
            lambda tb: tb.set_label("● Listening…" if tb.get_active() else "Capture Keys"),
        )
        ks_hdr.append(ks_lbl)
        ks_hdr.append(self.custom_capture_btn)
        keys_col.append(ks_hdr)
        self.custom_keys_entry = Gtk.Entry()
        self.custom_keys_entry.set_placeholder_text("e.g. Predator,Power or W,A,S,D")
        self.custom_keys_entry.set_text("Predator,Power")
        keys_col.append(self.custom_keys_entry)

        # Pause capture automatically while typing in the entry.
        _fc = Gtk.EventControllerFocus()
        _fc.connect("enter", lambda _c: self.custom_capture_btn.set_active(False))
        self.custom_keys_entry.add_controller(_fc)

        _kc = Gtk.EventControllerKey()
        def _on_custom_key_pressed(_c, keyval, _keycode, _state) -> bool:
            if not self.custom_capture_btn.get_active():
                return False
            from app.pages.gamesync import _gdk_keyval_to_name
            mapped = _gdk_keyval_to_name(keyval)
            if not mapped:
                return False
            cur = [k.strip() for k in self.custom_keys_entry.get_text().split(",") if k.strip()]
            if mapped not in cur:
                cur.append(mapped)
                self.custom_keys_entry.set_text(",".join(cur))
            return True
        _kc.connect("key-pressed", _on_custom_key_pressed)
        self.add_controller(_kc)

        presets = Gtk.FlowBox()
        presets.set_selection_mode(Gtk.SelectionMode.NONE)
        presets.set_row_spacing(6)
        presets.set_column_spacing(6)
        presets.set_max_children_per_line(5)
        self._custom_preset_btns: list[tuple[str, Gtk.Button]] = []
        for plabel, pkeys in (
            ("Predator + Power", "Predator,Power"),
            ("Predator", "Predator"),
            ("Power", "Power"),
            ("WASD", "W,A,S,D"),
            ("Arrows", "Up,Down,Left,Right"),
            ("F-Row", "F1,F2,F3,F4,F5,F6,F7,F8,F9,F10,F11,F12"),
            ("Numbers", "1,2,3,4,5,6,7,8,9,0"),
            ("Modifiers", "Ctrl,LShift,LAlt,Windows,Tab,CapsLock"),
            ("Space/Enter", "Space,Return,Backspace,Esc"),
            ("Media", "PlayPause,Backward,Forward"),
            ("ZQSD", "Z,Q,S,D"),
            ("MOBA/FPS", "Q,W,E,R,Space,Ctrl,LShift,1,2,3,4"),
            ("Numpad", "NumLk,Num/,*,-,Num7,Num8,Num9,+,Num4,Num5,Num6,Num1,Num2,Num3,Num0,Num.,NumEnter"),
            ("Letters", "A,B,C,D,E,F,G,H,I,J,K,L,M,N,O,P,Q,R,S,T,U,V,W,X,Y,Z"),
            ("Nav/Edit", "Ins,Del,PrtSc,Fn,Options,RAlt,RCtrl,RShift"),
            ("Top Row", "Esc,F1,F2,F3,F4,F5,F6,F7,F8,F9,F10,F11,F12,Del,Power"),
        ):
            pbtn = Gtk.Button(label=plabel)
            pbtn.add_css_class("ps-btn-chip")
            pbtn.connect("clicked", lambda _b, k=pkeys: self._select_custom_preset(k))
            presets.append(pbtn)
            self._custom_preset_btns.append((pkeys, pbtn))
        self.custom_keys_entry.connect("changed", lambda _e: self._sync_custom_preset_btns())
        self._sync_custom_preset_btns()
        keys_col.append(presets)
        cgrid.attach(keys_col, 0, 0, 1, 1)

        ccol_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ccol_box.append(make_label("KEY COLOR (CLICK SWATCH TO APPLY)", "ps-kv-label"))
        ccol_box.append(self._make_swatch_bar(self._on_custom_key_swatch))
        cust_color_row, self.custom_key_color_entry, self.custom_key_wheel = _make_wheel_color_picker(
            "#00e5ff",
            on_commit=lambda _c: self._on_apply_custom_keys() if self.client is not None else None,
            wheel_size=280,
        )
        ccol_box.append(cust_color_row)
        cgrid.attach(ccol_box, 1, 0, 1, 1)
        cust_view.append(cgrid)

        cactions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        fill_btn = Gtk.Button(label="Fill Entire Keyboard")
        fill_btn.add_css_class("ps-btn-chip")
        fill_btn.set_sensitive(self.client is not None)
        fill_btn.connect("clicked", lambda _b: self._on_fill_all_keys())
        cactions.append(fill_btn)

        pin_lbl = make_label("Pin over anim", "ps-muted")
        cactions.append(pin_lbl)
        self.custom_overlay_switch = Gtk.Switch()
        self.custom_overlay_switch.set_valign(Gtk.Align.CENTER)
        self.custom_overlay_switch.set_active(True)
        self.custom_overlay_switch.set_tooltip_text(
            "When enabled, applied keys stay pinned on top of running per-key animations."
        )
        cactions.append(self.custom_overlay_switch)

        self.custom_overlay_pill = make_pill("○ 0 PINNED", "muted")
        cactions.append(self.custom_overlay_pill)

        clear_pins_btn = Gtk.Button(label="Clear Pins")
        clear_pins_btn.add_css_class("ps-btn-chip")
        clear_pins_btn.set_sensitive(self.client is not None)
        clear_pins_btn.connect("clicked", lambda _b: self._on_clear_pins())
        cactions.append(clear_pins_btn)
        self._refresh_overlay_pill()

        cspacer = Gtk.Box()
        cspacer.set_hexpand(True)
        cactions.append(cspacer)
        apply_keys_btn = Gtk.Button(label="Apply Selected Keys")
        apply_keys_btn.add_css_class("ps-btn-primary")
        apply_keys_btn.set_sensitive(self.client is not None)
        apply_keys_btn.connect("clicked", lambda _b: self._on_apply_custom_keys())
        cactions.append(apply_keys_btn)
        cust_view.append(cactions)
        self.kb_cat_stack.add_named(cust_view, "custom")

        box.append(mode_card)
        if self._init_kb_hw_mode == "perkey":
            if self._active_design:
                self._select_kb_cat("designs")
                self._sync_design_buttons()
            else:
                self._select_kb_cat("custom")
        else:
            self._select_kb_cat("effects")
        self._update_color_sensitivity()
        return box

    # -------------------------------------------------------------- Tab 2: Rear Lightbar
    def _build_lightbar_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        prev_card = make_card("ps-card-flat", spacing=10)
        phdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        plbl = make_label("REAR EXHAUST LIGHTBAR PREVIEW", "ps-section-title")
        plbl.set_hexpand(True)
        play_btn = Gtk.Button(label="Pause Preview")
        play_btn.add_css_class("ps-btn-chip")
        play_btn.connect("clicked", self._toggle_play)
        self._play_buttons.append(play_btn)
        phdr.append(plbl)
        phdr.append(play_btn)
        prev_card.append(phdr)

        self.lb_preview = LightbarPreview(height=98)
        prev_card.append(self.lb_preview)
        box.append(prev_card)

        ctrl_card = make_card("ps-card-flat", spacing=12)
        ctrl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ctrl_title = make_label("LIGHTBAR CONTROLS", "ps-section-title")
        ctrl_title.set_hexpand(True)
        ctrl_hdr.append(ctrl_title)
        ctrl_hdr.append(make_pill("SELECT → APPLY", "cyan"))
        ctrl_card.append(ctrl_hdr)

        # Sub-tab bar (consistent with Keyboard RGB)
        lb_subbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lb_subtab_btns: dict[str, Gtk.Button] = {}
        self.lb_cat_stack = Gtk.Stack()
        self.lb_cat_stack.set_vhomogeneous(False)
        self.lb_cat_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.lb_cat_stack.set_transition_duration(100)
        for key, label in (("effects", "Hardware Effects"), ("anims", "Custom Animations")):
            sbtn = Gtk.Button(label=label)
            sbtn.add_css_class("ps-btn-chip")
            if key == "effects":
                sbtn.add_css_class("active")
            sbtn.connect("clicked", self._on_lb_subtab, key)
            lb_subbar.append(sbtn)
            self._lb_subtab_btns[key] = sbtn
        ctrl_card.append(lb_subbar)

        # Shared Brightness & Speed sliders affecting both Hardware Effects & Custom Animations
        cur_lb = self.client.get_lightbar() if self.client and self.client.lightbar_present() else {}
        lb_sliders = Gtk.Grid(column_spacing=20, row_spacing=8)
        lb_sliders.set_column_homogeneous(True)

        self.lb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 0.5)
        self.lb_brightness.set_increments(0.5, 2)
        self.lb_brightness.set_draw_value(True)
        self.lb_brightness.set_digits(0)
        self.lb_brightness.set_format_value_func(lambda _s, v: f"{int(round(v))}%")
        try:
            self.lb_brightness.set_value(_byte_to_pct(max(0, min(255, int(cur_lb.get("brightness", 180))))))
        except (TypeError, ValueError):
            self.lb_brightness.set_value(_byte_to_pct(180))
        self.lb_brightness.connect("value-changed", self._on_lb_brightness_changed)

        self.lb_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 10, 1)
        self.lb_speed.set_draw_value(True)
        self.lb_speed.set_digits(0)
        try:
            self.lb_speed.set_value(max(1, min(10, int(cur_lb.get("speed", 5)))))
        except (TypeError, ValueError):
            self.lb_speed.set_value(5)
        self.lb_speed.connect("value-changed", self._on_lb_speed_changed)

        self.lba_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.25, 25.0, 0.05)
        self.lba_speed.set_draw_value(True)
        self.lba_speed.set_digits(2)
        self.lba_speed.set_format_value_func(lambda _s, v: f"{v:.2f}×")
        self.lba_speed.set_value(1.0)
        self.lba_speed.connect("value-changed", self._on_lba_speed_changed)

        lb_b_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        lb_hw_s_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        lb_cu_s_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._control_row(lb_b_col, "Brightness", self.lb_brightness)
        self._control_row(lb_hw_s_col, "Speed (1–10)", self.lb_speed)
        self._control_row(lb_cu_s_col, "Speed (custom)", self.lba_speed)

        self.lb_speed_stack = Gtk.Stack()
        self.lb_speed_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.lb_speed_stack.set_transition_duration(80)
        self.lb_speed_stack.add_named(lb_hw_s_col, "effects")
        self.lb_speed_stack.add_named(lb_cu_s_col, "anims")
        self.lb_speed_stack.set_visible_child_name("effects")

        lb_sliders.attach(lb_b_col, 0, 0, 1, 1)
        lb_sliders.attach(self.lb_speed_stack, 1, 0, 1, 1)
        ctrl_card.append(lb_sliders)

        ctrl_card.append(self.lb_cat_stack)

        # ---- Sub-view A: Hardware Effects
        lb_eff_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.lb_modes = [m for m in PredatorSenseClient.LIGHTBAR_MODES if m != "off"]
        init_lb_mode = str(cur_lb.get("mode") or "static").lower()
        self._selected_lb_mode = init_lb_mode if init_lb_mode in self.lb_modes else "static"

        lb_eff_view.append(make_label("EFFECT MODE", "ps-kv-label"))
        lb_flow = Gtk.FlowBox()
        lb_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        lb_flow.set_row_spacing(8)
        lb_flow.set_column_spacing(8)
        lb_flow.set_max_children_per_line(4)
        lb_flow.set_homogeneous(True)
        for mode in self.lb_modes:
            btn = Gtk.Button()
            btn.add_css_class("ps-effect-tile")
            if mode == self._selected_lb_mode:
                btn.add_css_class("active")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            inner.set_halign(Gtk.Align.CENTER)
            inner.set_valign(Gtk.Align.CENTER)
            inner.append(make_label(_EFFECT_ICONS.get(mode.lower(), "◈"), "", xalign=0.5))
            inner.append(make_label(mode.replace("_", " ").title(), "ps-muted", xalign=0.5))
            btn.set_child(inner)
            btn.connect("clicked", self._on_lb_mode_clicked, mode)
            lb_flow.append(btn)
            self._lb_mode_btns[mode] = btn
        lb_eff_view.append(lb_flow)

        div_lb = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        div_lb.add_css_class("ps-divider")
        lb_eff_view.append(div_lb)

        # 2. Color swatches + picker below (auto-disabled for multicolor/off modes)
        lb_eff_view.append(make_label("COLOR", "ps-kv-label"))
        self.lb_swatch_box = self._make_swatch_bar(self._on_lb_swatch)
        lb_eff_view.append(self.lb_swatch_box)

        raw_col = str(cur_lb.get("color", "")).lstrip("#")
        init_col = f"#{raw_col}" if len(raw_col) == 6 else "#00b0c8"
        self.lb_color_row, self.lb_color_entry, self.lb_color_wheel = _make_wheel_color_picker(
            init_col, on_change=lambda _c: self._sync_preview(), wheel_size=196,
        )
        lb_eff_view.append(self.lb_color_row)
        self.lb_color_hint = make_label("", "ps-muted", wrap=True)
        lb_eff_view.append(self.lb_color_hint)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.lb_off_btn = Gtk.Button(label="Off")
        self.lb_off_btn.add_css_class("ps-btn-danger")
        self.lb_off_btn.connect(
            "clicked",
            lambda _b: (self._stop_lb_anim(), self._run_action("lightbar off", self.client.lightbar_off)) if self.client else None,
        )
        self.lb_state_label = make_label("State: waiting…", "ps-muted", wrap=True, xalign=0.5)
        self.lb_state_label.set_hexpand(True)
        self.lb_apply_btn = Gtk.Button(label="Apply Lightbar")
        self.lb_apply_btn.add_css_class("ps-btn-primary")
        self.lb_apply_btn.connect("clicked", lambda _b: (self._stop_lb_anim(), self._on_apply_lightbar(_b)))
        actions.append(self.lb_off_btn)
        actions.append(self.lb_state_label)
        actions.append(self.lb_apply_btn)
        lb_eff_view.append(actions)
        self.lb_cat_stack.add_named(lb_eff_view, "effects")

        # ---- Sub-view B: Custom Lightbar Animations
        lb_anim_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        lba_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lba_desc = make_label(
            "Click a custom animation to run it on the rear lightbar (Brightness & Speed update live).",
            "ps-muted", wrap=True,
        )
        lba_desc.set_hexpand(True)
        self.lb_anim_pill = make_pill("○ IDLE", "muted")
        lba_stop_btn = Gtk.Button(label="Stop")
        lba_stop_btn.add_css_class("ps-btn-danger")
        lba_stop_btn.connect("clicked", lambda _b: self._stop_lb_anim())
        lba_hdr.append(lba_desc)
        lba_hdr.append(self.lb_anim_pill)
        lba_hdr.append(lba_stop_btn)
        lb_anim_view.append(lba_hdr)

        # Live color picker for monochrome custom lightbar animations
        lba_col_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lba_clbl = make_label("Color", "ps-kv-label")
        lba_clbl.set_size_request(54, -1)
        self.lba_swatch_box = self._make_swatch_bar(self._on_lba_swatch)
        self.lba_color_row, self.lba_color_entry, _ = _make_wheel_color_picker(
            init_col, on_change=self._on_lba_color_changed, wheel_size=196,
        )
        lba_col_row.append(lba_clbl)
        lba_col_row.append(self.lba_swatch_box)
        lba_col_row.append(self.lba_color_row)
        lb_anim_view.append(lba_col_row)
        self.lba_color_hint = make_label("", "ps-muted", wrap=True)
        lb_anim_view.append(self.lba_color_hint)

        lb_anim_map = {
            n: p for n, p in (self.client.list_lightbar_animations() if self.client else {}).items()
            if n != "custom_template"
        }
        lb_anims = sorted(lb_anim_map)
        self._colorable_lb_anims = {
            n for n, p in lb_anim_map.items() if animation_supports_color(p)
        }
        self._lb_anim_btns: dict[str, Gtk.Button] = {}
        if not lb_anims:
            lb_anim_view.append(make_label("No custom lightbar animations found.", "ps-muted"))
        else:
            lba_flow = Gtk.FlowBox()
            lba_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            lba_flow.set_row_spacing(8)
            lba_flow.set_column_spacing(8)
            lba_flow.set_max_children_per_line(5)
            lba_flow.set_homogeneous(True)
            for name in lb_anims:
                btn = Gtk.Button(label=name.replace("_", " ").title())
                btn.add_css_class("ps-btn-chip")
                if name in self._colorable_lb_anims:
                    btn.set_tooltip_text("Supports live custom color")
                btn.connect("clicked", lambda _b, n=name: self._launch_lb_anim(n))
                lba_flow.append(btn)
                self._lb_anim_btns[name] = btn
            lb_anim_view.append(lba_flow)
        self.lb_cat_stack.add_named(lb_anim_view, "anims")

        box.append(ctrl_card)
        self._update_lb_color_sensitivity()
        self._update_lba_color_sensitivity()
        return box

    def _update_lba_color_sensitivity(self) -> None:
        if not hasattr(self, "lba_swatch_box"):
            return
        active = self._active_lb_anim
        supports = bool(active and active in getattr(self, "_colorable_lb_anims", set()))
        self.lba_swatch_box.set_sensitive(supports)
        self.lba_color_row.set_sensitive(supports)
        if active is None:
            names = ", ".join(sorted(getattr(self, "_colorable_lb_anims", set()))) or "none"
            self.lba_color_hint.set_text(f"Select a monochrome animation to edit color ({names}).")
        elif supports:
            self.lba_color_hint.set_text(f"Applied live to '{active}'.")
        else:
            self.lba_color_hint.set_text(f"'{active}' uses a built-in palette (custom color disabled).")

    def _on_lba_swatch(self, hex_color: str) -> None:
        self.lba_color_entry.set_text(hex_color)
        self._on_lba_color_changed(hex_color)

    def _on_lba_color_changed(self, hex_color: str) -> None:
        norm = parse_color(hex_color)
        if norm:
            try:
                p = Path.home() / ".cache" / "predatorsense" / "lb_anim_color"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(norm, encoding="utf-8")
            except OSError:
                pass
            self._sync_preview()

    def _on_lba_speed_changed(self, scale: Gtk.Scale) -> None:
        try:
            p = Path.home() / ".cache" / "predatorsense" / "lb_anim_speed"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"{float(scale.get_value()):.2f}", encoding="utf-8")
        except OSError:
            pass
        self._sync_preview()

    def _on_lb_subtab(self, _btn: Gtk.Button, key: str) -> None:
        self.lb_cat_stack.set_visible_child_name(key)
        if hasattr(self, "lb_speed_stack"):
            self.lb_speed_stack.set_visible_child_name(key)
        for k, b in self._lb_subtab_btns.items():
            (b.add_css_class if k == key else b.remove_css_class)("active")

    def _stop_lb_anim(self) -> None:
        proc = self._lb_anim_proc
        self._lb_anim_proc = None
        self._active_lb_anim = None
        try:
            p = Path.home() / ".cache" / "predatorsense" / "lb_anim_active"
            if not p.is_symlink() and p.exists():
                p.unlink()
        except OSError:
            pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
        if hasattr(self, "lb_anim_pill"):
            set_pill(self.lb_anim_pill, "○ IDLE", "muted")
        for b in getattr(self, "_lb_anim_btns", {}).values():
            b.remove_css_class("active")
        self._update_lba_color_sensitivity()
        self._sync_preview()

    def _launch_lb_anim(self, name: str) -> None:
        import subprocess
        self._stop_lb_anim()
        try:
            self._lb_anim_proc = subprocess.Popen(
                ["predatorsense", "lightbar", "anim", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
            self._active_lb_anim = name
            try:
                p = Path.home() / ".cache" / "predatorsense" / "lb_anim_active"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(name, encoding="utf-8")
            except OSError:
                pass
            if hasattr(self, "lb_anim_pill"):
                set_pill(self.lb_anim_pill, f"● {name.replace('_', ' ').upper()}", "green")
            for n, b in getattr(self, "_lb_anim_btns", {}).items():
                (b.add_css_class if n == name else b.remove_css_class)("active")
            self._update_lba_color_sensitivity()
            self._sync_preview()
        except OSError as exc:
            self._toast(f"Lightbar anim failed: {exc}")

    # -------------------------------------------------------------- Tab 3: Unified Scenes
    def _build_unified_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        sync_card = make_card("ps-card-flat", spacing=10)
        uhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ulbl = make_label("SYNCHRONIZED PREVIEW (KEYBOARD + LIGHTBAR)", "ps-section-title")
        ulbl.set_hexpand(True)
        uplay_btn = Gtk.Button(label="Pause Preview")
        uplay_btn.add_css_class("ps-btn-chip")
        uplay_btn.connect("clicked", self._toggle_play)
        self._play_buttons.append(uplay_btn)
        uhdr.append(ulbl)
        uhdr.append(uplay_btn)
        sync_card.append(uhdr)
        self.uni_kb_preview = KeyboardPreview(
            height=160, show_lightbar=False, frame_reader=self._read_live_frame
        )
        self.uni_lb_preview = LightbarPreview(height=48)
        sync_card.append(self.uni_kb_preview)
        sync_card.append(self.uni_lb_preview)
        box.append(sync_card)

        cat_card = make_card("ps-card-flat", spacing=12)
        cat_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cat_title = make_label("UNIFIED LIGHTING CATALOG", "ps-section-title")
        cat_title.set_hexpand(True)
        self.scene_card_pill = make_pill("○ NONE", "muted")
        cat_hdr.append(cat_title)
        cat_hdr.append(self.scene_card_pill)
        cat_card.append(cat_hdr)
        themes = self.client.list_unified_themes() if self.client else {}
        if not themes:
            cat_card.append(make_label(
                "No unified themes available (module offline or none installed).",
                "ps-muted",
            ))
        else:
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_row_spacing(10)
            flow.set_column_spacing(10)
            flow.set_max_children_per_line(3)
            flow.set_homogeneous(True)
            for name, path in sorted(themes.items()):
                meta = _read_scene_meta(path)
                desc = str(meta.get("description") or "Synchronized keyboard & lightbar scene.")
                kb_cfg = meta.get("keyboard") if isinstance(meta.get("keyboard"), dict) else {}
                lb_cfg = meta.get("lightbar") if isinstance(meta.get("lightbar"), dict) else {}
                accent_c = parse_color(str(kb_cfg.get("color") or lb_cfg.get("color") or "")) or self._accent

                sc = FacetedCard(name.replace("-", " ").upper(), accent=accent_c, simple=True, spacing=6)
                sc.set_vexpand(False)
                sc.set_valign(Gtk.Align.START)
                desc_lbl = make_label(desc, "ps-muted", wrap=True)
                sc.content.append(desc_lbl)
                btn = Gtk.Button(label="Apply Scene")
                btn.add_css_class("ps-btn-chip")
                btn.set_halign(Gtk.Align.FILL)
                btn.connect(
                    "clicked",
                    lambda _b, n=name: self._launch_scene(n),
                )
                sc.content.append(btn)
                self._scene_btns[name] = btn
                flow.append(sc)
            cat_card.append(flow)
        box.append(cat_card)

        # ---- Saved Named Lighting Profiles (predatorsense profile save/load/delete)
        prof_card = make_card("ps-card-flat", spacing=10)
        prof_card.append(make_label("SAVED LIGHTING PROFILES", "ps-section-title"))
        save_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.profile_name_entry = Gtk.Entry()
        self.profile_name_entry.set_placeholder_text("Profile name (e.g. gaming, night, work)")
        self.profile_name_entry.set_hexpand(True)
        save_btn = Gtk.Button(label="Save Current")
        save_btn.add_css_class("ps-btn-primary")
        save_btn.set_sensitive(self.client is not None)
        save_btn.connect("clicked", lambda _b: self._on_save_profile())
        save_row.append(self.profile_name_entry)
        save_row.append(save_btn)
        prof_card.append(save_row)
        self.profiles_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prof_card.append(self.profiles_box)
        box.append(prof_card)
        self._rebuild_profiles()
        return box

    # -------------------------------------------------------------- Handlers
    def _on_destroy(self, _w) -> None:
        self._destroyed = True
        for attr in (
            "_timeout_debounce_id",
            "_kb_bright_debounce_id",
            "_lb_bright_debounce_id",
            "_lb_speed_debounce_id",
        ):
            tid = getattr(self, attr, 0)
            if tid:
                GLib.source_remove(tid)
                setattr(self, attr, 0)

    def _rebuild_profiles(self) -> None:
        if not hasattr(self, "profiles_box"):
            return
        while (child := self.profiles_box.get_first_child()) is not None:
            self.profiles_box.remove(child)
        names = [n for n in (self.client.profile_list() if self.client else []) if n != "default"]
        if not names:
            self.profiles_box.append(make_label("No saved profiles yet.", "ps-muted"))
            return
        for name in names:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = make_label(name, "ps-kv-value")
            lbl.set_hexpand(True)
            load_btn = Gtk.Button(label="Load")
            load_btn.add_css_class("ps-btn-chip")
            load_btn.set_sensitive(self.client is not None)
            load_btn.connect("clicked", lambda _b, n=name: self._run_action(f"load profile {n}", lambda p=n: self.client.profile_load(p)))
            del_btn = Gtk.Button(label="Delete")
            del_btn.add_css_class("ps-btn-danger")
            del_btn.set_sensitive(self.client is not None)
            del_btn.connect("clicked", lambda _b, n=name: self._on_delete_profile(n))
            row.append(lbl)
            row.append(load_btn)
            row.append(del_btn)
            self.profiles_box.append(row)

    def _on_save_profile(self) -> None:
        if self.client is None:
            return
        name = self.profile_name_entry.get_text().strip()
        if not name:
            self._notify("Enter a profile name first")
            return
        self.client.profile_save(name)
        self.profile_name_entry.set_text("")
        self._rebuild_profiles()
        self._notify(f"Saved lighting profile '{name}'")

    def _on_delete_profile(self, name: str) -> None:
        if self.client is None:
            return
        self.client.profile_delete(name)
        self._rebuild_profiles()
        self._notify(f"Deleted lighting profile '{name}'")

    def _effective_timeout(self) -> int:
        return 0 if self.kb_never_off_switch.get_active() else int(self.kb_timeout.get_value())

    def _schedule_timeout_apply(self) -> None:
        if self._syncing_timeout or self.client is None or self._destroyed:
            return
        if self._timeout_debounce_id:
            GLib.source_remove(self._timeout_debounce_id)
            self._timeout_debounce_id = 0
        self._timeout_debounce_id = GLib.timeout_add(250, self._apply_timeout_now)

    def _apply_timeout_now(self) -> bool:
        self._timeout_debounce_id = 0
        if self._destroyed or self.client is None:
            return False
        timeout = self._effective_timeout()
        label = "keyboard never off" if timeout == 0 else f"keyboard timeout {timeout}s"
        self._run_action(label, lambda t=timeout: self.client.rgb_timeout(t))
        return False

    def _on_never_off_toggled(self, sw: Gtk.Switch, _p) -> None:
        self.kb_timeout.set_sensitive(not sw.get_active())
        self._schedule_timeout_apply()

    def _on_timeout_value_changed(self, _spin: Gtk.SpinButton) -> None:
        if not self.kb_never_off_switch.get_active():
            self._schedule_timeout_apply()

    def _select_custom_preset(self, keys_csv: str) -> None:
        self.custom_keys_entry.set_text(keys_csv)
        self._sync_custom_preset_btns()

    def _sync_custom_preset_btns(self) -> None:
        cur = ",".join(k.strip().lower() for k in self.custom_keys_entry.get_text().split(",") if k.strip())
        for pkeys, btn in getattr(self, "_custom_preset_btns", ()):
            norm = ",".join(k.strip().lower() for k in pkeys.split(",") if k.strip())
            (btn.add_css_class if cur == norm else btn.remove_css_class)("active")

    def _on_custom_key_swatch(self, hex_color: str) -> None:
        self.custom_key_color_entry.set_text(hex_color)
        if self.client is not None:
            self._on_apply_custom_keys()

    def _hw_color(self, hex_color: str) -> str:
        if hasattr(self, "kb_gamma_switch") and self.kb_gamma_switch.get_active():
            gamma = float(self.kb_gamma_scale.get_value()) if hasattr(self, "kb_gamma_scale") else _COLOR_GAMMA
            return apply_led_gamma(hex_color, gamma)
        return hex_color

    def _on_fill_all_keys(self) -> None:
        if self.client is None:
            return
        color = parse_color(self.custom_key_color_entry.get_text())
        if not color:
            self._toast("Invalid color (use #RRGGBB)")
            return
        hw_color = self._hw_color(color)
        bright = _pct_to_byte(self.kb_brightness.get_value())
        timeout = self._effective_timeout()
        self._set_active_design(None)
        self._run_action(
            f"fill keyboard {color}",
            lambda c=hw_color: self.client.rgb_fill(c, brightness=bright, timeout=timeout),
        )

    def _refresh_overlay_pill(self) -> None:
        if not hasattr(self, "custom_overlay_pill"):
            return
        count = 0
        try:
            p = Path.home() / ".cache" / "predatorsense" / "key_overlay.json"
            if not p.is_symlink() and p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    count = len(data)
        except (OSError, ValueError):
            count = 0
        if count > 0:
            set_pill(self.custom_overlay_pill, f"● {count} PINNED", "green")
        else:
            set_pill(self.custom_overlay_pill, "○ 0 PINNED", "muted")

    def _on_clear_pins(self) -> None:
        if self.client is None:
            return
        design = self._active_design
        bright = _pct_to_byte(self.kb_brightness.get_value())
        timeout = self._effective_timeout()

        def _do_clear():
            res = self.client.clear_key_overlay()
            if getattr(res, "returncode", 0) == 0 and design:
                res = self.client.rgb_design(design, brightness=bright, timeout=timeout)
            GLib.idle_add(self._refresh_overlay_pill)
            return res

        self._run_action("clear pinned keys", _do_clear)

    def _on_apply_custom_keys(self) -> None:
        if self.client is None:
            return
        raw_keys = self.custom_keys_entry.get_text()
        keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
        if not keys:
            self._toast("Enter at least one key name (e.g. W,A,S,D)")
            return
        color = parse_color(self.custom_key_color_entry.get_text())
        if not color:
            self._toast("Invalid color (use #RRGGBB)")
            return
        hw_color = self._hw_color(color)
        bright = _pct_to_byte(self.kb_brightness.get_value())
        timeout = self._effective_timeout()
        overlay = bool(getattr(self, "custom_overlay_switch", None) and self.custom_overlay_switch.get_active())
        if not overlay:
            self._set_active_design(None)
        label = f"pin {len(keys)} key(s) {color}" if overlay else f"paint {len(keys)} key(s) {color}"

        def _do_apply(c=hw_color):
            res = self.client.rgb_keys(
                keys, c, brightness=bright, timeout=timeout, overlay=overlay,
            )
            if overlay:
                GLib.idle_add(self._refresh_overlay_pill)
            return res

        self._run_action(label, _do_apply)

    def _update_color_sensitivity(self) -> None:
        uses_color = self._selected_kb_mode.lower() not in _MULTICOLOR_EFFECTS
        self.kb_swatch_box.set_sensitive(uses_color)
        self.kb_color_picker_row.set_sensitive(uses_color)
        if uses_color:
            self.kb_color_hint.set_text("Applied to the selected single-color effect.")
        else:
            self.kb_color_hint.set_text("This effect uses built-in multi-color lighting.")

    def _set_active_design(self, name: str | None) -> None:
        self._active_design = name
        self._sync_design_buttons()

    def _sync_design_buttons(self) -> None:
        if not hasattr(self, "design_card_pill"):
            return
        def _norm(s: str | None) -> str:
            return (s or "").strip().lower().replace(" ", "_").replace("-", "_")
        want = _norm(self._active_design)
        matched_key = next((n for n in self._design_btns if want and _norm(n) == want), None)
        if matched_key:
            set_pill(
                self.design_card_pill,
                f"● {matched_key.replace('_', ' ').upper()}",
                "green",
            )
        else:
            set_pill(self.design_card_pill, "○ NONE", "muted")
        for n, b in self._design_btns.items():
            (b.add_css_class if n == matched_key else b.remove_css_class)("active")

    def _set_active_scene(self, name: str | None) -> None:
        self._active_scene = name
        if not hasattr(self, "scene_card_pill"):
            return
        if name and name in self._scene_btns:
            set_pill(self.scene_card_pill, f"● {name.replace('-', ' ').upper()}", "green")
        else:
            set_pill(self.scene_card_pill, "○ NONE", "muted")
        for n, b in self._scene_btns.items():
            is_act = n == name
            (b.add_css_class if is_act else b.remove_css_class)("active")
            b.set_label("Active Scene" if is_act else "Apply Scene")

    def _launch_scene(self, name: str) -> None:
        if self.client is None:
            return
        self._set_active_design(None)
        self._set_active_scene(name)
        self._preview_follow_live = True
        self._run_action(f"scene {name}", lambda: self.client.unified_apply(name))

    def _launch_design(self, name: str) -> None:
        if self.client is None:
            return
        self._preview_follow_live = True
        self._set_active_scene(None)
        self._set_active_design(name)
        self._run_action(
            f"design {name}",
            lambda: self.client.rgb_design(
                name,
                brightness=_pct_to_byte(self.kb_brightness.get_value()),
                timeout=self._effective_timeout(),
            ),
        )

    def _launch_animation(self, name: str) -> None:
        if self.client is None:
            return
        self._selected_anim = name
        self._preview_follow_live = True
        self._set_active_scene(None)
        self._set_active_design(None)
        self._update_anim_color_sensitivity()
        color = None
        if name in self._colorable_anims:
            raw_c = parse_color(self.anim_color_entry.get_text())
            color = self._hw_color(raw_c) if raw_c else None
        self._run_action(
            f"animation {name}",
            lambda: self.client.rgb_animate(
                name,
                brightness=_pct_to_byte(self.kb_brightness.get_value()),
                timeout=self._effective_timeout(),
                speed=float(self.kb_anim_speed.get_value()),
                color=color,
            ),
        )

    def _on_anim_swatch(self, hex_color: str) -> None:
        self.anim_color_entry.set_text(hex_color)
        self._on_anim_color_changed(hex_color)

    def _on_anim_color_changed(self, hex_color: str) -> None:
        norm = parse_color(hex_color)
        if norm:
            try:
                write_anim_color(norm)
            except OSError:
                pass

    def _update_anim_color_sensitivity(self) -> None:
        if not hasattr(self, "anim_color_row"):
            return
        target = self._selected_anim
        if target is None:
            enabled = bool(self._colorable_anims)
            if enabled:
                names = ", ".join(sorted(self._colorable_anims))
                self.anim_color_hint.set_text(f"Custom color supported by: {names}.")
            else:
                self.anim_color_hint.set_text("No single-color animations installed.")
        elif target in self._colorable_anims:
            enabled = True
            self.anim_color_hint.set_text(f"Live custom color active for '{target}'.")
        else:
            enabled = False
            self.anim_color_hint.set_text(f"'{target}' uses a built-in multicolor palette.")
        self.anim_swatch_box.set_sensitive(enabled)
        self.anim_color_row.set_sensitive(enabled)

    def _on_anim_speed_changed(self, scale: Gtk.Scale) -> None:
        try:
            write_anim_speed(float(scale.get_value()))
        except OSError:
            pass

    def _on_kb_brightness_changed(self, scale: Gtk.Scale) -> None:
        preview_val = _pct_to_preview_byte(scale.get_value())
        # Only update brightness on the previews so dragging the slider never
        # clobbers the active live mode/color/per-key frame with stale picker state.
        self.kb_preview.set_state(kb_bright=preview_val)
        self.uni_kb_preview.set_state(kb_bright=preview_val)
        if self._syncing_kb_bright or self.client is None or self._destroyed:
            return
        if self._kb_bright_debounce_id:
            GLib.source_remove(self._kb_bright_debounce_id)
            self._kb_bright_debounce_id = 0
        self._kb_bright_debounce_id = GLib.timeout_add(120, self._apply_kb_brightness_now)

    def _apply_kb_brightness_now(self) -> bool:
        self._kb_bright_debounce_id = 0
        if self._destroyed or self.client is None:
            return False
        val = _pct_to_byte(self.kb_brightness.get_value())
        try:
            (self.client.dev / "brightness").write_text(str(val))
            # For static / effect / per-key modes, commit immediately so the
            # hardware updates live as the user drags the slider.
            if not self._anim_running:
                mode = (self.client.get_mode() or "").strip().lower()
                if mode and mode != "off":
                    (self.client.dev / "apply").write_text("1")
            # Persist slider brightness to default.json so timeout wake-ups and
            # restores keep the user's latest brightness.
            try:
                p = Path.home() / ".config" / "predatorsense" / "profiles" / "default.json"
                if not p.is_symlink() and p.is_file():
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        data["brightness"] = str(int(val))
                        tmp = p.with_suffix(".tmp")
                        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
                        tmp.replace(p)
            except (OSError, ValueError):
                pass
        except OSError:
            pass
        return False

    def _on_lb_brightness_changed(self, _scale: Gtk.Scale) -> None:
        self._sync_preview()
        if self.client is None or not self.client.lightbar_present() or self._destroyed:
            return
        if self._lb_bright_debounce_id:
            GLib.source_remove(self._lb_bright_debounce_id)
            self._lb_bright_debounce_id = 0
        self._lb_bright_debounce_id = GLib.timeout_add(120, self._apply_lb_brightness_now)

    def _apply_lb_brightness_now(self) -> bool:
        self._lb_bright_debounce_id = 0
        if self._destroyed or self.client is None or not self.client.lightbar_present():
            return False
        val = _pct_to_byte(self.lb_brightness.get_value())
        try:
            p = Path.home() / ".cache" / "predatorsense" / "lb_anim_bright"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(val), encoding="utf-8")
        except OSError:
            pass
        lb_dir = self.client.LIGHTBAR_DIR
        try:
            (lb_dir / "brightness").write_text(str(val))
            if self._lb_anim_proc is None or self._lb_anim_proc.poll() is not None:
                (lb_dir / "apply").write_text("1")
        except OSError:
            pass
        return False

    def _on_lb_speed_changed(self, _scale: Gtk.Scale) -> None:
        self._sync_preview()
        if self.client is None or not self.client.lightbar_present() or self._destroyed:
            return
        if self._lb_speed_debounce_id:
            GLib.source_remove(self._lb_speed_debounce_id)
            self._lb_speed_debounce_id = 0
        self._lb_speed_debounce_id = GLib.timeout_add(120, self._apply_lb_speed_now)

    def _apply_lb_speed_now(self) -> bool:
        self._lb_speed_debounce_id = 0
        if self._destroyed or self.client is None or not self.client.lightbar_present():
            return False
        val = max(1, min(10, int(round(self.lb_speed.get_value()))))
        lb_dir = self.client.LIGHTBAR_DIR
        try:
            (lb_dir / "speed").write_text(str(val))
            if self._lb_anim_proc is None or self._lb_anim_proc.poll() is not None:
                (lb_dir / "apply").write_text("1")
        except OSError:
            pass
        return False

    def _read_live_frame(self) -> bytes | None:
        if self.client is None:
            return None
        try:
            raw = (self.client.dev / "frame").read_bytes()
            if len(raw) >= 3 and len(raw) % 3 == 0:
                return raw
        except OSError:
            pass
        return None

    def _on_effect_clicked(self, _btn, mode: str) -> None:
        self._preview_follow_live = False
        self.kb_preview.set_live_follow(False)
        self.uni_kb_preview.set_live_follow(False)
        self._selected_kb_mode = mode
        for m, b in self._effect_btns.items():
            (b.add_css_class if m == mode else b.remove_css_class)("active")
        self._update_color_sensitivity()
        self._sync_preview()

    def _on_kb_swatch(self, hex_color: str) -> None:
        self._preview_follow_live = False
        self.kb_preview.set_live_follow(False)
        self.uni_kb_preview.set_live_follow(False)
        self.kb_color_entry.set_text(hex_color)
        self._sync_preview()

    def _on_lb_mode_clicked(self, _btn, mode: str) -> None:
        self._selected_lb_mode = mode
        for m, b in self._lb_mode_btns.items():
            (b.add_css_class if m == mode else b.remove_css_class)("active")
        self._update_lb_color_sensitivity()
        self._sync_preview()

    def _update_lb_color_sensitivity(self) -> None:
        if not hasattr(self, "lb_swatch_box"):
            return
        uses_color = self._selected_lb_mode.lower() not in _LB_NO_COLOR_MODES
        self.lb_swatch_box.set_sensitive(uses_color)
        self.lb_color_row.set_sensitive(uses_color)
        if uses_color:
            self.lb_color_hint.set_text("Applied to the selected single-color lightbar effect.")
        else:
            self.lb_color_hint.set_text("This lightbar mode uses built-in multi-color cycling.")

    def _on_lb_swatch(self, hex_color: str) -> None:
        self.lb_color_entry.set_text(hex_color)
        self._sync_preview()

    def _on_copy_to_lightbar(self, _btn) -> None:
        col = parse_color(self.kb_color_entry.get_text())
        if col:
            self.lb_color_entry.set_text(col)
            self._sync_preview()
            self._notify(f"Copied {col} to Rear Lightbar picker")

    def _sync_preview(self) -> None:
        kb_col = parse_color(self.kb_color_entry.get_text()) or self._accent
        kb_b = _pct_to_preview_byte(self.kb_brightness.get_value())
        lb_b = _pct_to_preview_byte(self.lb_brightness.get_value())
        if self._active_lb_anim:
            lb_mode = self._active_lb_anim
            raw_lba_c = self.lba_color_entry.get_text() if hasattr(self, "lba_color_entry") else ""
            lb_col = parse_color(raw_lba_c) or parse_color(self.lb_color_entry.get_text()) or self._accent
            raw_spd = float(self.lba_speed.get_value()) if hasattr(self, "lba_speed") else 1.0
            lb_s = max(1, min(10, int(round(1.0 + (raw_spd - 0.25) * (9.0 / 24.75)))))
        else:
            lb_col = parse_color(self.lb_color_entry.get_text()) or self._accent
            lb_s = max(1, min(10, int(round(self.lb_speed.get_value()))))
            lb_mode = self._selected_lb_mode or "static"

        self.kb_preview.set_state(kb_mode=self._selected_kb_mode, kb_color=kb_col, kb_bright=kb_b)
        self.lb_preview.set_state(mode=lb_mode, color=lb_col, brightness=lb_b, speed=lb_s)
        self.uni_kb_preview.set_state(kb_mode=self._selected_kb_mode, kb_color=kb_col, kb_bright=kb_b)
        self.uni_lb_preview.set_state(mode=lb_mode, color=lb_col, brightness=lb_b, speed=lb_s)

    def _on_apply_keyboard(self, _btn) -> None:
        if self.client is None:
            return
        self._preview_follow_live = True
        mode = self._selected_kb_mode
        bright = _pct_to_byte(self.kb_brightness.get_value())
        timeout = self._effective_timeout()
        if mode == "off":
            self._set_active_scene(None)
            self._set_active_design(None)
            self._run_action("keyboard off", self.client.rgb_off)
            return
        color = parse_color(self.kb_color_entry.get_text())
        if color is None:
            self._notify("Enter a valid hex color like #00b0c8")
            return
        hw_color = self._hw_color(color)
        self._set_active_scene(None)
        self._set_active_design(None)
        if mode == "static":
            self._run_action(
                "keyboard lighting",
                lambda c=hw_color: self.client.rgb_static(c, brightness=bright, timeout=timeout),
            )
        else:
            self._run_action(
                "keyboard effect",
                lambda c=hw_color: self.client.rgb_effect(mode, hex_color=c, brightness=bright, timeout=timeout),
            )

    def _on_apply_lightbar(self, _btn) -> None:
        if self.client is None or not self.client.lightbar_present():
            self._notify("Lightbar interface unavailable")
            return
        mode = self._selected_lb_mode or "static"
        color = None
        if mode not in _LB_NO_COLOR_MODES:
            color = parse_color(self.lb_color_entry.get_text())
            if color is None:
                self._notify("Enter a valid hex color like #00b0c8")
                return
            color = self._hw_color(color)
        self._set_active_scene(None)
        self._run_action(
            "lightbar lighting",
            lambda c=color: self.client.set_lightbar(
                mode=mode,
                hex_color=c,
                brightness=_pct_to_byte(self.lb_brightness.get_value()),
                speed=int(self.lb_speed.get_value()),
            ),
        )

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        # Sync KeyboardPreview to real hardware state (including real per-key RGB frame!)
        kb_live = snap.get("kb_live") or {}
        live_mode = (kb_live.get("mode") or "").lower()
        live_frame = kb_live.get("frame")
        if live_mode and self._preview_follow_live:
            live_col = parse_color(str(kb_live.get("color") or "")) or self._accent
            live_b = kb_live.get("brightness")
            if live_b is not None and not self._kb_bright_debounce_id and not self._syncing_kb_bright:
                target_pct = _byte_to_pct(int(live_b))
                if abs(self.kb_brightness.get_value() - target_pct) >= 1.5:
                    self._syncing_kb_bright = True
                    try:
                        self.kb_brightness.set_value(target_pct)
                    finally:
                        self._syncing_kb_bright = False
            kb_b = (
                _pct_to_preview_byte(_byte_to_pct(int(live_b)))
                if live_b is not None
                else _pct_to_preview_byte(self.kb_brightness.get_value())
            )
            is_perkey = live_mode == "perkey"
            self.kb_preview.set_live_follow(is_perkey)
            self.uni_kb_preview.set_live_follow(is_perkey)
            self.kb_preview.set_perkey_frame(live_frame if is_perkey else None, self._keymap)
            self.uni_kb_preview.set_perkey_frame(live_frame if is_perkey else None, self._keymap)
            self.kb_preview.set_state(kb_mode=live_mode, kb_color=live_col, kb_bright=kb_b)
            self.uni_kb_preview.set_state(kb_mode=live_mode, kb_color=live_col, kb_bright=kb_b)

        bg = snap.get("bg_status") or {}
        running = bool(bg.get("running"))
        active_anim = bg.get("anim_name") if running else None
        self._anim_running = bool(running and active_anim)
        if not self._synced_initial_tab:
            self._synced_initial_tab = True
            if self._anim_running:
                self._select_kb_cat("anims")
        if active_anim and active_anim != self._selected_anim:
            self._selected_anim = active_anim
            self._update_anim_color_sensitivity()
        if live_mode and (live_mode != "perkey" or active_anim):
            if self._active_design is not None:
                self._set_active_design(None)
        elif live_mode == "perkey" and not active_anim:
            saved_design = read_active_design()
            if saved_design != self._active_design:
                self._set_active_design(saved_design)
        last_err = bg.get("last_error")

        if running and active_anim:
            txt = f"● {active_anim.replace('_', ' ').upper()}"
            variant = "green"
        elif running:
            txt = "● KEEPALIVE"
            variant = "cyan"
        elif last_err:
            txt = "⚠ WORKER ERROR"
            variant = "red"
        else:
            txt = "○ ANIM IDLE"
            variant = "muted"
        set_pill(self.anim_status_pill, txt, variant)
        if hasattr(self, "anim_card_pill"):
            set_pill(self.anim_card_pill, txt, variant)
            self.kb_stop_btn.set_sensitive(self.client is not None and running)
            for name, btn in self._anim_btns.items():
                (btn.add_css_class if name == active_anim else btn.remove_css_class)("active")
            if last_err:
                self.anim_err_label.set_text(f"Last log error: {last_err}")
                self.anim_err_label.set_visible(True)
            else:
                self.anim_err_label.set_visible(False)

        available = self.client is not None and snap["lightbar_present"]
        set_pill(
            self.badge_lb,
            "● LB READY" if available else "○ LB N/A",
            "green" if available else "muted",
        )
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
