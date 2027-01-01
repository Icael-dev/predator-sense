# SPDX-License-Identifier: GPL-2.0-only
"""Dedicated Game Sync page: automatic profile, RGB scene & fan mode per app/game."""
from __future__ import annotations

import datetime
import json
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import (
    POWER_LABELS,
    PredatorSenseClient,
    find_matching_game_rule,
    list_running_apps,
    load_game_sync,
    save_game_sync,
    set_fan_control_mode,
)
from app.widgets import (
    FacetedCard,
    make_card,
    make_label,
    make_pill,
    set_pill,
)


class GameSyncPage(Gtk.ScrolledWindow):
    """Automatic rule engine matching running processes to profile, scene & fan mode."""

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
        self._cfg: dict[str, Any] = load_game_sync()
        self._active_rule: dict[str, Any] | None = None
        self._pre_game_profile: str | None = None
        self._pre_game_fan_mode: str | None = None
        self._pre_game_rgb_snapshot: str | None = None
        self._daemon_check_ts: float = 0.0
        self._daemon_active: bool = False
        self._last_proc_refresh: float = 0.0
        self._last_proc_keys: list[str] = []
        self._last_log_text: str = ""
        self._choices_loaded: list[str] = []
        self._fan_info: dict[str, Any] = {"available": False, "mode": "readonly"}
        self._log_lines: deque[str] = deque(maxlen=25)
        self._scene_names: list[str] = sorted(
            self.client.list_unified_themes().keys()
        ) if self.client is not None else []
        self._anim_names: list[str] = sorted(
            self.client.list_animations().keys()
        ) if self.client is not None else []
        self._design_names: list[str] = sorted(
            self.client.list_designs().keys()
        ) if self.client is not None else []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(18)
        root.set_margin_bottom(26)
        root.set_margin_start(22)
        root.set_margin_end(22)
        self.set_child(root)

        # ---- Hero banner
        self.hero = FacetedCard("GAME SYNC", accent=self._accent, spacing=10)
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hleft.set_hexpand(True)
        hleft.append(make_label("Automatic Per-Game & App Profiles", "ps-hero-title"))
        hleft.append(make_label(
            "Detects running processes under /proc and automatically switches power profile, "
            "RGB scene / animation / design, and fan mode — restoring your previous state on exit.",
            "ps-muted", wrap=True,
        ))
        hrow.append(hleft)
        self.daemon_btn = Gtk.Button(label="Enable Daemon")
        self.daemon_btn.add_css_class("ps-btn-chip")
        self.daemon_btn.set_valign(Gtk.Align.CENTER)
        self.daemon_btn.set_tooltip_text("Run Game Sync in the background even when this window is closed.")
        self.daemon_btn.connect("clicked", lambda _b: self._on_toggle_daemon())
        self.status_pill = make_pill("OFF", "muted")
        self.master_switch = Gtk.Switch()
        self.master_switch.set_valign(Gtk.Align.CENTER)
        self.master_switch.set_active(bool(self._cfg.get("enabled", False)))
        self.master_switch.connect("notify::active", self._on_master_toggled)
        hrow.append(self.daemon_btn)
        hrow.append(self.status_pill)
        hrow.append(self.master_switch)
        self.hero.content.append(hrow)

        # Summary strip with subtle separator
        hero_div = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        hero_div.add_css_class("ps-divider")
        self.hero.content.append(hero_div)
        stats_grid = Gtk.Grid(column_spacing=24, row_spacing=4)
        stats_grid.set_column_homogeneous(True)
        self.stat_rules = self._kv(stats_grid, "CONFIGURED RULES", 0)
        self.stat_active = self._kv(stats_grid, "ACTIVE MATCH", 1)
        self.stat_restore = self._kv(stats_grid, "RESTORE ON EXIT", 2)
        self.stat_mode = self._kv(stats_grid, "CURRENT PROFILE", 3)
        self.hero.content.append(stats_grid)
        root.append(self.hero)

        # ---- Add New Rule card
        add_card = make_card("ps-card-flat", spacing=10)
        add_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        add_title = make_label("ADD NEW RULE", "ps-section-title")
        add_title.set_hexpand(True)
        add_hdr.append(add_title)
        add_hdr.append(make_label("Templates:", "ps-muted"))
        for tlabel, tprof, tfan in (
            ("Gaming", "performance", "max"),
            ("Work / Code", "balanced", "auto"),
            ("Media / Eco", "low-power", "auto"),
        ):
            tbtn = Gtk.Button(label=tlabel)
            tbtn.add_css_class("ps-btn-chip")
            tbtn.connect("clicked", lambda _b, p=tprof, f=tfan: self._apply_template(p, f))
            add_hdr.append(tbtn)
        add_card.append(add_hdr)

        row1 = Gtk.Grid(column_spacing=12, row_spacing=8)
        row1.set_column_homogeneous(True)
        nbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        nbox.append(make_label("FRIENDLY NAME (OPTIONAL)", "ps-kv-label"))
        self.entry_name = Gtk.Entry()
        self.entry_name.set_placeholder_text("e.g. Cyberpunk 2077")
        nbox.append(self.entry_name)
        pbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pbox.append(make_label("PROCESS MATCHER (REQUIRED)", "ps-kv-label"))
        self.entry_proc = Gtk.Entry()
        self.entry_proc.set_placeholder_text("e.g. cs2, cyberpunk2077, blender")
        pbox.append(self.entry_proc)
        row1.attach(nbox, 0, 0, 1, 1)
        row1.attach(pbox, 1, 0, 1, 1)
        add_card.append(row1)

        row2 = Gtk.Grid(column_spacing=12, row_spacing=8)
        row2.set_column_homogeneous(True)
        pr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pr_box.append(make_label("POWER PROFILE", "ps-kv-label"))
        self.combo_profile = Gtk.ComboBoxText()
        self.combo_profile.append("", "(keep current)")
        self.combo_profile.set_active(0)
        pr_box.append(self.combo_profile)

        sc_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sc_box.append(make_label("RGB SCENE / ANIM / DESIGN", "ps-kv-label"))
        self.combo_scene = Gtk.ComboBoxText()
        self.combo_scene.append("", "(keep current)")
        for sname in self._scene_names:
            self.combo_scene.append(f"scene:{sname}", f"Scene · {sname}")
        for aname in self._anim_names:
            self.combo_scene.append(f"anim:{aname}", f"Anim · {aname}")
        for dname in self._design_names:
            self.combo_scene.append(f"design:{dname}", f"Design · {dname}")
        self.combo_scene.set_active(0)
        sc_box.append(self.combo_scene)

        fn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        fn_box.append(make_label("FAN MODE (WMBH)", "ps-kv-label"))
        self.combo_fan = Gtk.ComboBoxText()
        self.combo_fan.append("", "(keep current)")
        self.combo_fan.append("auto", "Auto")
        self.combo_fan.append("max", "Max (Turbo)")
        self.combo_fan.set_active(0)
        fn_box.append(self.combo_fan)

        row2.attach(pr_box, 0, 0, 1, 1)
        row2.attach(sc_box, 1, 0, 1, 1)
        row2.attach(fn_box, 2, 0, 1, 1)
        add_card.append(row2)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.chk_restore = Gtk.CheckButton(label="Restore previous profile, RGB & fan mode when app exits")
        self.chk_restore.set_active(True)
        self.chk_restore.set_hexpand(True)
        add_btn = Gtk.Button(label="Add Rule")
        add_btn.add_css_class("ps-btn-primary")
        add_btn.connect("clicked", lambda _b: self._on_add_rule())
        foot.append(self.chk_restore)
        foot.append(add_btn)
        add_card.append(foot)
        self.add_err_label = make_label("", "ps-muted", wrap=True)
        self.add_err_label.set_visible(False)
        add_card.append(self.add_err_label)
        root.append(add_card)

        # ---- Configured Rules card
        rules_card = make_card("ps-card-flat", spacing=10)
        rhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rtitle = make_label("CONFIGURED RULES", "ps-section-title")
        rtitle.set_hexpand(True)
        self.rules_count_pill = make_pill("0 RULES", "muted")
        rhdr.append(rtitle)
        rhdr.append(self.rules_count_pill)
        rules_card.append(rhdr)
        self.rules_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        rules_card.append(self.rules_box)
        root.append(rules_card)

        # ---- Running processes quick-picker + Activity log side by side
        bot_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        bot_grid.set_column_homogeneous(True)
        bot_grid.set_vexpand(True)

        proc_card = make_card("ps-card-flat", spacing=10)
        proc_card.set_vexpand(True)
        phdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ptitle = make_label("RUNNING APPLICATIONS (QUICK PICK)", "ps-section-title")
        ptitle.set_hexpand(True)
        ref_btn = Gtk.Button(label="Refresh")
        ref_btn.add_css_class("ps-btn-chip")
        ref_btn.set_valign(Gtk.Align.CENTER)
        ref_btn.connect("clicked", lambda _b: self._refresh_processes())
        phdr.append(ptitle)
        phdr.append(ref_btn)
        proc_card.append(phdr)
        self.proc_flow = Gtk.FlowBox()
        self.proc_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.proc_flow.set_row_spacing(8)
        self.proc_flow.set_column_spacing(8)
        self.proc_flow.set_max_children_per_line(3)
        self.proc_flow.set_homogeneous(True)
        self.proc_flow.set_valign(Gtk.Align.START)
        proc_scroll = Gtk.ScrolledWindow()
        proc_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        proc_scroll.set_vexpand(True)
        proc_scroll.set_child(self.proc_flow)
        proc_card.append(proc_scroll)
        bot_grid.attach(proc_card, 0, 0, 1, 1)

        log_card = make_card("ps-card-flat", spacing=10)
        log_card.set_vexpand(True)
        lhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ltitle = make_label("ACTIVITY LOG", "ps-section-title")
        ltitle.set_hexpand(True)
        clr_log_btn = Gtk.Button(label="Clear")
        clr_log_btn.add_css_class("ps-btn-chip")
        clr_log_btn.set_valign(Gtk.Align.CENTER)
        clr_log_btn.connect("clicked", lambda _b: self._clear_log())
        lhdr.append(ltitle)
        lhdr.append(clr_log_btn)
        log_card.append(lhdr)
        self.log_lbl = make_label("No Game Sync events yet.", "ps-mono", wrap=True)
        self.log_lbl.set_selectable(True)
        self.log_lbl.set_valign(Gtk.Align.START)
        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        log_scroll.set_vexpand(True)
        log_scroll.set_child(self.log_lbl)
        log_card.append(log_scroll)
        bot_grid.attach(log_card, 1, 0, 1, 1)
        root.append(bot_grid)

        self._rebuild_rules()
        self._refresh_processes()
        self._sync_daemon_btn()
        self._refresh_summary(None)

    @staticmethod
    def _kv(grid: Gtk.Grid, title: str, col: int) -> Gtk.Label:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.append(make_label(title, "ps-kv-label"))
        val = make_label("—", "ps-kv-value")
        box.append(val)
        grid.attach(box, col, 0, 1, 1)
        return val

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.hero.set_accent(hex_color)

    def _log(self, msg: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self._log_lines.appendleft(f"{ts}  {msg}")
        self.log_lbl.set_text("\n".join(self._log_lines))

    def _clear_log(self) -> None:
        self._log_lines.clear()
        self._last_log_text = ""
        try:
            p = Path.home() / ".cache" / "predatorsense" / "gamesync.log"
            if not p.is_symlink() and p.is_file():
                p.unlink()
        except OSError:
            pass
        self.log_lbl.set_text("No Game Sync events yet.")

    def _sync_daemon_log(self) -> None:
        try:
            p = Path.home() / ".cache" / "predatorsense" / "gamesync.log"
            if p.is_symlink() or not p.is_file():
                return
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
            if txt and txt != self._last_log_text:
                self._last_log_text = txt
                self.log_lbl.set_text(txt)
        except OSError:
            pass

    def _read_daemon_state(self) -> dict[str, Any]:
        try:
            p = Path.home() / ".cache" / "predatorsense" / "gamesync_state.json"
            if not p.is_symlink() and p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except (OSError, ValueError):
            pass
        return {}

    def _apply_template(self, profile: str, fan_mode: str) -> None:
        self.combo_profile.set_active_id(profile)
        self.combo_fan.set_active_id(fan_mode)
        self.add_err_label.set_visible(False)

    def _sync_daemon_btn(self) -> None:
        if not hasattr(self, "daemon_btn"):
            return
        active = self._gamesyncd_active()
        self.daemon_btn.set_label("Stop Daemon" if active else "Enable Daemon")
        (self.daemon_btn.add_css_class if active else self.daemon_btn.remove_css_class)("active")

    def _on_toggle_daemon(self) -> None:
        active = self._gamesyncd_active()
        cmd = ["systemctl", "--user", "disable" if active else "enable", "--now", "predatorsense-gamesync.service"]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3.0)
            self._daemon_check_ts = 0.0
            self._sync_daemon_btn()
            self._log("Background daemon stopped." if active else "Background daemon enabled & started.")
        except (OSError, subprocess.SubprocessError) as exc:
            self._log(f"Daemon toggle failed: {exc}")

    def _refresh_processes(self, *, only_if_changed: bool = False) -> None:
        apps = list_running_apps(limit=20)
        keys = [f"{a['label']}|{a['process']}" for a in apps]
        if only_if_changed and keys == self._last_proc_keys:
            return
        self._last_proc_keys = keys
        while (child := self.proc_flow.get_first_child()) is not None:
            self.proc_flow.remove(child)
        if not apps:
            self.proc_flow.append(make_label("No open applications detected.", "ps-muted"))
            return
        for app_info in apps:
            label = app_info["label"]
            proc = app_info["process"]
            btn = Gtk.Button(label=label)
            btn.add_css_class("ps-btn-chip")
            btn.set_tooltip_text(f"Use '{label}' (process: {proc})")
            btn.connect("clicked", lambda _b, l=label, p=proc: self._prefill_process(l, p))
            self.proc_flow.append(btn)

    def _prefill_process(self, label: str, proc: str) -> None:
        self.entry_proc.set_text(proc)
        self.entry_name.set_text(label)

    @staticmethod
    def _rgb_profile_path() -> Path:
        return Path.home() / ".config" / "predatorsense" / "profiles" / "default.json"

    def _snapshot_rgb(self) -> str | None:
        try:
            p = self._rgb_profile_path()
            if not p.is_symlink() and p.is_file():
                raw = p.read_text(encoding="utf-8")
                json.loads(raw)
                return raw
        except (OSError, ValueError):
            pass
        return None

    def _restore_rgb(self, snapshot: str | None) -> None:
        if not snapshot or self.client is None:
            return
        try:
            p = self._rgb_profile_path()
            if p.is_symlink():
                return
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(snapshot, encoding="utf-8")
            tmp.replace(p)
        except OSError:
            return
        self._run_action(
            "game-sync restore → RGB",
            lambda: self.client.profile_load("default"),
        )

    def _on_master_toggled(self, sw: Gtk.Switch, _p) -> None:
        enabled = bool(sw.get_active())
        self._cfg["enabled"] = enabled
        save_game_sync(self._cfg)
        self._log("Game Sync enabled." if enabled else "Game Sync disabled.")
        if not enabled:
            prev_rule = self._active_rule
            restore_prof = self._pre_game_profile
            restore_fan = self._pre_game_fan_mode
            restore_rgb = self._pre_game_rgb_snapshot
            self._active_rule = None
            self._pre_game_profile = None
            self._pre_game_fan_mode = None
            self._pre_game_rgb_snapshot = None
            if prev_rule is not None and bool(prev_rule.get("restore_on_exit", True)) and self.client is not None:
                if restore_prof:
                    self._run_action(
                        f"game-sync restore → {restore_prof}",
                        lambda p=restore_prof: self.client.set_power_profile(p),
                    )
                if restore_fan in ("auto", "max") and self._fan_info.get("available"):
                    info = dict(self._fan_info)
                    self._run_action(
                        f"game-sync restore fan → {restore_fan}",
                        lambda m=restore_fan, i=info: set_fan_control_mode(m, i),
                    )
                if restore_rgb and prev_rule.get("scene"):
                    self._restore_rgb(restore_rgb)
                self._log(
                    f"Disabled during '{prev_rule.get('name') or prev_rule.get('process')}' "
                    f"→ restored {POWER_LABELS.get(restore_prof, restore_prof) if restore_prof else 'state'}."
                )
            if prev_rule is not None:
                self._rebuild_rules()
        self._refresh_summary(None)

    def _on_add_rule(self) -> None:
        proc = self.entry_proc.get_text().strip()
        name = self.entry_name.get_text().strip() or proc
        prof = self.combo_profile.get_active_id() or ""
        scene = self.combo_scene.get_active_id() or ""
        fan_mode = self.combo_fan.get_active_id() or ""
        if not proc:
            self.add_err_label.set_text("Enter a process matcher (or click a running app below).")
            self.add_err_label.set_visible(True)
            return
        if not prof and not scene and not fan_mode:
            self.add_err_label.set_text("Choose at least one action: Power Profile, RGB, or Fan Mode.")
            self.add_err_label.set_visible(True)
            return
        self.add_err_label.set_visible(False)
        new_rule = {
            "name": name,
            "process": proc,
            "profile": prof,
            "scene": scene,
            "fan_mode": fan_mode,
            "enabled": True,
            "restore_on_exit": bool(self.chk_restore.get_active()),
        }
        # Update existing rule for the same process (case-insensitive) instead of duplicating.
        existing_idx = next(
            (i for i, r in enumerate(self._cfg["rules"]) if str(r.get("process", "")).strip().lower() == proc.lower()),
            None,
        )
        if existing_idx is not None:
            self._cfg["rules"][existing_idx] = new_rule
            action_msg = f"Updated rule '{name}' ({proc})."
        else:
            self._cfg["rules"].append(new_rule)
            action_msg = f"Added rule '{name}' ({proc})."
        save_game_sync(self._cfg)
        self._log(action_msg)
        self.entry_name.set_text("")
        self.entry_proc.set_text("")
        self.combo_profile.set_active_id("")
        self.combo_scene.set_active_id("")
        self.combo_fan.set_active_id("")
        self._rebuild_rules()
        self._refresh_summary(None)

    def _on_toggle_rule(self, idx: int, sw: Gtk.Switch) -> None:
        rules = self._cfg.get("rules") or []
        if 0 <= idx < len(rules):
            rules[idx]["enabled"] = bool(sw.get_active())
            save_game_sync(self._cfg)
            label = rules[idx].get("name") or rules[idx].get("process")
            self._log(f"{'Enabled' if rules[idx]['enabled'] else 'Disabled'} rule '{label}'.")
            self._refresh_summary(None)

    def _on_edit_rule(self, idx: int) -> None:
        rules = self._cfg.get("rules") or []
        if not (0 <= idx < len(rules)):
            return
        rule = rules[idx]
        self.entry_name.set_text(str(rule.get("name") or ""))
        self.entry_proc.set_text(str(rule.get("process") or ""))
        self.combo_profile.set_active_id(str(rule.get("profile") or ""))
        sc = str(rule.get("scene") or "")
        if sc and ":" not in sc:
            sc = f"scene:{sc}"
        self.combo_scene.set_active_id(sc)
        self.combo_fan.set_active_id(str(rule.get("fan_mode") or ""))
        self.chk_restore.set_active(bool(rule.get("restore_on_exit", True)))
        self.add_err_label.set_visible(False)
        self.entry_proc.grab_focus()

    def _on_remove_rule(self, idx: int) -> None:
        rules = self._cfg.get("rules") or []
        if 0 <= idx < len(rules):
            removed = rules.pop(idx)
            save_game_sync(self._cfg)
            self._log(f"Removed rule '{removed.get('name') or removed.get('process')}'.")
            self._rebuild_rules()
            self._refresh_summary(None)

    def _apply_rule_actions(self, rule: dict[str, Any], *, reason: str = "matched") -> None:
        if self.client is None:
            return
        name = rule.get("name") or rule.get("process")
        prof = rule.get("profile") or ""
        scene = rule.get("scene") or ""
        fan_mode = rule.get("fan_mode") or ""
        parts = []
        if prof:
            parts.append(POWER_LABELS.get(prof, prof))
            self._run_action(
                f"game-sync {name} → {prof}",
                lambda p=prof: self.client.set_power_profile(p),
            )
        if scene:
            if scene.startswith("anim:"):
                aname = scene.split(":", 1)[1]
                parts.append(f"anim:{aname}")
                self._run_action(
                    f"game-sync anim → {aname}",
                    lambda a=aname: self.client.rgb_animate(a),
                )
            elif scene.startswith("design:"):
                dname = scene.split(":", 1)[1]
                parts.append(f"design:{dname}")
                self._run_action(
                    f"game-sync design → {dname}",
                    lambda d=dname: self.client.rgb_design(d),
                )
            else:
                sname = scene.split(":", 1)[1] if scene.startswith("scene:") else scene
                parts.append(f"scene:{sname}")
                self._run_action(
                    f"game-sync scene → {sname}",
                    lambda s=sname: self.client.unified_apply(s),
                )
        if fan_mode in ("auto", "max") and self._fan_info.get("available"):
            parts.append(f"fan:{fan_mode}")
            info = dict(self._fan_info)
            self._run_action(
                f"game-sync fan → {fan_mode}",
                lambda m=fan_mode, i=info: set_fan_control_mode(m, i),
            )
        self._log(f"{reason.capitalize()} '{name}' → {' · '.join(parts) or 'no action'}")

    def _rebuild_rules(self) -> None:
        while (child := self.rules_box.get_first_child()) is not None:
            self.rules_box.remove(child)
        rules = self._cfg.get("rules") or []
        set_pill(self.rules_count_pill, f"{len(rules)} RULE{'S' if len(rules) != 1 else ''}", "cyan" if rules else "muted")
        if not rules:
            self.rules_box.append(make_label(
                "No Game Sync rules configured yet. Use the form above or click a running process below.",
                "ps-muted", wrap=True,
            ))
            return
        for idx, rule in enumerate(rules):
            rcard = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            rcard.set_margin_top(2)
            rcard.set_margin_bottom(2)

            sw = Gtk.Switch()
            sw.set_active(bool(rule.get("enabled", True)))
            sw.set_valign(Gtk.Align.CENTER)
            sw.connect("notify::active", lambda s, _p, i=idx: self._on_toggle_rule(i, s))
            rcard.append(sw)

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            info.set_hexpand(True)
            title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            title_row.append(make_label(rule.get("name") or rule["process"], "ps-kv-value"))
            title_row.append(make_pill(rule["process"], "muted"))
            if self._active_rule and str(self._active_rule.get("process") or "").lower() == str(rule.get("process") or "").lower():
                title_row.append(make_pill("ACTIVE", "green"))
            info.append(title_row)

            pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            if rule.get("profile"):
                pills.append(make_pill(f"Profile: {POWER_LABELS.get(rule['profile'], rule['profile'])}", "cyan"))
            if rule.get("scene"):
                sc = str(rule["scene"])
                lbl = sc.replace(":", ": ", 1).capitalize() if ":" in sc else f"Scene: {sc}"
                pills.append(make_pill(lbl, "amber"))
            if rule.get("fan_mode"):
                pills.append(make_pill(f"Fan: {rule['fan_mode'].upper()}", "green"))
            if rule.get("restore_on_exit", True):
                pills.append(make_pill("Restore on exit", "muted"))
            info.append(pills)
            rcard.append(info)

            edit_btn = Gtk.Button(label="Edit")
            edit_btn.add_css_class("ps-btn-chip")
            edit_btn.set_valign(Gtk.Align.CENTER)
            edit_btn.connect("clicked", lambda _b, i=idx: self._on_edit_rule(i))
            rcard.append(edit_btn)

            test_btn = Gtk.Button(label="Test")
            test_btn.add_css_class("ps-btn-chip")
            test_btn.set_valign(Gtk.Align.CENTER)
            test_btn.set_sensitive(self.client is not None)
            test_btn.connect("clicked", lambda _b, r=dict(rule): self._apply_rule_actions(r, reason="test"))
            rcard.append(test_btn)

            rm_btn = Gtk.Button(label="Remove")
            rm_btn.add_css_class("ps-btn-danger")
            rm_btn.set_valign(Gtk.Align.CENTER)
            rm_btn.connect("clicked", lambda _b, i=idx: self._on_remove_rule(i))
            rcard.append(rm_btn)
            self.rules_box.append(rcard)

    def _refresh_summary(self, current_profile: str | None) -> None:
        rules = self._cfg.get("rules") or []
        enabled_count = sum(1 for r in rules if r.get("enabled", True))
        self.stat_rules.set_text(f"{enabled_count} / {len(rules)} enabled")
        if self._active_rule is not None:
            self.stat_active.set_text(self._active_rule.get("name") or self._active_rule.get("process") or "—")
        else:
            self.stat_active.set_text("None")
        self.stat_restore.set_text(
            POWER_LABELS.get(self._pre_game_profile, self._pre_game_profile)
            if self._pre_game_profile else "—"
        )
        self.stat_mode.set_text(
            POWER_LABELS.get(current_profile, current_profile) if current_profile else "—"
        )

    def _gamesyncd_active(self) -> bool:
        now = time.monotonic()
        if (now - self._daemon_check_ts) >= 5.0:
            self._daemon_check_ts = now
            try:
                rc = subprocess.run(
                    ["systemctl", "--user", "is-active", "--quiet", "predatorsense-gamesync.service"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                ).returncode
                self._daemon_active = rc == 0
            except (OSError, subprocess.SubprocessError):
                self._daemon_active = False
        return self._daemon_active

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        choices = snap.get("choices") or []
        current_profile = snap.get("profile")
        self._fan_info = snap.get("fan_control") or {"available": False, "mode": "readonly"}

        if choices != self._choices_loaded:
            self._choices_loaded = list(choices)
            prev_id = self.combo_profile.get_active_id() or ""
            self.combo_profile.remove_all()
            self.combo_profile.append("", "(keep current)")
            for c in choices:
                self.combo_profile.append(c, POWER_LABELS.get(c, c))
            self.combo_profile.set_active_id(prev_id)

        if not self._cfg.get("enabled"):
            set_pill(self.status_pill, "OFF", "muted")
            self._refresh_summary(current_profile)
            return

        matched = find_matching_game_rule(self._cfg.get("rules") or [])
        now_ts = time.monotonic()
        if (now_ts - self._last_proc_refresh) >= 4.0:
            self._last_proc_refresh = now_ts
            self._refresh_processes(only_if_changed=True)
        daemon_on = self._gamesyncd_active()
        self._sync_daemon_btn()
        if daemon_on:
            self._sync_daemon_log()
            dstate = self._read_daemon_state()
            self._pre_game_profile = dstate.get("pre_profile")
            # Background daemon owns rule execution & restore so GUI never double-fires.
            prev_proc = self._active_rule.get("process") if self._active_rule else None
            if matched is not None:
                label = matched.get("name") or matched.get("process")
                set_pill(self.status_pill, f"DAEMON · {str(label).upper()}", "green")
                self._active_rule = matched
            else:
                set_pill(self.status_pill, "DAEMON WATCHING", "cyan")
                self._active_rule = None
            new_proc = self._active_rule.get("process") if self._active_rule else None
            if new_proc != prev_proc:
                self._rebuild_rules()
            self._refresh_summary(current_profile)
            return

        if matched is not None:
            label = matched.get("name") or matched.get("process")
            set_pill(self.status_pill, f"ACTIVE: {str(label).upper()}", "green")
            if self._active_rule != matched:
                if self._active_rule is None:
                    self._pre_game_profile = current_profile
                    self._pre_game_fan_mode = self._fan_info.get("mode") if self._fan_info.get("available") else None
                    self._pre_game_rgb_snapshot = self._snapshot_rgb()
                self._active_rule = matched
                self._apply_rule_actions(matched, reason="matched")
                self._rebuild_rules()
        else:
            set_pill(self.status_pill, "WATCHING", "cyan")
            if self._active_rule is not None:
                prev_rule = self._active_rule
                should_restore = bool(prev_rule.get("restore_on_exit", True))
                restore_prof = self._pre_game_profile
                restore_fan = self._pre_game_fan_mode
                restore_rgb = self._pre_game_rgb_snapshot
                self._active_rule = None
                self._pre_game_profile = None
                self._pre_game_fan_mode = None
                self._pre_game_rgb_snapshot = None
                if should_restore and self.client is not None:
                    if restore_prof:
                        self._run_action(
                            f"game-sync restore → {restore_prof}",
                            lambda p=restore_prof: self.client.set_power_profile(p),
                        )
                    if restore_fan in ("auto", "max") and self._fan_info.get("available"):
                        info = dict(self._fan_info)
                        self._run_action(
                            f"game-sync restore fan → {restore_fan}",
                            lambda m=restore_fan, i=info: set_fan_control_mode(m, i),
                        )
                    if restore_rgb and prev_rule.get("scene"):
                        self._restore_rgb(restore_rgb)
                    self._log(
                        f"Exited '{prev_rule.get('name') or prev_rule.get('process')}' "
                        f"→ restored {POWER_LABELS.get(restore_prof, restore_prof) if restore_prof else 'state'}."
                    )
                self._rebuild_rules()

        self._refresh_summary(current_profile)
