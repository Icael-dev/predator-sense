# SPDX-License-Identifier: GPL-2.0-only
"""Dedicated AeroBlade 3D Fans page inspired by predator-sense1's Fan Control."""
from __future__ import annotations

from collections import deque
import threading
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import (
    DEFAULT_FAN_CURVE,
    FAN_CURVE_CRITICAL_TEMP_C,
    POWER_LABELS,
    interpolate_fan_curve,
    load_fan_curve,
    save_fan_curve,
    set_fan_control_mode,
)
from app.widgets import (
    AeroBladeFan,
    FacetedCard,
    SparkChart,
    make_card,
    make_label,
    make_pill,
    set_pill,
)

_MAX_FAN_RPM = 6500.0


class FansPage(Gtk.ScrolledWindow):
    def __init__(
        self,
        on_set_profile: Callable[[str], None] | None = None,
        on_run_action: Callable[[str, Callable[[], Any]], None] | None = None,
    ):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._on_set_profile = on_set_profile
        self._on_run_action = on_run_action
        self._accent = "#00b0c8"
        self._fan_cards: dict[int, tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label, Gtk.Label, Gtk.ProgressBar, Gtk.Label]] = {}
        self._profile_btns: dict[str, Gtk.Button] = {}
        self._known_choices: list[str] = []
        self._fan1_hist: deque[float] = deque(maxlen=60)
        self._fan2_hist: deque[float] = deque(maxlen=60)
        self._fan_info: dict[str, Any] = {"available": False, "mode": "readonly"}
        self._syncing_fan_sliders = False
        self._manual_selected = False
        self._curve: dict[str, Any] = load_fan_curve()
        self._last_curve_target: tuple[int, int] | None = None
        self._syncing_curve_switch = False
        self._cpu_curve_scales: list[tuple[int, Gtk.Scale]] = []
        self._gpu_curve_scales: list[tuple[int, Gtk.Scale]] = []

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
        self.hero_pill = make_pill("READ-ONLY TACHOMETERS", "amber")
        hrow.append(self.hero_pill)
        self.hero.content.append(hrow)
        root.append(self.hero)

        # ---- Large animated AeroBlade fan cards
        self.fans_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.fans_row.set_homogeneous(True)
        self.fans_empty = make_label("No fan tachometers exposed by EC / hwmon.", "ps-muted")
        root.append(self.fans_empty)
        root.append(self.fans_row)

        # ---- Dual-curve live RPM chart + Fan Speed Mode side by side
        mid_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        mid_grid.set_column_homogeneous(True)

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
            height=290,
        )
        self.rpm_chart.set_vexpand(True)
        chart_card.append(self.rpm_chart)
        mid_grid.attach(chart_card, 0, 0, 1, 1)

        # ---- Manual fan control (honestly gated on real hwmon PWM / linuwu-sense)
        ctrl_card = make_card("ps-card-flat", spacing=12)
        ctrl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ct = make_label("FAN SPEED MODE", "ps-section-title")
        ct.set_hexpand(True)
        self.ctrl_pill = make_pill("NO PWM INTERFACE", "amber")
        ctrl_hdr.append(ct)
        ctrl_hdr.append(self.ctrl_pill)
        ctrl_card.append(ctrl_hdr)

        self.ctrl_reason_lbl = make_label(
            "Checking kernel fan PWM interface…",
            "ps-muted",
            wrap=True,
        )
        ctrl_card.append(self.ctrl_reason_lbl)

        mode_btns_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.btn_fan_auto = Gtk.Button(label="Auto")
        self.btn_fan_max = Gtk.Button(label="Max")
        self.btn_fan_manual = Gtk.Button(label="Manual")
        for b, mode in (
            (self.btn_fan_auto, "auto"),
            (self.btn_fan_max, "max"),
            (self.btn_fan_manual, "manual"),
        ):
            b.add_css_class("ps-btn-chip")
            b.set_sensitive(False)
            b.connect("clicked", lambda _btn, m=mode: self._on_fan_mode_clicked(m))
            mode_btns_row.append(b)
        ctrl_card.append(mode_btns_row)

        sliders_grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        cpu_lbl = make_label("CPU Fan", "ps-kv-label")
        cpu_lbl.set_size_request(76, -1)
        self.cpu_fan_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.cpu_fan_scale.set_hexpand(True)
        self.cpu_fan_scale.set_draw_value(True)
        self.cpu_fan_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.cpu_fan_scale.set_digits(0)
        self.cpu_fan_scale.set_format_value_func(lambda _s, v: f"{int(round(v))}%")
        self.cpu_fan_scale.set_value(60)
        self.cpu_fan_scale.set_sensitive(False)
        self.cpu_fan_live_lbl = make_label("— RPM (—%)", "ps-kv-value", xalign=1.0)
        self.cpu_fan_live_lbl.set_size_request(132, -1)
        sliders_grid.attach(cpu_lbl, 0, 0, 1, 1)
        sliders_grid.attach(self.cpu_fan_scale, 1, 0, 1, 1)
        sliders_grid.attach(self.cpu_fan_live_lbl, 2, 0, 1, 1)

        gpu_lbl = make_label("GPU Fan", "ps-kv-label")
        gpu_lbl.set_size_request(76, -1)
        self.gpu_fan_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.gpu_fan_scale.set_hexpand(True)
        self.gpu_fan_scale.set_draw_value(True)
        self.gpu_fan_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.gpu_fan_scale.set_digits(0)
        self.gpu_fan_scale.set_format_value_func(lambda _s, v: f"{int(round(v))}%")
        self.gpu_fan_scale.set_value(60)
        self.gpu_fan_scale.set_sensitive(False)
        self.gpu_fan_live_lbl = make_label("— RPM (—%)", "ps-kv-value", xalign=1.0)
        self.gpu_fan_live_lbl.set_size_request(132, -1)
        sliders_grid.attach(gpu_lbl, 0, 1, 1, 1)
        sliders_grid.attach(self.gpu_fan_scale, 1, 1, 1, 1)
        sliders_grid.attach(self.gpu_fan_live_lbl, 2, 1, 1, 1)
        ctrl_card.append(sliders_grid)

        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        apply_spacer = Gtk.Box()
        apply_spacer.set_hexpand(True)
        self.btn_fan_apply = Gtk.Button(label="Apply Manual Speed")
        self.btn_fan_apply.add_css_class("ps-btn-primary")
        self.btn_fan_apply.set_sensitive(False)
        self.btn_fan_apply.connect("clicked", lambda _b: self._apply_manual_speeds())
        apply_row.append(apply_spacer)
        apply_row.append(self.btn_fan_apply)
        ctrl_card.append(apply_row)
        mid_grid.attach(ctrl_card, 1, 0, 1, 1)
        root.append(mid_grid)

        # ---- Custom temperature → fan % curve (uses real WMBH manual control)
        curve_card = make_card("ps-card-flat", spacing=12)
        curve_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        curvet = make_label("CUSTOM FAN CURVE (TEMPERATURE → %)", "ps-section-title")
        curvet.set_hexpand(True)
        self.curve_pill = make_pill("OFF", "muted")
        self.curve_switch = Gtk.Switch()
        self.curve_switch.set_valign(Gtk.Align.CENTER)
        self.curve_switch.set_active(bool(self._curve.get("enabled", False)))
        self.curve_switch.connect("notify::active", self._on_curve_toggled)
        curve_hdr.append(curvet)
        curve_hdr.append(self.curve_pill)
        curve_hdr.append(self.curve_switch)
        curve_card.append(curve_hdr)

        curve_card.append(make_label(
            f"Automatically adjusts CPU & GPU fan speeds from live temperatures while PredatorSense is running "
            f"(safety override: 100% at ≥ {int(FAN_CURVE_CRITICAL_TEMP_C)} °C).",
            "ps-muted", wrap=True,
        ))

        curves_cols = Gtk.Grid(column_spacing=24, row_spacing=10)
        curves_cols.set_column_homogeneous(True)
        for col_idx, (title, key, target_list, target_attr) in enumerate((
            ("CPU CURVE", "cpu", self._cpu_curve_scales, "cpu_curve_target_lbl"),
            ("GPU CURVE", "gpu", self._gpu_curve_scales, "gpu_curve_target_lbl"),
        )):
            cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            chdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            clbl = make_label(title, "ps-kv-label")
            clbl.set_hexpand(True)
            tlbl = make_label("Target: —", "ps-kv-value")
            setattr(self, target_attr, tlbl)
            chdr.append(clbl)
            chdr.append(tlbl)
            cbox.append(chdr)
            cgrid = Gtk.Grid(column_spacing=10, row_spacing=6)
            for row_idx, (temp_pt, pct_pt) in enumerate(self._curve[key]):
                pt_lbl = make_label(f"{int(temp_pt)} °C", "ps-muted")
                pt_lbl.set_size_request(44, -1)
                sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
                sc.set_hexpand(True)
                sc.set_draw_value(True)
                sc.set_value_pos(Gtk.PositionType.RIGHT)
                sc.set_digits(0)
                sc.set_format_value_func(lambda _s, v: f"{int(round(v))}%")
                sc.set_value(float(pct_pt))
                cgrid.attach(pt_lbl, 0, row_idx, 1, 1)
                cgrid.attach(sc, 1, row_idx, 1, 1)
                target_list.append((int(temp_pt), sc))
            cbox.append(cgrid)
            curves_cols.attach(cbox, col_idx, 0, 1, 1)
        curve_card.append(curves_cols)

        curve_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        curve_spacer = Gtk.Box()
        curve_spacer.set_hexpand(True)
        self.btn_curve_reset = Gtk.Button(label="Reset Default")
        self.btn_curve_reset.add_css_class("ps-btn-chip")
        self.btn_curve_reset.connect("clicked", lambda _b: self._reset_curve())
        self.btn_curve_save = Gtk.Button(label="Save Curve")
        self.btn_curve_save.add_css_class("ps-btn-primary")
        self.btn_curve_save.connect("clicked", lambda _b: self._save_curve())
        curve_btns.append(self.btn_curve_reset)
        curve_btns.append(curve_spacer)
        curve_btns.append(self.btn_curve_save)
        curve_card.append(curve_btns)
        root.append(curve_card)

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
        for card, fan, _rpm, _pct_pill, _tmp, _bar, _pct in self._fan_cards.values():
            card.set_accent(hex_color)
            fan.set_accent(hex_color)
        self.rpm_chart.accent = hex_color
        self.rpm_chart.queue_draw()

    def _ensure_fan_card(
        self, idx: int
    ) -> tuple[FacetedCard, AeroBladeFan, Gtk.Label, Gtk.Label, Gtk.Label, Gtk.ProgressBar, Gtk.Label]:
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
            readout_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            rpm_lbl = make_label("— RPM", "ps-big-readout")
            pct_pill = make_pill("—%", "cyan")
            readout_row.append(rpm_lbl)
            readout_row.append(pct_pill)
            temp_lbl = make_label("Sensor: —", "ps-kv-value")
            bar = Gtk.ProgressBar()
            bar.set_show_text(False)
            pct_lbl = make_label("0% of 6500 RPM max", "ps-muted")
            right.append(readout_row)
            right.append(temp_lbl)
            right.append(bar)
            right.append(pct_lbl)
            card.content.append(fan)
            card.content.append(right)
            self.fans_row.append(card)
            self._fan_cards[idx] = (card, fan, rpm_lbl, pct_pill, temp_lbl, bar, pct_lbl)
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

    def _on_fan_mode_clicked(self, mode: str) -> None:
        if not self._fan_info.get("available"):
            return
        if mode == "manual":
            if self._curve.get("enabled"):
                self._set_curve_enabled(False)
            self._manual_selected = True
            self._update_fan_mode_buttons("manual")
            self.cpu_fan_scale.set_sensitive(True)
            self.gpu_fan_scale.set_sensitive(bool(self._fan_info.get("has_gpu_pwm", True)))
            self.btn_fan_apply.set_sensitive(self._on_run_action is not None)
            return
        self._manual_selected = False
        if self._curve.get("enabled"):
            self._set_curve_enabled(False)
        if self._on_run_action is None:
            return
        info = dict(self._fan_info)
        self._on_run_action(
            f"fan mode {mode}",
            lambda: set_fan_control_mode(mode, info),
        )

    def _apply_manual_speeds(self) -> None:
        if not self._fan_info.get("available") or self._on_run_action is None:
            return
        info = dict(self._fan_info)
        cpu_pct = int(round(self.cpu_fan_scale.get_value()))
        gpu_pct = int(round(self.gpu_fan_scale.get_value()))
        self._on_run_action(
            f"fan manual CPU {cpu_pct}% / GPU {gpu_pct}%",
            lambda: set_fan_control_mode("manual", info, cpu_pct=cpu_pct, gpu_pct=gpu_pct),
        )

    def _read_curve_from_ui(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.curve_switch.get_active()),
            "cpu": [[t, int(round(sc.get_value()))] for t, sc in self._cpu_curve_scales],
            "gpu": [[t, int(round(sc.get_value()))] for t, sc in self._gpu_curve_scales],
        }

    def _set_curve_enabled(self, enabled: bool) -> None:
        self._curve["enabled"] = enabled
        self._last_curve_target = None
        if self.curve_switch.get_active() != enabled:
            self._syncing_curve_switch = True
            try:
                self.curve_switch.set_active(enabled)
            finally:
                self._syncing_curve_switch = False
        save_fan_curve(self._curve)

    def _on_curve_toggled(self, sw: Gtk.Switch, _p) -> None:
        if self._syncing_curve_switch:
            return
        self._curve = self._read_curve_from_ui()
        self._last_curve_target = None
        save_fan_curve(self._curve)
        if sw.get_active() and self._fan_info.get("available"):
            self._manual_selected = False
        elif not sw.get_active() and self._fan_info.get("available") and not self._manual_selected:
            if self._on_run_action is not None:
                info = dict(self._fan_info)
                self._on_run_action(
                    "fan mode auto",
                    lambda i=info: set_fan_control_mode("auto", i),
                )

    def _save_curve(self) -> None:
        self._curve = self._read_curve_from_ui()
        self._last_curve_target = None
        save_fan_curve(self._curve)

    def _reset_curve(self) -> None:
        for (_, sc), (_, pct) in zip(self._cpu_curve_scales, DEFAULT_FAN_CURVE["cpu"]):
            sc.set_value(float(pct))
        for (_, sc), (_, pct) in zip(self._gpu_curve_scales, DEFAULT_FAN_CURVE["gpu"]):
            sc.set_value(float(pct))
        self._save_curve()

    def _apply_curve_async(self, info: dict[str, Any], cpu_pct: int, gpu_pct: int) -> None:
        threading.Thread(
            target=set_fan_control_mode,
            args=("manual", dict(info)),
            kwargs={"cpu_pct": cpu_pct, "gpu_pct": gpu_pct},
            daemon=True,
        ).start()

    def _update_fan_mode_buttons(self, active_mode: str) -> None:
        for btn, mode in (
            (self.btn_fan_auto, "auto"),
            (self.btn_fan_max, "max"),
            (self.btn_fan_manual, "manual"),
        ):
            (btn.add_css_class if mode == active_mode else btn.remove_css_class)("active")

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        fans = snap.get("fans") or {}
        temps = snap.get("temps") or {}
        profile = snap.get("profile")
        choices = snap.get("choices") or []
        fan_ctrl = snap.get("fan_control") or {"available": False, "mode": "readonly"}
        self._fan_info = fan_ctrl

        avail = bool(fan_ctrl.get("available"))
        can_act = avail and self._on_run_action is not None
        if avail:
            backend = fan_ctrl.get("backend") or "pwm"
            set_pill(self.hero_pill, f"PWM ACTIVE · {backend.upper()}", "green")
            set_pill(self.ctrl_pill, backend.upper(), "green")
            self.ctrl_reason_lbl.set_text(
                "Real hardware fan control available. Select Auto (firmware curve), Max, or Manual speeds (0–100%)."
            )
            cur_mode = "manual" if self._manual_selected else (fan_ctrl.get("mode") or "auto")
            self._update_fan_mode_buttons(cur_mode)
            if cur_mode != "manual" and not self._syncing_fan_sliders:
                self._syncing_fan_sliders = True
                try:
                    if fan_ctrl.get("cpu_pct") is not None:
                        self.cpu_fan_scale.set_value(float(fan_ctrl["cpu_pct"]))
                    if fan_ctrl.get("gpu_pct") is not None:
                        self.gpu_fan_scale.set_value(float(fan_ctrl["gpu_pct"]))
                finally:
                    self._syncing_fan_sliders = False
            manual_enabled = can_act and cur_mode == "manual"
            self.cpu_fan_scale.set_sensitive(manual_enabled)
            self.gpu_fan_scale.set_sensitive(manual_enabled and bool(fan_ctrl.get("has_gpu_pwm", True)))
            self.btn_fan_apply.set_sensitive(manual_enabled)
        else:
            set_pill(self.hero_pill, "READ-ONLY TACHOMETERS", "amber")
            set_pill(self.ctrl_pill, "NO PWM INTERFACE", "amber")
            self.ctrl_reason_lbl.set_text(
                fan_ctrl.get("reason")
                or "No writable hwmon PWM or linuwu-sense fan_speed interface detected on this kernel."
            )
            self._update_fan_mode_buttons("")
            self.cpu_fan_scale.set_sensitive(False)
            self.gpu_fan_scale.set_sensitive(False)
            self.btn_fan_apply.set_sensitive(False)

        for b in (self.btn_fan_auto, self.btn_fan_max, self.btn_fan_manual):
            b.set_sensitive(can_act)
        self.curve_switch.set_sensitive(avail)

        cpu_temp = temps.get("cpu_pkg", temps.get("cpu"))
        gpu_temp = temps.get("gpu")
        cpu_target = interpolate_fan_curve(self._curve["cpu"], cpu_temp)
        gpu_target = interpolate_fan_curve(self._curve["gpu"], gpu_temp)
        self.cpu_curve_target_lbl.set_text(
            f"Target: {cpu_temp} °C → {cpu_target}%" if cpu_temp is not None else f"Target: {cpu_target}%"
        )
        self.gpu_curve_target_lbl.set_text(
            f"Target: {gpu_temp} °C → {gpu_target}%" if gpu_temp is not None else f"Target: {gpu_target}%"
        )
        if not avail:
            set_pill(self.curve_pill, "NO PWM", "amber")
        elif self._curve.get("enabled"):
            critical = (
                (cpu_temp is not None and cpu_temp >= FAN_CURVE_CRITICAL_TEMP_C)
                or (gpu_temp is not None and gpu_temp >= FAN_CURVE_CRITICAL_TEMP_C)
            )
            set_pill(self.curve_pill, "SAFETY 100%" if critical else "ACTIVE", "red" if critical else "green")
            prev = self._last_curve_target
            if prev is None or abs(cpu_target - prev[0]) >= 2 or abs(gpu_target - prev[1]) >= 2 or critical:
                if prev != (cpu_target, gpu_target):
                    self._last_curve_target = (cpu_target, gpu_target)
                    self._apply_curve_async(fan_ctrl, cpu_target, gpu_target)
        else:
            set_pill(self.curve_pill, "OFF", "muted")

        self.fans_empty.set_visible(not bool(fans))
        for idx, rpm in sorted(fans.items()):
            _card, fan, rpm_lbl, pct_pill, temp_lbl, bar, pct_lbl = self._ensure_fan_card(idx)
            val = float(rpm)
            fan.set_rpm(val)
            rpm_lbl.set_text(f"{int(rpm)} RPM")
            frac = max(0.0, min(1.0, val / _MAX_FAN_RPM))
            pct_int = int(round(frac * 100.0))
            set_pill(pct_pill, f"{pct_int}%", "cyan" if pct_int < 70 else "amber" if pct_int < 88 else "red")
            bar.set_fraction(frac)
            pct_lbl.set_text(f"{pct_int}% of {int(_MAX_FAN_RPM)} RPM max")
            if idx == 1:
                t = temps.get("cpu_pkg", temps.get("cpu"))
                temp_lbl.set_text(f"CPU Temp: {t} °C" if t is not None else "CPU Temp: —")
                self.cpu_fan_live_lbl.set_text(f"{int(rpm)} RPM ({pct_int}%)")
            elif idx == 2:
                t = temps.get("gpu")
                temp_lbl.set_text(f"GPU Temp: {t} °C" if t is not None else "GPU Temp: —")
                self.gpu_fan_live_lbl.set_text(f"{int(rpm)} RPM ({pct_int}%)")
            else:
                temp_lbl.set_text("EC tachometer speed")

        if 1 in fans:
            self._fan1_hist.append(float(fans[1]))
        if 2 in fans:
            self._fan2_hist.append(float(fans[2]))
        self.rpm_chart.set_data(self._fan1_hist, secondary=self._fan2_hist, accent=self._accent)
        self._sync_profiles(choices, profile)
