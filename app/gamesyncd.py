# SPDX-License-Identifier: GPL-2.0-only
"""Lightweight background daemon for PredatorSense Game Sync.

Watches /proc against ~/.config/predatorsense/game_sync.json so Game Sync
works even when the GTK 4 desktop window is closed.
"""
from __future__ import annotations

import json
import signal
import sys
import time
from pathlib import Path
from typing import Any

# Ensure `app` package resolves when launched from /usr/share/predatorsense/app/gamesyncd.py
_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.data import (
    PredatorSenseClient,
    find_matching_game_rule,
    load_game_sync,
    read_fan_control_info,
    set_fan_control_mode,
)

_POLL_SECONDS = 2.5
_DEFAULT_PROFILE = Path.home() / ".config" / "predatorsense" / "profiles" / "default.json"


def _snapshot_rgb() -> str | None:
    try:
        if not _DEFAULT_PROFILE.is_symlink() and _DEFAULT_PROFILE.is_file():
            raw = _DEFAULT_PROFILE.read_text(encoding="utf-8")
            json.loads(raw)
            return raw
    except (OSError, ValueError):
        pass
    return None


def _restore_rgb(client: PredatorSenseClient, snapshot: str | None) -> None:
    if not snapshot:
        return
    try:
        if _DEFAULT_PROFILE.is_symlink():
            return
        _DEFAULT_PROFILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _DEFAULT_PROFILE.with_suffix(".tmp")
        tmp.write_text(snapshot, encoding="utf-8")
        tmp.replace(_DEFAULT_PROFILE)
        client.profile_load("default")
    except OSError:
        pass


def _apply_rule(client: PredatorSenseClient, rule: dict[str, Any], fan_info: dict[str, Any]) -> None:
    prof = rule.get("profile") or ""
    scene = rule.get("scene") or ""
    fan_mode = rule.get("fan_mode") or ""
    if prof:
        client.set_power_profile(prof)
    if scene:
        if scene.startswith("anim:"):
            client.rgb_animate(scene.split(":", 1)[1])
        elif scene.startswith("design:"):
            client.rgb_design(scene.split(":", 1)[1])
        else:
            sname = scene.split(":", 1)[1] if scene.startswith("scene:") else scene
            client.unified_apply(sname)
    if fan_mode in ("auto", "max") and fan_info.get("available"):
        set_fan_control_mode(fan_mode, fan_info)


def main() -> int:
    stop = {"flag": False}

    def _handle(_sig, _frame) -> None:
        stop["flag"] = True

    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)

    client = PredatorSenseClient()
    active_rule: dict[str, Any] | None = None
    pre_profile: str | None = None
    pre_fan_mode: str | None = None
    pre_rgb: str | None = None

    while not stop["flag"]:
        try:
            cfg = load_game_sync()
            fan_info = read_fan_control_info(client.dev) if hasattr(client, "dev") else {"available": False}
            if not cfg.get("enabled"):
                if active_rule is not None:
                    if bool(active_rule.get("restore_on_exit", True)):
                        if pre_profile:
                            client.set_power_profile(pre_profile)
                        if pre_fan_mode in ("auto", "max") and fan_info.get("available"):
                            set_fan_control_mode(pre_fan_mode, fan_info)
                        if pre_rgb and active_rule.get("scene"):
                            _restore_rgb(client, pre_rgb)
                    active_rule = None
                    pre_profile = None
                    pre_fan_mode = None
                    pre_rgb = None
                time.sleep(_POLL_SECONDS)
                continue

            matched = find_matching_game_rule(cfg.get("rules") or [])
            if matched is not None:
                if active_rule != matched:
                    if active_rule is None:
                        pre_profile = client.get_power_profile()
                        pre_fan_mode = fan_info.get("mode") if fan_info.get("available") else None
                        pre_rgb = _snapshot_rgb()
                    active_rule = matched
                    _apply_rule(client, matched, fan_info)
            elif active_rule is not None:
                if bool(active_rule.get("restore_on_exit", True)):
                    if pre_profile:
                        client.set_power_profile(pre_profile)
                    if pre_fan_mode in ("auto", "max") and fan_info.get("available"):
                        set_fan_control_mode(pre_fan_mode, fan_info)
                    if pre_rgb and active_rule.get("scene"):
                        _restore_rgb(client, pre_rgb)
                active_rule = None
                pre_profile = None
                pre_fan_mode = None
                pre_rgb = None
        except Exception as exc:
            sys.stderr.write(f"predatorsense-gamesyncd: {exc}\n")

        time.sleep(_POLL_SECONDS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
