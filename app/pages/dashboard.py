# SPDX-License-Identifier: GPL-2.0-only
"""Home / Predator Overview page inspired by predator-sense2's dashboard."""
from __future__ import annotations

import platform
from collections import deque
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import POWER_LABELS, format_bytes
from app.theme import accent_hex_for
from app.widgets import (
    CircularGauge,
    FacetedCard,
    SparkChart,
    make_label,
    make_pill,
    set_pill,
)


def _read_cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "Unknown CPU"


def _spec_card(label: str, value: str, *, accent: str = "#00cce6") -> tuple[FacetedCard, Gtk.Label]:
    card = FacetedCard(label, accent=accent, simple=True, spacing=4)
    val_lbl = make_label(value, "ps-mono", wrap=True)
    card.content.append(val_lbl)
    return card, val_lbl


class DashboardPage(Gtk.ScrolledWindow):
    def __init__(self, on_set_profile: Callable[[str], None] | None):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._on_set_profile = on_set_profile
        self._accent = "#00cce6"
        self._cpu_hist: deque[float] = deque(maxlen=48)
        self._temp_hist: deque[float] = deque(maxlen=48)
        self._profile_buttons: dict[str, Gtk.Button] = {}
        self._known_choices: list[str] = []
        self._faceted_cards: list[FacetedCard] = []

        self._cpu_model = _read_cpu_model()
        self._kernel_str = f"Linux {platform.release()}"

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(18)
        root.set_margin_bottom(24)
        root.set_margin_start(22)
        root.set_margin_end(22)
        self.set_child(root)

        # ---- Hero faceted banner
        hero = FacetedCard("PREDATORSENSE CONTROL CENTER", accent=self._accent, spacing=10)
        self._faceted_cards.append(hero)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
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

        pills_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pills_box.set_valign(Gtk.Align.CENTER)
        self.pill_ac = make_pill("AC: —", "muted")
        self.pill_thermal = make_pill("THERMAL: OK", "green")
        pills_box.append(self.pill_ac)
        pills_box.append(self.pill_thermal)
        top_row.append(pills_box)
        hero.content.append(top_row)
        root.append(hero)

        # ---- Four segmented LED circular gauges inside FacetedCards
        gauge_grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        gauge_grid.set_column_homogeneous(True)
        self.gauge_cpu = CircularGauge("CPU LOAD", "%", size=158, accent=None)
        self.gauge_temp = CircularGauge(
            "CPU TEMP", "°C", min_val=20, max_val=105, warn_frac=0.68, crit_frac=0.82, size=158
        )
        self.gauge_gpu = CircularGauge("GPU LOAD", "%", accent="#38bdf8", size=158)
        self.gauge_mem = CircularGauge("MEMORY", "%", accent="#a78bfa", size=158)

        titles = ("CPU", "THERMAL", "GPU", "MEMORY")
        for idx, (title, gauge) in enumerate(zip(titles, (self.gauge_cpu, self.gauge_temp, self.gauge_gpu, self.gauge_mem))):
            card = FacetedCard(title, accent=self._accent, simple=True, spacing=4)
            self._faceted_cards.append(card)
            gauge.set_halign(Gtk.Align.CENTER)
            gauge.set_valign(Gtk.Align.CENTER)
            card.content.append(gauge)
            gauge_grid.attach(card, idx, 0, 1, 1)
        root.append(gauge_grid)

        # ---- Live charts row
        charts_grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        charts_grid.set_column_homogeneous(True)

        cpu_chart_card = FacetedCard("CPU UTILIZATION", accent=self._accent, spacing=6)
        self._faceted_cards.append(cpu_chart_card)
        self.cpu_chart = SparkChart("Total Load", accent=self._accent, unit="%", height=152)
        cpu_chart_card.content.append(self.cpu_chart)
        charts_grid.attach(cpu_chart_card, 0, 0, 1, 1)

        temp_chart_card = FacetedCard("PEAK TEMPERATURE", accent=self._accent, spacing=6)
        self._faceted_cards.append(temp_chart_card)
        self.temp_chart = SparkChart("Hottest Sensor", accent="#fd164c", min_val=20, max_val=105, unit="°C", height=152)
        temp_chart_card.content.append(self.temp_chart)
        charts_grid.attach(temp_chart_card, 1, 0, 1, 1)
        root.append(charts_grid)

        # ---- Quick Power Profile + Cooling & Battery
        mid_grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        mid_grid.set_column_homogeneous(True)

        profile_card = FacetedCard("QUICK POWER PROFILE", accent=self._accent, simple=True, spacing=10)
        self._faceted_cards.append(profile_card)
        self.profile_flow = Gtk.FlowBox()
        self.profile_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.profile_flow.set_row_spacing(8)
        self.profile_flow.set_column_spacing(8)
        self.profile_flow.set_max_children_per_line(3)
        profile_card.content.append(self.profile_flow)
        mid_grid.attach(profile_card, 0, 0, 1, 1)

        fan_card = FacetedCard("COOLING & BATTERY", accent=self._accent, simple=True, spacing=6)
        self._faceted_cards.append(fan_card)
        self.fans_label = make_label("Fans: —", "ps-metric-value")
        self.battery_label = make_label("Battery: —", "ps-muted", wrap=True)
        self.net_label = make_label("Network: collecting…", "ps-muted", wrap=True)
        fan_card.content.append(self.fans_label)
        fan_card.content.append(self.battery_label)
        fan_card.content.append(self.net_label)
        mid_grid.attach(fan_card, 1, 0, 1, 1)
        root.append(mid_grid)

        # ---- Specifications 2-column grid (psense-1.png style)
        root.append(make_label("SPECIFICATIONS", "ps-section-title"))
        spec_grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        spec_grid.set_column_homogeneous(True)

        c_cpu, self.spec_cpu = _spec_card("CPU", self._cpu_model, accent=self._accent)
        c_gpu, self.spec_gpu = _spec_card("GPU", "Detecting…", accent=self._accent)
        c_mem, self.spec_mem = _spec_card("MEMORY", "Detecting…", accent=self._accent)
        c_stg, self.spec_storage = _spec_card("STORAGE (/)", "Detecting…", accent=self._accent)
        c_net, self.spec_net = _spec_card("NETWORK", "Sampling…", accent=self._accent)
        c_sys, self.spec_sys = _spec_card("SYSTEM", f"Arch Linux · {self._kernel_str}", accent=self._accent)

        for card in (c_cpu, c_gpu, c_mem, c_stg, c_net, c_sys):
            self._faceted_cards.append(card)

        spec_grid.attach(c_cpu, 0, 0, 1, 1)
        spec_grid.attach(c_gpu, 1, 0, 1, 1)
        spec_grid.attach(c_mem, 0, 1, 1, 1)
        spec_grid.attach(c_stg, 1, 1, 1, 1)
        spec_grid.attach(c_net, 0, 2, 1, 1)
        spec_grid.attach(c_sys, 1, 2, 1, 1)
        root.append(spec_grid)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        for card in self._faceted_cards:
            card.set_accent(hex_color)
        self.gauge_cpu.set_accent(hex_color)
        self.gauge_temp.set_accent(hex_color)
        self.cpu_chart.accent = hex_color
        self.cpu_chart.queue_draw()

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
                btn.set_sensitive(self._on_set_profile is not None)
                if self._on_set_profile is not None:
                    btn.connect("clicked", lambda _b, p=choice: self._on_set_profile(p))
                self.profile_flow.append(btn)
                self._profile_buttons[choice] = btn
        for choice, btn in self._profile_buttons.items():
            if choice == current:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")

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

        pretty_profile = POWER_LABELS.get(profile, profile) if profile else "Monitoring Only"
        self.hero_title.set_text(pretty_profile if module_ok else "Monitoring Mode")
        self.hero_sub.set_text(
            f"{device_name} · {metrics.get('process_count', '—')} processes"
            if module_ok
            else "Kernel module unavailable · showing Linux system telemetry"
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

        gpus = metrics.get("gpus", [])
        gpu_util = gpus[0].get("utilization_percent") if gpus else None
        gpu_sub = ""
        if gpus:
            g0 = gpus[0]
            gpu_sub = g0.get("driver") or g0.get("card", "")
            gpu_lines = [
                f"{g.get('card', 'gpu')} ({g.get('driver') or 'n/a'})"
                + (f" · {g['frequency_mhz']:g} MHz" if g.get("frequency_mhz") is not None else "")
                for g in gpus
            ]
            self.spec_gpu.set_text(" | ".join(gpu_lines))
        else:
            self.spec_gpu.set_text("No DRM GPU telemetry exposed")
        self.gauge_gpu.set_value(gpu_util, gpu_sub)

        mem = metrics.get("memory", {})
        mem_pct = mem.get("used_percent")
        mem_sub = ""
        if mem.get("total_bytes") is not None and mem.get("available_bytes") is not None:
            used = mem["total_bytes"] - mem["available_bytes"]
            mem_sub = f"{format_bytes(used)} / {format_bytes(mem['total_bytes'])}"
            self.spec_mem.set_text(
                f"{format_bytes(used)} used / {format_bytes(mem['total_bytes'])} total ({mem_pct:.1f}%)"
                if mem_pct is not None else mem_sub
            )
        else:
            self.spec_mem.set_text("Unavailable")
        self.gauge_mem.set_value(mem_pct, mem_sub)

        disk = metrics.get("disk", {})
        if disk.get("total_bytes") is not None:
            self.spec_storage.set_text(
                f"{format_bytes(disk.get('used_bytes'))} / {format_bytes(disk.get('total_bytes'))}"
                + (f" ({disk['used_percent']:.1f}%)" if disk.get("used_percent") is not None else "")
            )
        else:
            self.spec_storage.set_text("Unavailable")

        self.cpu_chart.set_data(self._cpu_hist, accent=self._accent)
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
            rate_str = f"↓ {format_bytes(int(rx))}/s  ·  ↑ {format_bytes(int(tx))}/s"
            self.net_label.set_text(f"Network: {rate_str}")
            self.spec_net.set_text(rate_str)
        else:
            self.net_label.set_text("Network: collecting sample…")
            self.spec_net.set_text("Collecting sample…")

        uptime = metrics.get("uptime_seconds")
        up_str = f" · up {uptime / 3600:.1f} h" if uptime is not None else ""
        self.spec_sys.set_text(f"{device_name} · {self._kernel_str}{up_str}")
        if profile:
            self.gauge_cpu.set_accent(accent_hex_for(profile))
