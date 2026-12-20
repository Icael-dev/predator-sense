# SPDX-License-Identifier: GPL-2.0-only
"""Power, Cooling & Gaming Misc page inspired by predator-sense2's Mode & Fan Control."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import POWER_LABELS, PredatorSenseClient
from app.theme import PROFILE_ACCENTS, accent_hex_for
from app.widgets import (
    AeroBladeFan,
    FacetedCard,
    make_label,
    make_pill,
    set_pill,
)

_BATTERY_SAFE = {"low-power", "quiet", "balanced"}

_MODE_DESCRIPTIONS: dict[str, str] = {
    "low-power": "Maximum battery life and minimal noise.",
    "quiet": "Low fan acoustics for reading and office work.",
    "balanced": "Automatic balance of acoustics and performance.",
    "balanced-performance": "Elevated clocks for heavy multitasking.",
    "performance": "Peak thermal headroom and sustained turbo.",
}


def _style_mode_button(btn: Gtk.Button, hex_color: str, active: bool) -> None:
    provider = Gtk.CssProvider()
    if active:
        css = (
            f"button.ps-mode-btn {{ background-color: {hex_color}; background-image: none; "
            f"color: #031016; font-weight: 800; border: 1px solid {hex_color}; border-radius: 4px; }}"
        )
    else:
        css = (
            f"button.ps-mode-btn {{ background-color: rgba(15, 22, 34, 0.92); background-image: none; "
            f"color: {hex_color}; font-weight: 700; border: 1px solid {hex_color}; border-radius: 4px; }}"
        )
    provider.load_from_data(css.encode("utf-8"))
    ctx = btn.get_style_context()
    old = getattr(btn, "_ps_provider", None)
    if old is not None:
        ctx.remove_provider(old)
    ctx.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    btn._ps_provider = provider  # type: ignore[attr-defined]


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
        self._accent = "#00cce6"
        self._faceted_cards: list[FacetedCard] = []
        self._mode_cards: dict[str, tuple[FacetedCard, Gtk.Button, Gtk.Label]] = {}
        self._fan_cards: dict[int, tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label]] = {}
        self._ac_btns: dict[str, Gtk.Button] = {}
        self._bat_btns: dict[str, Gtk.Button] = {}
        self._choices_loaded: list[str] = []
        self._syncing_misc = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(18)
        root.set_margin_bottom(24)
        root.set_margin_start(22)
        root.set_margin_end(22)
        self.set_child(root)

        # ---- Header status strip
        hero = FacetedCard("OPERATING MODE & COOLING", accent=self._accent, simple=True, spacing=6)
        self._faceted_cards.append(hero)
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hleft.set_hexpand(True)
        self.current_label = make_label("Unavailable", "ps-hero-title")
        hleft.append(self.current_label)
        self.source_label = make_label("Power source: —", "ps-muted")
        hleft.append(self.source_label)
        hrow.append(hleft)
        self.ac_pill = make_pill("—", "muted")
        hrow.append(self.ac_pill)
        hero.content.append(hrow)
        root.append(hero)

        # ---- Signature side-by-side colored Mode cards (psense-6.png)
        root.append(make_label("SELECT MODE", "ps-section-title"))
        self.modes_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.modes_grid.set_homogeneous(True)
        self.modes_empty = make_label("No platform_profile choices exposed.", "ps-muted")
        root.append(self.modes_empty)
        root.append(self.modes_grid)

        # ---- Animated AeroBlade Fan cards (psense-7.png)
        root.append(make_label("COOLING FANS (READ-ONLY TACHOMETERS)", "ps-section-title"))
        self.fans_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.fans_row.set_homogeneous(True)
        self.fans_empty = make_label("No fan tachometers exposed by firmware / EC.", "ps-muted")
        root.append(self.fans_empty)
        root.append(self.fans_row)

        # ---- Auto AC / Battery policy
        pol_card = FacetedCard("AUTO PROFILE POLICY (BOOT & PLUG / UNPLUG)", accent=self._accent, simple=True, spacing=10)
        self._faceted_cards.append(pol_card)
        self.policy_label = make_label("AC → —  ·  Battery → —", "ps-muted")
        pol_card.content.append(self.policy_label)

        pol_card.content.append(make_label("On AC Power", "ps-muted"))
        self.ac_flow = Gtk.FlowBox()
        self.ac_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.ac_flow.set_row_spacing(8)
        self.ac_flow.set_column_spacing(8)
        self.ac_flow.set_max_children_per_line(5)
        pol_card.content.append(self.ac_flow)

        pol_card.content.append(make_label("On Battery", "ps-muted"))
        self.bat_flow = Gtk.FlowBox()
        self.bat_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.bat_flow.set_row_spacing(8)
        self.bat_flow.set_column_spacing(8)
        self.bat_flow.set_max_children_per_line(5)
        pol_card.content.append(self.bat_flow)

        self.adv_check = Gtk.CheckButton(
            label="Advanced: allow Performance / Turbo on battery (higher wear)"
        )
        self.adv_check.connect("toggled", self._on_adv_toggled)
        pol_card.content.append(self.adv_check)
        root.append(pol_card)

        # ---- Competing Power Managers + WMBH Gaming Misc
        bottom_grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        bottom_grid.set_column_homogeneous(True)

        mgr_card = FacetedCard("POWER MANAGERS", accent=self._accent, simple=True, spacing=10)
        self._faceted_cards.append(mgr_card)
        mgr_card.content.append(make_label(
            "Other daemons (PPD, tuned, auto-cpufreq, TLP) can override platform_profile on plug/unplug.",
            "ps-muted", wrap=True,
        ))
        mrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.detach_btn = Gtk.Button(label="Detach Managers")
        self.detach_btn.add_css_class("ps-btn-chip")
        self.detach_btn.connect(
            "clicked",
            lambda _b: self._run_action("detach managers", self.client.detach_ppd) if self.client else None,
        )
        self.attach_btn = Gtk.Button(label="Attach Managers")
        self.attach_btn.add_css_class("ps-btn-chip")
        self.attach_btn.connect(
            "clicked",
            lambda _b: self._run_action("attach managers", self.client.attach_ppd) if self.client else None,
        )
        self.detach_btn.set_sensitive(self.client is not None)
        self.attach_btn.set_sensitive(self.client is not None)
        mrow.append(self.detach_btn)
        mrow.append(self.attach_btn)
        mgr_card.content.append(mrow)
        bottom_grid.attach(mgr_card, 0, 0, 1, 1)

        misc_card = FacetedCard("FIRMWARE GAMING SETTINGS (WMBH)", accent=self._accent, simple=True, spacing=10)
        self._faceted_cards.append(misc_card)
        self.misc_empty = make_label("Not exposed by this firmware / kernel module.", "ps-muted")
        misc_card.content.append(self.misc_empty)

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
            misc_card.content.append(row)
            self.misc_switches[attr] = sw
            self.misc_rows[attr] = row
        bottom_grid.attach(misc_card, 1, 0, 1, 1)
        root.append(bottom_grid)

    def set_accent(self, hex_color: str) -> None:
        """Update non-mode cards; keep each Mode card permanently in its signature color."""
        self._accent = hex_color
        for card in self._faceted_cards:
            card.set_accent(hex_color)
        for card, fan, _rpm, _tmp in self._fan_cards.values():
            card.set_accent(hex_color)
            fan.set_accent(hex_color)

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
        self._mode_cards.clear()
        while (child := self.modes_grid.get_first_child()) is not None:
            self.modes_grid.remove(child)
        for flow, store in ((self.ac_flow, self._ac_btns), (self.bat_flow, self._bat_btns)):
            store.clear()
            while (child := flow.get_first_child()) is not None:
                flow.remove(child)

        self.modes_empty.set_visible(not bool(choices))
        if not choices:
            return

        adv = self.adv_check.get_active()
        for choice in choices:
            label = POWER_LABELS.get(choice, choice)
            hex_c = accent_hex_for(choice)

            # Permanent signature colored Mode card (psense-6.png)
            mcard = FacetedCard(label.upper(), accent=hex_c, spacing=8)
            mcard.set_hexpand(True)
            desc = make_label(
                _MODE_DESCRIPTIONS.get(choice, "Firmware operating profile."),
                "ps-muted", wrap=True,
            )
            desc.set_vexpand(True)
            status_lbl = make_label("AVAILABLE", "ps-eyebrow")
            st_prov = Gtk.CssProvider()
            st_prov.load_from_data(f"label {{ color: {hex_c}; font-size: 10px; font-weight: 700; }}".encode("utf-8"))
            status_lbl.get_style_context().add_provider(st_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

            btn = Gtk.Button(label="Select")
            btn.add_css_class("ps-mode-btn")
            btn.set_sensitive(self.client is not None)
            btn.connect(
                "clicked",
                lambda _b, p=choice: self._run_action(f"profile {p}", lambda: self.client.set_power_profile(p)),
            )
            _style_mode_button(btn, hex_c, active=False)

            mcard.content.append(status_lbl)
            mcard.content.append(desc)
            mcard.content.append(btn)
            self.modes_grid.append(mcard)
            self._mode_cards[choice] = (mcard, btn, status_lbl)

            # Policy buttons
            b_ac = Gtk.Button(label=label)
            b_ac.add_css_class("ps-btn-chip")
            b_ac.set_sensitive(self.client is not None)
            b_ac.connect(
                "clicked",
                lambda _b, p=choice: self._run_action(f"AC policy {p}", lambda: self.client.set_power_policy("ac", p)),
            )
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

    def _ensure_fan_card(self, idx: int) -> tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label]:
        if idx not in self._fan_cards:
            label = "CPU FAN" if idx == 1 else "GPU FAN" if idx == 2 else f"FAN {idx}"
            card = FacetedCard(
                f"{label} (READ-ONLY)",
                accent=self._accent,
                spacing=14,
                orientation=Gtk.Orientation.HORIZONTAL,
            )
            fan = AeroBladeFan(size=122, accent=self._accent)
            fan.set_valign(Gtk.Align.CENTER)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            info.set_valign(Gtk.Align.CENTER)
            info.set_hexpand(True)
            rpm_lbl = make_label("— RPM", "ps-big-readout")
            temp_lbl = make_label("Sensor: —", "ps-muted")
            info.append(rpm_lbl)
            info.append(temp_lbl)
            card.content.append(fan)
            card.content.append(info)
            self.fans_row.append(card)
            self._fan_cards[idx] = (card, fan, rpm_lbl, temp_lbl)
        return self._fan_cards[idx]

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        profile = snap["profile"]
        choices = snap["choices"]
        on_ac = snap["on_ac"]
        policy = snap["policy"]
        fans = snap["fans"]
        temps = snap.get("temps", {})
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

        for choice, (_card, btn, st_lbl) in self._mode_cards.items():
            is_active = choice == profile
            hex_c = PROFILE_ACCENTS.get(choice, PROFILE_ACCENTS["default"])["hex"]
            btn.set_label("Active" if is_active else "Select")
            st_lbl.set_text("● ACTIVE" if is_active else "AVAILABLE")
            _style_mode_button(btn, hex_c, active=is_active)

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
        self.fans_empty.set_visible(not bool(fans))
        for idx, rpm in sorted(fans.items()):
            _card, fan, rpm_lbl, temp_lbl = self._ensure_fan_card(idx)
            fan.set_rpm(float(rpm))
            rpm_lbl.set_text(f"{int(rpm)} RPM")
            if idx == 1:
                t = temps.get("cpu_pkg", temps.get("cpu"))
                temp_lbl.set_text(f"CPU Temp: {t} °C" if t is not None else "CPU Temp: —")
            elif idx == 2:
                t = temps.get("gpu")
                temp_lbl.set_text(f"GPU Temp: {t} °C" if t is not None else "GPU Temp: —")
            else:
                temp_lbl.set_text("EC tachometer speed")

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
