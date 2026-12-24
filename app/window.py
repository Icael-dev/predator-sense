# SPDX-License-Identifier: GPL-2.0-only
"""Main libadwaita window styled with a refined, airy PredatorSense layout."""
from __future__ import annotations

import threading
from typing import Any, Callable

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, GLib, Gtk

from app.button import probe_button_status
from app.data import (
    POWER_LABELS,
    CpuTelemetryTracker,
    NetworkDetailsTracker,
    PredatorSenseClient,
    StorageTracker,
    SystemMonitor,
    ThermalAlert,
    collect_capabilities,
    collect_doctor,
    collect_snapshot,
    detect_power_managers,
    format_doctor,
    read_app_version,
    read_bg_log,
)
from app.pages.battery import BatteryPage
from app.pages.dashboard import DashboardPage
from app.pages.diagnostics import DiagnosticsPage
from app.pages.fans import FansPage
from app.pages.gamesync import GameSyncPage
from app.pages.info import SystemInfoPage
from app.pages.lighting import LightingPage
from app.pages.performance import PerformancePage
from app.pages.power import PowerPage
from app.theme import accent_hex_for, build_css
from app.widgets import PredatorSensePanel, PredatorTopBanner, make_label

NAV_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    ("MONITORING", (
        ("dashboard",   "Dashboard",   "view-grid-symbolic"),
        ("performance", "Performance", "utilities-system-monitor-symbolic"),
    )),
    ("CONTROL", (
        ("lighting",    "Lighting",    "display-brightness-symbolic"),
        ("power",       "Power",       "power-profile-performance-symbolic"),
        ("fans",        "Fans",        "weather-windy-symbolic"),
        ("battery",     "Battery",     "battery-level-80-symbolic"),
        ("gamesync",    "Game Sync",   "applications-games-symbolic"),
    )),
    ("SYSTEM", (
        ("info",        "System Info", "computer-symbolic"),
        ("diagnostics", "Diagnostics", "dialog-information-symbolic"),
    )),
)
NAV_ITEMS = tuple(item for _grp, items in NAV_GROUPS for item in items)


class PredatorSenseWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app)
        self.version = read_app_version()
        self.set_title("PredatorSense")
        self.set_resizable(True)
        self.set_size_request(1020, 740)
        self.set_default_size(1020, 740)
        self.add_css_class("ps-window")

        self._destroyed = False
        self._busy = False
        self._active_profile: str | None = None
        self._css_provider: Gtk.CssProvider | None = None
        self._monitor_lock = threading.Lock()
        self.monitor = SystemMonitor()
        self.cpu_tracker = CpuTelemetryTracker()
        self.storage_tracker = StorageTracker()
        self.net_tracker = NetworkDetailsTracker()
        self.thermal_alert = ThermalAlert()
        self.connect("destroy", self._on_destroy)

        try:
            self.client: PredatorSenseClient | None = PredatorSenseClient()
            self.device_name = self.client.device_name()
        except RuntimeError:
            self.client = None
            self.device_name = "Monitoring only"

        self._init_css()
        self._build_ui()

        self._poll_telemetry()
        self._poll_diagnostics()
        GLib.timeout_add_seconds(2, self._poll_telemetry)
        GLib.timeout_add_seconds(12, self._poll_diagnostics)

    def _init_css(self) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        self._css_provider = Gtk.CssProvider()
        self._css_provider.load_from_data(build_css(None).encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display, self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _apply_accent(self, profile: str | None) -> None:
        key = profile or "default"
        if key == self._active_profile:
            return
        self._active_profile = key
        if self._css_provider is not None:
            self._css_provider.load_from_data(build_css(key).encode("utf-8"))
        hex_color = accent_hex_for(key)
        from app.widgets import set_global_card_accent
        set_global_card_accent(hex_color)
        self.top_banner.set_accent(hex_color)
        self.main_panel.set_accent(hex_color)
        for page in (
            self.page_dashboard,
            self.page_performance,
            self.page_lighting,
            self.page_power,
            self.page_fans,
            self.page_battery,
            self.page_gamesync,
            self.page_info,
            self.page_diagnostics,
        ):
            page.set_accent(hex_color)

    def _build_ui(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        split = Adw.NavigationSplitView()
        split.set_min_sidebar_width(214)
        split.set_max_sidebar_width(236)
        self.toast_overlay.set_child(split)

        # ---- Sidebar
        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar_box.add_css_class("ps-sidebar")

        brand_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        brand_box.add_css_class("ps-sidebar-header")
        logo_path = next(
            (
                p for p in (
                    __import__("pathlib").Path(__file__).resolve().parent.parent / "assets" / "predator-emblem.png",
                    __import__("pathlib").Path("/usr/local/share/predatorsense/assets/predator-emblem.png"),
                    __import__("pathlib").Path("/usr/share/predatorsense/assets/predator-emblem.png"),
                )
                if p.is_file()
            ),
            None,
        )
        if logo_path is not None:
            brand_pic = Gtk.Image.new_from_file(str(logo_path))
            brand_pic.set_pixel_size(42)
            brand_pic.set_halign(Gtk.Align.CENTER)
            brand_pic.set_valign(Gtk.Align.CENTER)
            brand_box.append(brand_pic)
        else:
            brand_box.append(make_label("PREDATOR", "ps-brand-bar", xalign=0.5))
        sidebar_box.append(brand_box)

        self.nav_list = Gtk.ListBox()
        self.nav_list.add_css_class("ps-nav-list")
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.connect("row-selected", self._on_nav_selected)

        first_selectable = None
        self._nav_items: dict[str, Any] = {}
        for group_label, items in NAV_GROUPS:
            hdr_row = Gtk.ListBoxRow()
            hdr_row.add_css_class("ps-nav-header-row")
            hdr_row.set_selectable(False)
            hdr_row.set_activatable(False)
            hdr_row.set_can_target(False)
            hdr_lbl = make_label(group_label, "ps-nav-section")
            hdr_row.set_child(hdr_lbl)
            self.nav_list.append(hdr_row)
            for key, title, icon_name in items:
                row = Gtk.ListBoxRow()
                row._ps_key = key  # type: ignore[attr-defined]
                line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
                icon = Gtk.Image.new_from_icon_name(icon_name)
                icon.set_pixel_size(15)
                line.append(icon)
                line.append(make_label(title))
                from app.widgets import ChamferedNavItem
                item = ChamferedNavItem(line, cut=7.0)
                row.set_child(item)
                self._nav_items[key] = item
                self.nav_list.append(row)
                if first_selectable is None:
                    first_selectable = row
        nav_scroll = Gtk.ScrolledWindow()
        nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        nav_scroll.set_vexpand(True)
        nav_scroll.set_child(self.nav_list)
        sidebar_box.append(nav_scroll)

        from app.widgets import make_card
        footer = make_card("ps-sidebar-footer", spacing=2)
        footer.set_vexpand(False)
        footer.set_valign(Gtk.Align.END)
        if self.client is not None:
            status_lbl = make_label("● Module active", "ps-status-dot-ok")
        else:
            status_lbl = make_label("● Monitoring only", "ps-status-dot-warn")
        footer.append(status_lbl)
        self.sidebar_live_lbl = make_label("—", "ps-kv-value")
        footer.append(self.sidebar_live_lbl)
        div = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        div.add_css_class("ps-divider")
        footer.append(div)
        footer.append(make_label(self.device_name, "ps-muted", wrap=True))
        footer.append(make_label(f"v{self.version} · Arch Linux", "ps-muted"))
        footer.append(make_label("by @Icael-dev", "ps-muted"))
        sidebar_box.append(footer)

        self._first_nav_row = first_selectable
        split.set_sidebar(Adw.NavigationPage.new(sidebar_box, "PredatorSense"))

        # ---- Single sleek predator-sense1 Top Banner + Notched Cyan Content Panel
        content_toolbar = Adw.ToolbarView()

        handle = Gtk.WindowHandle()
        self.top_banner = PredatorTopBanner(accent=accent_hex_for(None))
        refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_btn.add_css_class("ps-top-icon")
        refresh_btn.set_tooltip_text("Refresh telemetry")
        refresh_btn.connect("clicked", self._on_refresh_clicked)
        self.top_banner.right_box.append(refresh_btn)
        win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
        self.top_banner.right_box.append(win_controls)
        handle.set_child(self.top_banner)
        content_toolbar.add_top_bar(handle)

        self.main_panel = PredatorSensePanel(accent=accent_hex_for(None))
        self.main_panel.set_margin_top(6)
        self.main_panel.set_margin_bottom(12)
        self.main_panel.set_margin_start(6)
        self.main_panel.set_margin_end(14)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        self.page_dashboard = DashboardPage(
            on_set_profile=(
                (lambda p: self._run_action(f"profile {p}", lambda: self.client.set_power_profile(p)))
                if self.client else None
            ),
            on_run_action=self._run_local_action,
        )
        self.page_performance = PerformancePage()
        self.page_lighting = LightingPage(self.client, self._run_action, self._toast)
        self.page_power = PowerPage(self.client, self._run_action)
        self.page_fans = FansPage(
            on_set_profile=(
                (lambda p: self._run_action(f"profile {p}", lambda: self.client.set_power_profile(p)))
                if self.client else None
            ),
            on_run_action=self._run_local_action,
        )
        self.page_battery = BatteryPage(self.client, self._run_action, self)
        self.page_gamesync = GameSyncPage(self.client, self._run_action)
        self.page_info = SystemInfoPage(self._poll_diagnostics)
        self.page_diagnostics = DiagnosticsPage(
            self._poll_diagnostics,
            on_stop_worker=(
                (lambda: self._run_action("stop worker", self.client.bg_stop))
                if self.client else None
            ),
        )

        self.stack.add_named(self.page_dashboard, "dashboard")
        self.stack.add_named(self.page_performance, "performance")
        self.stack.add_named(self.page_lighting, "lighting")
        self.stack.add_named(self.page_power, "power")
        self.stack.add_named(self.page_fans, "fans")
        self.stack.add_named(self.page_battery, "battery")
        self.stack.add_named(self.page_gamesync, "gamesync")
        self.stack.add_named(self.page_info, "info")
        self.stack.add_named(self.page_diagnostics, "diagnostics")

        self.main_panel.content.append(self.stack)
        content_toolbar.set_content(self.main_panel)
        split.set_content(Adw.NavigationPage.new(content_toolbar, "Control Center"))

        if self._first_nav_row is not None:
            self.nav_list.select_row(self._first_nav_row)

    def _on_destroy(self, _w) -> None:
        self._destroyed = True

    def _on_nav_selected(self, _lb, row) -> None:
        if row is None or not hasattr(row, "_ps_key"):
            return
        key = row._ps_key
        for k, item in getattr(self, "_nav_items", {}).items():
            item.set_selected(k == key)
        self.stack.set_visible_child_name(key)
        title = next((t for k, t, _ in NAV_ITEMS if k == key), key.title())
        self.top_banner.set_page_title(title)
        self.set_title(f"PredatorSense — {title}")
        if key in ("info", "diagnostics"):
            self._poll_diagnostics()

    def _on_refresh_clicked(self, _btn) -> None:
        self._poll_telemetry()
        if self.stack.get_visible_child_name() in ("info", "diagnostics"):
            self._poll_diagnostics()

    def _toast(self, message: str) -> None:
        if self._destroyed:
            return
        toast = Adw.Toast.new(message[:160])
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _run_local_action(self, title: str, operation: Callable[[], Any]) -> None:
        """Run a non-kernel-module userspace action (e.g. logind display backlight)."""
        def worker() -> None:
            try:
                res = operation()
                err = None
            except Exception as exc:
                res = None
                err = exc
            GLib.idle_add(self._finish_action, title, res, err)

        threading.Thread(target=worker, daemon=True).start()

    def _run_action(self, title: str, operation: Callable[[], Any]) -> None:
        if self.client is None:
            self._toast("Hardware module not detected (monitoring only)")
            return
        self._run_local_action(title, operation)

    def _finish_action(self, title: str, res: Any, err: Exception | None) -> bool:
        if self._destroyed:
            return False
        if title == "battery charge limit":
            self.page_battery.clear_pending()
        if err is not None:
            self._toast(f"{title} failed: {err}")
        elif res is None:
            self._toast(f"{title} failed: no result")
        elif res.returncode == 0:
            self._toast(f"Applied: {title}")
        else:
            msg = (res.stderr or res.stdout or "Command failed").strip()
            self._toast(f"{title} failed: {msg}")
        self._poll_telemetry()
        return False

    def _poll_telemetry(self) -> bool:
        if self._destroyed:
            return False
        if self._busy:
            return True
        self._busy = True

        def worker() -> None:
            try:
                with self._monitor_lock:
                    snap = collect_snapshot(
                        self.client,
                        self.monitor,
                        self.cpu_tracker,
                        self.storage_tracker,
                        self.net_tracker,
                    )
                err = None
            except Exception as exc:
                snap = {}
                err = exc
            GLib.idle_add(self._apply_telemetry, snap, err)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_telemetry(self, snap: dict[str, Any], err: Exception | None) -> bool:
        self._busy = False
        if self._destroyed or err is not None or not snap:
            return False

        self._apply_accent(snap.get("profile"))

        temps = snap["temps"]
        active = [float(v) for k, v in temps.items() if k in ("cpu", "cpu_pkg", "gpu") and v > 0]
        hottest = max(active, default=None)
        alert_active = self.thermal_alert.update(hottest)

        prof_txt = POWER_LABELS.get(snap.get("profile") or "", snap.get("profile") or "Monitor")
        temp_txt = f"{hottest:.0f} °C" if hottest is not None else "—"
        self.sidebar_live_lbl.set_text(f"{prof_txt} · {temp_txt}")

        self.page_dashboard.update_snapshot(snap, alert_active, hottest, self.device_name, self.client is not None)
        self.page_performance.update_snapshot(
            snap, alert_active, hottest,
            self.thermal_alert.threshold_c, self.thermal_alert.hysteresis_c,
        )
        self.page_lighting.update_snapshot(snap)
        self.page_power.update_snapshot(snap)
        self.page_fans.update_snapshot(snap)
        self.page_gamesync.update_snapshot(snap)
        self.page_battery.update_snapshot(snap)
        self.page_info.update_snapshot(snap)
        return False

    def _poll_diagnostics(self) -> bool:
        if self._destroyed:
            return False

        def worker() -> None:
            try:
                doctor = collect_doctor()
                caps = collect_capabilities()
                report_text = format_doctor(doctor)
                bg_log = read_bg_log()
                power_mgrs = detect_power_managers()
                btn_status = probe_button_status()
                payload = (doctor, report_text, caps, bg_log, power_mgrs, btn_status, None)
            except Exception as exc:
                payload = ({}, "", {}, "", [], {}, exc)
            GLib.idle_add(self._apply_diagnostics, *payload)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_diagnostics(
        self,
        doctor: dict[str, Any],
        report_text: str,
        caps: dict[str, Any],
        bg_log: str,
        power_mgrs: list[dict[str, Any]],
        btn_status: dict[str, Any],
        err: Exception | None,
    ) -> bool:
        if self._destroyed:
            return False
        self.page_power.update_power_managers(power_mgrs)
        self.page_info.update_report(doctor, caps, btn_status)
        self.page_diagnostics.update_report(doctor, report_text, caps, bg_log, power_mgrs, btn_status, err)
        return False
