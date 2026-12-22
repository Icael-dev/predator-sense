# SPDX-License-Identifier: GPL-2.0-only
"""Power, Cooling & Gaming Misc page with colored Mode cards, AeroBlade fans,
live competing power-manager detection, and read-only CPU EPP telemetry."""
from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import (
    POWER_LABELS,
    PredatorSenseClient,
    find_matching_game_rule,
    load_game_sync,
    save_game_sync,
)
from app.theme import PROFILE_ACCENTS, accent_hex_for
from app.widgets import (
    AeroBladeFan,
    FacetedCard,
    make_card,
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
            f"color: #031016; font-weight: 800; border: 1px solid {hex_color}; border-radius: 5px; }}"
        )
    else:
        css = (
            f"button.ps-mode-btn {{ background-color: rgba(15, 22, 34, 0.92); background-image: none; "
            f"color: {hex_color}; font-weight: 700; border: 1px solid {hex_color}; border-radius: 5px; }}"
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
        self._accent = "#00b0c8"
        self._mode_cards: dict[str, tuple[FacetedCard, Gtk.Button, Gtk.Label]] = {}
        self._fan_cards: dict[int, tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label]] = {}
        self._ac_btns: dict[str, Gtk.Button] = {}
        self._bat_btns: dict[str, Gtk.Button] = {}
        self._choices_loaded: list[str] = []
        self._syncing_misc = False
        self._game_sync: dict[str, Any] = load_game_sync()
        self._active_game_rule: dict[str, str] | None = None
        self._pre_game_profile: str | None = None
        self._scene_names: list[str] = sorted(
            self.client.list_unified_themes().keys()
        ) if self.client is not None else []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        root.set_margin_top(20)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        # ---- Header status strip (clean flat)
        hero = make_card("ps-card-flat", spacing=4)
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hleft.set_hexpand(True)
        hleft.append(make_label("OPERATING MODE & COOLING", "ps-eyebrow"))
        self.current_label = make_label("Unavailable", "ps-hero-title")
        hleft.append(self.current_label)
        self.source_label = make_label("Power source: —", "ps-muted")
        hleft.append(self.source_label)
        hrow.append(hleft)
        self.ac_pill = make_pill("—", "muted")
        hrow.append(self.ac_pill)
        hero.append(hrow)
        root.append(hero)

        # ---- Signature side-by-side colored Mode cards (focal FacetedCards)
        root.append(make_label("SELECT MODE", "ps-section-title"))
        self.modes_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.modes_grid.set_homogeneous(True)
        self.modes_empty = make_label("No platform_profile choices exposed.", "ps-muted")
        root.append(self.modes_empty)
        root.append(self.modes_grid)

        # ---- Animated AeroBlade Fan cards (focal FacetedCards)
        root.append(make_label("COOLING FANS (READ-ONLY TACHOMETERS)", "ps-section-title"))
        self.fans_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.fans_row.set_homogeneous(True)
        self.fans_empty = make_label("No fan tachometers exposed by firmware / EC.", "ps-muted")
        root.append(self.fans_empty)
        root.append(self.fans_row)

        # ---- CPU Energy Policy (EPP) read-only + Auto AC / Battery Policy
        pol_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        pol_grid.set_column_homogeneous(True)

        pol_card = make_card("ps-card-flat", spacing=12)
        pol_card.append(make_label("AUTO PROFILE POLICY (PLUG / UNPLUG)", "ps-section-title"))
        self.policy_label = make_label("AC → —  ·  Battery → —", "ps-muted")
        pol_card.append(self.policy_label)

        ab_grid = Gtk.Grid(column_spacing=18, row_spacing=8)
        ab_grid.set_column_homogeneous(True)
        ac_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ac_col.append(make_label("ON AC POWER", "ps-kv-label"))
        self.ac_flow = Gtk.FlowBox()
        self.ac_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.ac_flow.set_row_spacing(6)
        self.ac_flow.set_column_spacing(6)
        self.ac_flow.set_max_children_per_line(3)
        ac_col.append(self.ac_flow)

        bat_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        bat_col.append(make_label("ON BATTERY", "ps-kv-label"))
        self.bat_flow = Gtk.FlowBox()
        self.bat_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.bat_flow.set_row_spacing(6)
        self.bat_flow.set_column_spacing(6)
        self.bat_flow.set_max_children_per_line(3)
        bat_col.append(self.bat_flow)
        ab_grid.attach(ac_col, 0, 0, 1, 1)
        ab_grid.attach(bat_col, 1, 0, 1, 1)
        pol_card.append(ab_grid)

        self.adv_check = Gtk.CheckButton(
            label="Advanced: allow Performance / Turbo on battery (higher wear)"
        )
        self.adv_check.connect("toggled", self._on_adv_toggled)
        pol_card.append(self.adv_check)
        pol_grid.attach(pol_card, 0, 0, 1, 1)

        epp_card = make_card("ps-card-flat", spacing=10)
        epp_card.append(make_label("CPU ENERGY POLICY (READ-ONLY)", "ps-section-title"))
        self.epp_driver = make_label("Driver: —", "ps-kv-value")
        self.epp_governor = make_label("Governor: —", "ps-kv-value")
        self.epp_current = make_label("EPP: —", "ps-metric-value")
        self.epp_avail = make_label("Available: —", "ps-muted", wrap=True)
        epp_card.append(self.epp_current)
        epp_card.append(self.epp_driver)
        epp_card.append(self.epp_governor)
        epp_card.append(self.epp_avail)
        epp_card.append(make_label(
            "Changing firmware mode automatically updates CPU Energy Performance Preference on intel_pstate.",
            "ps-muted", wrap=True,
        ))
        pol_grid.attach(epp_card, 1, 0, 1, 1)
        root.append(pol_grid)

        # ---- Competing Power Managers (with live detection pills) + WMBH Gaming Misc
        bottom_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        bottom_grid.set_column_homogeneous(True)

        mgr_card = make_card("ps-card-flat", spacing=10)
        mgr_card.append(make_label("COMPETING POWER MANAGERS", "ps-section-title"))
        self.pm_flow = Gtk.FlowBox()
        self.pm_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.pm_flow.set_row_spacing(6)
        self.pm_flow.set_column_spacing(6)
        self.pm_flow.set_max_children_per_line(3)
        self.pm_flow.append(make_pill("Checking…", "muted"))
        mgr_card.append(self.pm_flow)
        mgr_card.append(make_label(
            "Active daemons can override platform_profile on plug/unplug.",
            "ps-muted", wrap=True,
        ))
        mrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mrow.set_valign(Gtk.Align.END)
        mrow.set_vexpand(True)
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
        mgr_card.append(mrow)
        bottom_grid.attach(mgr_card, 0, 0, 1, 1)

        misc_card = make_card("ps-card-flat", spacing=10)
        misc_card.append(make_label("FIRMWARE GAMING SETTINGS (WMBH)", "ps-section-title"))
        self.misc_empty = make_label("Not exposed by this firmware / kernel module.", "ps-muted")
        misc_card.append(self.misc_empty)

        self.misc_switches: dict[str, Gtk.Switch] = {}
        self.misc_rows: dict[str, Gtk.Box] = {}
        for attr, title, desc in (
            ("lcd_overdrive", "LCD Overdrive", "Reduce panel pixel response time (165 Hz displays)."),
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
            misc_card.append(row)
            self.misc_switches[attr] = sw
            self.misc_rows[attr] = row
        bottom_grid.attach(misc_card, 1, 0, 1, 1)
        root.append(bottom_grid)

        # ---- Game Sync (automatic profile + unified scene on process launch)
        gs_card = make_card("ps-card-flat", spacing=10)
        gs_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        gs_title = make_label("GAME SYNC (AUTO PROFILE & SCENE)", "ps-section-title")
        gs_title.set_hexpand(True)
        self.gs_pill = make_pill("OFF", "muted")
        self.gs_switch = Gtk.Switch()
        self.gs_switch.set_valign(Gtk.Align.CENTER)
        self.gs_switch.set_active(bool(self._game_sync.get("enabled", False)))
        self.gs_switch.connect("notify::active", self._on_gs_toggled)
        gs_hdr.append(gs_title)
        gs_hdr.append(self.gs_pill)
        gs_hdr.append(self.gs_switch)
        gs_card.append(gs_hdr)
        gs_card.append(make_label(
            "Automatically switches power profile and unified RGB scene when a matching app/game runs, "
            "and restores your previous profile when it exits.",
            "ps-muted", wrap=True,
        ))

        self.gs_rules_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        gs_card.append(self.gs_rules_box)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.gs_proc_entry = Gtk.Entry()
        self.gs_proc_entry.set_placeholder_text("Process name (e.g. cs2, blender)")
        self.gs_proc_entry.set_hexpand(True)
        self.gs_prof_combo = Gtk.ComboBoxText()
        self.gs_prof_combo.append("", "(keep profile)")
        self.gs_prof_combo.set_active(0)
        self.gs_scene_combo = Gtk.ComboBoxText()
        self.gs_scene_combo.append("", "(no scene)")
        for sname in self._scene_names:
            self.gs_scene_combo.append(sname, sname)
        self.gs_scene_combo.set_active(0)
        gs_add_btn = Gtk.Button(label="Add Rule")
        gs_add_btn.add_css_class("ps-btn-primary")
        gs_add_btn.connect("clicked", lambda _b: self._on_gs_add_rule())
        add_row.append(self.gs_proc_entry)
        add_row.append(self.gs_prof_combo)
        add_row.append(self.gs_scene_combo)
        add_row.append(gs_add_btn)
        gs_card.append(add_row)
        root.append(gs_card)
        self._rebuild_gs_rules()

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        for card, fan, _rpm, _tmp in self._fan_cards.values():
            card.set_accent(hex_color)
            fan.set_accent(hex_color)

    def update_power_managers(self, managers: list[dict[str, Any]]) -> None:
        while (child := self.pm_flow.get_first_child()) is not None:
            self.pm_flow.remove(child)
        if not managers:
            self.pm_flow.append(make_pill("Unavailable", "muted"))
            return
        for pm in managers:
            name = pm.get("name", "?")
            state = pm.get("state", "unknown")
            if pm.get("active"):
                self.pm_flow.append(make_pill(f"● {name}: {state}", "amber"))
            elif pm.get("unknown"):
                self.pm_flow.append(make_pill(f"? {name}: {state}", "muted"))
            else:
                self.pm_flow.append(make_pill(f"○ {name}: {state}", "green"))

    def _on_adv_toggled(self, _chk) -> None:
        adv = self.adv_check.get_active()
        for choice, btn in self._bat_btns.items():
            if choice not in _BATTERY_SAFE:
                btn.set_sensitive(self.client is not None and adv)

    def _on_gs_toggled(self, sw: Gtk.Switch, _p) -> None:
        self._game_sync["enabled"] = bool(sw.get_active())
        save_game_sync(self._game_sync)
        if not self._game_sync["enabled"]:
            self._active_game_rule = None
            self._pre_game_profile = None

    def _on_gs_add_rule(self) -> None:
        proc = self.gs_proc_entry.get_text().strip()
        prof = self.gs_prof_combo.get_active_id() or ""
        scene = self.gs_scene_combo.get_active_id() or ""
        if not proc or (not prof and not scene):
            return
        self._game_sync["rules"].append({"process": proc, "profile": prof, "scene": scene})
        save_game_sync(self._game_sync)
        self.gs_proc_entry.set_text("")
        self._rebuild_gs_rules()

    def _on_gs_remove_rule(self, idx: int) -> None:
        rules = self._game_sync.get("rules") or []
        if 0 <= idx < len(rules):
            rules.pop(idx)
            save_game_sync(self._game_sync)
            self._rebuild_gs_rules()

    def _rebuild_gs_rules(self) -> None:
        while (child := self.gs_rules_box.get_first_child()) is not None:
            self.gs_rules_box.remove(child)
        rules = self._game_sync.get("rules") or []
        if not rules:
            self.gs_rules_box.append(make_label("No Game Sync rules configured yet.", "ps-muted"))
            return
        for idx, rule in enumerate(rules):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            parts = []
            if rule.get("profile"):
                parts.append(POWER_LABELS.get(rule["profile"], rule["profile"]))
            if rule.get("scene"):
                parts.append(f"scene: {rule['scene']}")
            lbl = make_label(f"{rule['process']}  →  {' · '.join(parts)}", "ps-kv-value")
            lbl.set_hexpand(True)
            rm = Gtk.Button(label="Remove")
            rm.add_css_class("ps-btn-chip")
            rm.connect("clicked", lambda _b, i=idx: self._on_gs_remove_rule(i))
            row.append(lbl)
            row.append(rm)
            self.gs_rules_box.append(row)

    def _tick_game_sync(self, current_profile: str | None) -> None:
        if not self._game_sync.get("enabled"):
            set_pill(self.gs_pill, "OFF", "muted")
            return
        matched = find_matching_game_rule(self._game_sync.get("rules") or [])
        if matched is not None:
            set_pill(self.gs_pill, f"ACTIVE: {matched['process'].upper()}", "green")
            if self._active_game_rule != matched:
                if self._active_game_rule is None:
                    self._pre_game_profile = current_profile
                self._active_game_rule = matched
                if self.client is not None:
                    prof = matched.get("profile") or ""
                    scene = matched.get("scene") or ""
                    if prof:
                        self._run_action(
                            f"game-sync {matched['process']} → {prof}",
                            lambda p=prof: self.client.set_power_profile(p),
                        )
                    if scene:
                        self._run_action(
                            f"game-sync scene → {scene}",
                            lambda s=scene: self.client.unified_apply(s),
                        )
        else:
            set_pill(self.gs_pill, "WATCHING", "cyan")
            if self._active_game_rule is not None:
                restore_prof = self._pre_game_profile
                self._active_game_rule = None
                self._pre_game_profile = None
                if self.client is not None and restore_prof:
                    self._run_action(
                        f"game-sync restore → {restore_prof}",
                        lambda p=restore_prof: self.client.set_power_profile(p),
                    )

    def _on_misc_toggled(self, sw: Gtk.Switch, _p, attr: str) -> None:
        if self._syncing_misc or self.client is None:
            return
        val = "on" if sw.get_active() else "off"
        cli_attr = attr.replace("_", "-")
        self._run_action(f"{cli_attr} {val}", lambda: self.client._run("misc", cli_attr, val))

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
            fan = AeroBladeFan(size=118, accent=self._accent)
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
        cpu_detail = snap.get("cpu_detail") or {}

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
            prev_id = self.gs_prof_combo.get_active_id() or ""
            self.gs_prof_combo.remove_all()
            self.gs_prof_combo.append("", "(keep profile)")
            for c in choices:
                self.gs_prof_combo.append(c, POWER_LABELS.get(c, c))
            self.gs_prof_combo.set_active_id(prev_id)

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

        # CPU EPP read-only info
        epp = cpu_detail.get("epp")
        self.epp_current.set_text(epp or "Unavailable")
        self.epp_driver.set_text(f"Driver   : {cpu_detail.get('scaling_driver') or '—'}")
        self.epp_governor.set_text(f"Governor : {cpu_detail.get('scaling_governor') or '—'}")
        avail = cpu_detail.get("epp_available") or []
        self.epp_avail.set_text(f"Available: {', '.join(avail)}" if avail else "Available: —")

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
        any_misc = any(attr in gaming for attr in self.misc_rows)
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

        self._tick_game_sync(profile)
