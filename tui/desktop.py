#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""GTK desktop interface for PredatorSense.

The interface reads telemetry through the shared client and delegates every
hardware mutation to the existing PredatorSense CLI. It is intentionally an
optional frontend; the Textual TUI remains available for terminal and SSH use.
"""
from __future__ import annotations

import os
import sys
import threading
from collections import deque
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import gi

    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
except (ImportError, ValueError) as error:
    sys.stderr.write(
        f"Missing GTK 4 Python bindings for the desktop interface: {error}\n"
        "  Arch:   sudo pacman -S gtk4 python-gobject\n"
    )
    raise SystemExit(1)

from tui_common import POWER_LABELS, parse_color
from client import PredatorSenseClient
from predatorsense_monitor import (
    SystemMonitor,
    ThermalAlert,
    collect_capabilities,
    collect_doctor,
    format_bytes,
    format_doctor,
    sparkline,
)


APP_CSS = """
window.predatorsense-window {
    background-color: #070a0d;
    color: #edf5f6;
}
headerbar {
    min-height: 48px;
    background: #0c1115;
    border-bottom: 1px solid #1c3037;
}
.brand-label {
    color: #eef4f5;
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 3px;
}
.sidebar {
    min-width: 205px;
    padding: 18px 12px;
    background-color: #090e12;
    border-right: 1px solid #1c3037;
}
.sidebar-caption {
    padding: 2px 8px 12px 8px;
    color: #76878c;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 2px;
}
button.nav-button {
    min-height: 40px;
    padding: 6px 10px;
    color: #a7b3b7;
    background: #101619;
    border: 1px solid #182328;
    border-left: 3px solid #008899;
    border-radius: 2px;
    box-shadow: none;
}
button.nav-button:hover {
    color: #edf5f6;
    background: #142126;
}
button.nav-button.selected {
    color: #00d6ee;
    background: #07333a;
    border-color: #007f8e;
    border-left-color: #00cce6;
}
.sidebar-device {
    padding: 10px 8px;
    color: #95a3a6;
    font-size: 11px;
}
.content-area {
    padding: 22px 26px;
}
.page-title {
    color: #f5f8f8;
    font-size: 27px;
    font-weight: 750;
}
.page-description {
    margin-bottom: 8px;
    color: #89979b;
    font-size: 13px;
}
.hero-card {
    padding: 24px;
    background-color: #101619;
    border: 1px solid #00aabe;
    border-radius: 3px;
}
.eyebrow {
    color: #00cce6;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 2px;
}
.hero-title {
    color: #f5f8f8;
    font-size: 30px;
    font-weight: 750;
}
.hero-detail, .muted {
    color: #97a2a5;
}
.metric-card {
    padding: 15px;
    background-color: #11181c;
    border: 1px solid #26373c;
    border-radius: 3px;
}
.metric-title {
    color: #00cce6;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 1px;
}
.metric-value {
    padding-top: 6px;
    color: #f1f6f7;
    font-size: 23px;
    font-weight: 700;
}
.metric-detail {
    padding-top: 5px;
    color: #8d999c;
    font-size: 12px;
}
.section-title {
    margin-top: 8px;
    color: #dce5e7;
    font-size: 17px;
    font-weight: 700;
}
.control-card {
    padding: 18px;
    background-color: #101619;
    border: 1px solid #26373c;
    border-radius: 3px;
}
.status-line {
    padding: 8px 12px;
    color: #a9b5b8;
    background-color: #0c1115;
    border-top: 1px solid #1c3037;
    font-size: 11px;
}
.report {
    padding: 14px;
    color: #c4d0d2;
    background-color: #0d1316;
    border: 1px solid #26373c;
    font-family: monospace;
    font-size: 12px;
}
progressbar trough {
    min-height: 8px;
    background-color: #1c292d;
    border-radius: 2px;
}
progressbar progress {
    min-height: 8px;
    background-color: #00bcd4;
    border-radius: 2px;
}
scale trough {
    min-height: 6px;
    background-color: #253338;
}
scale highlight {
    background-color: #00bcd4;
}
entry, dropdown, spinbutton {
    color: #edf5f6;
    background-color: #0c1115;
}
button.action-button {
    min-height: 38px;
    padding: 6px 14px;
    color: #eafcff;
    background-color: #075c68;
    border: 1px solid #00aabe;
    border-radius: 3px;
    box-shadow: none;
}
button.action-button:hover {
    background-color: #087989;
}
"""

PAGES = (
    ("dashboard", "Dashboard", "view-grid-symbolic"),
    ("monitoring", "Monitoring", "utilities-system-monitor-symbolic"),
    ("lighting", "Lighting", "preferences-color-symbolic"),
    ("power", "Performance", "power-profile-balanced-symbolic"),
    ("battery", "Battery", "battery-symbolic"),
    ("diagnostics", "Diagnostics", "dialog-information-symbolic"),
)


def _read_model_name() -> str:
    try:
        return Path("/sys/class/dmi/id/product_name").read_text().strip() or "Acer system"
    except OSError:
        return "Acer system"


def _percent(value: float | int | None) -> str:
    return f"{value:.1f}%" if value is not None else "Unavailable"


def _amp_hours(value) -> str:
    """Convert power_supply charge values (µAh) to Ah for display."""
    try:
        return f"{int(value) / 1_000_000:.2f} Ah"
    except (TypeError, ValueError):
        return "Unavailable"


def _label(text: str = "", css_class: str | None = None, *, wrap: bool = False) -> Gtk.Label:
    widget = Gtk.Label(label=text)
    widget.set_xalign(0)
    widget.set_wrap(wrap)
    if css_class:
        widget.add_css_class(css_class)
    return widget


def _metric_card(title: str) -> tuple[Gtk.Frame, Gtk.Label, Gtk.Label]:
    frame = Gtk.Frame()
    frame.add_css_class("metric-card")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    title_label = _label(title.upper(), "metric-title")
    value_label = _label("—", "metric-value")
    detail_label = _label("", "metric-detail", wrap=True)
    box.append(title_label)
    box.append(value_label)
    box.append(detail_label)
    frame.set_child(box)
    return frame, value_label, detail_label


def _new_page(title: str, description: str) -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_hexpand(True)
    scroll.set_vexpand(True)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    content.add_css_class("content-area")
    content.append(_label(title, "page-title"))
    content.append(_label(description, "page-description", wrap=True))
    scroll.set_child(content)
    return scroll, content


def _two_column_grid() -> Gtk.Grid:
    grid = Gtk.Grid()
    grid.set_column_spacing(12)
    grid.set_row_spacing(12)
    grid.set_column_homogeneous(True)
    return grid


class PredatorSenseWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application):
        super().__init__(application=application)
        self.set_title("PredatorSense")
        self.set_default_size(1200, 820)
        self.set_size_request(880, 600)
        self.add_css_class("predatorsense-window")
        self.model_name = _read_model_name()
        self.monitor = SystemMonitor()
        self.thermal_alert = ThermalAlert()
        self.cpu_history: deque[float] = deque(maxlen=36)
        self.temp_history: deque[float] = deque(maxlen=36)
        self._updating_battery = False
        self._battery_pending = False
        self._destroyed = False
        self._telemetry_busy = False
        self._monitor_lock = threading.Lock()
        self._selected_page = "dashboard"
        self.connect("destroy", self._on_destroy)

        self.client: PredatorSenseClient | None
        try:
            self.client = PredatorSenseClient()
            self.device_name = self.client.device_name()
            self.module_error = ""
        except RuntimeError as error:
            self.client = None
            self.device_name = "PredatorSense hardware not detected"
            self.module_error = str(error)

        self._build_window()
        self._refresh_all()
        self._refresh_diagnostics()
        GLib.timeout_add_seconds(2, self._refresh_all)
        GLib.timeout_add_seconds(10, self._refresh_diagnostics)

    def _build_window(self) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            provider = Gtk.CssProvider()
            provider.load_from_data(APP_CSS.encode("utf-8"))
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

        header = Gtk.HeaderBar()
        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        title_box.append(_label("Predator", "brand-label"))
        sense_label = _label("Sense", "eyebrow")
        sense_label.set_margin_start(4)
        title_box.append(sense_label)
        header.set_title_widget(title_box)
        refresh_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_button.set_tooltip_text("Refresh telemetry")
        refresh_button.connect("clicked", self._on_manual_refresh)
        header.pack_end(refresh_button)
        self.set_titlebar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.set_hexpand(True)
        body.set_vexpand(True)
        root.append(body)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sidebar.add_css_class("sidebar")
        caption = _label("CONTROL CENTER", "sidebar-caption")
        sidebar.append(caption)
        self.nav_buttons: dict[str, Gtk.Button] = {}
        for key, title, icon_name in PAGES:
            button = Gtk.Button()
            button.add_css_class("nav-button")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(16)
            row.append(icon)
            row.append(_label(title))
            button.set_child(row)
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", self._on_navigate, key)
            sidebar.append(button)
            self.nav_buttons[key] = button

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        sidebar.append(spacer)
        self.sidebar_device = _label(self.model_name, "sidebar-device", wrap=True)
        sidebar.append(self.sidebar_device)
        body.append(sidebar)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main.set_hexpand(True)
        main.set_vexpand(True)
        self.page_heading = _label("Dashboard", "page-title")
        self.page_heading.set_margin_start(24)
        self.page_heading.set_margin_top(15)
        self.page_heading.set_margin_bottom(10)
        main.append(self.page_heading)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self._build_dashboard()
        self._build_monitoring()
        self._build_lighting()
        self._build_power()
        self._build_battery()
        self._build_diagnostics()
        main.append(self.stack)
        body.append(main)

        self.status_label = _label("Ready", "status-line")
        self.status_label.set_halign(Gtk.Align.FILL)
        root.append(self.status_label)
        self.set_child(root)
        self._on_navigate(None, "dashboard")

    def _page(self, key: str, title: str, description: str) -> Gtk.Box:
        scroll, content = _new_page(title, description)
        self.stack.add_named(scroll, key)
        return content

    def _build_dashboard(self) -> None:
        content = self._page(
            "dashboard", "Your Predator system",
            "Live overview of your system and PredatorSense hardware.",
        )
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hero.add_css_class("hero-card")
        hero.append(_label("ACER GAMING SYSTEM", "eyebrow"))
        hero.append(_label(self.model_name, "hero-title", wrap=True))
        hero_detail = self.device_name
        if self.module_error:
            hero_detail += " · Hardware controls unavailable"
        self.dashboard_hero_detail = _label(hero_detail, "hero-detail", wrap=True)
        hero.append(self.dashboard_hero_detail)
        content.append(hero)

        grid = _two_column_grid()
        self.dashboard_cards = {}
        for index, (key, title) in enumerate((
            ("cpu", "CPU"), ("gpu", "GPU"), ("memory", "Memory"),
            ("storage", "Storage"), ("network", "Network"),
            ("battery", "Battery"),
        )):
            frame, value, detail = _metric_card(title)
            grid.attach(frame, index % 2, index // 2, 1, 1)
            self.dashboard_cards[key] = (value, detail)
        content.append(grid)

    def _build_monitoring(self) -> None:
        content = self._page(
            "monitoring", "System monitoring",
            "Read-only telemetry from Linux interfaces; unavailable data is shown explicitly.",
        )
        grid = _two_column_grid()
        self.monitor_cards = {}
        for index, (key, title) in enumerate((
            ("cpu", "CPU load"), ("memory", "Memory"), ("gpu", "GPU devices"),
            ("temperatures", "Temperatures"), ("fans", "Cooling"),
            ("network", "Network throughput"),
        )):
            frame, value, detail = _metric_card(title)
            grid.attach(frame, index % 2, index // 2, 1, 1)
            self.monitor_cards[key] = (value, detail)
        content.append(grid)

        history_card = Gtk.Frame()
        history_card.add_css_class("control-card")
        history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        history_box.append(_label("RECENT HISTORY · 36 SAMPLES", "metric-title"))
        self.history_label = _label("CPU   —\nTEMP  —", "report")
        history_box.append(self.history_label)
        history_card.set_child(history_box)
        content.append(history_card)

        self.thermal_alert_label = _label(
            "Thermal status normal · warning at 85 °C, clears at 80 °C",
            "muted", wrap=True,
        )
        content.append(self.thermal_alert_label)

    def _build_lighting(self) -> None:
        content = self._page(
            "lighting", "Lighting studio",
            "Choose an effect and color, then apply it to the keyboard or lightbar.",
        )
        grid = _two_column_grid()
        keyboard_card = Gtk.Frame()
        keyboard_card.add_css_class("control-card")
        keyboard_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        keyboard_box.append(_label("KEYBOARD RGB", "section-title"))
        self.rgb_modes = self.client.available_modes() if self.client else []
        if not self.rgb_modes:
            self.rgb_modes = ["off", "static", "breathing", "rainbow"]
        self.rgb_mode_dropdown = Gtk.DropDown.new_from_strings(self.rgb_modes)
        cur_rgb_mode = self.client.get_mode() if self.client else ""
        if cur_rgb_mode in self.rgb_modes:
            self.rgb_mode_dropdown.set_selected(self.rgb_modes.index(cur_rgb_mode))
        self.rgb_color_entry = Gtk.Entry()
        self.rgb_color_entry.set_text(
            self.client.get_color() if self.client and self.client.get_color() else "#00cce6"
        )
        self.rgb_color_entry.set_placeholder_text("#RRGGBB")
        self.rgb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.rgb_brightness.set_draw_value(True)
        self.rgb_brightness.set_value(self.client.get_brightness() if self.client else 180)
        self._append_control(keyboard_box, "Effect", self.rgb_mode_dropdown)
        self._append_control(keyboard_box, "Color", self.rgb_color_entry)
        self._append_control(keyboard_box, "Brightness", self.rgb_brightness)
        self.rgb_apply_button = Gtk.Button(label="Apply keyboard lighting")
        self.rgb_apply_button.add_css_class("action-button")
        self.rgb_apply_button.connect("clicked", self._apply_keyboard)
        keyboard_box.append(self.rgb_apply_button)
        keyboard_card.set_child(keyboard_box)
        grid.attach(keyboard_card, 0, 0, 1, 1)

        lightbar_card = Gtk.Frame()
        lightbar_card.add_css_class("control-card")
        lightbar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        lightbar_box.append(_label("REAR LIGHTBAR", "section-title"))
        self.lightbar_modes = list(PredatorSenseClient.LIGHTBAR_MODES)
        self.lightbar_mode_dropdown = Gtk.DropDown.new_from_strings(self.lightbar_modes)
        cur_lb = (
            self.client.get_lightbar()
            if self.client and self.client.lightbar_present() else {}
        )
        cur_lb_mode = cur_lb.get("mode", "")
        if cur_lb_mode in self.lightbar_modes:
            self.lightbar_mode_dropdown.set_selected(self.lightbar_modes.index(cur_lb_mode))
        self.lightbar_color_entry = Gtk.Entry()
        cur_lb_color = cur_lb.get("color", "").lstrip("#")
        self.lightbar_color_entry.set_text(
            f"#{cur_lb_color}" if len(cur_lb_color) == 6 else "#00cce6"
        )
        self.lightbar_color_entry.set_placeholder_text("#RRGGBB")
        self.lightbar_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.lightbar_brightness.set_draw_value(True)
        try:
            init_lb_bright = int(cur_lb.get("brightness", 180))
        except (TypeError, ValueError):
            init_lb_bright = 180
        self.lightbar_brightness.set_value(max(0, min(255, init_lb_bright)))
        self.lightbar_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        self.lightbar_speed.set_draw_value(True)
        try:
            init_lb_speed = int(cur_lb.get("speed", 5))
        except (TypeError, ValueError):
            init_lb_speed = 5
        self.lightbar_speed.set_value(max(0, min(255, init_lb_speed)))
        self._append_control(lightbar_box, "Effect", self.lightbar_mode_dropdown)
        self._append_control(lightbar_box, "Color", self.lightbar_color_entry)
        self._append_control(lightbar_box, "Brightness", self.lightbar_brightness)
        self._append_control(lightbar_box, "Speed", self.lightbar_speed)
        self.lightbar_apply_button = Gtk.Button(label="Apply lightbar")
        self.lightbar_apply_button.add_css_class("action-button")
        self.lightbar_apply_button.connect("clicked", self._apply_lightbar)
        lightbar_box.append(self.lightbar_apply_button)
        self.lightbar_card_detail = _label("State: waiting for hardware", "muted", wrap=True)
        lightbar_box.append(self.lightbar_card_detail)
        lightbar_card.set_child(lightbar_box)
        grid.attach(lightbar_card, 1, 0, 1, 1)
        content.append(grid)

        note = Gtk.Frame()
        note.add_css_class("metric-card")
        note.set_child(_label(
            "Changes are applied only after you press an Apply button. "
            "No lighting effects run automatically when the app opens.",
            "muted", wrap=True,
        ))
        content.append(note)
        if self.client is None:
            self.rgb_apply_button.set_sensitive(False)
            self.lightbar_apply_button.set_sensitive(False)

    def _build_power(self) -> None:
        content = self._page(
            "power", "Performance profiles",
            "Select an available firmware power profile. Changes are applied only on request.",
        )
        info_card = Gtk.Frame()
        info_card.add_css_class("hero-card")
        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        info_box.append(_label("CURRENT PROFILE", "eyebrow"))
        self.power_current = _label("Unavailable", "hero-title")
        info_box.append(self.power_current)
        self.power_detail = _label("", "hero-detail", wrap=True)
        info_box.append(self.power_detail)
        info_card.set_child(info_box)
        content.append(info_card)

        content.append(_label("Available firmware profiles", "section-title"))
        self.power_choices_box = Gtk.FlowBox()
        self.power_choices_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.power_choices_box.set_row_spacing(10)
        self.power_choices_box.set_column_spacing(10)
        self.power_choices_box.set_max_children_per_line(4)
        self.power_choices_box.set_homogeneous(True)
        content.append(self.power_choices_box)
        self.power_choice_buttons: list[tuple[str, Gtk.Button]] = []
        choices = self.client.get_power_profile_choices() if self.client else []
        if not choices:
            self.power_choices_box.append(_label("No platform profile choices were exposed by the system."))
        for choice in choices:
            button = Gtk.Button(label=choice.replace("-", " ").title())
            button.add_css_class("action-button")
            button.connect("clicked", self._apply_power_profile, choice)
            self.power_choices_box.append(button)
            self.power_choice_buttons.append((choice, button))
        if self.client is None:
            self.power_choices_box.set_sensitive(False)

    def _build_battery(self) -> None:
        content = self._page(
            "battery", "Battery care",
            "Battery information and the supported charge limit. Calibration is intentionally not exposed here.",
        )
        grid = _two_column_grid()
        self.battery_cards = {}
        for index, (key, title) in enumerate((
            ("charge", "Charge"), ("status", "Status"),
            ("health", "Charge limit"), ("design", "Capacity"),
        )):
            frame, value, detail = _metric_card(title)
            grid.attach(frame, index % 2, index // 2, 1, 1)
            self.battery_cards[key] = (value, detail)
        content.append(grid)

        limit_card = Gtk.Frame()
        limit_card.add_css_class("control-card")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_box.set_hexpand(True)
        text_box.append(_label("80% battery longevity limit", "section-title"))
        text_box.append(_label(
            "Toggle to enable or disable the firmware charge cap. This writes a setting only when changed.",
            "muted", wrap=True,
        ))
        row.append(text_box)
        self.battery_limit_switch = Gtk.Switch()
        self.battery_limit_switch.set_valign(Gtk.Align.CENTER)
        self.battery_limit_switch.connect("notify::active", self._on_battery_limit_changed)
        row.append(self.battery_limit_switch)
        limit_card.set_child(row)
        content.append(limit_card)
        if self.client is None:
            self.battery_limit_switch.set_sensitive(False)

    def _build_diagnostics(self) -> None:
        content = self._page(
            "diagnostics", "System diagnostics",
            "Read-only checks for the kernel module, interfaces, permissions and services.",
        )
        refresh = Gtk.Button(label="Refresh report")
        refresh.add_css_class("action-button")
        refresh.set_halign(Gtk.Align.START)
        refresh.connect("clicked", lambda _button: self._refresh_diagnostics())
        content.append(refresh)
        self.diagnostics_report = _label("Collecting diagnostics…", "report", wrap=True)
        self.diagnostics_report.set_selectable(True)
        self.diagnostics_report.set_halign(Gtk.Align.FILL)
        content.append(self.diagnostics_report)
        self.diagnostics_detail = _label("", "muted", wrap=True)
        content.append(self.diagnostics_detail)

    @staticmethod
    def _append_control(box: Gtk.Box, title: str, widget: Gtk.Widget) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.append(_label(title))
        widget.set_hexpand(True)
        row.append(widget)
        box.append(row)

    def _on_navigate(self, _button, key: str) -> None:
        self._selected_page = key
        self.stack.set_visible_child_name(key)
        for page_key, button in self.nav_buttons.items():
            if page_key == key:
                button.add_css_class("selected")
            else:
                button.remove_css_class("selected")
        title = next(title for page_key, title, _icon in PAGES if page_key == key)
        self.page_heading.set_text(title)
        if key == "diagnostics":
            self._refresh_diagnostics()

    def _on_destroy(self, _widget) -> None:
        self._destroyed = True

    def _on_manual_refresh(self, _button) -> None:
        self._refresh_all()
        if self._selected_page == "diagnostics":
            self._refresh_diagnostics()

    def _refresh_all(self) -> bool:
        if self._destroyed:
            return False
        if self._telemetry_busy:
            return True
        self._telemetry_busy = True

        def collect() -> None:
            try:
                with self._monitor_lock:
                    metrics = (
                        self.client.get_system_metrics()
                        if self.client else self.monitor.snapshot()
                    )
                temperatures = self.client.get_temps() if self.client else {}
                fans = self.client.get_fans() if self.client else {}
                battery = self.client.get_battery_info() if self.client else {}
                profile = self.client.get_power_profile() if self.client else None
                on_ac = self.client.on_ac_power() if self.client else None
                lb_present = self.client.lightbar_present() if self.client else False
                lightbar = self.client.get_lightbar() if lb_present else {}
                payload = (metrics, temperatures, fans, battery, profile, on_ac, lb_present, lightbar, None)
            except Exception as error:
                payload = ({}, {}, {}, {}, None, None, False, {}, error)
            GLib.idle_add(self._apply_telemetry, *payload)

        threading.Thread(target=collect, name="predatorsense-telemetry", daemon=True).start()
        return True

    def _apply_telemetry(
        self,
        metrics: dict,
        temperatures: dict,
        fans: dict,
        battery: dict,
        profile: str | None,
        on_ac: bool | None,
        lb_present: bool,
        lightbar: dict,
        error: Exception | None,
    ) -> bool:
        self._telemetry_busy = False
        if self._destroyed:
            return False
        if error is not None:
            self.status_label.set_text(f"Telemetry refresh failed: {error}")
            return False

        cpu = metrics.get("cpu_percent")
        memory = metrics.get("memory", {})
        disk = metrics.get("disk", {})
        network = metrics.get("network", {})
        gpus = metrics.get("gpus", [])

        if cpu is not None:
            self.cpu_history.append(cpu)
        active_temps = [value for key, value in temperatures.items()
                        if key in ("cpu", "cpu_pkg", "gpu") and value > 0]
        hottest = max(active_temps, default=None)
        if hottest is not None:
            self.temp_history.append(hottest)

        gpu_lines = [
            f"{gpu.get('card', 'GPU')} · {gpu.get('vendor', 'unknown')} · "
            f"{_percent(gpu.get('utilization_percent'))}"
            for gpu in gpus
        ]
        gpu_summary = "\n".join(gpu_lines) if gpu_lines else "No DRM GPU telemetry available"
        mem_used = None
        if memory.get("total_bytes") is not None and memory.get("available_bytes") is not None:
            mem_used = memory["total_bytes"] - memory["available_bytes"]
        disk_summary = (
            f"{format_bytes(disk.get('used_bytes'))} / {format_bytes(disk.get('total_bytes'))}"
        )
        net_rx = network.get("rx_bytes_per_second")
        net_tx = network.get("tx_bytes_per_second")
        network_summary = (
            f"↓ {format_bytes(int(net_rx))}/s  ·  ↑ {format_bytes(int(net_tx))}/s"
            if net_rx is not None and net_tx is not None else "Collecting network sample…"
        )

        self._set_card(self.dashboard_cards["cpu"], _percent(cpu),
                       f"CPU temperature {temperatures.get('cpu_pkg', temperatures.get('cpu', '—'))} °C")
        self._set_card(self.dashboard_cards["gpu"], gpu_lines[0] if gpu_lines else "Unavailable",
                       "GPU interfaces are read-only; unsupported counters stay unavailable.")
        self._set_card(self.dashboard_cards["memory"], _percent(memory.get("used_percent")),
                       f"{format_bytes(mem_used)} used of {format_bytes(memory.get('total_bytes'))}")
        self._set_card(self.dashboard_cards["storage"], _percent(disk.get("used_percent")), disk_summary)
        self._set_card(self.dashboard_cards["network"], "Network", network_summary)
        capacity = battery.get("capacity", "—")
        self._set_card(self.dashboard_cards["battery"],
                       f"{capacity}%" if str(capacity).isdigit() else str(capacity),
                       str(battery.get("status", "Battery data unavailable")))

        self._set_card(self.monitor_cards["cpu"], _percent(cpu),
                       f"CPU package: {temperatures.get('cpu_pkg', temperatures.get('cpu', '—'))} °C")
        self._set_card(self.monitor_cards["memory"], _percent(memory.get("used_percent")),
                       f"{format_bytes(mem_used)} / {format_bytes(memory.get('total_bytes'))}")
        self._set_card(self.monitor_cards["gpu"], gpu_summary, "Driver telemetry, where exposed")
        temp_summary = "\n".join(
            f"{name.replace('_', ' ').title()}: {value} °C"
            for name, value in temperatures.items()
        ) or "Temperature sensors unavailable"
        self._set_card(self.monitor_cards["temperatures"],
                       f"{hottest} °C" if hottest is not None else "Unavailable", temp_summary)
        fan_summary = "\n".join(f"Fan {index}: {rpm} RPM" for index, rpm in sorted(fans.items()))
        self._set_card(self.monitor_cards["fans"],
                       f"{sum(fans.values())} RPM total" if fans else "Unavailable",
                       fan_summary or "Fan tachometers not exposed")
        self._set_card(self.monitor_cards["network"], "Live", network_summary)
        self.history_label.set_text(
            f"CPU   {sparkline(self.cpu_history)}\nTEMP  {sparkline(self.temp_history)}"
        )
        if self.thermal_alert.update(hottest):
            self.thermal_alert_label.set_text(
                f"THERMAL WARNING · sensor reached {hottest} °C "
                f"(clears at ≤ {self.thermal_alert.threshold_c - self.thermal_alert.hysteresis_c} °C)"
            )
        else:
            self.thermal_alert_label.set_text(
                f"Thermal status normal · warning at {self.thermal_alert.threshold_c} °C, "
                f"clears at {self.thermal_alert.threshold_c - self.thermal_alert.hysteresis_c} °C"
            )

        self.power_current.set_text(
            POWER_LABELS.get(profile, profile) if profile else "Unavailable"
        )
        source_text = (
            "AC adapter" if on_ac is True
            else "Battery" if on_ac is False
            else "Unknown"
        )
        self.power_detail.set_text(
            f"Power source: {source_text}"
            if self.client else self.module_error
        )

        self._update_battery(battery)
        if self.client and lb_present:
            self.lightbar_card_detail.set_text(
                "Current state: " + ", ".join(
                    f"{key} {value}" for key, value in lightbar.items()
                )
            )
            self.lightbar_apply_button.set_sensitive(True)
        else:
            self.lightbar_card_detail.set_text("Lightbar interface unavailable")
            self.lightbar_apply_button.set_sensitive(False)
        self.rgb_apply_button.set_sensitive(self.client is not None)
        if not self.module_error:
            if self.status_label.get_text() == "Ready":
                self.status_label.set_text(
                    "Connected · hardware actions require an explicit button press"
                )
        else:
            self.status_label.set_text(f"Monitoring only · {self.module_error}")
        return False

    @staticmethod
    def _set_card(card: tuple[Gtk.Label, Gtk.Label], value: str, detail: str) -> None:
        card[0].set_text(value)
        card[1].set_text(detail)

    def _update_battery(self, battery: dict) -> None:
        capacity = battery.get("capacity")
        capacity_text = f"{capacity}%" if str(capacity).isdigit() else "Unavailable"
        self._set_card(self.battery_cards["charge"], capacity_text,
                       f"{battery.get('status', 'Battery state unavailable')}")
        self._set_card(self.battery_cards["status"],
                       str(battery.get("status", "Unavailable")).title(),
                       f"{battery.get('technology', 'Battery telemetry')}")
        health = battery.get("health_mode")
        threshold = battery.get("charge_control_end_threshold")
        limit_value = "Enabled" if str(health) == "1" else "Disabled" if str(health) == "0" else "Unavailable"
        self._set_card(self.battery_cards["health"], limit_value,
                       f"Charge threshold: {threshold}%" if threshold else "Firmware limit state")
        design = battery.get("charge_full_design")
        full = battery.get("charge_full")
        self._set_card(self.battery_cards["design"],
                       _amp_hours(full) if full else "Unavailable",
                       f"Design capacity: {_amp_hours(design)}" if design else "Capacity telemetry")
        if not self._battery_pending:
            self._updating_battery = True
            self.battery_limit_switch.set_active(str(health) == "1")
            self.battery_limit_switch.set_sensitive(self.client is not None and health is not None)
            self._updating_battery = False

    def _refresh_diagnostics(self) -> bool:
        if self._destroyed:
            return False

        def collect() -> None:
            try:
                doctor = collect_doctor()
                capabilities = collect_capabilities()
                result = (format_doctor(doctor), capabilities, None)
            except Exception as error:
                result = ("Unable to collect diagnostics.", {}, error)
            GLib.idle_add(self._show_diagnostics, *result)

        threading.Thread(target=collect, name="predatorsense-diagnostics", daemon=True).start()
        return True

    def _show_diagnostics(self, doctor_text: str, diagnostics: dict, error: Exception | None) -> bool:
        if self._destroyed:
            return False
        if error:
            self.diagnostics_report.set_text(f"{doctor_text}\n{error}")
            return False
        source_data = diagnostics.get("sources", {}).get("predatorsense", {})
        component_rows = source_data.get("components", {})
        components = ", ".join(f"{name}: {status}" for name, status in component_rows.items())
        self.diagnostics_report.set_text(doctor_text)
        self.diagnostics_detail.set_text(
            f"Detected interfaces: {source_data.get('status', 'unknown')}"
            + (f" · {components}" if components else "")
            + "\nA detected interface does not guarantee that each hardware operation has been validated."
        )
        return False

    def _start_action(self, title: str, operation) -> None:
        if self.client is None:
            self.status_label.set_text("Hardware controls unavailable: PredatorSense module not detected")
            return
        self.status_label.set_text(f"Applying {title}…")

        def run() -> None:
            try:
                result = operation()
                error = None
            except Exception as exception:
                result = None
                error = exception
            GLib.idle_add(self._finish_action, title, result, error)

        threading.Thread(target=run, name="predatorsense-action", daemon=True).start()

    def _finish_action(self, title: str, result, error: Exception | None) -> bool:
        if self._destroyed:
            return False
        if title == "battery charge limit":
            self._battery_pending = False
        if error is not None:
            self.status_label.set_text(f"{title} failed: {error}")
            return False
        if result is None:
            message = f"{title} failed: no result"
        elif result.returncode == 0:
            message = (result.stdout or "").strip() or f"{title} applied successfully"
        else:
            message = (result.stderr or result.stdout or "Command failed").strip()
            message = f"{title} failed: {message}"
        self._refresh_all()
        self.status_label.set_text(message[:240])
        return False

    @staticmethod
    def _normalize_color(entry: Gtk.Entry) -> str | None:
        return parse_color(entry.get_text())

    def _apply_keyboard(self, _button) -> None:
        if self.client is None:
            return
        index = self.rgb_mode_dropdown.get_selected()
        mode = self.rgb_modes[index] if index < len(self.rgb_modes) else "static"
        brightness = int(self.rgb_brightness.get_value())
        if mode == "off":
            operation = self.client.rgb_off
        else:
            color = self._normalize_color(self.rgb_color_entry)
            if color is None:
                self.status_label.set_text("Enter a valid six-digit hex color, for example #00cce6")
                return
            if mode == "static":
                operation = lambda: self.client.rgb_static(color, brightness=brightness)
            else:
                operation = lambda: self.client.rgb_effect(
                    mode, hex_color=color, brightness=brightness,
                )
        self._start_action("keyboard lighting", operation)

    def _apply_lightbar(self, _button) -> None:
        if self.client is None or not self.client.lightbar_present():
            self.status_label.set_text("Lightbar controls are unavailable on this system")
            return
        index = self.lightbar_mode_dropdown.get_selected()
        mode = self.lightbar_modes[index] if index < len(self.lightbar_modes) else "off"
        color: str | None = None
        if mode != "off":
            color = self._normalize_color(self.lightbar_color_entry)
            if color is None:
                self.status_label.set_text("Enter a valid six-digit hex color, for example #00cce6")
                return
        self._start_action(
            "lightbar lighting",
            lambda: self.client.set_lightbar(
                mode=mode, hex_color=color,
                brightness=int(self.lightbar_brightness.get_value()),
                speed=int(self.lightbar_speed.get_value()),
            ),
        )

    def _apply_power_profile(self, _button, profile: str) -> None:
        if self.client:
            self._start_action(
                f"power profile {profile}",
                lambda: self.client.set_power_profile(profile),
            )

    def _on_battery_limit_changed(self, switch: Gtk.Switch, _property) -> None:
        if self._updating_battery or self.client is None:
            return
        self._battery_pending = True
        enabled = switch.get_active()
        self._start_action(
            "battery charge limit",
            lambda: self.client.set_health_mode(enabled),
        )


class PredatorSenseDesktop(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.predatorsense.desktop")

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is None:
            window = PredatorSenseWindow(self)
        window.present()


def main() -> int:
    return PredatorSenseDesktop().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())