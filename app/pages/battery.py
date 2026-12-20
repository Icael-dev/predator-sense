# SPDX-License-Identifier: GPL-2.0-only
"""Battery Care page with health gauge, 80% cap, and calibration controls."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gtk

from app.data import PredatorSenseClient, format_battery_capacity
from app.widgets import CircularGauge, make_card, make_label


class BatteryPage(Gtk.ScrolledWindow):
    def __init__(
        self,
        client: PredatorSenseClient | None,
        run_action: Callable[[str, Callable[[], Any]], None],
        parent_window: Gtk.Window,
    ):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self.client = client
        self._run_action = run_action
        self._parent_window = parent_window
        self._syncing = False
        self._limit_pending = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(20)
        root.set_margin_bottom(24)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        root.append(make_label("BATTERY CARE", "ps-eyebrow"))
        root.append(make_label("Health, Charge Limit & Calibration", "ps-hero-title"))

        top_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        top_grid.set_column_homogeneous(True)

        gauge_card = make_card("ps-card", spacing=6)
        self.cap_gauge = CircularGauge("CHARGE", "%", accent="#34d399", size=180)
        self.cap_gauge.set_halign(Gtk.Align.CENTER)
        gauge_card.append(self.cap_gauge)
        self.status_label = make_label("Status: —", "ps-muted", xalign=0.5)
        gauge_card.append(self.status_label)
        top_grid.attach(gauge_card, 0, 0, 1, 1)

        info_card = make_card("ps-card", spacing=8)
        info_card.append(make_label("PACK TELEMETRY", "ps-section-title"))
        self.info_label = make_label("Collecting…", "ps-mono", wrap=True)
        info_card.append(self.info_label)
        top_grid.attach(info_card, 1, 0, 1, 1)
        root.append(top_grid)

        # ---- 80% Charge limit card
        limit_card = make_card("ps-card", spacing=6)
        lrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ltxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        ltxt.set_hexpand(True)
        ltxt.append(make_label("80% Battery Longevity Limit", ""))
        ltxt.append(make_label(
            "Caps maximum charge at 80% via firmware WMBE to extend battery lifespan.",
            "ps-muted", wrap=True,
        ))
        self.limit_switch = Gtk.Switch()
        self.limit_switch.set_valign(Gtk.Align.CENTER)
        self.limit_switch.connect("notify::active", self._on_limit_toggled)
        lrow.append(ltxt)
        lrow.append(self.limit_switch)
        limit_card.append(lrow)
        root.append(limit_card)

        # ---- Calibration card
        calib_card = make_card("ps-card", spacing=10)
        calib_card.append(make_label("BATTERY CALIBRATION", "ps-section-title"))
        self.calib_status = make_label("State: unavailable", "ps-muted", wrap=True)
        calib_card.append(self.calib_status)
        crow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.calib_start_btn = Gtk.Button(label="Start Calibration")
        self.calib_start_btn.add_css_class("ps-btn-danger")
        self.calib_start_btn.connect("clicked", self._confirm_calibration)
        self.calib_stop_btn = Gtk.Button(label="Stop Calibration")
        self.calib_stop_btn.add_css_class("ps-btn-chip")
        self.calib_stop_btn.connect(
            "clicked",
            lambda _b: self._run_action("stop calibration", lambda: self.client.set_calibration_mode(False)) if self.client else None,
        )
        crow.append(self.calib_start_btn)
        crow.append(self.calib_stop_btn)
        calib_card.append(crow)
        root.append(calib_card)

    def clear_pending(self) -> None:
        self._limit_pending = False

    def _on_limit_toggled(self, sw: Gtk.Switch, _p) -> None:
        if self._syncing or self.client is None:
            return
        self._limit_pending = True
        enable = sw.get_active()
        self._run_action("battery charge limit", lambda: self.client.set_health_mode(enable))

    def _confirm_calibration(self, _btn) -> None:
        if self.client is None:
            return
        dialog = Adw.AlertDialog(
            heading="Start battery calibration?",
            body=(
                "Calibration may initiate a full discharge and recharge cycle to "
                "re-learn pack capacity. Keep the AC adapter connected."
            ),
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("start", "Start")
        dialog.set_response_appearance("start", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def _on_resp(_d, resp: str) -> None:
            if resp == "start" and self.client is not None:
                self._run_action("start calibration", lambda: self.client.set_calibration_mode(True))

        dialog.connect("response", _on_resp)
        dialog.present(self._parent_window)

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        bat = snap["battery"]
        cap_raw = bat.get("capacity")
        try:
            cap_val = float(cap_raw) if cap_raw is not None else None
        except ValueError:
            cap_val = None

        status = str(bat.get("status", "Unavailable"))
        thresh = bat.get("charge_control_end_threshold")
        self.cap_gauge.set_value(cap_val, f"Cap {thresh}%" if thresh else "")
        self.status_label.set_text(f"Status: {status}")

        full_str, design_str, health_pct = format_battery_capacity(bat)
        lines = []
        if bat.get("manufacturer") or bat.get("model_name"):
            lines.append(f"Model      : {bat.get('manufacturer', '')} {bat.get('model_name', '')}".strip())
        if bat.get("technology"):
            lines.append(f"Technology : {bat['technology']}")
        if bat.get("voltage_now"):
            try:
                lines.append(f"Voltage    : {int(bat['voltage_now']) / 1_000_000:.2f} V")
            except ValueError:
                pass
        if bat.get("power_now"):
            try:
                lines.append(f"Power      : {int(bat['power_now']) / 1_000_000:.2f} W")
            except ValueError:
                pass
        elif bat.get("current_now"):
            try:
                lines.append(f"Current    : {int(bat['current_now']) / 1_000_000:.2f} A")
            except ValueError:
                pass
        lines.append(f"Full cap   : {full_str}")
        lines.append(f"Design cap : {design_str}")
        if health_pct is not None:
            lines.append(f"Pack health: {health_pct:.0f}% of design")
        self.info_label.set_text("\n".join(lines))

        hmode = bat.get("health_mode")
        if not self._limit_pending:
            self._syncing = True
            try:
                self.limit_switch.set_active(str(hmode) == "1")
                self.limit_switch.set_sensitive(self.client is not None and hmode is not None)
            finally:
                self._syncing = False

        calib = bat.get("calibration_mode")
        has_calib = self.client is not None and calib is not None
        self.calib_start_btn.set_sensitive(has_calib)
        self.calib_stop_btn.set_sensitive(has_calib)
        if calib == "1":
            self.calib_status.set_text("State: RUNNING (keep AC connected)")
        elif calib == "0":
            self.calib_status.set_text("State: idle")
        else:
            self.calib_status.set_text("State: not exposed by kernel module / firmware")
