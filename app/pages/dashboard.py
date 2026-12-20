# SPDX-License-Identifier: GPL-2.0-only
"""Refined, airy PredatorSense Overview page with faceted hero, flat telemetry
charts, quick profile & display brightness controls, and clean 2-column specs."""
from __future__ import annotations

import platform
import time
from collections import deque
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from app.data import POWER_LABELS, format_bytes, set_backlight_percent
from app.widgets import (
    CircularGauge,
    FacetedCard,
    SparkChart,
    make_card,
    make_label,
    make_pill,
    set_pill,
)


class DashboardPage(Gtk.ScrolledWindow):
    def __init__(
        self,
        on_set_profile: Callable[[str], None] | None,
        on_run_action: Callable[[str, Callable[[], Any]], None] | None = None,
    ):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._on_set_profile = on_set_profile
        self._on_run_action = on_run_action
        self._accent = "#00b0c8"
        self._cpu_hist: deque[float] = deque(maxlen=60)
        self._temp_hist: deque[float] = deque(maxlen=60)
        self._profile_buttons: dict[str, Gtk.Button] = {}
        self._known_choices: list[str] = []
        self._backlight_name: str | None = None
        self._syncing_backlight = False
        self._backlight_hold_until = 0.0
        self._backlight_debounce_id = 0
        self._last_applied_backlight: int | None = None
        self._kernel_str = f"Linux {platform.release()}"
        self.connect("destroy", self._on_destroy)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        root.set_margin_top(20)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        # ---- Focal Faceted Hero banner (signature Predator accent)
        self.hero = FacetedCard("OVERVIEW", accent=self._accent, spacing=10)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_box.set_hexpand(True)
        self.hero_title = make_label("Ready", "ps-hero-title")
        title_box.append(self.hero_title)
        self.hero_sub = make_label(
            "Live hardware telemetry · read-only until you apply a change",
            "ps-muted", wrap=True,
        )
        title_box.append(self.hero_sub)
        top_row.append(title_box)

        pills_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pills_box.set_valign(Gtk.Align.CENTER)
        self.pill_ac = make_pill("AC: —", "muted")
        self.pill_thermal = make_pill("THERMAL: —", "muted")
        pills_box.append(self.pill_ac)
        pills_box.append(self.pill_thermal)
        top_row.append(pills_box)
        self.hero.content.append(top_row)
        root.append(self.hero)

        # ---- Four segmented LED circular gauges in airy flat cards
        gauge_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        gauge_grid.set_column_homogeneous(True)
        self.gauge_cpu = CircularGauge("CPU LOAD", "%", size=154, accent=None)
        self.gauge_temp = CircularGauge(
            "CPU TEMP", "°C", min_val=20, max_val=105, warn_frac=0.68, crit_frac=0.82, size=154
        )
        self.gauge_gpu = CircularGauge("GPU LOAD", "%", accent="#38bdf8", size=154)
        self.gauge_mem = CircularGauge("MEMORY", "%", accent="#a78bfa", size=154)

        for idx, gauge in enumerate((self.gauge_cpu, self.gauge_temp, self.gauge_gpu, self.gauge_mem)):
            card = make_card("ps-card-flat", spacing=4)
            gauge.set_halign(Gtk.Align.CENTER)
            gauge.set_valign(Gtk.Align.CENTER)
            card.append(gauge)
            gauge_grid.attach(card, idx, 0, 1, 1)
        root.append(gauge_grid)

        # ---- Live telemetry charts (clean flat cards)
        charts_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        charts_grid.set_column_homogeneous(True)

        cpu_chart_card = make_card("ps-card-flat", spacing=6)
        self.cpu_chart = SparkChart("CPU Utilization", accent=self._accent, unit="%", height=162)
        cpu_chart_card.append(self.cpu_chart)
        charts_grid.attach(cpu_chart_card, 0, 0, 1, 1)

        temp_chart_card = make_card("ps-card-flat", spacing=6)
        self.temp_chart = SparkChart("Peak Temperature", accent="#f43f5e", min_val=20, max_val=105, unit="°C", height=162)
        temp_chart_card.append(self.temp_chart)
        charts_grid.attach(temp_chart_card, 1, 0, 1, 1)
        root.append(charts_grid)

        # ---- Quick Controls (Profile + Real Display Backlight) & Status Summary
        mid_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        mid_grid.set_column_homogeneous(True)

        controls_card = make_card("ps-card-flat", spacing=12)
        controls_card.append(make_label("QUICK CONTROLS", "ps-section-title"))
        self.profile_flow = Gtk.FlowBox()
        self.profile_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.profile_flow.set_row_spacing(8)
        self.profile_flow.set_column_spacing(8)
        self.profile_flow.set_max_children_per_line(3)
        controls_card.append(self.profile_flow)

        div = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        div.add_css_class("ps-divider")
        controls_card.append(div)

        self.backlight_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.backlight_lbl = make_label("Display", "ps-kv-label")
        self.backlight_lbl.set_size_request(58, -1)
        self.backlight_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        self.backlight_scale.set_hexpand(True)
        self.backlight_scale.set_draw_value(True)
        self.backlight_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.backlight_scale.set_digits(0)
        self.backlight_scale.set_format_value_func(lambda _s, v: f"{int(round(v))}%")
        self.backlight_scale.set_sensitive(False)
        self.backlight_scale.connect("value-changed", self._on_backlight_changed)
        self.backlight_apply_btn = Gtk.Button(label="Set")
        self.backlight_apply_btn.add_css_class("ps-btn-chip")
        self.backlight_apply_btn.set_sensitive(False)
        self.backlight_apply_btn.connect("clicked", self._on_apply_backlight)
        self.backlight_row.append(self.backlight_lbl)
        self.backlight_row.append(self.backlight_scale)
        self.backlight_row.append(self.backlight_apply_btn)
        controls_card.append(self.backlight_row)
        mid_grid.attach(controls_card, 0, 0, 1, 1)

        status_card = make_card("ps-card-flat", spacing=10)
        status_card.append(make_label("COOLING, BATTERY & NETWORK", "ps-section-title"))

        def _kv_row(parent: Gtk.Box, key_text: str) -> Gtk.Label:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            k = make_label(key_text, "ps-kv-label")
            k.set_halign(Gtk.Align.START)
            k.set_valign(Gtk.Align.CENTER)
            v = make_label("—", "ps-kv-value", xalign=1.0)
            v.set_hexpand(True)
            v.set_ellipsize(3)  # Pango.EllipsizeMode.END
            row.append(k)
            row.append(v)
            parent.append(row)
            return v

        self.fans_label = _kv_row(status_card, "FANS")
        d1 = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        d1.add_css_class("ps-divider")
        status_card.append(d1)
        self.battery_label = _kv_row(status_card, "BATTERY")
        d2 = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        d2.add_css_class("ps-divider")
        status_card.append(d2)
        self.net_label = _kv_row(status_card, "NETWORK")
        mid_grid.attach(status_card, 1, 0, 1, 1)
        root.append(mid_grid)

        # ---- Single clean 2-column Specifications table card
        spec_card = make_card("ps-card-flat", spacing=12)
        spec_card.append(make_label("SYSTEM SPECIFICATIONS", "ps-section-title"))
        spec_grid = Gtk.Grid(column_spacing=28, row_spacing=10)
        spec_grid.set_column_homogeneous(True)
        self._spec_values: dict[str, Gtk.Label] = {}
        spec_defs = (
            ("cpu", "CPU", 0, 0),
            ("gpu", "GPU", 1, 0),
            ("memory", "MEMORY", 0, 1),
            ("storage", "STORAGE (/)", 1, 1),
            ("topology", "CPU POLICY", 0, 2),
            ("system", "SYSTEM", 1, 2),
        )
        for key, title, col, row in spec_defs:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            cell.append(make_label(title, "ps-kv-label"))
            val = make_label("—", "ps-kv-value", wrap=True)
            cell.append(val)
            spec_grid.attach(cell, col, row, 1, 1)
            self._spec_values[key] = val
        spec_card.append(spec_grid)
        root.append(spec_card)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.hero.set_accent(hex_color)
        self.gauge_cpu.set_accent(hex_color)
        self.gauge_temp.set_accent(hex_color)
        self.cpu_chart.accent = hex_color
        self.cpu_chart.queue_draw()

    def _on_destroy(self, _w) -> None:
        if self._backlight_debounce_id != 0:
            GLib.source_remove(self._backlight_debounce_id)
            self._backlight_debounce_id = 0

    def _on_backlight_changed(self, _scale) -> None:
        if self._syncing_backlight or not self._backlight_name or self._on_run_action is None:
            return
        self._backlight_hold_until = time.monotonic() + 4.0
        if self._backlight_debounce_id != 0:
            GLib.source_remove(self._backlight_debounce_id)
        self._backlight_debounce_id = GLib.timeout_add(180, self._commit_backlight_debounced)

    def _commit_backlight_debounced(self) -> bool:
        self._backlight_debounce_id = 0
        self._apply_backlight_now(force=False)
        return False

    def _apply_backlight_now(self, *, force: bool = True) -> None:
        if not self._backlight_name or self._on_run_action is None:
            return
        name = self._backlight_name
        pct = max(1, min(100, int(round(self.backlight_scale.get_value()))))
        if not force and pct == self._last_applied_backlight:
            return
        self._last_applied_backlight = pct
        self._backlight_hold_until = time.monotonic() + 4.0
        self._on_run_action(f"display brightness {pct}%", lambda: set_backlight_percent(name, pct))

    def _on_apply_backlight(self, _btn) -> None:
        if self._backlight_debounce_id != 0:
            GLib.source_remove(self._backlight_debounce_id)
            self._backlight_debounce_id = 0
        self._apply_backlight_now(force=True)

    def _sync_profile_buttons(self, choices: list[str], current: str | None) -> None:
        if choices != self._known_choices:
            self._known_choices = list(choices)
            self._profile_buttons.clear()
            while (child := self.profile_flow.get_first_child()) is not None:
                self.profile_flow.remove(child)
            if not choices:
                self.profile_flow.append(make_label("No power profiles exposed", "ps-muted"))
            for choice in choices:
                btn = Gtk.Button(label=POWER_LABELS.get(choice, choice))
                btn.add_css_class("ps-btn-chip")
                btn.set_sensitive(self._on_set_profile is not None)
                if self._on_set_profile is not None:
                    btn.connect("clicked", lambda _b, p=choice: self._on_set_profile(p))
                self.profile_flow.append(btn)
                self._profile_buttons[choice] = btn
        for choice, btn in self._profile_buttons.items():
            (btn.add_css_class if choice == current else btn.remove_css_class)("active")

    def update_snapshot(
        self,
        snap: dict[str, Any],
        alert_active: bool,
        hottest: float | None,
        device_name: str,
        module_ok: bool,
    ) -> None:
        metrics = snap["metrics"]
        temps = snap["temps"]
        fans = snap["fans"]
        battery = snap["battery"]
        profile = snap["profile"]
        on_ac = snap["on_ac"]
        cpu_detail = snap.get("cpu_detail") or {}
        backlight = snap.get("backlight")

        pretty_profile = POWER_LABELS.get(profile, profile) if profile else "Monitoring Only"
        self.hero_title.set_text(pretty_profile if module_ok else "Monitoring Mode")
        epp = cpu_detail.get("epp")
        extra = f" · EPP {epp}" if epp else ""
        self.hero_sub.set_text(
            f"{device_name} · {metrics.get('process_count', '—')} processes{extra}"
            if module_ok
            else f"Kernel module unavailable · showing Linux telemetry{extra}"
        )

        if on_ac is True:
            set_pill(self.pill_ac, "AC CONNECTED", "cyan")
        elif on_ac is False:
            set_pill(self.pill_ac, "ON BATTERY", "amber")
        else:
            set_pill(self.pill_ac, "POWER: —", "muted")

        if alert_active and hottest is not None:
            set_pill(self.pill_thermal, f"THERMAL {hottest:.0f}°C", "red")
        elif hottest is not None:
            set_pill(self.pill_thermal, f"PEAK {hottest:.0f}°C", "green")
        else:
            set_pill(self.pill_thermal, "THERMAL: —", "muted")

        cpu = metrics.get("cpu_percent")
        cpu_temp = temps.get("cpu_pkg", temps.get("cpu"))
        if cpu is not None:
            self._cpu_hist.append(float(cpu))
        if hottest is not None:
            self._temp_hist.append(float(hottest))

        self.gauge_cpu.set_value(cpu, f"{cpu_temp} °C" if cpu_temp is not None else "")
        self.gauge_temp.set_value(cpu_temp if cpu_temp is not None else hottest, "CPU / Peak")

        gpus = snap.get("gpus_detail") or metrics.get("gpus", [])
        active_gpu = next(
            (g for g in gpus if g.get("utilization_percent") is not None),
            gpus[0] if gpus else None,
        )
        gpu_util = active_gpu.get("utilization_percent") if active_gpu else None
        if active_gpu:
            if active_gpu.get("runtime_status") == "suspended":
                gpu_sub = f"{active_gpu.get('vendor', 'GPU')} · suspended"
            else:
                gpu_sub = active_gpu.get("vendor") or active_gpu.get("driver") or active_gpu.get("card", "")
        else:
            gpu_sub = ""
        self.gauge_gpu.set_value(gpu_util, gpu_sub)
        if gpus:
            self._spec_values["gpu"].set_text(
                " | ".join(
                    f"{g.get('vendor') or g.get('card', 'gpu')} ({g.get('driver') or 'n/a'})"
                    + (f" · {g['clock_mhz']:.0f} MHz" if g.get("clock_mhz") is not None else
                       f" · {g['frequency_mhz']:g} MHz" if g.get("frequency_mhz") is not None else "")
                    for g in gpus
                )
            )
        else:
            self._spec_values["gpu"].set_text("No DRM GPU telemetry exposed")

        mem = metrics.get("memory", {})
        mem_pct = mem.get("used_percent")
        mem_sub = ""
        if mem.get("total_bytes") is not None and mem.get("available_bytes") is not None:
            used = mem["total_bytes"] - mem["available_bytes"]
            mem_sub = f"{format_bytes(used)} / {format_bytes(mem['total_bytes'])}"
            self._spec_values["memory"].set_text(
                f"{mem_sub} ({mem_pct:.1f}%)" if mem_pct is not None else mem_sub
            )
        else:
            self._spec_values["memory"].set_text("Unavailable")
        self.gauge_mem.set_value(mem_pct, mem_sub)

        disk = metrics.get("disk", {})
        if disk.get("total_bytes") is not None:
            self._spec_values["storage"].set_text(
                f"{format_bytes(disk.get('used_bytes'))} / {format_bytes(disk.get('total_bytes'))}"
                + (f" ({disk['used_percent']:.1f}%)" if disk.get("used_percent") is not None else "")
            )
        else:
            self._spec_values["storage"].set_text("Unavailable")

        self._spec_values["cpu"].set_text(cpu_detail.get("model_name") or "Unknown CPU")
        policy_bits = []
        if cpu_detail.get("scaling_governor"):
            policy_bits.append(cpu_detail["scaling_governor"])
        if epp:
            policy_bits.append(f"EPP: {epp}")
        if cpu_detail.get("logical_cpus"):
            policy_bits.append(f"{cpu_detail['logical_cpus']} threads")
        self._spec_values["topology"].set_text(" · ".join(policy_bits) if policy_bits else "Unavailable")

        uptime = metrics.get("uptime_seconds")
        up_str = f" · up {uptime / 3600:.1f} h" if uptime is not None else ""
        self._spec_values["system"].set_text(f"Arch Linux · {self._kernel_str}{up_str}")

        self.cpu_chart.set_data(self._cpu_hist, accent=self._accent)
        self.temp_chart.set_data(self._temp_hist)

        self._sync_profile_buttons(snap["choices"], profile)

        # Real Display Backlight control via logind (pause poll sync while user adjusts)
        if backlight:
            self._backlight_name = backlight["name"]
            self.backlight_row.set_visible(True)
            can_write = self._on_run_action is not None
            self.backlight_scale.set_sensitive(can_write)
            self.backlight_apply_btn.set_sensitive(can_write)
            if not self._syncing_backlight and time.monotonic() >= self._backlight_hold_until:
                self._syncing_backlight = True
                try:
                    val = float(backlight["percent"])
                    self.backlight_scale.set_value(val)
                    self._last_applied_backlight = int(round(val))
                finally:
                    self._syncing_backlight = False
        else:
            self._backlight_name = None
            self.backlight_row.set_visible(False)

        if fans:
            self.fans_label.set_text(
                " · ".join(f"F{idx} {rpm}" for idx, rpm in sorted(fans.items())) + " RPM"
            )
        else:
            self.fans_label.set_text("Unavailable")

        cap = battery.get("capacity")
        status = battery.get("status", "unavailable")
        hmode = battery.get("health_mode")
        cap_limit = " · 80% cap" if str(hmode) == "1" else " · 100%" if str(hmode) == "0" else ""
        self.battery_label.set_text(
            f"{cap}% ({status}){cap_limit}" if cap is not None else "Unavailable"
        )

        net = metrics.get("network", {})
        rx, tx = net.get("rx_bytes_per_second"), net.get("tx_bytes_per_second")
        if rx is not None and tx is not None:
            self.net_label.set_text(f"↓ {format_bytes(int(rx))}/s  ·  ↑ {format_bytes(int(tx))}/s")
        else:
            self.net_label.set_text("Collecting sample…")
