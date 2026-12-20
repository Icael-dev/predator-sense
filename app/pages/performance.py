# SPDX-License-Identifier: GPL-2.0-only
"""Mission-Center-style Performance page with live scrolling Cairo charts."""
from __future__ import annotations

from collections import deque
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import format_bytes
from app.widgets import CircularGauge, SparkChart, make_card, make_label


class PerformancePage(Gtk.Box):
    """Two-pane Mission Center layout: device list (left) + live chart view (right)."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.add_css_class("ps-page")
        self.set_margin_top(16)
        self.set_margin_bottom(20)
        self.set_margin_start(20)
        self.set_margin_end(20)

        self._cpu_hist: deque[float] = deque(maxlen=60)
        self._mem_hist: deque[float] = deque(maxlen=60)
        self._gpu_hist: deque[float] = deque(maxlen=60)
        self._rx_hist: deque[float] = deque(maxlen=60)
        self._tx_hist: deque[float] = deque(maxlen=60)
        self._temp_hist: deque[float] = deque(maxlen=60)

        # ---- Left selector list
        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_size_request(210, -1)
        self.selector = Gtk.ListBox()
        self.selector.add_css_class("ps-perf-list")
        self.selector.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.selector.connect("row-selected", self._on_row_selected)
        list_scroll.set_child(self.selector)
        self.append(list_scroll)

        self._row_subs: dict[str, Gtk.Label] = {}
        self._items = (
            ("cpu", "CPU", "Processor load"),
            ("memory", "Memory", "RAM usage"),
            ("gpu", "GPU", "DRM telemetry"),
            ("network", "Network", "Live RX / TX"),
            ("storage", "Storage", "Root filesystem"),
            ("thermals", "Thermals & Fans", "EC sensors"),
        )
        for key, title, sub in self._items:
            row = Gtk.ListBoxRow()
            row._ps_key = key  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.append(make_label(title, ""))
            sub_lbl = make_label(sub, "ps-muted")
            box.append(sub_lbl)
            row.set_child(box)
            self.selector.append(row)
            self._row_subs[key] = sub_lbl

        # ---- Right detail stack
        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.append(self.stack)

        self._build_cpu()
        self._build_memory()
        self._build_gpu()
        self._build_network()
        self._build_storage()
        self._build_thermals()

        first = self.selector.get_row_at_index(0)
        if first is not None:
            self.selector.select_row(first)

    def _on_row_selected(self, _box, row) -> None:
        if row is not None:
            self.stack.set_visible_child_name(row._ps_key)

    def _pane(self, name: str, title: str, subtitle: str) -> Gtk.Box:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_start(4)
        box.set_margin_end(4)
        box.append(make_label(title, "ps-hero-title"))
        box.append(make_label(subtitle, "ps-muted", wrap=True))
        scroll.set_child(box)
        self.stack.add_named(scroll, name)
        return box

    def _build_cpu(self) -> None:
        box = self._pane("cpu", "CPU", "Processor utilization and runtime counters.")
        card = make_card("ps-card")
        self.cpu_chart = SparkChart("Total Utilization", accent="#00d9ff", unit="%", height=240)
        card.append(self.cpu_chart)
        box.append(card)
        stats = make_card("ps-card", spacing=6)
        self.cpu_details = make_label("Collecting…", "ps-mono", wrap=True)
        stats.append(self.cpu_details)
        box.append(stats)

    def _build_memory(self) -> None:
        box = self._pane("memory", "Memory", "System RAM utilization.")
        card = make_card("ps-card")
        self.mem_chart = SparkChart("Memory Used", accent="#a78bfa", unit="%", height=240)
        card.append(self.mem_chart)
        box.append(card)
        stats = make_card("ps-card", spacing=6)
        self.mem_details = make_label("Collecting…", "ps-mono", wrap=True)
        stats.append(self.mem_details)
        box.append(stats)

    def _build_gpu(self) -> None:
        box = self._pane("gpu", "GPU", "Read-only DRM driver telemetry.")
        card = make_card("ps-card")
        self.gpu_chart = SparkChart("Primary GPU Utilization", accent="#38bdf8", unit="%", height=240)
        card.append(self.gpu_chart)
        box.append(card)
        stats = make_card("ps-card", spacing=6)
        self.gpu_details = make_label("Collecting…", "ps-mono", wrap=True)
        stats.append(self.gpu_details)
        box.append(stats)

    def _build_network(self) -> None:
        box = self._pane("network", "Network", "Combined non-loopback throughput (blue = RX, red = TX).")
        card = make_card("ps-card")
        self.net_chart = SparkChart("Throughput", accent="#00d9ff", auto_scale=True, unit="KiB/s", height=240)
        card.append(self.net_chart)
        box.append(card)
        stats = make_card("ps-card", spacing=6)
        self.net_details = make_label("Collecting first sample…", "ps-mono", wrap=True)
        stats.append(self.net_details)
        box.append(stats)

    def _build_storage(self) -> None:
        box = self._pane("storage", "Storage", "Root filesystem space usage.")
        card = make_card("ps-card", spacing=12)
        self.disk_gauge = CircularGauge("ROOT FS", "%", accent="#34d399", size=180)
        self.disk_gauge.set_halign(Gtk.Align.CENTER)
        card.append(self.disk_gauge)
        self.disk_details = make_label("Collecting…", "ps-mono", wrap=True, xalign=0.5)
        card.append(self.disk_details)
        box.append(card)

    def _build_thermals(self) -> None:
        box = self._pane("thermals", "Thermals & Fans", "Live temperature sensors and tachometer speeds.")
        self.alert_card = make_card("ps-card-ok", spacing=4)
        self.alert_label = make_label("Thermal status normal (warning at 85 °C, clears ≤ 80 °C)", "")
        self.alert_card.append(self.alert_label)
        box.append(self.alert_card)

        chart_card = make_card("ps-card")
        self.temp_chart = SparkChart("Hottest Sensor", accent="#ff2d55", min_val=20, max_val=105, unit="°C", height=200)
        chart_card.append(self.temp_chart)
        box.append(chart_card)

        self.fans_box = Gtk.FlowBox()
        self.fans_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.fans_box.set_row_spacing(12)
        self.fans_box.set_column_spacing(12)
        self.fans_box.set_max_children_per_line(4)
        self.fan_gauges: dict[int, CircularGauge] = {}
        box.append(self.fans_box)

        sensors_card = make_card("ps-card", spacing=6)
        sensors_card.append(make_label("ALL TEMPERATURE SENSORS", "ps-section-title"))
        self.sensors_label = make_label("Unavailable", "ps-mono", wrap=True)
        sensors_card.append(self.sensors_label)
        box.append(sensors_card)

    def update_snapshot(self, snap: dict[str, Any], alert_active: bool,
                        hottest: float | None, threshold_c: float, hysteresis_c: float) -> None:
        metrics = snap["metrics"]
        temps = snap["temps"]
        fans = snap["fans"]

        # CPU
        cpu = metrics.get("cpu_percent")
        if cpu is not None:
            self._cpu_hist.append(float(cpu))
            self._row_subs["cpu"].set_text(f"{cpu:.1f}%")
        else:
            self._row_subs["cpu"].set_text("Unavailable")
        self.cpu_chart.set_data(self._cpu_hist)
        uptime = metrics.get("uptime_seconds")
        procs = metrics.get("process_count")
        self.cpu_details.set_text(
            f"Utilization : {f'{cpu:.1f}%' if cpu is not None else 'unavailable'}\n"
            f"Processes   : {procs if procs is not None else 'unavailable'}\n"
            f"Uptime      : {f'{uptime / 3600:.2f} h' if uptime is not None else 'unavailable'}"
        )

        # Memory
        mem = metrics.get("memory", {})
        mem_pct = mem.get("used_percent")
        if mem_pct is not None:
            self._mem_hist.append(float(mem_pct))
            self._row_subs["memory"].set_text(f"{mem_pct:.1f}%")
        else:
            self._row_subs["memory"].set_text("Unavailable")
        self.mem_chart.set_data(self._mem_hist)
        tot = mem.get("total_bytes")
        avail = mem.get("available_bytes")
        used = (tot - avail) if tot is not None and avail is not None else None
        self.mem_details.set_text(
            f"Used      : {format_bytes(used)}\n"
            f"Available : {format_bytes(avail)}\n"
            f"Total     : {format_bytes(tot)}"
        )

        # GPU
        gpus = metrics.get("gpus", [])
        if gpus:
            g0 = gpus[0]
            util = g0.get("utilization_percent")
            if util is not None:
                self._gpu_hist.append(float(util))
                self._row_subs["gpu"].set_text(f"{util:.0f}%")
            else:
                self._row_subs["gpu"].set_text(g0.get("driver") or "Detected")
            lines = []
            for gpu in gpus:
                freq = gpu.get("frequency_mhz")
                power = gpu.get("power_watts")
                lines.append(
                    f"{gpu.get('card', 'gpu')}  driver={gpu.get('driver') or 'n/a'}  "
                    f"util={gpu.get('utilization_percent', 'n/a')}%  "
                    f"freq={f'{freq:g} MHz' if freq is not None else 'n/a'}  "
                    f"power={f'{power:.1f} W' if power is not None else 'n/a'}"
                )
            self.gpu_details.set_text("\n".join(lines))
        else:
            self._row_subs["gpu"].set_text("Unavailable")
            self.gpu_details.set_text("No DRM GPU telemetry exposed.")
        self.gpu_chart.set_data(self._gpu_hist)

        # Network
        net = metrics.get("network", {})
        rx = net.get("rx_bytes_per_second")
        tx = net.get("tx_bytes_per_second")
        if rx is not None and tx is not None:
            self._rx_hist.append(float(rx) / 1024.0)
            self._tx_hist.append(float(tx) / 1024.0)
            self._row_subs["network"].set_text(f"↓ {format_bytes(int(rx))}/s")
            self.net_details.set_text(
                f"Download (RX) : {format_bytes(int(rx))}/s\n"
                f"Upload   (TX) : {format_bytes(int(tx))}/s"
            )
        else:
            self._row_subs["network"].set_text("Sampling…")
        self.net_chart.set_data(self._rx_hist, secondary=self._tx_hist)

        # Storage
        disk = metrics.get("disk", {})
        dpct = disk.get("used_percent")
        self.disk_gauge.set_value(dpct, "used")
        self._row_subs["storage"].set_text(f"{dpct:.1f}%" if dpct is not None else "Unavailable")
        self.disk_details.set_text(
            f"Used  : {format_bytes(disk.get('used_bytes'))}\n"
            f"Total : {format_bytes(disk.get('total_bytes'))}"
        )

        # Thermals & Fans
        if hottest is not None:
            self._temp_hist.append(float(hottest))
            self._row_subs["thermals"].set_text(f"{hottest:.0f} °C")
        else:
            self._row_subs["thermals"].set_text("Unavailable")
        self.temp_chart.set_data(self._temp_hist)

        self.alert_card.remove_css_class("ps-card-alert")
        self.alert_card.remove_css_class("ps-card-ok")
        if alert_active:
            self.alert_card.add_css_class("ps-card-alert")
            self.alert_label.set_text(
                f"THERMAL WARNING · Sensor at {hottest:.0f} °C (clears at ≤ {threshold_c - hysteresis_c:.0f} °C)"
            )
        else:
            self.alert_card.add_css_class("ps-card-ok")
            self.alert_label.set_text(
                f"Thermal status normal · warning at {threshold_c:.0f} °C, clears at ≤ {threshold_c - hysteresis_c:.0f} °C"
            )

        for idx, rpm in sorted(fans.items()):
            if idx not in self.fan_gauges:
                card = make_card("ps-card", spacing=4)
                gauge = CircularGauge(f"FAN {idx}", "RPM", min_val=0, max_val=6500, size=144)
                gauge.set_halign(Gtk.Align.CENTER)
                card.append(gauge)
                self.fans_box.append(card)
                self.fan_gauges[idx] = gauge
            self.fan_gauges[idx].set_value(float(rpm))

        if temps:
            self.sensors_label.set_text(
                "\n".join(f"{name.replace('_', ' ').title():14s} : {val} °C" for name, val in temps.items())
            )
        else:
            self.sensors_label.set_text("No temperature sensors exposed.")
