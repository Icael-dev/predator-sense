# SPDX-License-Identifier: GPL-2.0-only
"""Rich Mission-Center × PredatorSense Performance page with smooth glowing charts,
dynamic 30 FPS per-core CPU bars, full RAM/Swap/ZRAM, all GPUs (zero dGPU wake),
per-interface Network, Storage I/O & mounts, and full hwmon Thermals & Fan RPM chart."""
from __future__ import annotations

from collections import deque
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import format_bytes
from app.widgets import (
    CircularGauge,
    CpuCoreBars,
    FacetedCard,
    SparkChart,
    make_card,
    make_label,
    make_pill,
)


def _kv_cell(grid: Gtk.Grid, label: str, col: int, row: int) -> Gtk.Label:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    box.append(make_label(label, "ps-kv-label"))
    val = make_label("—", "ps-kv-value", wrap=True)
    box.append(val)
    grid.attach(box, col, row, 1, 1)
    return val


def _clear_box(container: Gtk.Box) -> None:
    while (child := container.get_first_child()) is not None:
        container.remove(child)


def _fmt_rate(bps: float | None) -> str:
    if bps is None:
        return "Sampling…"
    return f"{format_bytes(int(round(bps)))}/s"


class PerformancePage(Gtk.Box):
    """Two-pane Performance view with dynamic charts and comprehensive telemetry."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("ps-page")
        self.set_margin_top(14)
        self.set_margin_bottom(18)
        self.set_margin_start(18)
        self.set_margin_end(18)

        self._accent = "#00b0c8"
        self._temp_cards: dict[str, tuple[FacetedCard, Gtk.Label, CircularGauge]] = {}
        self._gpu_gauges: dict[str, tuple[Gtk.Box, CircularGauge]] = {}
        self._gpu_gauge_order: list[str] = []
        self._storage_gauges: dict[str, tuple[Gtk.Box, CircularGauge]] = {}
        self._storage_gauge_order: list[str] = []

        self._cpu_hist: deque[float] = deque(maxlen=60)
        self._mem_hist: deque[float] = deque(maxlen=60)
        self._swap_hist: deque[float] = deque(maxlen=60)
        self._gpu_hist: deque[float] = deque(maxlen=60)
        self._gpu_igpu_hist: deque[float] = deque(maxlen=60)
        self._rx_hist: deque[float] = deque(maxlen=60)
        self._tx_hist: deque[float] = deque(maxlen=60)
        self._disk_r_hist: deque[float] = deque(maxlen=60)
        self._disk_w_hist: deque[float] = deque(maxlen=60)
        self._per_disk_r_hist: dict[str, deque[float]] = {}
        self._per_disk_w_hist: dict[str, deque[float]] = {}
        self._selected_disk: str | None = None
        self._disk_model_map: dict[str, str] = {}
        self._disk_btns: dict[str, tuple[Gtk.Button, Gtk.Label]] = {}
        self._disk_btn_order: list[str] = []
        self._mem_filter: str = "both"
        self._temp_hist: deque[float] = deque(maxlen=60)

        # ---- Horizontal top selector bar (gives full width to charts & grids)
        self.tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.tab_bar.set_homogeneous(True)
        self.tab_bar.set_hexpand(True)
        self.append(self.tab_bar)

        self._row_subs: dict[str, Gtk.Label] = {}
        self._row_items: dict[str, Any] = {}
        items = (
            ("cpu", "CPU", "Cores & clocks"),
            ("memory", "Memory", "RAM & ZRAM"),
            ("gpu", "GPU", "DRM / NVIDIA"),
            ("network", "Network", "RX / TX"),
            ("storage", "Storage", "I/O & disks"),
            ("thermals", "Thermals", "hwmon temps"),
        )
        from app.widgets import ChamferedNavItem
        for key, title, sub in items:
            btn = Gtk.Button()
            btn.add_css_class("ps-perf-tab")
            btn.set_hexpand(True)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            box.append(make_label(title, ""))
            sub_lbl = make_label(sub, "ps-muted")
            box.append(sub_lbl)
            item = ChamferedNavItem(box, cut=7.0)
            item.content_box.set_margin_top(13)
            item.content_box.set_margin_bottom(13)
            btn.set_child(item)
            btn.connect("clicked", lambda _b, k=key: self._select_tab(k))
            self.tab_bar.append(btn)
            self._row_subs[key] = sub_lbl
            self._row_items[key] = item

        # ---- Detail stack (full width)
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

        self._select_tab("cpu")

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.cpu_cores.set_accent(hex_color)
        for card, _lbl, gauge in self._temp_cards.values():
            card.set_accent(hex_color)
            gauge.set_accent(hex_color)
        self.cpu_chart.accent = hex_color
        self.cpu_chart.queue_draw()
        self.net_chart.accent = hex_color
        self.net_chart.queue_draw()

    def _select_tab(self, key: str) -> None:
        for k, item in self._row_items.items():
            item.set_selected(k == key)
        self.stack.set_visible_child_name(key)

    def _pane(self, name: str, title: str, subtitle: str) -> Gtk.Box:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_start(4)
        box.set_margin_end(6)
        box.set_margin_bottom(16)
        box.append(make_label(title, "ps-hero-title"))
        box.append(make_label(subtitle, "ps-muted", wrap=True))
        scroll.set_child(box)
        self.stack.add_named(scroll, name)
        return box

    # -------------------------------------------------------------- CPU
    def _build_cpu(self) -> None:
        box = self._pane("cpu", "CPU", "Total load, dynamic P/E per-core bars, clocks, load average & Intel EPP.")
        card = make_card("ps-card-flat", spacing=6)
        self.cpu_chart = SparkChart("Total Utilization", accent=self._accent, unit="%", height=188)
        card.append(self.cpu_chart)
        box.append(card)

        cores_card = make_card("ps-card-flat", spacing=6)
        self.cpu_cores = CpuCoreBars(height=196)
        cores_card.append(self.cpu_cores)
        box.append(cores_card)

        stats = make_card("ps-card-flat", spacing=10)
        stats.append(make_label("CPU DETAILS & POLICY", "ps-section-title"))
        grid = Gtk.Grid(column_spacing=24, row_spacing=10)
        grid.set_column_homogeneous(True)
        self._cpu_kv = {
            "freq": _kv_cell(grid, "CLOCK (AVG / MAX)", 0, 0),
            "topology": _kv_cell(grid, "CORES / THREADS", 1, 0),
            "driver": _kv_cell(grid, "SCALING DRIVER", 0, 1),
            "governor": _kv_cell(grid, "GOVERNOR", 1, 1),
            "epp": _kv_cell(grid, "ENERGY PREFERENCE (EPP)", 0, 2),
            "loadavg": _kv_cell(grid, "LOAD AVG (1 / 5 / 15m)", 1, 2),
            "uptime": _kv_cell(grid, "UPTIME / PROCESSES", 0, 3),
            "model": _kv_cell(grid, "MODEL", 1, 3),
        }
        stats.append(grid)
        box.append(stats)

    # -------------------------------------------------------------- Memory / Virtual / Swap / ZRAM
    def _build_memory(self) -> None:
        box = self._pane("memory", "Memory & Virtual", "Physical RAM, page cache, committed virtual memory, swap & ZRAM.")

        # 3 Circular LED gauges for RAM, ZRAM, and Swap
        gauges_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        gauges_grid.set_column_homogeneous(True)
        self.mem_gauge_ram = CircularGauge("RAM", "%", accent="#a78bfa", size=146)
        self.mem_gauge_zram = CircularGauge("ZRAM", "%", accent="#00b0c8", size=146)
        self.mem_gauge_swap = CircularGauge("SWAP", "%", accent="#fb923c", size=146)
        for idx, gauge in enumerate((self.mem_gauge_ram, self.mem_gauge_zram, self.mem_gauge_swap)):
            gc = make_card("ps-card-flat", spacing=4)
            gauge.set_halign(Gtk.Align.CENTER)
            gauge.set_valign(Gtk.Align.CENTER)
            gc.append(gauge)
            gauges_grid.attach(gc, idx, 0, 1, 1)
        box.append(gauges_grid)

        card = make_card("ps-card-flat", spacing=6)
        mem_flt_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mem_flt_lbl = make_label("FILTER", "ps-kv-label")
        mem_flt_lbl.set_hexpand(True)
        mem_flt_row.append(mem_flt_lbl)
        self._mem_filter_btns: dict[str, Gtk.Button] = {}
        for mkey, mlabel in (("both", "RAM + Swap"), ("ram", "RAM"), ("swap", "Swap")):
            mb = Gtk.Button(label=mlabel)
            mb.add_css_class("ps-btn-chip")
            if mkey == "both":
                mb.add_css_class("active")
            mb.connect("clicked", lambda _b, k=mkey: self._select_mem_filter(k))
            mem_flt_row.append(mb)
            self._mem_filter_btns[mkey] = mb
        card.append(mem_flt_row)
        self.mem_chart = SparkChart(
            "Memory Usage",
            accent="#a78bfa",
            secondary_accent="#fb923c",
            primary_label="RAM",
            secondary_label="Swap",
            unit="%",
            height=188,
        )
        card.append(self.mem_chart)
        box.append(card)

        stats = make_card("ps-card-flat", spacing=10)
        stats.append(make_label("RAM & VIRTUAL BREAKDOWN", "ps-section-title"))
        grid = Gtk.Grid(column_spacing=24, row_spacing=10)
        grid.set_column_homogeneous(True)
        self._mem_kv = {
            "used": _kv_cell(grid, "RAM USED", 0, 0),
            "avail": _kv_cell(grid, "AVAILABLE", 1, 0),
            "total": _kv_cell(grid, "TOTAL RAM", 2, 0),
            "cached": _kv_cell(grid, "PAGE CACHE", 0, 1),
            "buffers": _kv_cell(grid, "BUFFERS", 1, 1),
            "reclaim": _kv_cell(grid, "RECLAIMABLE", 2, 1),
            "shmem": _kv_cell(grid, "SHARED (SHMEM)", 0, 2),
            "dirty": _kv_cell(grid, "DIRTY PAGES", 1, 2),
            "committed": _kv_cell(grid, "COMMITTED (VIRTUAL)", 2, 2),
        }
        stats.append(grid)
        box.append(stats)

        swap_card = make_card("ps-card-flat", spacing=10)
        swap_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        st = make_label("SWAP & ZRAM", "ps-section-title")
        st.set_hexpand(True)
        self.swap_summary_lbl = make_label("—", "ps-kv-value")
        swap_hdr.append(st)
        swap_hdr.append(self.swap_summary_lbl)
        swap_card.append(swap_hdr)
        self.swaps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        swap_card.append(self.swaps_box)
        box.append(swap_card)

    # -------------------------------------------------------------- All GPUs
    def _build_gpu(self) -> None:
        box = self._pane("gpu", "GPU", "All detected DRM GPUs (Intel iGPU & NVIDIA dGPU — never wakes a suspended dGPU).")
        self.gpu_gauges_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        self.gpu_gauges_grid.set_column_homogeneous(True)
        box.append(self.gpu_gauges_grid)

        card = make_card("ps-card-flat", spacing=6)
        self.gpu_chart = SparkChart(
            "GPU Utilization",
            accent="#22c55e",
            secondary_accent="#38bdf8",
            primary_label="NVIDIA",
            secondary_label="Intel",
            unit="%",
            height=195,
        )
        card.append(self.gpu_chart)
        box.append(card)

        self.gpus_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.gpus_box)

    # -------------------------------------------------------------- Network
    def _build_network(self) -> None:
        box = self._pane("network", "Network", "Combined throughput and live per-interface statistics.")
        card = make_card("ps-card-flat", spacing=6)
        self.net_chart = SparkChart(
            "Throughput",
            accent=self._accent,
            secondary_accent="#f43f5e",
            primary_label="RX",
            secondary_label="TX",
            auto_scale=True,
            unit="KiB/s",
            height=205,
        )
        card.append(self.net_chart)
        box.append(card)

        tot_card = make_card("ps-card-flat", spacing=10)
        tot_card.append(make_label("COMBINED RATES", "ps-section-title"))
        ng = Gtk.Grid(column_spacing=24, row_spacing=6)
        ng.set_column_homogeneous(True)
        self._net_kv = {
            "rx": _kv_cell(ng, "DOWNLOAD (RX)", 0, 0),
            "tx": _kv_cell(ng, "UPLOAD (TX)", 1, 0),
        }
        tot_card.append(ng)
        box.append(tot_card)

        self.ifaces_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.append(self.ifaces_box)

    # -------------------------------------------------------------- Storage
    def _build_storage(self) -> None:
        box = self._pane("storage", "Storage", "Physical & removable USB drives, live I/O throughput, and mounted partitions.")
        self.storage_gauges_flow = Gtk.FlowBox()
        self.storage_gauges_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.storage_gauges_flow.set_row_spacing(12)
        self.storage_gauges_flow.set_column_spacing(12)
        self.storage_gauges_flow.set_max_children_per_line(4)
        self.storage_gauges_flow.set_homogeneous(True)
        box.append(self.storage_gauges_flow)

        io_card = make_card("ps-card-flat", spacing=6)
        self.disk_io_chart = SparkChart(
            "Disk I/O",
            accent="#4ade80",
            secondary_accent="#00b0c8",
            primary_label="Read",
            secondary_label="Write",
            auto_scale=True,
            unit="KiB/s",
            height=190,
        )
        io_card.append(self.disk_io_chart)
        box.append(io_card)

        disks_card = make_card("ps-card-flat", spacing=10)
        disks_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        disks_title = make_label("PHYSICAL & REMOVABLE DRIVES (CLICK TO FILTER CHART)", "ps-section-title")
        disks_title.set_hexpand(True)
        self.all_disks_btn = Gtk.Button(label="All Drives")
        self.all_disks_btn.add_css_class("ps-btn-chip")
        self.all_disks_btn.add_css_class("active")
        self.all_disks_btn.connect("clicked", lambda _b: self._select_disk(None))
        disks_hdr.append(disks_title)
        disks_hdr.append(self.all_disks_btn)
        disks_card.append(disks_hdr)
        self.disks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        disks_card.append(self.disks_box)
        box.append(disks_card)

        mnt_card = make_card("ps-card-flat", spacing=10)
        mnt_card.append(make_label("MOUNTED FILESYSTEMS", "ps-section-title"))
        self.mounts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        mnt_card.append(self.mounts_box)
        box.append(mnt_card)

    # -------------------------------------------------------------- Thermals
    def _build_thermals(self) -> None:
        box = self._pane("thermals", "Thermals", "Live EC and hwmon temperature sensors and peak thermal history.")
        self.alert_card = make_card("ps-card-ok", spacing=4)
        self.alert_label = make_label("Thermal status normal (warning at 85 °C, clears ≤ 80 °C)", "")
        self.alert_card.append(self.alert_label)
        box.append(self.alert_card)

        self.temp_grid = Gtk.FlowBox()
        self.temp_grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.temp_grid.set_row_spacing(12)
        self.temp_grid.set_column_spacing(12)
        self.temp_grid.set_max_children_per_line(3)
        self.temp_grid.set_homogeneous(True)
        self.temp_empty = make_label("Waiting for temperature sensors…", "ps-muted")
        box.append(self.temp_empty)
        box.append(self.temp_grid)

        tc = make_card("ps-card-flat")
        self.temp_chart = SparkChart("Hottest Sensor", accent="#f43f5e", min_val=20, max_val=105, unit="°C", height=188)
        tc.append(self.temp_chart)
        box.append(tc)

        hw_card = make_card("ps-card-flat", spacing=10)
        hw_card.append(make_label("ALL HWMON SENSORS", "ps-section-title"))
        self.hwmon_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hw_card.append(self.hwmon_box)
        box.append(hw_card)

    def _ensure_temp_card(self, name: str) -> tuple[FacetedCard, Gtk.Label, CircularGauge]:
        if name not in self._temp_cards:
            title = name.replace("_", " ").upper()
            card = FacetedCard(
                title, accent=self._accent, simple=True, spacing=8,
                orientation=Gtk.Orientation.HORIZONTAL,
            )
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            left.set_valign(Gtk.Align.CENTER)
            left.set_hexpand(True)
            readout = make_label("—°", "ps-big-readout")
            left.append(readout)
            left.append(make_label("CELSIUS", "ps-muted"))
            gauge = CircularGauge(
                "", "°C", min_val=20, max_val=105, warn_frac=0.68, crit_frac=0.82,
                size=80, show_center_text=False,
            )
            gauge.set_accent(self._accent)
            gauge.set_valign(Gtk.Align.CENTER)
            card.content.append(left)
            card.content.append(gauge)
            self.temp_grid.append(card)
            self._temp_cards[name] = (card, readout, gauge)
        return self._temp_cards[name]

    def _sync_gpu_gauges(self, gpus: list[dict[str, Any]]) -> None:
        keys = [g.get("card", f"gpu{i}") for i, g in enumerate(gpus)]
        if keys != self._gpu_gauge_order:
            while (child := self.gpu_gauges_grid.get_first_child()) is not None:
                self.gpu_gauges_grid.remove(child)
            self._gpu_gauges.clear()
            self._gpu_gauge_order = list(keys)
            for idx, g in enumerate(gpus):
                key = keys[idx]
                vendor_id = (g.get("vendor_id") or "").lower()
                accent = "#4ade80" if vendor_id == "0x10de" else "#fb923c" if vendor_id == "0x1002" else "#38bdf8"
                title = f"{g.get('vendor') or 'GPU'} ({g.get('driver') or key})"
                gc = make_card("ps-card-flat", spacing=4)
                gauge = CircularGauge(title[:16], "%", accent=accent, size=148)
                gauge.set_halign(Gtk.Align.CENTER)
                gauge.set_valign(Gtk.Align.CENTER)
                gc.append(gauge)
                self.gpu_gauges_grid.attach(gc, idx, 0, 1, 1)
                self._gpu_gauges[key] = (gc, gauge)
        for i, g in enumerate(gpus):
            key = keys[i]
            _, gauge = self._gpu_gauges[key]
            util = g.get("utilization_percent")
            rt = g.get("runtime_status", "")
            clk = g.get("clock_mhz")
            if util is not None:
                sub = f"{clk:.0f} MHz" if clk is not None else (g.get("card") or "")
                gauge.set_value(float(util), sub)
            elif rt == "suspended":
                gauge.set_value(None, "SUSPENDED")
            elif clk is not None:
                gauge.set_value(None, f"{clk:.0f} MHz")
            else:
                gauge.set_value(None, g.get("driver") or "No load sensor")

    def _sync_storage_gauges(self, mounts: list[dict[str, Any]]) -> None:
        keys = [m["mount"] for m in mounts]
        if keys != self._storage_gauge_order:
            while (child := self.storage_gauges_flow.get_first_child()) is not None:
                self.storage_gauges_flow.remove(child)
            self._storage_gauges.clear()
            self._storage_gauge_order = list(keys)
            for m in mounts:
                key = m["mount"]
                label = "ROOT (/)" if key == "/" else key.rstrip("/").rsplit("/", 1)[-1]
                if len(label) > 14:
                    label = label[:13] + "…"
                accent = "#fb923c" if m.get("removable") else "#4ade80"
                gc = make_card("ps-card-flat", spacing=4)
                gauge = CircularGauge(label, "%", accent=accent, size=128)
                gauge.set_halign(Gtk.Align.CENTER)
                gauge.set_valign(Gtk.Align.CENTER)
                gc.append(gauge)
                self.storage_gauges_flow.append(gc)
                self._storage_gauges[key] = (gc, gauge)
        for m in mounts:
            _, gauge = self._storage_gauges[m["mount"]]
            sub = f"{format_bytes(m['used_bytes'])} / {format_bytes(m['total_bytes'])}"
            if m.get("removable"):
                sub = f"USB · {format_bytes(m['used_bytes'])}"
            gauge.set_value(float(m["used_percent"]), sub)

    def _select_mem_filter(self, key: str) -> None:
        self._mem_filter = key
        for k, b in self._mem_filter_btns.items():
            (b.add_css_class if k == key else b.remove_css_class)("active")
        self._update_mem_chart()

    def _update_mem_chart(self) -> None:
        if self._mem_filter == "ram":
            self.mem_chart.title = "Memory Usage (RAM)"
            self.mem_chart.primary_label = "RAM"
            self.mem_chart.secondary_label = ""
            self.mem_chart.set_data(self._mem_hist, secondary=None)
        elif self._mem_filter == "swap":
            self.mem_chart.title = "Memory Usage (Swap)"
            self.mem_chart.primary_label = "Swap"
            self.mem_chart.secondary_label = ""
            self.mem_chart.accent = "#fb923c"
            self.mem_chart.set_data(self._swap_hist, secondary=None)
            return
        else:
            self.mem_chart.title = "Memory Usage"
            self.mem_chart.primary_label = "RAM"
            self.mem_chart.secondary_label = "Swap"
            self.mem_chart.accent = "#a78bfa"
            self.mem_chart.set_data(self._mem_hist, secondary=self._swap_hist)
            return
        self.mem_chart.accent = "#a78bfa"

    def _select_disk(self, name: str | None) -> None:
        self._selected_disk = name
        self._update_disk_io_chart()
        (self.all_disks_btn.add_css_class if name is None else self.all_disks_btn.remove_css_class)("active")
        for dname, (btn, _rate_lbl) in self._disk_btns.items():
            (btn.add_css_class if dname == name else btn.remove_css_class)("active")

    def _sync_disk_buttons(self, disks: list[dict[str, Any]]) -> None:
        names = [d["name"] for d in disks]
        if names != self._disk_btn_order:
            self._disk_btn_order = list(names)
            self._disk_btns.clear()
            _clear_box(self.disks_box)
            if not disks:
                self.disks_box.append(make_label("No block devices detected.", "ps-muted"))
                return
            for d in disks:
                dname = d["name"]
                row_btn = Gtk.Button()
                row_btn.add_css_class("ps-btn-chip")
                row_btn.set_halign(Gtk.Align.FILL)
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                lbl = make_label(f"{dname} · {d['model']}", "ps-kv-value")
                lbl.set_hexpand(True)
                lbl.set_xalign(0.0)
                row.append(lbl)
                if d.get("removable"):
                    badge = "USB / EXT" if d.get("transport") == "usb" else "REMOVABLE"
                    row.append(make_pill(badge, "amber"))
                rate_lbl = make_label("", "ps-muted")
                row.append(rate_lbl)
                row_btn.set_child(row)
                row_btn.connect("clicked", lambda _b, n=dname: self._select_disk(n))
                self.disks_box.append(row_btn)
                self._disk_btns[dname] = (row_btn, rate_lbl)
        for d in disks:
            dname = d["name"]
            if dname in self._disk_btns:
                btn, rate_lbl = self._disk_btns[dname]
                (btn.add_css_class if dname == self._selected_disk else btn.remove_css_class)("active")
                rate_lbl.set_text(
                    f"R {_fmt_rate(d.get('read_bps'))}  ·  W {_fmt_rate(d.get('write_bps'))}  ·  {format_bytes(d.get('size_bytes'))}"
                )

    def _update_disk_io_chart(self) -> None:
        if self._selected_disk is None:
            self.disk_io_chart.title = "Disk I/O (All Drives)"
            self.disk_io_chart.set_data(self._disk_r_hist, secondary=self._disk_w_hist)
        else:
            model = self._disk_model_map.get(self._selected_disk, self._selected_disk)
            self.disk_io_chart.title = f"Disk I/O — {self._selected_disk} ({model})"
            rh = self._per_disk_r_hist.get(self._selected_disk, deque(maxlen=60))
            wh = self._per_disk_w_hist.get(self._selected_disk, deque(maxlen=60))
            self.disk_io_chart.set_data(rh, secondary=wh)
        (self.all_disks_btn.add_css_class if self._selected_disk is None else self.all_disks_btn.remove_css_class)("active")

    # -------------------------------------------------------------- Update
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
        cpu_detail = snap.get("cpu_detail") or {}
        loadavg = snap.get("loadavg") or {}
        mem_d = snap.get("mem_detail") or {}
        gpus = snap.get("gpus_detail") or metrics.get("gpus", [])
        stg = snap.get("storage_detail") or {}
        ifaces = snap.get("net_detail") or []
        hwmon_temps = snap.get("hwmon_temps") or []

        # ---- CPU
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
        avg_f, max_f = cpu_detail.get("avg_freq_mhz"), cpu_detail.get("max_freq_mhz")
        self._cpu_kv["freq"].set_text(
            f"{avg_f:.0f} / {max_f:.0f} MHz" if avg_f is not None and max_f is not None else "—"
        )
        phys, logi = cpu_detail.get("physical_cores"), cpu_detail.get("logical_cpus")
        hyb = " (hybrid P/E)" if cpu_detail.get("is_hybrid") else ""
        self._cpu_kv["topology"].set_text(f"{phys or '?'} cores / {logi or '?'} threads{hyb}")
        self._cpu_kv["driver"].set_text(cpu_detail.get("scaling_driver") or "—")
        self._cpu_kv["governor"].set_text(cpu_detail.get("scaling_governor") or "—")
        self._cpu_kv["epp"].set_text(cpu_detail.get("epp") or "—")
        if loadavg:
            self._cpu_kv["loadavg"].set_text(
                f"{loadavg['load_1m']:.2f} / {loadavg['load_5m']:.2f} / {loadavg['load_15m']:.2f}"
            )
        else:
            self._cpu_kv["loadavg"].set_text("—")
        uptime = metrics.get("uptime_seconds")
        procs = metrics.get("process_count")
        self._cpu_kv["uptime"].set_text(
            f"{f'{uptime / 3600:.2f} h' if uptime is not None else '—'} · {procs if procs is not None else '—'} procs"
        )
        self._cpu_kv["model"].set_text(cpu_detail.get("model_name") or "—")

        # ---- Memory / Virtual / Swap / ZRAM
        mem_pct = mem_d.get("used_percent")
        swap_pct = mem_d.get("swap_percent", 0.0)
        if mem_pct is not None:
            self._mem_hist.append(float(mem_pct))
            self._swap_hist.append(float(swap_pct or 0.0))
            self._row_subs["memory"].set_text(f"{mem_pct:.1f}%")
        else:
            self._row_subs["memory"].set_text("Unavailable")
        self._update_mem_chart()

        ram_sub = (
            f"{format_bytes(mem_d.get('used_bytes'))} / {format_bytes(mem_d.get('total_bytes'))}"
            if mem_d.get("total_bytes") else ""
        )
        self.mem_gauge_ram.set_value(mem_pct, ram_sub)

        zram_info = mem_d.get("zram")
        zram_sw = next((s for s in (mem_d.get("swaps") or []) if "zram" in s["name"]), None)
        if zram_sw and zram_sw["size_bytes"] > 0:
            z_pct = 100.0 * zram_sw["used_bytes"] / zram_sw["size_bytes"]
            z_sub = f"{format_bytes(zram_sw['used_bytes'])} / {format_bytes(zram_sw['size_bytes'])}"
            if zram_info and zram_info.get("ratio"):
                z_sub += f" ({zram_info['ratio']:.1f}×)"
            self.mem_gauge_zram.set_value(z_pct, z_sub)
        elif zram_info:
            self.mem_gauge_zram.set_value(0.0, zram_info.get("algorithm", ""))
        else:
            self.mem_gauge_zram.set_value(None, "Not active")

        st_tot_g, st_used_g = mem_d.get("swap_total_bytes"), mem_d.get("swap_used_bytes")
        swap_sub = f"{format_bytes(st_used_g)} / {format_bytes(st_tot_g)}" if st_tot_g else "No swap"
        self.mem_gauge_swap.set_value(swap_pct if st_tot_g else None, swap_sub)
        self._mem_kv["used"].set_text(format_bytes(mem_d.get("used_bytes")))
        self._mem_kv["avail"].set_text(format_bytes(mem_d.get("available_bytes")))
        self._mem_kv["total"].set_text(format_bytes(mem_d.get("total_bytes")))
        self._mem_kv["cached"].set_text(format_bytes(mem_d.get("cached_bytes")))
        self._mem_kv["buffers"].set_text(format_bytes(mem_d.get("buffers_bytes")))
        self._mem_kv["reclaim"].set_text(format_bytes(mem_d.get("reclaimable_bytes")))
        self._mem_kv["shmem"].set_text(format_bytes(mem_d.get("shmem_bytes")))
        self._mem_kv["dirty"].set_text(format_bytes(mem_d.get("dirty_bytes")))
        self._mem_kv["committed"].set_text(format_bytes(mem_d.get("committed_bytes")))

        st_tot, st_used = mem_d.get("swap_total_bytes"), mem_d.get("swap_used_bytes")
        self.swap_summary_lbl.set_text(
            f"{format_bytes(st_used)} / {format_bytes(st_tot)} ({swap_pct:.1f}%)" if st_tot else "No swap"
        )
        _clear_box(self.swaps_box)
        for sw in mem_d.get("swaps") or []:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            lbl = make_label(f"{sw['name']} ({sw['type']}, prio {sw['priority']})", "ps-kv-value")
            lbl.set_hexpand(True)
            row.append(lbl)
            row.append(make_label(
                f"{format_bytes(sw['used_bytes'])} / {format_bytes(sw['size_bytes'])}",
                "ps-muted",
            ))
            self.swaps_box.append(row)
        zram = mem_d.get("zram")
        if zram:
            div = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            div.add_css_class("ps-divider")
            self.swaps_box.append(div)
            zrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            zrow.append(make_pill(f"ZRAM · {zram['algorithm'].upper()}", "cyan"))
            ratio_s = f" · ratio {zram['ratio']:.2f}×" if zram.get("ratio") else ""
            zrow.append(make_label(
                f"Orig {format_bytes(zram.get('orig_bytes'))} → "
                f"Compr {format_bytes(zram.get('compr_bytes'))}{ratio_s}",
                "ps-kv-value",
            ))
            self.swaps_box.append(zrow)

        # ---- All GPUs
        self._sync_gpu_gauges(gpus)
        _clear_box(self.gpus_box)
        nv_util = next(
            (g["utilization_percent"] for g in gpus
             if (g.get("vendor_id") == "0x10de" or g.get("driver") == "nvidia")
             and g.get("utilization_percent") is not None),
            None,
        )
        intel_util = next(
            (g["utilization_percent"] for g in gpus
             if (g.get("vendor_id") == "0x8086" or g.get("driver") in ("i915", "xe"))
             and g.get("utilization_percent") is not None),
            None,
        )
        active_utils = [float(g["utilization_percent"]) for g in gpus if g.get("utilization_percent") is not None]
        if nv_util is not None:
            self._gpu_hist.append(float(nv_util))
        elif gpus and intel_util is None and active_utils:
            self._gpu_hist.append(active_utils[0])
        if intel_util is not None:
            self._gpu_igpu_hist.append(float(intel_util))
        if active_utils:
            self._row_subs["gpu"].set_text(f"{max(active_utils):.0f}% · {len(gpus)} GPU")
        else:
            self._row_subs["gpu"].set_text(f"{len(gpus)} detected" if gpus else "Unavailable")
        self.gpu_chart.set_data(
            self._gpu_hist,
            secondary=self._gpu_igpu_hist if self._gpu_igpu_hist else None,
        )

        for g in gpus:
            gcard = make_card("ps-card-flat", spacing=10)
            ghdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            gtitle = make_label(g.get("name") or g.get("card", "GPU"), "ps-section-title")
            gtitle.set_hexpand(True)
            rt = g.get("runtime_status", "unknown")
            ghdr.append(gtitle)
            ghdr.append(make_pill(f"{g.get('driver') or 'n/a'}", "cyan"))
            ghdr.append(make_pill(rt.upper(), "green" if rt == "active" else "muted"))
            gcard.append(ghdr)

            gg = Gtk.Grid(column_spacing=24, row_spacing=8)
            gg.set_column_homogeneous(True)
            util = g.get("utilization_percent")
            _kv_cell(gg, "UTILIZATION", 0, 0).set_text(f"{util:.0f}%" if util is not None else "—")
            vu, vt = g.get("vram_used_bytes"), g.get("vram_total_bytes")
            _kv_cell(gg, "VRAM", 1, 0).set_text(
                f"{format_bytes(vu)} / {format_bytes(vt)}" if vt else "Shared / n/a"
            )
            clk = g.get("clock_mhz")
            mclk = g.get("max_clock_mhz")
            clk_s = (
                f"{clk:.0f} / {mclk:.0f} MHz" if clk is not None and mclk is not None
                else f"{clk:.0f} MHz" if clk is not None else "—"
            )
            _kv_cell(gg, "CORE CLOCK", 2, 0).set_text(clk_s)
            tc = g.get("temp_c")
            _kv_cell(gg, "TEMPERATURE", 0, 1).set_text(f"{tc:.0f} °C" if tc is not None else "—")
            pw = g.get("power_watts")
            _kv_cell(gg, "POWER", 1, 1).set_text(f"{pw:.1f} W" if pw is not None else "—")
            mc = g.get("mem_clock_mhz")
            _kv_cell(gg, "MEM CLOCK", 2, 1).set_text(f"{mc:.0f} MHz" if mc is not None else "—")
            gcard.append(gg)
            self.gpus_box.append(gcard)

        if not gpus:
            c = make_card("ps-card-flat")
            c.append(make_label("No DRM GPU devices detected.", "ps-muted"))
            self.gpus_box.append(c)

        # ---- Network
        net = metrics.get("network", {})
        rx, tx = net.get("rx_bytes_per_second"), net.get("tx_bytes_per_second")
        if rx is not None and tx is not None:
            self._rx_hist.append(float(rx) / 1024.0)
            self._tx_hist.append(float(tx) / 1024.0)
            self._row_subs["network"].set_text(f"↓ {format_bytes(int(rx))}/s")
            self._net_kv["rx"].set_text(f"{format_bytes(int(rx))}/s")
            self._net_kv["tx"].set_text(f"{format_bytes(int(tx))}/s")
        else:
            self._row_subs["network"].set_text("Sampling…")
        self.net_chart.set_data(self._rx_hist, secondary=self._tx_hist, accent=self._accent)

        _clear_box(self.ifaces_box)
        if not ifaces:
            c = make_card("ps-card-flat")
            c.append(make_label("No active non-loopback interfaces.", "ps-muted"))
            self.ifaces_box.append(c)
        for iface in ifaces:
            ic = make_card("ps-card-flat", spacing=8)
            ih = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            inm = make_label(iface["name"], "ps-section-title")
            inm.set_hexpand(True)
            ih.append(inm)
            if iface.get("signal_dbm") is not None:
                ih.append(make_pill(f"{iface['signal_dbm']} dBm", "cyan"))
            st = iface.get("state", "unknown")
            ih.append(make_pill(st.upper(), "green" if st == "up" else "muted"))
            ic.append(ih)
            ig = Gtk.Grid(column_spacing=20, row_spacing=4)
            ig.set_column_homogeneous(True)
            _kv_cell(ig, "RX RATE", 0, 0).set_text(_fmt_rate(iface.get("rx_bps")))
            _kv_cell(ig, "TX RATE", 1, 0).set_text(_fmt_rate(iface.get("tx_bps")))
            _kv_cell(ig, "TOTAL RX", 2, 0).set_text(format_bytes(iface.get("rx_bytes")))
            _kv_cell(ig, "TOTAL TX", 3, 0).set_text(format_bytes(iface.get("tx_bytes")))
            ic.append(ig)
            self.ifaces_box.append(ic)

        # ---- Storage
        mounts = stg.get("mounts") or []
        self._sync_storage_gauges(mounts)
        rbps, wbps = stg.get("read_bps"), stg.get("write_bps")
        if rbps is not None and wbps is not None:
            self._disk_r_hist.append(float(rbps) / 1024.0)
            self._disk_w_hist.append(float(wbps) / 1024.0)

        disks = stg.get("disks") or []
        live_names = {d["name"] for d in disks}
        self._disk_model_map = {d["name"]: str(d.get("model") or d["name"]) for d in disks}
        for d in disks:
            dname = d["name"]
            rh = self._per_disk_r_hist.setdefault(dname, deque(maxlen=60))
            wh = self._per_disk_w_hist.setdefault(dname, deque(maxlen=60))
            dr, dw = d.get("read_bps"), d.get("write_bps")
            if dr is not None and dw is not None:
                rh.append(float(dr) / 1024.0)
                wh.append(float(dw) / 1024.0)
        for stale in list(self._per_disk_r_hist.keys()):
            if stale not in live_names:
                self._per_disk_r_hist.pop(stale, None)
                self._per_disk_w_hist.pop(stale, None)
        if self._selected_disk is not None and self._selected_disk not in live_names:
            self._selected_disk = None
        self._update_disk_io_chart()
        self._sync_disk_buttons(disks)

        _clear_box(self.mounts_box)
        if mounts:
            rem_count = sum(1 for m in mounts if m.get("removable"))
            extra = f" · +{rem_count} ext" if rem_count else ""
            self._row_subs["storage"].set_text(f"{mounts[0]['used_percent']:.1f}% ({mounts[0]['mount']}){extra}")
        else:
            self._row_subs["storage"].set_text("Unavailable")
        for m in mounts:
            mcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            mh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ml = make_label(f"{m['mount']}  ({m['source']} · {m['fstype']})", "ps-kv-value")
            ml.set_hexpand(True)
            mh.append(ml)
            if m.get("removable"):
                mh.append(make_pill("USB / EXT", "amber"))
            mh.append(make_label(
                f"{format_bytes(m['used_bytes'])} / {format_bytes(m['total_bytes'])} ({m['used_percent']:.1f}%)",
                "ps-muted",
            ))
            pbar = Gtk.ProgressBar()
            pbar.set_fraction(max(0.0, min(1.0, m["used_percent"] / 100.0)))
            mcol.append(mh)
            mcol.append(pbar)
            self.mounts_box.append(mcol)

        # ---- Thermals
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

        display_temps: dict[str, float | int] = dict(temps)
        ram_vals = [float(s["temp_c"]) for s in hwmon_temps if s.get("chip") == "spd5118"]
        if ram_vals:
            display_temps["ram"] = round(max(ram_vals))
        for s in hwmon_temps:
            chip = s.get("chip", "")
            lbl = str(s.get("label", ""))
            tc = s.get("temp_c")
            if tc is None:
                continue
            if chip == "iwlwifi_1":
                display_temps["wi-fi"] = round(float(tc))
            elif chip == "coretemp" and lbl.startswith("Peak Core"):
                display_temps["cpu_peak"] = round(float(tc))
            elif chip == "nvme" and lbl == "Sensor 1":
                display_temps["nvme_2"] = round(float(tc))

        self.temp_empty.set_visible(not bool(display_temps))
        for name, val in display_temps.items():
            _card, readout, gauge = self._ensure_temp_card(name)
            readout.set_text(f"{val}°")
            gauge.set_value(float(val))

        _clear_box(self.hwmon_box)
        if not hwmon_temps:
            self.hwmon_box.append(make_label("No hwmon sensors exposed.", "ps-muted"))
        else:
            hg = Gtk.Grid(column_spacing=24, row_spacing=6)
            hg.set_column_homogeneous(True)
            for i, s in enumerate(hwmon_temps):
                col = i % 2
                row = i // 2
                rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                k = make_label(f"{s['chip']} · {s['label']}", "ps-kv-label")
                k.set_hexpand(True)
                v = make_label(f"{s['temp_c']:.1f} °C", "ps-kv-value", xalign=1.0)
                rbox.append(k)
                rbox.append(v)
                hg.attach(rbox, col, row, 1, 1)
            self.hwmon_box.append(hg)
