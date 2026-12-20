# SPDX-License-Identifier: GPL-2.0-only
"""System Diagnostics, Health Checks & Background Worker Log page."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.widgets import FacetedCard, make_label, make_pill


class DiagnosticsPage(Gtk.ScrolledWindow):
    def __init__(self, on_refresh: Callable[[], None]):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._accent = "#00cce6"
        self._faceted_cards: list[FacetedCard] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(18)
        root.set_margin_bottom(24)
        root.set_margin_start(22)
        root.set_margin_end(22)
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

        # ---- Doctor checks list
        checks_card = FacetedCard("DOCTOR CHECKS", accent=self._accent, simple=True, spacing=8)
        self._faceted_cards.append(checks_card)
        self.checks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.checks_box.append(make_label("Collecting checks…", "ps-muted"))
        checks_card.content.append(self.checks_box)
        root.append(checks_card)

        # ---- Background worker logs
        log_card = FacetedCard("BACKGROUND RGB WORKER LOG", accent=self._accent, simple=True, spacing=8)
        self._faceted_cards.append(log_card)
        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_monospace(True)
        self.log_view.add_css_class("ps-log-view")
        self.log_view.set_size_request(-1, 140)
        log_card.content.append(self.log_view)
        root.append(log_card)

        # ---- Raw report
        raw_card = FacetedCard("INTERFACES & RAW REPORT", accent=self._accent, simple=True, spacing=8)
        self._faceted_cards.append(raw_card)
        self.raw_view = Gtk.TextView()
        self.raw_view.set_editable(False)
        self.raw_view.set_monospace(True)
        self.raw_view.add_css_class("ps-log-view")
        self.raw_view.set_size_request(-1, 180)
        raw_card.content.append(self.raw_view)
        root.append(raw_card)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        for card in self._faceted_cards:
            card.set_accent(hex_color)

    def update_report(
        self,
        doctor: dict[str, Any],
        doctor_text: str,
        caps: dict[str, Any],
        bg_log: str,
        error: Exception | None,
    ) -> None:
        while (child := self.checks_box.get_first_child()) is not None:
            self.checks_box.remove(child)

        if error is not None:
            self.checks_box.append(make_label(f"Failed to run diagnostics: {error}", "ps-muted", wrap=True))
            return

        for check in doctor.get("checks", []):
            status = str(check.get("status", "warn")).lower()
            variant = "green" if status == "pass" else "red" if status == "fail" else "amber"
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.append(make_pill(status.upper(), variant))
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
