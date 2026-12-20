# SPDX-License-Identifier: GPL-2.0-only
"""Mission-Center × predator-sense2 Performance page with TMOG per-core CPU bars,
clean flat charts, big-readout thermal gauges, and animated AeroBlade fans."""
from __future__ import annotations

from collections import deque
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import format_bytes
from app.widgets import (
    AeroBladeFan,
    CircularGauge,
    CpuCoreBars,
    FacetedCard,
    SparkChart,
    make_card,
    make_label,
)


class PerformancePage(Gtk.Box):
    """Two-pane Mission Center layout with airy flat charts & faceted focal sensors."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.add_css_class("ps-page")
        self.set_margin_top(18)
        self.set_margin_bottom(22)
        self.set_margin_start(22)
        self.set_margin_end(22)

        self._accent = "#00b0c8"
        self._temp_cards: dict[str, tuple[FacetedCard, Gtk.Label, CircularGauge]] = {}
        self._fan_cards: dict[int, tuple[FacetedCard, AeroBladeFan, Gtk.Label]] = {}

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
            ("cpu", "CPU", "Processor & cores"),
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

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.cpu_cores.set_accent(hex_color)
        for card, _lbl, gauge in self._temp_cards.values():
            card.set_accent(hex_color)
            gauge.set_accent(hex_color)
        for card, fan, _lbl in self._fan_cards.values():
            card.set_accent(hex_color)
            fan.set_accent(hex_color)
        self.cpu_chart.accent = hex_color
        self.cpu_chart.queue_draw()
        self.net_chart.accent = hex_color
        self.net_chart.queue_draw()

    def _on_row_selected(self, _box, row) -> None:
        if row is not None:
            self.stack.set_visible_child_name(row._ps_key)

    def _pane(self, name: str, title: str, subtitle: str) -> Gtk.Box:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_start(4)
        box.set_margin_end(4)
        box.set_margin_bottom(14)
        box.append(make_label(title, "ps-hero-title"))
        box.append(make_label(subtitle, "ps-muted", wrap=True))
        scroll.set_child(box)
        self.stack.add_named(scroll, name)
        return box

    def _build_cpu(self) -> None:
        box = self._pane("cpu", "CPU", "Processor load, per-core hybrid bars, clocks, and Intel EPP.")
        card = make_card("ps-card-flat", spacing=6)
        self.cpu_chart = SparkChart("Total Utilization", accent=self._accent, unit="%", height=185)
        card.append(self.cpu_chart)
        box.append(card)

        cores_card = make_card("ps-card-flat", spacing=6)
        self.cpu_cores = CpuCoreBars(height=180)
        cores_card.append(self.cpu_cores)
        box.append(cores_card)

        stats = make_card("ps-card-flat", spacing=8)
        stats.append(make_label("CPU DETAILS & POLICY", "ps-section-title"))
        grid = Gtk.Grid(column_spacing=24, row_spacing=8)
        grid.set_column_homogeneous(True)
        self._cpu_kv: dict[str, Gtk.Label] = {}
        defs = (
            ("freq", "CLOCK (AVG / MAX)", 0, 0),
            ("topology", "CORES / THREADS", 1, 0),
            ("driver", "SCALING DRIVER", 0, 1),
            ("governor", "GOVERNOR", 1, 1),
            ("epp", "ENERGY PREFERENCE (EPP)", 0, 2),
            ("uptime", "UPTIME / PROCESSES", 1, 2),
        )
        for key, label, col, row in defs:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            cell.append(make_label(label, "ps-kv-label"))
            val = make_label("—", "ps-kv-value", wrap=True)
            cell.append(val)
            grid.attach(cell, col, row, 1, 1)
            self._cpu_kv[key] = val
        stats.append(grid)
        box.append(stats)

    def _build_memory(self) -> None:
        box = self._pane("memory", "Memory", "System RAM utilization.")
        card = make_card("ps-card-flat")
        self.mem_chart = SparkChart("RAM Utilization", accent="#a78bfa", unit="%", height=240)
        card.append(self.mem_chart)
        box.append(card)

        # ---- Memory 2-col aligned stats
        stats = make_card("ps-card-flat", spacing=8)
        stats.append(make_label("CAPACITY", "ps-section-title"))
        mem_grid = Gtk.Grid(column_spacing=24, row_spacing=6)
        mem_grid.set_column_homogeneous(True)
        self._mem_kv: dict[str, Gtk.Label] = {}
        for idx, (key, title) in enumerate((("used", "USED"), ("avail", "AVAILABLE"), ("total", "TOTAL"))):
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            c.append(make_label(title, "ps-kv-label"))
            v = make_label("—", "ps-kv-value")
            c.append(v)
            mem_grid.attach(c, idx, 0, 1, 1)
            self._mem_kv[key] = v
        stats.append(mem_grid)
        box.append(stats)

    def _build_gpu(self) -> None:
        box = self._pane("gpu", "GPU", "Read-only DRM driver telemetry.")
        card = make_card("ps-card-flat")
        self.gpu_chart = SparkChart("Primary GPU", accent="#38bdf8", unit="%", height=240)
        card.append(self.gpu_chart)
        box.append(card)

        stats = make_card("ps-card-flat", spacing=6)
        stats.append(make_label("DRM TELEMETRY", "ps-section-title"))
        self.gpu_details = make_label("Collecting…", "ps-kv-value", wrap=True)
        stats.append(self.gpu_details)
        box.append(stats)

    def _build_network(self) -> None:
        box = self._pane("network", "Network", "Combined non-loopback throughput (accent = RX, red = TX).")
        card = make_card("ps-card-flat")
        self.net_chart = SparkChart("RX / TX", accent=self._accent, auto_scale=True, unit="KiB/s", height=240)
        card.append(self.net_chart)
        box.append(card)

        stats = make_card("ps-card-flat", spacing=8)
        stats.append(make_label("RATES", "ps-section-title"))
        net_grid = Gtk.Grid(column_spacing=24, row_spacing=6)
        net_grid.set_column_homogeneous(True)
        self._net_kv: dict[str, Gtk.Label] = {}
        for idx, (key, title) in enumerate((("rx", "DOWNLOAD (RX)"), ("tx", "UPLOAD (TX)"))):
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            c.append(make_label(title, "ps-kv-label"))
            v = make_label("—", "ps-kv-value")
            c.append(v)
            net_grid.attach(c, idx, 0, 1, 1)
            self._net_kv[key] = v
        stats.append(net_grid)
        box.append(stats)

    def _build_storage(self) -> None:
        box = self._pane("storage", "Storage", "Root filesystem space usage.")
        card = make_card("ps-card-flat", spacing=12)
        self.disk_gauge = CircularGauge("ROOT FS", "%", accent="#4ade80", size=184)
        self.disk_gauge.set_halign(Gtk.Align.CENTER)
        card.append(self.disk_gauge)
        self.disk_details = make_label("Collecting…", "ps-kv-value", wrap=True, xalign=0.5)
        card.append(self.disk_details)
        box.append(card)

    def _build_thermals(self) -> None:
        box = self._pane("thermals", "Thermals & Fans", "Live temperature sensors and tachometer speeds.")
        self.alert_card = make_card("ps-card-ok", spacing=4)
        self.alert_label = make_label("Thermal status normal (warning at 85 °C, clears ≤ 80 °C)", "")
        self.alert_card.append(self.alert_label)
        box.append(self.alert_card)

        # Signature chamfered focal cards for temperature readouts
        self.temp_grid = Gtk.FlowBox()
        self.temp_grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.temp_grid.set_row_spacing(12)
        self.temp_grid.set_column_spacing(12)
        self.temp_grid.set_max_children_per_line(3)
        self.temp_grid.set_homogeneous(True)
        self.temp_empty = make_label("Waiting for temperature sensors…", "ps-muted")
        box.append(self.temp_empty)
        box.append(self.temp_grid)

        self.fans_box = Gtk.FlowBox()
        self.fans_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.fans_box.set_row_spacing(12)
        self.fans_box.set_column_spacing(12)
        self.fans_box.set_max_children_per_line(3)
        self.fans_box.set_homogeneous(True)
        box.append(self.fans_box)

        chart_card = make_card("ps-card-flat")
        self.temp_chart = SparkChart("Hottest Sensor", accent="#f43f5e", min_val=20, max_val=105, unit="°C", height=185)
        chart_card.append(self.temp_chart)
        box.append(chart_card)

    def _ensure_temp_card(self, name: str) -> tuple[FacetedCard, Gtk.Label, CircularGauge]:
        if name not in self._temp_cards:
            title = name.replace("_", " ").upper()
            card = FacetedCard(
                title,
                accent=self._accent,
                spacing=12,
                orientation=Gtk.Orientation.HORIZONTAL,
            )
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            left.set_valign(Gtk.Align.CENTER)
            left.set_hexpand(True)
            readout = make_label("—°", "ps-big-readout")
            left.append(readout)
            left.append(make_label("CELSIUS", "ps-muted"))
            gauge = CircularGauge(
                "", "°C", min_val=20, max_val=105, warn_frac=0.68, crit_frac=0.82,
                size=108, show_center_text=False,
            )
            gauge.set_accent(self._accent)
            gauge.set_valign(Gtk.Align.CENTER)
            card.content.append(left)
            card.content.append(gauge)
            self.temp_grid.append(card)
            self._temp_cards[name] = (card, readout, gauge)
        return self._temp_cards[name]

    def _ensure_fan_card(self, idx: int) -> tuple[FacetedCard, AeroBladeFan, Gtk.Label]:
        if idx not in self._fan_cards:
            card = FacetedCard(
                f"FAN {idx} (READ-ONLY)",
                accent=self._accent,
                spacing=12,
                orientation=Gtk.Orientation.HORIZONTAL,
            )
            fan = AeroBladeFan(size=106, accent=self._accent)
            fan.set_valign(Gtk.Align.CENTER)
            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            right.set_valign(Gtk.Align.CENTER)
            right.set_hexpand(True)
            rpm_lbl = make_label("— RPM", "ps-big-readout")
            right.append(rpm_lbl)
            right.append(make_label("EC tachometer speed", "ps-muted"))
            card.content.append(fan)
            card.content.append(right)
            self.fans_box.append(card)
            self._fan_cards[idx] = (card, fan, rpm_lbl)
        return self._fan_cards[idx]

    def update_snapshot(
        self,
        snap: dict[str, Any],
        alert_active: bool,
        hottest: float | None,
        threshold_c: float,
        hysteresis_c: float,
    ) -> None:
        metrics = snap["metrics"]
        temps = snap["temps"]
        fans = snap["fans"]
        cpu_detail = snap.get("cpu_detail") or {}

        # CPU
        cpu = metrics.get("cpu_percent")
        if cpu is not None:
            self._cpu_hist.append(float(cpu))
            self._row_subs["cpu"].set_text(f"{cpu:.1f}%")
        else:
            self._row_subs["cpu"].set_text("Unavailable")
        self.cpu_chart.set_data(self._cpu_hist, accent=self._accent)

        self.cpu_cores.set_data(
            cpu_detail.get("per_core_usage") or (),
            is_hybrid=bool(cpu_detail.get("is_hybrid")),
            p_cores=cpu_detail.get("p_cores") or (),
            e_cores=cpu_detail.get("e_cores") or (),
            freqs_mhz=cpu_detail.get("core_freqs_mhz"),
        )

        avg_f = cpu_detail.get("avg_freq_mhz")
        max_f = cpu_detail.get("max_freq_mhz")
        self._cpu_kv["freq"].set_text(
            f"{avg_f:.0f} / {max_f:.0f} MHz" if avg_f is not None and max_f is not None else "—"
        )
        phys = cpu_detail.get("physical_cores")
        logi = cpu_detail.get("logical_cpus")
        hyb = " (hybrid P/E)" if cpu_detail.get("is_hybrid") else ""
        self._cpu_kv["topology"].set_text(
            f"{phys or '?'} cores / {logi or '?'} threads{hyb}"
        )
        self._cpu_kv["driver"].set_text(cpu_detail.get("scaling_driver") or "—")
        self._cpu_kv["governor"].set_text(cpu_detail.get("scaling_governor") or "—")
        self._cpu_kv["epp"].set_text(cpu_detail.get("epp") or "—")
        uptime = metrics.get("uptime_seconds")
        procs = metrics.get("process_count")
        self._cpu_kv["uptime"].set_text(
            f"{f'{uptime / 3600:.2f} h' if uptime is not None else '—'}  ·  {procs if procs is not None else '—'} procs"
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
        self._mem_kv["used"].set_text(format_bytes(used))
        self._mem_kv["avail"].set_text(format_bytes(avail))
        self._mem_kv["total"].set_text(format_bytes(tot))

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
            self._net_kv["rx"].set_text(f"{format_bytes(int(rx))}/s")
            self._net_kv["tx"].set_text(f"{format_bytes(int(tx))}/s")
        else:
            self._row_subs["network"].set_text("Sampling…")
        self.net_chart.set_data(self._rx_hist, secondary=self._tx_hist, accent=self._accent)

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
        if alert_active and hottest is not None:
            self.alert_card.add_css_class("ps-card-alert")
            self.alert_label.set_text(
                f"THERMAL WARNING · Sensor at {hottest:.0f} °C (clears at ≤ {threshold_c - hysteresis_c:.0f} °C)"
            )
        else:
            self.alert_card.add_css_class("ps-card-ok")
            self.alert_label.set_text(
                f"Thermal status normal · warning at {threshold_c:.0f} °C, clears at ≤ {threshold_c - hysteresis_c:.0f} °C"
            )

        self.temp_empty.set_visible(not bool(temps))
        for name, val in temps.items():
            _card, readout, gauge = self._ensure_temp_card(name)
            readout.set_text(f"{val}°")
            gauge.set_value(float(val))

        for idx, rpm in sorted(fans.items()):
            _card, fan, rpm_lbl = self._ensure_fan_card(idx)
            fan.set_rpm(float(rpm))
            rpm_lbl.set_text(f"{int(rpm)} RPM")
