# SPDX-License-Identifier: GPL-2.0-only
"""System Diagnostics, Health Checks, Power Managers & Background Worker Log page."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.widgets import make_card, make_label, make_pill, set_pill


class DiagnosticsPage(Gtk.ScrolledWindow):
    def __init__(
        self,
        on_refresh: Callable[[], None],
        on_stop_worker: Callable[[], None] | None = None,
    ):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._accent = "#00b0c8"

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(20)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hleft.set_hexpand(True)
        hleft.append(make_label("HEALTH & DIAGNOSTICS", "ps-eyebrow"))
        hleft.append(make_label("System Checks & Worker Logs", "ps-hero-title"))
        hrow.append(hleft)
        refresh_btn = Gtk.Button(label="Refresh Report")
        refresh_btn.add_css_class("ps-btn-primary")
        refresh_btn.set_valign(Gtk.Align.CENTER)
        refresh_btn.connect("clicked", lambda _b: on_refresh())
        hrow.append(refresh_btn)
        root.append(hrow)

        # ---- Power Managers & Hardware Button summary card
        pm_card = make_card("ps-card-flat", spacing=10)
        pm_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pm_title = make_label("POWER MANAGERS & HARDWARE BUTTON", "ps-section-title")
        pm_title.set_hexpand(True)
        self.btn_status_pill = make_pill("CHECKING", "muted")
        pm_hdr.append(pm_title)
        pm_hdr.append(self.btn_status_pill)
        pm_card.append(pm_hdr)
        self.btn_status_label = make_label("Predator button: checking…", "ps-muted", wrap=True)
        pm_card.append(self.btn_status_label)
        self.pm_flow = Gtk.FlowBox()
        self.pm_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.pm_flow.set_row_spacing(6)
        self.pm_flow.set_column_spacing(6)
        self.pm_flow.set_max_children_per_line(5)
        self.pm_flow.append(make_pill("Checking…", "muted"))
        pm_card.append(self.pm_flow)
        root.append(pm_card)

        # ---- Doctor checks list
        checks_card = make_card("ps-card-flat", spacing=10)
        checks_card.append(make_label("DOCTOR CHECKS", "ps-section-title"))
        self.checks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.checks_box.append(make_label("Collecting checks…", "ps-muted"))
        checks_card.append(self.checks_box)
        root.append(checks_card)

        # ---- Background worker logs
        log_card = make_card("ps-card-flat", spacing=8)
        log_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        log_title = make_label("BACKGROUND RGB WORKER LOG", "ps-section-title")
        log_title.set_hexpand(True)
        log_hdr.append(log_title)
        if on_stop_worker is not None:
            stop_btn = Gtk.Button(label="Stop Worker")
            stop_btn.add_css_class("ps-btn-danger")
            stop_btn.connect("clicked", lambda _b: on_stop_worker())
            log_hdr.append(stop_btn)
        log_card.append(log_hdr)
        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_monospace(True)
        self.log_view.add_css_class("ps-log-view")
        self.log_view.set_size_request(-1, 140)
        log_card.append(self.log_view)
        root.append(log_card)

        # ---- Raw report
        raw_card = make_card("ps-card-flat", spacing=8)
        raw_card.append(make_label("INTERFACES & RAW REPORT", "ps-section-title"))
        self.raw_view = Gtk.TextView()
        self.raw_view.set_editable(False)
        self.raw_view.set_monospace(True)
        self.raw_view.add_css_class("ps-log-view")
        self.raw_view.set_size_request(-1, 180)
        raw_card.append(self.raw_view)
        root.append(raw_card)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color

    def update_report(
        self,
        doctor: dict[str, Any],
        doctor_text: str,
        caps: dict[str, Any],
        bg_log: str,
        power_mgrs: list[dict[str, Any]] | None,
        btn_status: dict[str, Any] | None,
        error: Exception | None,
    ) -> None:
        bs = btn_status or {}
        if bs.get("state") == "ready":
            set_pill(self.btn_status_pill, "BUTTON READY", "green")
            self.btn_status_label.set_text(
                f"Listening read-only on {bs.get('device')} (04f2:0117 interface 02)."
            )
        elif bs.get("state") == "permission_denied":
            set_pill(self.btn_status_pill, "PERMISSION", "amber")
            self.btn_status_label.set_text(
                f"Found {bs.get('device')}, permission denied — run sudo make module-install "
                "(or enable predatorsense-perms.service)."
            )
        else:
            set_pill(self.btn_status_pill, "NOT FOUND", "muted")
            self.btn_status_label.set_text("04f2:0117 interface 02 not detected.")

        while (child := self.pm_flow.get_first_child()) is not None:
            self.pm_flow.remove(child)
        for pm in power_mgrs or []:
            name = pm.get("name", "?")
            state = pm.get("state", "unknown")
            variant = "amber" if pm.get("active") else "muted" if pm.get("unknown") else "green"
            prefix = "●" if pm.get("active") else "?" if pm.get("unknown") else "○"
            self.pm_flow.append(make_pill(f"{prefix} {name}: {state}", variant))

        while (child := self.checks_box.get_first_child()) is not None:
            self.checks_box.remove(child)

        if error is not None:
            self.checks_box.append(make_label(f"Failed to run diagnostics: {error}", "ps-muted", wrap=True))
            return

        for check in doctor.get("checks", []):
            status = str(check.get("status", "warn")).lower()
            variant = "green" if status == "pass" else "red" if status == "fail" else "amber"
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            pill = make_pill(status.upper(), variant)
            pill.add_css_class("ps-pill-fixed")
            pill.set_xalign(0.5)
            row.append(pill)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tbox.set_hexpand(True)
            tbox.append(make_label(f"{check.get('name', 'check')}: {check.get('details', '')}", "", wrap=True))
            if check.get("action"):
                tbox.append(make_label(check["action"], "ps-muted", wrap=True))
            row.append(tbox)
            self.checks_box.append(row)

        ps_data = caps.get("sources", {}).get("predatorsense", {})
        comps = ps_data.get("components", {})
        comp_str = ", ".join(f"{k}={v}" for k, v in comps.items())
        self.raw_view.get_buffer().set_text(
            f"{doctor_text}\n\n"
            f"PredatorSense class: {ps_data.get('status', 'unknown')} ({comp_str})\n"
            f"Note: Interface detection does not guarantee hardware validation."
        )
        self.log_view.get_buffer().set_text(bg_log)
