# SPDX-License-Identifier: GPL-2.0-only
"""Dedicated AeroBlade 3D Fans page inspired by predator-sense1's Fan Control."""
from __future__ import annotations

from collections import deque
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import POWER_LABELS
from app.widgets import (
    AeroBladeFan,
    FacetedCard,
    SparkChart,
    make_card,
    make_label,
    make_pill,
)

_MAX_FAN_RPM = 6500.0


class FansPage(Gtk.ScrolledWindow):
    def __init__(self, on_set_profile: Callable[[str], None] | None = None):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._on_set_profile = on_set_profile
        self._accent = "#00b0c8"
        self._fan_cards: dict[int, tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label, Gtk.ProgressBar, Gtk.Label]] = {}
        self._profile_btns: dict[str, Gtk.Button] = {}
        self._known_choices: list[str] = []
        self._fan1_hist: deque[float] = deque(maxlen=60)
        self._fan2_hist: deque[float] = deque(maxlen=60)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        root.set_margin_top(20)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        # ---- Hero banner
        self.hero = FacetedCard("AEROBLADE 3D FAN CONTROL", accent=self._accent, spacing=8)
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hleft.set_hexpand(True)
        self.hero_title = make_label("Live Fan Tachometers", "ps-hero-title")
        hleft.append(self.hero_title)
        hleft.append(make_label(
            "EC manages fan curves automatically. Select a thermal mode below to adjust aggressiveness.",
            "ps-muted", wrap=True,
        ))
        hrow.append(hleft)
        hrow.append(make_pill("READ-ONLY TACHOMETERS", "cyan"))
        self.hero.content.append(hrow)
        root.append(self.hero)

        # ---- Large animated AeroBlade fan cards
        self.fans_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.fans_row.set_homogeneous(True)
        self.fans_empty = make_label("No fan tachometers exposed by EC / hwmon.", "ps-muted")
        root.append(self.fans_empty)
        root.append(self.fans_row)

        # ---- Dual-curve live RPM chart
        chart_card = make_card("ps-card-flat", spacing=6)
        self.rpm_chart = SparkChart(
            "AeroBlade Fan Speeds",
            accent=self._accent,
            secondary_accent="#a78bfa",
            primary_label="Fan 1",
            secondary_label="Fan 2",
            min_val=0,
            max_val=_MAX_FAN_RPM,
            unit="RPM",
            height=220,
        )
        chart_card.append(self.rpm_chart)
        root.append(chart_card)

        # ---- Quick thermal mode selector (the real control affecting fan curves)
        mode_card = make_card("ps-card-flat", spacing=10)
        mode_card.append(make_label("THERMAL PROFILE (AFFECTS FAN CURVE)", "ps-section-title"))
        self.profile_flow = Gtk.FlowBox()
        self.profile_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.profile_flow.set_row_spacing(8)
        self.profile_flow.set_column_spacing(8)
        self.profile_flow.set_max_children_per_line(5)
        mode_card.append(self.profile_flow)
        root.append(mode_card)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.hero.set_accent(hex_color)
        for card, fan, _rpm, _tmp, _bar, _pct in self._fan_cards.values():
            card.set_accent(hex_color)
            fan.set_accent(hex_color)
        self.rpm_chart.accent = hex_color
        self.rpm_chart.queue_draw()

    def _ensure_fan_card(
        self, idx: int
    ) -> tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label, Gtk.ProgressBar, Gtk.Label]:
        if idx not in self._fan_cards:
            title = "CPU FAN (AEROBLADE)" if idx == 1 else "GPU FAN (AEROBLADE)" if idx == 2 else f"FAN {idx}"
            card = FacetedCard(
                title, accent=self._accent, spacing=18, orientation=Gtk.Orientation.HORIZONTAL
            )
            fan = AeroBladeFan(size=152, accent=self._accent)
            fan.set_valign(Gtk.Align.CENTER)

            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            right.set_valign(Gtk.Align.CENTER)
            right.set_hexpand(True)
            rpm_lbl = make_label("— RPM", "ps-big-readout")
            temp_lbl = make_label("Sensor: —", "ps-kv-value")
            bar = Gtk.ProgressBar()
            bar.set_show_text(False)
            pct_lbl = make_label("0% of 6500 RPM max", "ps-muted")
            right.append(rpm_lbl)
            right.append(temp_lbl)
            right.append(bar)
            right.append(pct_lbl)
            card.content.append(fan)
            card.content.append(right)
            self.fans_row.append(card)
            self._fan_cards[idx] = (card, fan, rpm_lbl, temp_lbl, bar, pct_lbl)
        return self._fan_cards[idx]

    def _sync_profiles(self, choices: list[str], current: str | None) -> None:
        if choices != self._known_choices:
            self._known_choices = list(choices)
            self._profile_btns.clear()
            while (child := self.profile_flow.get_first_child()) is not None:
                self.profile_flow.remove(child)
            if not choices:
                self.profile_flow.append(make_label("No platform_profile choices exposed.", "ps-muted"))
            for choice in choices:
                btn = Gtk.Button(label=POWER_LABELS.get(choice, choice))
                btn.add_css_class("ps-btn-chip")
                btn.set_sensitive(self._on_set_profile is not None)
                if self._on_set_profile is not None:
                    btn.connect("clicked", lambda _b, p=choice: self._on_set_profile(p))
                self.profile_flow.append(btn)
                self._profile_btns[choice] = btn
        for choice, btn in self._profile_btns.items():
            (btn.add_css_class if choice == current else btn.remove_css_class)("active")

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        fans = snap.get("fans") or {}
        temps = snap.get("temps") or {}
        profile = snap.get("profile")
        choices = snap.get("choices") or []

        self.fans_empty.set_visible(not bool(fans))
        for idx, rpm in sorted(fans.items()):
            _card, fan, rpm_lbl, temp_lbl, bar, pct_lbl = self._ensure_fan_card(idx)
            val = float(rpm)
            fan.set_rpm(val)
            rpm_lbl.set_text(f"{int(rpm)} RPM")
            frac = max(0.0, min(1.0, val / _MAX_FAN_RPM))
            bar.set_fraction(frac)
            pct_lbl.set_text(f"{frac * 100:.0f}% of 6500 RPM max")
            if idx == 1:
                t = temps.get("cpu_pkg", temps.get("cpu"))
                temp_lbl.set_text(f"CPU Temp: {t} °C" if t is not None else "CPU Temp: —")
            elif idx == 2:
                t = temps.get("gpu")
                temp_lbl.set_text(f"GPU Temp: {t} °C" if t is not None else "GPU Temp: —")
            else:
                temp_lbl.set_text("EC tachometer speed")

        if 1 in fans:
            self._fan1_hist.append(float(fans[1]))
        if 2 in fans:
            self._fan2_hist.append(float(fans[2]))
        self.rpm_chart.set_data(self._fan1_hist, secondary=self._fan2_hist, accent=self._accent)
        self._sync_profiles(choices, profile)
