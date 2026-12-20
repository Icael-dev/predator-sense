# SPDX-License-Identifier: GPL-2.0-only
"""Power, Cooling & Gaming Misc page."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import POWER_LABELS, PredatorSenseClient
from app.widgets import CircularGauge, make_card, make_label, make_pill, set_pill

_BATTERY_SAFE = {"low-power", "quiet", "balanced"}


class PowerPage(Gtk.ScrolledWindow):
    def __init__(
        self,
        client: PredatorSenseClient | None,
        run_action: Callable[[str, Callable[[], Any]], None],
    ):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self.client = client
        self._run_action = run_action
        self._profile_btns: dict[str, Gtk.Button] = {}
        self._ac_btns: dict[str, Gtk.Button] = {}
        self._bat_btns: dict[str, Gtk.Button] = {}
        self._choices_loaded: list[str] = []
        self._syncing_misc = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(20)
        root.set_margin_bottom(24)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        # ---- Hero profile card
        hero = make_card("ps-card-hero", spacing=8)
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hleft.set_hexpand(True)
        hleft.append(make_label("POWER & COOLING", "ps-eyebrow"))
        self.current_label = make_label("Unavailable", "ps-hero-title")
        hleft.append(self.current_label)
        self.source_label = make_label("Power source: —", "ps-muted")
        hleft.append(self.source_label)
        hrow.append(hleft)
        self.ac_pill = make_pill("—", "muted")
        hrow.append(self.ac_pill)
        hero.append(hrow)

        self.profile_flow = Gtk.FlowBox()
        self.profile_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.profile_flow.set_row_spacing(8)
        self.profile_flow.set_column_spacing(8)
        self.profile_flow.set_max_children_per_line(5)
        hero.append(self.profile_flow)
        root.append(hero)

        # ---- Competing managers + fan gauges
        mid_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        mid_grid.set_column_homogeneous(True)

        mgr_card = make_card("ps-card", spacing=10)
        mgr_card.append(make_label("POWER MANAGERS", "ps-section-title"))
        mgr_card.append(make_label(
            "Other daemons (PPD, tuned, auto-cpufreq, TLP) can override platform_profile on plug/unplug.",
            "ps-muted", wrap=True,
        ))
        mrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.detach_btn = Gtk.Button(label="Detach Managers")
        self.detach_btn.add_css_class("ps-btn-chip")
        self.detach_btn.connect("clicked", lambda _b: self._run_action("detach managers", self.client.detach_ppd) if self.client else None)
        self.attach_btn = Gtk.Button(label="Attach Managers")
        self.attach_btn.add_css_class("ps-btn-chip")
        self.attach_btn.connect("clicked", lambda _b: self._run_action("attach managers", self.client.attach_ppd) if self.client else None)
        self.detach_btn.set_sensitive(self.client is not None)
        self.attach_btn.set_sensitive(self.client is not None)
        mrow.append(self.detach_btn)
        mrow.append(self.attach_btn)
        mgr_card.append(mrow)
        mid_grid.attach(mgr_card, 0, 0, 1, 1)

        fans_card = make_card("ps-card", spacing=8)
        fans_card.append(make_label("COOLING FANS (READ-ONLY)", "ps-section-title"))
        self.fans_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.fans_box.set_halign(Gtk.Align.CENTER)
        self.fan_gauges: dict[int, CircularGauge] = {}
        self.fans_empty = make_label("No fan tachometers exposed", "ps-muted")
        self.fans_box.append(self.fans_empty)
        fans_card.append(self.fans_box)
        mid_grid.attach(fans_card, 1, 0, 1, 1)
        root.append(mid_grid)

        # ---- Auto AC / battery policy
        pol_card = make_card("ps-card", spacing=10)
        pol_card.append(make_label("AUTO PROFILE POLICY (BOOT & PLUG / UNPLUG)", "ps-section-title"))
        self.policy_label = make_label("AC → —  ·  Battery → —", "ps-muted")
        pol_card.append(self.policy_label)

        pol_card.append(make_label("On AC Power", "ps-muted"))
        self.ac_flow = Gtk.FlowBox()
        self.ac_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.ac_flow.set_row_spacing(8)
        self.ac_flow.set_column_spacing(8)
        self.ac_flow.set_max_children_per_line(5)
        pol_card.append(self.ac_flow)

        pol_card.append(make_label("On Battery", "ps-muted"))
        self.bat_flow = Gtk.FlowBox()
        self.bat_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.bat_flow.set_row_spacing(8)
        self.bat_flow.set_column_spacing(8)
        self.bat_flow.set_max_children_per_line(5)
        pol_card.append(self.bat_flow)

        self.adv_check = Gtk.CheckButton(label="Advanced: allow Performance / Turbo on battery (higher wear)")
        self.adv_check.connect("toggled", self._on_adv_toggled)
        pol_card.append(self.adv_check)
        root.append(pol_card)

        # ---- Gaming misc (WMBH)
        self.misc_card = make_card("ps-card", spacing=10)
        self.misc_card.append(make_label("FIRMWARE GAMING SETTINGS (WMBH)", "ps-section-title"))
        self.misc_empty = make_label("Not exposed by this firmware / kernel module.", "ps-muted")
        self.misc_card.append(self.misc_empty)

        self.misc_switches: dict[str, Gtk.Switch] = {}
        self.misc_rows: dict[str, Gtk.Box] = {}
        for attr, title, desc in (
            ("lcd_overdrive", "LCD Overdrive", "Reduce panel pixel response time (165 Hz displays)."),
            ("boot_sound", "Boot Sound", "Acer startup chime during firmware POST."),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tbox.set_hexpand(True)
            tbox.append(make_label(title, ""))
            tbox.append(make_label(desc, "ps-muted", wrap=True))
            sw = Gtk.Switch()
            sw.set_valign(Gtk.Align.CENTER)
            sw.connect("notify::active", self._on_misc_toggled, attr)
            row.append(tbox)
            row.append(sw)
            row.set_visible(False)
            self.misc_card.append(row)
            self.misc_switches[attr] = sw
            self.misc_rows[attr] = row
        root.append(self.misc_card)

    def _on_adv_toggled(self, _chk) -> None:
        adv = self.adv_check.get_active()
        for choice, btn in self._bat_btns.items():
            if choice not in _BATTERY_SAFE:
                btn.set_sensitive(self.client is not None and adv)

    def _on_misc_toggled(self, sw: Gtk.Switch, _p, attr: str) -> None:
        if self._syncing_misc or self.client is None:
            return
        val = "on" if sw.get_active() else "off"
        self._run_action(f"{attr} {val}", lambda: self.client._run("misc", attr, val))

    def _rebuild_choices(self, choices: list[str]) -> None:
        self._choices_loaded = list(choices)
        for flow, store in ((self.profile_flow, self._profile_btns),
                            (self.ac_flow, self._ac_btns),
                            (self.bat_flow, self._bat_btns)):
            store.clear()
            while (child := flow.get_first_child()) is not None:
                flow.remove(child)

        if not choices:
            self.profile_flow.append(make_label("No platform_profile choices exposed", "ps-muted"))
            return

        adv = self.adv_check.get_active()
        for choice in choices:
            label = POWER_LABELS.get(choice, choice)

            b_prof = Gtk.Button(label=label)
            b_prof.add_css_class("ps-btn-chip")
            b_prof.set_sensitive(self.client is not None)
            b_prof.connect("clicked", lambda _b, p=choice: self._run_action(f"profile {p}", lambda: self.client.set_power_profile(p)))
            self.profile_flow.append(b_prof)
            self._profile_btns[choice] = b_prof

            b_ac = Gtk.Button(label=label)
            b_ac.add_css_class("ps-btn-chip")
            b_ac.set_sensitive(self.client is not None)
            b_ac.connect("clicked", lambda _b, p=choice: self._run_action(f"AC policy {p}", lambda: self.client.set_power_policy("ac", p)))
            self.ac_flow.append(b_ac)
            self._ac_btns[choice] = b_ac

            b_bat = Gtk.Button(label=label)
            b_bat.add_css_class("ps-btn-chip")
            b_bat.set_sensitive(self.client is not None and (choice in _BATTERY_SAFE or adv))
            b_bat.connect(
                "clicked",
                lambda _b, p=choice: self._run_action(
                    f"battery policy {p}",
                    lambda: self.client.set_power_policy("battery", p, advanced=(p not in _BATTERY_SAFE)),
                ),
            )
            self.bat_flow.append(b_bat)
            self._bat_btns[choice] = b_bat

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        profile = snap["profile"]
        choices = snap["choices"]
        on_ac = snap["on_ac"]
        policy = snap["policy"]
        fans = snap["fans"]
        gaming = snap["gaming"]

        self.current_label.set_text(POWER_LABELS.get(profile, profile) if profile else "Unavailable")
        if on_ac is True:
            self.source_label.set_text("Power source: AC adapter")
            set_pill(self.ac_pill, "AC CONNECTED", "cyan")
        elif on_ac is False:
            self.source_label.set_text("Power source: Battery")
            set_pill(self.ac_pill, "ON BATTERY", "amber")
        else:
            self.source_label.set_text("Power source: Unknown")
            set_pill(self.ac_pill, "UNKNOWN", "muted")

        if choices != self._choices_loaded:
            self._rebuild_choices(choices)

        for choice, btn in self._profile_btns.items():
            (btn.add_css_class if choice == profile else btn.remove_css_class)("active")

        ac_p = policy.get("ac")
        bat_p = policy.get("battery")
        for choice, btn in self._ac_btns.items():
            (btn.add_css_class if choice == ac_p else btn.remove_css_class)("active")
        for choice, btn in self._bat_btns.items():
            (btn.add_css_class if choice == bat_p else btn.remove_css_class)("active")

        self.policy_label.set_text(
            f"AC → {POWER_LABELS.get(ac_p, ac_p) if ac_p else '—'}  ·  "
            f"Battery → {POWER_LABELS.get(bat_p, bat_p) if bat_p else '—'}"
        )

        # Fans
        if fans:
            self.fans_empty.set_visible(False)
            for idx, rpm in sorted(fans.items()):
                if idx not in self.fan_gauges:
                    gauge = CircularGauge(f"FAN {idx}", "RPM", min_val=0, max_val=6500, size=144)
                    self.fans_box.append(gauge)
                    self.fan_gauges[idx] = gauge
                self.fan_gauges[idx].set_value(float(rpm))
        else:
            self.fans_empty.set_visible(True)

        # Gaming misc
        any_misc = bool(gaming)
        self.misc_empty.set_visible(not any_misc)
        self._syncing_misc = True
        try:
            for attr, row in self.misc_rows.items():
                present = attr in gaming
                row.set_visible(present)
                if present and gaming[attr] is not None:
                    self.misc_switches[attr].set_active(bool(gaming[attr]))
                    self.misc_switches[attr].set_sensitive(self.client is not None)
                elif present:
                    self.misc_switches[attr].set_sensitive(False)
        finally:
            self._syncing_misc = False
