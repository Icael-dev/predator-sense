# SPDX-License-Identifier: GPL-2.0-only
"""Home / Predator Overview page with circular gauges and quick controls."""
from __future__ import annotations

from collections import deque
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import POWER_LABELS, format_bytes
from app.widgets import CircularGauge, SparkChart, make_card, make_label, make_pill, set_pill


class DashboardPage(Gtk.ScrolledWindow):
    def __init__(self, on_set_profile: Callable[[str], None]):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._on_set_profile = on_set_profile
        self._cpu_hist: deque[float] = deque(maxlen=48)
        self._temp_hist: deque[float] = deque(maxlen=48)
        self._profile_buttons: dict[str, Gtk.Button] = {}
        self._known_choices: list[str] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(20)
        root.set_margin_bottom(24)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        # ---- Hero header card
        hero = make_card("ps-card-hero", spacing=10)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_box.set_hexpand(True)
        title_box.append(make_label("PREDATORSENSE CONTROL CENTER", "ps-eyebrow"))
        self.hero_title = make_label("Ready", "ps-hero-title")
        title_box.append(self.hero_title)
        self.hero_sub = make_label("Live hardware telemetry · read-only until you apply a change", "ps-muted", wrap=True)
        title_box.append(self.hero_sub)
        top_row.append(title_box)

        pills_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pills_box.set_valign(Gtk.Align.CENTER)
        self.pill_ac = make_pill("AC: —", "muted")
        self.pill_thermal = make_pill("THERMAL: OK", "green")
        pills_box.append(self.pill_ac)
        pills_box.append(self.pill_thermal)
        top_row.append(pills_box)
        hero.append(top_row)
        root.append(hero)

        # ---- Four PredatorSense circular gauges
        gauge_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        gauge_grid.set_column_homogeneous(True)
        self.gauge_cpu = CircularGauge("CPU LOAD", "%", size=168)
        self.gauge_temp = CircularGauge("CPU TEMP", "°C", min_val=20, max_val=105, warn_frac=0.68, crit_frac=0.82, size=168)
        self.gauge_gpu = CircularGauge("GPU LOAD", "%", accent="#38bdf8", size=168)
        self.gauge_mem = CircularGauge("MEMORY", "%", accent="#a78bfa", size=168)

        for idx, gauge in enumerate((self.gauge_cpu, self.gauge_temp, self.gauge_gpu, self.gauge_mem)):
            card = make_card("ps-card", spacing=4)
            gauge.set_halign(Gtk.Align.CENTER)
            gauge.set_valign(Gtk.Align.CENTER)
            card.append(gauge)
            gauge_grid.attach(card, idx, 0, 1, 1)
        root.append(gauge_grid)

        # ---- Live charts row
        charts_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        charts_grid.set_column_homogeneous(True)

        cpu_chart_card = make_card("ps-card", spacing=6)
        self.cpu_chart = SparkChart("CPU Utilization", accent="#00d9ff", unit="%", height=160)
        cpu_chart_card.append(self.cpu_chart)
        charts_grid.attach(cpu_chart_card, 0, 0, 1, 1)

        temp_chart_card = make_card("ps-card", spacing=6)
        self.temp_chart = SparkChart("Peak Temperature", accent="#ff2d55", min_val=20, max_val=105, unit="°C", height=160)
        temp_chart_card.append(self.temp_chart)
        charts_grid.attach(temp_chart_card, 1, 0, 1, 1)
        root.append(charts_grid)

        # ---- Bottom summary strip (Quick Profile, Cooling, Battery)
        bottom_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        bottom_grid.set_column_homogeneous(True)

        profile_card = make_card("ps-card", spacing=10)
        profile_card.append(make_label("QUICK POWER PROFILE", "ps-section-title"))
        self.profile_flow = Gtk.FlowBox()
        self.profile_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.profile_flow.set_row_spacing(8)
        self.profile_flow.set_column_spacing(8)
        self.profile_flow.set_max_children_per_line(3)
        profile_card.append(self.profile_flow)
        bottom_grid.attach(profile_card, 0, 0, 1, 1)

        fan_card = make_card("ps-card", spacing=8)
        fan_card.append(make_label("COOLING & BATTERY", "ps-section-title"))
        self.fans_label = make_label("Fans: —", "ps-metric-value")
        self.battery_label = make_label("Battery: —", "ps-muted", wrap=True)
        self.net_label = make_label("Network: collecting…", "ps-muted", wrap=True)
        fan_card.append(self.fans_label)
        fan_card.append(self.battery_label)
        fan_card.append(self.net_label)
        bottom_grid.attach(fan_card, 1, 0, 1, 1)
        root.append(bottom_grid)

    def _sync_profile_buttons(self, choices: list[str], current: str | None) -> None:
        if choices != self._known_choices:
            self._known_choices = list(choices)
            self._profile_buttons.clear()
            while (child := self.profile_flow.get_first_child()) is not None:
                self.profile_flow.remove(child)
            if not choices:
                self.profile_flow.append(make_label("Unavailable", "ps-muted"))
            for choice in choices:
                btn = Gtk.Button(label=POWER_LABELS.get(choice, choice))
                btn.add_css_class("ps-btn-chip")
                btn.connect("clicked", lambda _b, p=choice: self._on_set_profile(p))
                self.profile_flow.append(btn)
                self._profile_buttons[choice] = btn
        for choice, btn in self._profile_buttons.items():
            if choice == current:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")

    def update_snapshot(self, snap: dict[str, Any], alert_active: bool, hottest: float | None,
                        device_name: str, module_ok: bool) -> None:
        metrics = snap["metrics"]
        temps = snap["temps"]
        fans = snap["fans"]
        battery = snap["battery"]
        profile = snap["profile"]
        on_ac = snap["on_ac"]

        pretty_profile = POWER_LABELS.get(profile, profile) if profile else "Monitoring Only"
        self.hero_title.set_text(pretty_profile if module_ok else "Monitoring Mode")
        self.hero_sub.set_text(
            f"{device_name} · {metrics.get('process_count', '—')} processes"
            if module_ok else f"Kernel module unavailable · showing Linux system telemetry"
        )

        if on_ac is True:
            set_pill(self.pill_ac, "AC CONNECTED", "cyan")
        elif on_ac is False:
            set_pill(self.pill_ac, "ON BATTERY", "amber")
        else:
            set_pill(self.pill_ac, "POWER: —", "muted")

        if alert_active:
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

        gpus = metrics.get("gpus", [])
        gpu_util = gpus[0].get("utilization_percent") if gpus else None
        gpu_sub = ""
        if gpus:
            g0 = gpus[0]
            gpu_sub = g0.get("driver") or g0.get("card", "")
        self.gauge_gpu.set_value(gpu_util, gpu_sub)

        mem = metrics.get("memory", {})
        mem_pct = mem.get("used_percent")
        mem_sub = ""
        if mem.get("total_bytes") is not None and mem.get("available_bytes") is not None:
            used = mem["total_bytes"] - mem["available_bytes"]
            mem_sub = f"{format_bytes(used)} / {format_bytes(mem['total_bytes'])}"
        self.gauge_mem.set_value(mem_pct, mem_sub)

        self.cpu_chart.set_data(self._cpu_hist)
        self.temp_chart.set_data(self._temp_hist)

        self._sync_profile_buttons(snap["choices"], profile)

        if fans:
            self.fans_label.set_text(
                " · ".join(f"F{idx} {rpm}" for idx, rpm in sorted(fans.items())) + " RPM"
            )
        else:
            self.fans_label.set_text("Fans: unavailable")

        cap = battery.get("capacity")
        status = battery.get("status", "unavailable")
        hmode = battery.get("health_mode")
        cap_limit = " · 80% cap ON" if str(hmode) == "1" else " · 100%" if str(hmode) == "0" else ""
        self.battery_label.set_text(
            f"Battery: {cap}% ({status}){cap_limit}" if cap is not None else "Battery: unavailable"
        )

        net = metrics.get("network", {})
        rx, tx = net.get("rx_bytes_per_second"), net.get("tx_bytes_per_second")
        if rx is not None and tx is not None:
            self.net_label.set_text(f"Network: ↓ {format_bytes(int(rx))}/s  ·  ↑ {format_bytes(int(tx))}/s")
        else:
            self.net_label.set_text("Network: collecting sample…")
