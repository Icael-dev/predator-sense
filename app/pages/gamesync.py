# SPDX-License-Identifier: GPL-2.0-only
"""Dedicated Game Sync page: automatic profile, RGB scene & fan mode per app/game."""
from __future__ import annotations

import datetime
import json
import re
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk

from app.data import (
    POWER_LABELS,
    PredatorSenseClient,
    find_matching_game_rule,
    list_running_apps,
    load_game_sync,
    parse_color,
    read_active_design,
    read_bg_status,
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


_GDK_TO_KEYMAP = {
    "Escape": "Esc",
    "BackSpace": "Backspace",
    "Return": "Return",
    "KP_Enter": "NumEnter",
    "space": "Space",
    "Tab": "Tab",
    "ISO_Left_Tab": "Tab",
    "Caps_Lock": "CapsLock",
    "Shift_L": "LShift",
    "Shift_R": "RShift",
    "Control_L": "Ctrl",
    "Control_R": "RCtrl",
    "Alt_L": "LAlt",
    "Alt_R": "RAlt",
    "ISO_Level3_Shift": "RAlt",
    "Super_L": "Windows",
    "Super_R": "Windows",
    "Menu": "Options",
    "Delete": "Del",
    "Insert": "Ins",
    "Print": "PrtSc",
    "Num_Lock": "NumLk",
    "KP_Decimal": "Num.",
    "KP_Divide": "Num/",
    "KP_Multiply": "*",
    "KP_Subtract": "-",
    "KP_Add": "+",
    "Up": "Up",
    "Down": "Down",
    "Left": "Left",
    "Right": "Right",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "semicolon": ";",
    "apostrophe": "'",
    "bracketleft": "[",
    "bracketright": "]",
    "backslash": "\\",
    "minus": "-",
    "equal": "=",
    "grave": "`",
    "XF86AudioPlay": "PlayPause",
    "XF86AudioPrev": "Backward",
    "XF86AudioNext": "Forward",
}


def _gdk_keyval_to_name(keyval: int) -> str | None:
    raw = Gdk.keyval_name(keyval) or ""
    if not raw:
        return None
    if raw in _GDK_TO_KEYMAP:
        return _GDK_TO_KEYMAP[raw]
    if raw.startswith("KP_") and len(raw) == 4 and raw[3].isdigit():
        return f"Num{raw[3]}"
    if len(raw) == 1:
        return raw.upper() if raw.isalpha() else raw
    if raw.startswith("F") and raw[1:].isdigit():
        return raw
    return None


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
        cap_btn = Gtk.Button(label="Capture Keys…")
        cap_btn.add_css_class("ps-btn-chip")
        cap_btn.set_tooltip_text("Press physical keys on your keyboard to save a custom RGB layout for this game.")
        cap_btn.connect("clicked", lambda _b: self._open_key_capture_dialog())
        add_btn = Gtk.Button(label="Add Rule")
        add_btn.add_css_class("ps-btn-primary")
        add_btn.connect("clicked", lambda _b: self._on_add_rule())
        foot.append(self.chk_restore)
        foot.append(cap_btn)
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

    def _restore_state_seq(
        self,
        prev_rule: dict[str, Any],
        restore_prof: str | None,
        restore_fan: str | None,
        restore_rgb: str | None,
        *,
        label: str,
    ) -> None:
        """Restore RGB, power profile, and fan mode sequentially on one thread.

        Running RGB first guarantees profile_load("default")'s power-policy
        re-apply never races with or overwrites restore_prof.
        """
        if self.client is None:
            return
        fan_info = dict(self._fan_info)
        want_rgb = bool(restore_rgb and prev_rule.get("scene"))
        rgb_path = self._rgb_profile_path()

        def _do_restore():
            last_res = None
            if want_rgb and restore_rgb:
                try:
                    if not rgb_path.is_symlink():
                        rgb_path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = rgb_path.with_suffix(".tmp")
                        tmp.write_text(restore_rgb, encoding="utf-8")
                        tmp.replace(rgb_path)
                        last_res = self.client.profile_load("default")
                except OSError:
                    pass
            if restore_prof:
                last_res = self.client.set_power_profile(restore_prof)
            if restore_fan in ("auto", "max") and fan_info.get("available"):
                last_res = set_fan_control_mode(restore_fan, fan_info)
            return last_res

        self._run_action(label, _do_restore)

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
                name = prev_rule.get("name") or prev_rule.get("process")
                self._restore_state_seq(
                    prev_rule, restore_prof, restore_fan, restore_rgb,
                    label=f"game-sync restore ({name})",
                )
                self._log(
                    f"Disabled during '{name}' "
                    f"→ restored {POWER_LABELS.get(restore_prof, restore_prof) if restore_prof else 'state'}."
                )
            if prev_rule is not None:
                self._rebuild_rules()
        self._refresh_summary(None)

    def _rebuild_scene_combo(self, select_id: str | None = None) -> None:
        prev = select_id if select_id is not None else (self.combo_scene.get_active_id() or "")
        if self.client is not None:
            self._design_names = sorted(self.client.list_designs().keys())
        self.combo_scene.remove_all()
        self.combo_scene.append("", "(keep current)")
        for sname in self._scene_names:
            self.combo_scene.append(f"scene:{sname}", f"Scene · {sname}")
        for aname in self._anim_names:
            self.combo_scene.append(f"anim:{aname}", f"Anim · {aname}")
        for dname in self._design_names:
            self.combo_scene.append(f"design:{dname}", f"Design · {dname}")
        if not self.combo_scene.set_active_id(prev):
            self.combo_scene.set_active(0)

    def _open_key_capture_dialog(self) -> None:
        """Open a modal that records pressed physical keys into a custom per-game JSON design."""
        dlg = Gtk.Window(title="Capture Custom Game Keys")
        dlg.set_modal(True)
        dlg.set_default_size(560, 440)
        dlg.set_resizable(False)
        root_win = self.get_root()
        if isinstance(root_win, Gtk.Window):
            dlg.set_transient_for(root_win)

        css = Gtk.CssProvider()
        css.load_from_data(b"window.ps-cap-dlg { background-color: #14161b; background-image: none; color: #eaeff5; }")
        dlg.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        dlg.add_css_class("ps-cap-dlg")

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_margin_top(18)
        outer.set_margin_bottom(18)
        outer.set_margin_start(20)
        outer.set_margin_end(20)
        dlg.set_child(outer)

        outer.append(make_label("CREATE CUSTOM KEYBOARD LAYOUT", "ps-section-title"))
        outer.append(make_label(
            "Press the keys you want to highlight on your keyboard. Toggle capture off while typing a name or color.",
            "ps-muted", wrap=True,
        ))

        top_grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        top_grid.set_column_homogeneous(True)
        name_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        name_box.append(make_label("DESIGN NAME", "ps-kv-label"))
        default_name = (self.entry_name.get_text().strip() or self.entry_proc.get_text().strip() or "custom_game")
        default_name = re.sub(r"\.exe$", "", default_name, flags=re.IGNORECASE)
        name_entry = Gtk.Entry()
        name_entry.set_text(default_name)
        name_box.append(name_entry)

        key_col_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        key_col_box.append(make_label("KEY COLOR (#RRGGBB)", "ps-kv-label"))
        key_col_entry = Gtk.Entry()
        key_col_entry.set_text("#00ff88")
        key_col_box.append(key_col_entry)

        base_col_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        base_col_box.append(make_label("BASE COLOR (#RRGGBB)", "ps-kv-label"))
        base_col_entry = Gtk.Entry()
        base_col_entry.set_text("#080814")
        base_col_box.append(base_col_entry)

        top_grid.attach(name_box, 0, 0, 1, 1)
        top_grid.attach(key_col_box, 1, 0, 1, 1)
        top_grid.attach(base_col_box, 2, 0, 1, 1)
        outer.append(top_grid)

        # Quick color swatches
        sw_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for hx in ("#00e5ff", "#00ff88", "#ffcc00", "#ff6600", "#ff2244", "#b44cff", "#ffffff"):
            sw = Gtk.Button()
            sw.add_css_class("ps-swatch")
            sw.set_size_request(28, 22)
            p = Gtk.CssProvider()
            p.load_from_data(f"button.ps-swatch {{ background-color: {hx}; background-image: none; border-radius: 4px; }}".encode())
            sw.get_style_context().add_provider(p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            sw.connect("clicked", lambda _b, c=hx: key_col_entry.set_text(c))
            sw_row.append(sw)
        outer.append(sw_row)

        cap_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        cap_toggle = Gtk.ToggleButton(label="● Listening for key presses")
        cap_toggle.add_css_class("ps-btn-chip")
        cap_toggle.set_active(True)
        cap_count = make_pill("0 KEYS", "muted")
        cap_bar.append(cap_toggle)
        cap_bar.append(cap_count)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        cap_bar.append(spacer)
        clr_btn = Gtk.Button(label="Clear")
        clr_btn.add_css_class("ps-btn-chip")
        cap_bar.append(clr_btn)
        outer.append(cap_bar)

        captured: dict[str, str] = {}
        chips_flow = Gtk.FlowBox()
        chips_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        chips_flow.set_row_spacing(6)
        chips_flow.set_column_spacing(6)
        chips_flow.set_valign(Gtk.Align.START)
        chips_scroll = Gtk.ScrolledWindow()
        chips_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        chips_scroll.set_vexpand(True)
        chips_scroll.set_child(chips_flow)
        outer.append(chips_scroll)

        def _render_chips() -> None:
            while (ch := chips_flow.get_first_child()) is not None:
                chips_flow.remove(ch)
            set_pill(cap_count, f"{len(captured)} KEY{'S' if len(captured) != 1 else ''}", "green" if captured else "muted")
            for kname, kcol in sorted(captured.items()):
                kb = Gtk.Button(label=f"{kname} · {kcol} ×")
                kb.add_css_class("ps-btn-chip")
                kb.connect("clicked", lambda _b, kn=kname: (captured.pop(kn, None), _render_chips()))
                chips_flow.append(kb)

        def _on_toggle(tb: Gtk.ToggleButton) -> None:
            tb.set_label("● Listening for key presses" if tb.get_active() else "○ Paused (typing mode)")

        cap_toggle.connect("toggled", _on_toggle)
        clr_btn.connect("clicked", lambda _b: (captured.clear(), _render_chips()))

        # Pause capture automatically while typing in text entries
        for ent in (name_entry, key_col_entry, base_col_entry):
            fc = Gtk.EventControllerFocus()
            fc.connect("enter", lambda _c: cap_toggle.set_active(False))
            ent.add_controller(fc)

        key_ctrl = Gtk.EventControllerKey()
        def _on_key_pressed(_c, keyval, _keycode, _state) -> bool:
            if not cap_toggle.get_active():
                return False
            mapped = _gdk_keyval_to_name(keyval)
            if not mapped:
                return False
            col = parse_color(key_col_entry.get_text()) or "#00ff88"
            captured[mapped] = col
            _render_chips()
            return True
        key_ctrl.connect("key-pressed", _on_key_pressed)
        dlg.add_controller(key_ctrl)

        err_lbl = make_label("", "ps-muted", wrap=True)
        err_lbl.set_visible(False)
        outer.append(err_lbl)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        b_sp = Gtk.Box()
        b_sp.set_hexpand(True)
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("ps-btn-chip")
        cancel_btn.connect("clicked", lambda _b: dlg.close())
        save_btn = Gtk.Button(label="Save & Select Design")
        save_btn.add_css_class("ps-btn-primary")
        def _on_save(_b) -> None:
            if not captured:
                err_lbl.set_text("Press at least one key first.")
                err_lbl.set_visible(True)
                return
            raw_name = name_entry.get_text().strip() or "custom_game"
            slug = re.sub(r"[^a-z0-9]+", "_", raw_name.lower()).strip("_") or "custom_game"
            base_col = parse_color(base_col_entry.get_text()) or "#080814"
            out_dir = Path.home() / ".config" / "predatorsense" / "designs"
            out_path = out_dir / f"{slug}.json"
            if out_path.is_symlink():
                err_lbl.set_text(f"Refusing to write symlink: {out_path}")
                err_lbl.set_visible(True)
                return
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
                payload = {
                    "name": raw_name,
                    "description": f"Custom Game Sync layout for {raw_name}",
                    "base_color": base_col,
                    "keys": dict(sorted(captured.items())),
                }
                tmp = out_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
                tmp.replace(out_path)
            except OSError as exc:
                err_lbl.set_text(f"Failed to save design: {exc}")
                err_lbl.set_visible(True)
                return
            self._rebuild_scene_combo(select_id=f"design:{slug}")
            self.add_err_label.set_visible(False)
            self._log(f"Saved custom design '{slug}' ({len(captured)} keys).")
            dlg.close()
        save_btn.connect("clicked", _on_save)
        btns.append(b_sp)
        btns.append(cancel_btn)
        btns.append(save_btn)
        outer.append(btns)
        dlg.present()

    def _save_captured_cells_design(self, rule_name: str, cells: dict[str, str]) -> str:
        """Persist captured per-key cell colors as a Game Sync custom design JSON."""
        raw_name = (rule_name or "custom_game").strip() or "custom_game"
        slug = re.sub(r"[^a-z0-9]+", "_", raw_name.lower()).strip("_") or "custom_game"
        out_dir = Path.home() / ".config" / "predatorsense" / "designs"
        out_path = out_dir / f"{slug}.json"
        if out_path.is_symlink():
            return ""
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "name": raw_name,
                "description": f"Custom Game Sync layout for {raw_name}",
                "base_color": "#000000",
                "cells": dict(sorted(cells.items(), key=lambda kv: int(kv[0]))),
            }
            tmp = out_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            tmp.replace(out_path)
        except OSError:
            return ""
        self._rebuild_scene_combo()
        # Clear pinned overlay after capturing it into the rule's design so those
        # game-specific keys don't linger or get resurrected after the game exits.
        try:
            cache_dir = Path.home() / ".cache" / "predatorsense"
            for fname in ("key_overlay.json", "key_overlay_base.json"):
                fp = cache_dir / fname
                if not fp.is_symlink() and fp.exists():
                    fp.unlink()
        except OSError:
            pass
        self._log(f"Captured {len(cells)} active key(s) into design '{slug}' (cleared live pins).")
        return f"design:{slug}"

    @staticmethod
    def _read_overlay_cells() -> dict[str, str]:
        out: dict[str, str] = {}
        try:
            p = Path.home() / ".cache" / "predatorsense" / "key_overlay.json"
            if p.is_symlink() or not p.is_file():
                return out
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(v, (list, tuple)) and len(v) == 3:
                        r, g, b = (max(0, min(255, int(c))) for c in v)
                        if r or g or b:
                            out[str(int(k))] = f"#{r:02x}{g:02x}{b:02x}"
        except (OSError, ValueError):
            pass
        return out

    def _capture_current_rgb(self, rule_name: str = "") -> str:
        """Capture currently active animation, per-key design, custom keys, or EC effect."""
        bg = read_bg_status()
        if bg.get("running") and bg.get("anim_name"):
            return f"anim:{bg['anim_name']}"
        overlay_cells = self._read_overlay_cells()
        try:
            p = self._rgb_profile_path()
            if not p.is_symlink() and p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    anim = data.get("animation_name")
                    if isinstance(anim, str) and anim:
                        return f"anim:{anim}"
                    mode = str(data.get("mode") or "").strip().lower()
                    if mode == "perkey":
                        dname = data.get("design_name")
                        if isinstance(dname, str) and dname and not overlay_cells:
                            slug = re.sub(r"[^a-z0-9]+", "_", dname.lower()).strip("_")
                            matched = next(
                                (d for d in self._design_names if re.sub(r"[^a-z0-9]+", "_", d.lower()).strip("_") == slug),
                                dname,
                            )
                            return f"design:{matched}"
                        # Raw Custom Keys (or design + pinned overlay): capture exact lit cells.
                        cells: dict[str, str] = {}
                        fhex = data.get("frame_hex")
                        if isinstance(fhex, str) and len(fhex) >= 6:
                            try:
                                buf = bytes.fromhex(fhex)
                                for idx in range(len(buf) // 3):
                                    r, g, b = buf[idx * 3], buf[idx * 3 + 1], buf[idx * 3 + 2]
                                    if r or g or b:
                                        cells[str(idx)] = f"#{r:02x}{g:02x}{b:02x}"
                            except ValueError:
                                pass
                        cells.update(overlay_cells)
                        if cells:
                            return self._save_captured_cells_design(rule_name, cells)
                    elif mode and mode != "off":
                        col = parse_color(str(data.get("color") or ""))
                        return f"ec:{mode}:{col}" if col else f"ec:{mode}"
        except (OSError, ValueError):
            pass
        if overlay_cells:
            return self._save_captured_cells_design(rule_name, overlay_cells)
        design = read_active_design()
        if design:
            slug = re.sub(r"[^a-z0-9]+", "_", design.lower()).strip("_")
            matched = next(
                (d for d in self._design_names if re.sub(r"[^a-z0-9]+", "_", d.lower()).strip("_") == slug),
                None,
            )
            if matched:
                return f"design:{matched}"
        return ""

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
        # When left on "(keep current)", capture whatever is currently active.
        if not prof and self.client is not None:
            prof = self.client.get_power_profile() or ""
        if not scene:
            scene = self._capture_current_rgb(rule_name=name)
        if not fan_mode and self._fan_info.get("available"):
            cur_fan = str(self._fan_info.get("mode") or "").lower()
            if cur_fan in ("auto", "max"):
                fan_mode = cur_fan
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
        if sc and not self.combo_scene.set_active_id(sc):
            if sc.startswith("ec:"):
                ec_parts = sc.split(":", 2)
                lbl = f"EC · {ec_parts[1]}" + (f" {ec_parts[2]}" if len(ec_parts) > 2 and ec_parts[2] else "")
            else:
                lbl = sc
            self.combo_scene.append(sc, lbl)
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
            label = removed.get("name") or removed.get("process")
            deleted_design: str | None = None
            scene = str(removed.get("scene") or "")
            if scene.startswith("design:"):
                slug = scene.split(":", 1)[1]
                still_used = any(str(r.get("scene") or "") == scene for r in rules)
                if (
                    slug
                    and not still_used
                    and "/" not in slug
                    and ".." not in slug
                    and Path(slug).name == slug
                ):
                    designs_dir = Path.home() / ".config" / "predatorsense" / "designs"
                    out_path = designs_dir / f"{slug}.json"
                    if out_path.exists() and not out_path.is_symlink() and out_path.is_file():
                        try:
                            data = json.loads(out_path.read_text(encoding="utf-8"))
                            desc = str(data.get("description") or "") if isinstance(data, dict) else ""
                            if desc.startswith("Custom Game Sync layout for "):
                                out_path.unlink()
                                deleted_design = slug
                                self._rebuild_scene_combo()
                        except (OSError, ValueError):
                            pass
            if deleted_design:
                self._log(f"Removed rule '{label}' and deleted custom design '{deleted_design}'.")
            else:
                self._log(f"Removed rule '{label}'.")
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
            elif scene.startswith("ec:"):
                parts_ec = scene.split(":", 2)
                emode = parts_ec[1] if len(parts_ec) > 1 else ""
                ecol = parts_ec[2] if len(parts_ec) > 2 and parts_ec[2] else None
                parts.append(f"ec:{emode}" + (f":{ecol}" if ecol else ""))
                if emode == "static" and ecol:
                    self._run_action(
                        f"game-sync ec → static {ecol}",
                        lambda c=ecol: self.client.rgb_static(c),
                    )
                else:
                    self._run_action(
                        f"game-sync ec → {emode}",
                        lambda m=emode, c=ecol: self.client.rgb_effect(m, hex_color=c),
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
                if sc.startswith("ec:"):
                    ec_parts = sc.split(":", 2)
                    lbl = f"EC: {ec_parts[1]}" + (f" {ec_parts[2]}" if len(ec_parts) > 2 and ec_parts[2] else "")
                else:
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
                    name = prev_rule.get("name") or prev_rule.get("process")
                    self._restore_state_seq(
                        prev_rule, restore_prof, restore_fan, restore_rgb,
                        label=f"game-sync restore ({name})",
                    )
                    self._log(
                        f"Exited '{name}' "
                        f"→ restored {POWER_LABELS.get(restore_prof, restore_prof) if restore_prof else 'state'}."
                    )
                self._rebuild_rules()

        self._refresh_summary(current_profile)
