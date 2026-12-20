# SPDX-License-Identifier: GPL-2.0-only
"""Battery Care page with faceted hero gauge, extended pack telemetry
(cycle count, battery temp, V×A fallback, thresholds), 80% cap, and calibration."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gtk

from app.data import PredatorSenseClient, format_battery_capacity
from app.widgets import CircularGauge, FacetedCard, make_card, make_label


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
        self._accent = "#00b0c8"
        self._syncing = False
        self._limit_pending = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        root.set_margin_top(20)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        root.append(make_label("BATTERY CARE", "ps-eyebrow"))
        root.append(make_label("Health, Charge Limit & Calibration", "ps-hero-title"))

        # ---- Focal Faceted Hero: LED gauge + clean 2-column specs table
        self.hero = FacetedCard("BATTERY PACK TELEMETRY", accent=self._accent, spacing=20)
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=30)
        hrow.set_valign(Gtk.Align.CENTER)

        gauge_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        gauge_col.set_valign(Gtk.Align.CENTER)
        self.cap_gauge = CircularGauge("CHARGE", "%", accent="#4ade80", size=192)
        self.cap_gauge.set_halign(Gtk.Align.CENTER)
        gauge_col.append(self.cap_gauge)
        self.status_label = make_label("Status: —", "ps-muted", xalign=0.5)
        gauge_col.append(self.status_label)
        hrow.append(gauge_col)

        vsep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        vsep.add_css_class("ps-divider")
        hrow.append(vsep)

        specs_grid = Gtk.Grid(column_spacing=26, row_spacing=12)
        specs_grid.set_hexpand(True)
        specs_grid.set_valign(Gtk.Align.CENTER)
        self._spec_values: dict[str, Gtk.Label] = {}
        spec_defs = (
            ("model", "MODEL", 0, 0),
            ("technology", "TECHNOLOGY", 1, 0),
            ("voltage", "VOLTAGE", 0, 1),
            ("power", "POWER / CURRENT", 1, 1),
            ("full_cap", "FULL CAPACITY", 0, 2),
            ("design_cap", "DESIGN CAPACITY", 1, 2),
            ("health", "PACK HEALTH", 0, 3),
            ("wear", "WEAR LEVEL", 1, 3),
            ("cycles", "CYCLE COUNT", 0, 4),
            ("temp", "PACK TEMP", 1, 4),
        )
        for key, label, col, row in spec_defs:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            cell.set_hexpand(True)
            cell.append(make_label(label, "ps-kv-label"))
            val = make_label("—", "ps-kv-value", wrap=True)
            cell.append(val)
            specs_grid.attach(cell, col, row, 1, 1)
            self._spec_values[key] = val
        hrow.append(specs_grid)
        self.hero.content.append(hrow)
        root.append(self.hero)

        # ---- Bottom row: clean flat cards for Limit 80% & Calibration
        bottom_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        bottom_grid.set_column_homogeneous(True)

        limit_card = make_card("ps-card-flat", spacing=10)
        limit_card.append(make_label("80% CHARGE LIMIT", "ps-section-title"))
        lrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ltxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        ltxt.set_hexpand(True)
        ltxt.append(make_label("Battery Longevity Mode", ""))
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
        self.thresh_label = make_label("Thresholds: —", "ps-muted")
        limit_card.append(self.thresh_label)
        bottom_grid.attach(limit_card, 0, 0, 1, 1)

        calib_card = make_card("ps-card-flat", spacing=10)
        calib_card.append(make_label("BATTERY CALIBRATION", "ps-section-title"))
        self.calib_status = make_label("State: unavailable", "ps-muted", wrap=True)
        calib_card.append(self.calib_status)
        crow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        crow.set_valign(Gtk.Align.END)
        crow.set_vexpand(True)
        self.calib_start_btn = Gtk.Button(label="Calibrate Battery")
        self.calib_start_btn.add_css_class("ps-btn-danger")
        self.calib_start_btn.connect("clicked", self._confirm_calibration)
        self.calib_stop_btn = Gtk.Button(label="Stop")
        self.calib_stop_btn.add_css_class("ps-btn-chip")
        self.calib_stop_btn.connect(
            "clicked",
            lambda _b: self._run_action(
                "stop calibration", lambda: self.client.set_calibration_mode(False)
            )
            if self.client else None,
        )
        crow.append(self.calib_start_btn)
        crow.append(self.calib_stop_btn)
        calib_card.append(crow)
        bottom_grid.attach(calib_card, 1, 0, 1, 1)
        root.append(bottom_grid)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.hero.set_accent(hex_color)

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
        model = f"{bat.get('manufacturer', '')} {bat.get('model_name', '')}".strip() or "—"
        self._spec_values["model"].set_text(model)
        self._spec_values["technology"].set_text(str(bat.get("technology") or "—"))

        volt_v: float | None = None
        if bat.get("voltage_now"):
            try:
                volt_v = int(bat["voltage_now"]) / 1_000_000.0
            except ValueError:
                pass
        self._spec_values["voltage"].set_text(f"{volt_v:.2f} V" if volt_v is not None else "—")

        pwr = "—"
        if bat.get("power_now"):
            try:
                pwr = f"{int(bat['power_now']) / 1_000_000:.2f} W"
            except ValueError:
                pass
        elif bat.get("current_now"):
            try:
                amps = int(bat["current_now"]) / 1_000_000.0
                if volt_v is not None:
                    pwr = f"{volt_v * amps:.2f} W ({amps:.2f} A)"
                else:
                    pwr = f"{amps:.2f} A"
            except ValueError:
                pass
        self._spec_values["power"].set_text(pwr)

        self._spec_values["full_cap"].set_text(full_str)
        self._spec_values["design_cap"].set_text(design_str)
        if health_pct is not None:
            wear = max(0.0, 100.0 - health_pct)
            self._spec_values["health"].set_text(f"{health_pct:.0f}% of design")
            self._spec_values["wear"].set_text(f"{wear:.0f}%")
        else:
            self._spec_values["health"].set_text("—")
            self._spec_values["wear"].set_text("—")

        cc = bat.get("cycle_count")
        self._spec_values["cycles"].set_text(str(cc) if cc is not None else "—")
        tc = bat.get("temp_c")
        self._spec_values["temp"].set_text(f"{tc:.1f} °C" if tc is not None else "—")

        tbits = []
        if bat.get("charge_start_threshold") is not None:
            tbits.append(f"start {bat['charge_start_threshold']}%")
        if thresh is not None:
            tbits.append(f"end {thresh}%")
        if bat.get("charge_behaviour"):
            tbits.append(str(bat["charge_behaviour"]))
        self.thresh_label.set_text(" · ".join(tbits) if tbits else "Thresholds: not exposed")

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
