# SPDX-License-Identifier: GPL-2.0-only
"""Lightweight background daemon for PredatorSense Game Sync.

Watches /proc against ~/.config/predatorsense/game-sync.json so Game Sync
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
    detect_fan_control,
    find_matching_game_rule,
    load_game_sync,
    set_fan_control_mode,
)

_POLL_SECONDS = 2.5
_EXIT_GRACE_TICKS = 2
_DEFAULT_PROFILE = Path.home() / ".config" / "predatorsense" / "profiles" / "default.json"
_CACHE_DIR = Path.home() / ".cache" / "predatorsense"
_LOG_PATH = _CACHE_DIR / "gamesync.log"
_STATE_PATH = _CACHE_DIR / "gamesync_state.json"
_KEY_OVERLAY_PATH = _CACHE_DIR / "key_overlay.json"


def _log_event(msg: str) -> None:
    try:
        if _LOG_PATH.is_symlink():
            return
        _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%H:%M:%S")
        lines: list[str] = []
        if _LOG_PATH.is_file():
            lines = _LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        lines.insert(0, f"{ts}  {msg}")
        _LOG_PATH.write_text("\n".join(lines[:30]) + "\n", encoding="utf-8")
    except OSError:
        pass


def _write_state(
    active_rule: dict[str, Any] | None,
    pre_profile: str | None,
    pre_fan_mode: str | None,
) -> None:
    """Persist live daemon state so the GTK page can display exact restore targets."""
    try:
        if _STATE_PATH.is_symlink():
            return
        _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_name": (active_rule.get("name") or active_rule.get("process")) if active_rule else None,
            "active_process": active_rule.get("process") if active_rule else None,
            "pre_profile": pre_profile,
            "pre_fan_mode": pre_fan_mode,
            "updated_at": int(time.time()),
        }
        tmp = _STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(_STATE_PATH)
    except OSError:
        pass


def _snapshot_rgb() -> str | None:
    try:
        if not _DEFAULT_PROFILE.is_symlink() and _DEFAULT_PROFILE.is_file():
            raw = _DEFAULT_PROFILE.read_text(encoding="utf-8")
            json.loads(raw)
            return raw
    except (OSError, ValueError):
        pass
    return None


def _snapshot_overlay() -> str | None:
    try:
        if not _KEY_OVERLAY_PATH.is_symlink() and _KEY_OVERLAY_PATH.is_file():
            return _KEY_OVERLAY_PATH.read_text(encoding="utf-8")
    except OSError:
        pass
    return None


def _hide_overlay() -> None:
    try:
        if not _KEY_OVERLAY_PATH.is_symlink() and _KEY_OVERLAY_PATH.exists():
            _KEY_OVERLAY_PATH.unlink()
    except OSError:
        pass


def _restore_overlay(snapshot: str | None, pre_rgb: str | None = None) -> None:
    """Restore pre-game key_overlay.json, clearing it if keyboard was off."""
    try:
        if _KEY_OVERLAY_PATH.is_symlink():
            return
        pre_mode = ""
        if pre_rgb:
            try:
                pre_mode = str(json.loads(pre_rgb).get("mode") or "").strip().lower()
            except ValueError:
                pre_mode = ""
        if snapshot is None or pre_mode == "off":
            if _KEY_OVERLAY_PATH.exists():
                _KEY_OVERLAY_PATH.unlink()
            return
        _KEY_OVERLAY_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _KEY_OVERLAY_PATH.with_suffix(".tmp")
        tmp.write_text(snapshot, encoding="utf-8")
        tmp.replace(_KEY_OVERLAY_PATH)
    except OSError:
        pass


def _restore_rgb(client: PredatorSenseClient, snapshot: str | None) -> bool:
    if not snapshot:
        return False
    try:
        if _DEFAULT_PROFILE.is_symlink():
            return False
        _DEFAULT_PROFILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _DEFAULT_PROFILE.with_suffix(".tmp")
        tmp.write_text(snapshot, encoding="utf-8")
        tmp.replace(_DEFAULT_PROFILE)
        res = client.profile_load("default")
        return res is None or getattr(res, "returncode", 0) == 0
    except OSError:
        return False


def _restore_state(
    client: PredatorSenseClient,
    rule: dict[str, Any],
    pre_profile: str | None,
    pre_fan_mode: str | None,
    pre_rgb: str | None,
    fan_info: dict[str, Any],
    *,
    reason: str,
) -> None:
    name = rule.get("name") or rule.get("process")
    restored: list[str] = []
    errors: list[str] = []

    if pre_rgb and rule.get("scene"):
        if _restore_rgb(client, pre_rgb):
            restored.append("rgb")
        else:
            errors.append("rgb restore failed")

    # Restore power profile AFTER profile_load("default") because profile_load
    # re-applies power-policy.json and would otherwise overwrite pre_profile.
    if pre_profile:
        res = client.set_power_profile(pre_profile)
        if res is None or getattr(res, "returncode", 0) == 0:
            restored.append(pre_profile)
        else:
            errors.append(f"profile({pre_profile}) failed")

    if fan_info.get("available"):
        target_fan = pre_fan_mode if pre_fan_mode in ("auto", "max") else ("auto" if rule.get("fan_mode") else "")
        if target_fan:
            res = set_fan_control_mode(target_fan, fan_info)
            if getattr(res, "returncode", 0) == 0:
                restored.append(f"fan:{target_fan}")
            else:
                msg = (getattr(res, "stderr", "") or getattr(res, "stdout", "") or "").strip() or f"exit {res.returncode}"
                errors.append(f"fan({target_fan}): {msg}")

    summary = " · ".join(restored) if restored else "state"
    if errors:
        _log_event(f"{reason} '{name}' → restored {summary} (warn: {'; '.join(errors)})")
    else:
        _log_event(f"{reason} '{name}' → restored {summary}.")


def _apply_rule(client: PredatorSenseClient, rule: dict[str, Any], fan_info: dict[str, Any]) -> None:
    prof = rule.get("profile") or ""
    scene = rule.get("scene") or ""
    fan_mode = rule.get("fan_mode") or ""
    applied: list[str] = []
    errors: list[str] = []

    if prof:
        res = client.set_power_profile(prof)
        if res is None or getattr(res, "returncode", 0) == 0:
            applied.append(prof)
        else:
            errors.append(f"profile({prof}) failed")

    if scene:
        if scene.startswith("anim:"):
            aname = scene.split(":", 1)[1]
            res = client.rgb_animate(aname)
            if res is None or getattr(res, "returncode", 0) == 0:
                applied.append(f"anim:{aname}")
            else:
                errors.append(f"anim({aname}) failed")
        elif scene.startswith("design:"):
            dname = scene.split(":", 1)[1]
            res = client.rgb_design(dname)
            if res is None or getattr(res, "returncode", 0) == 0:
                applied.append(f"design:{dname}")
            else:
                errors.append(f"design({dname}) failed")
        elif scene.startswith("ec:"):
            parts_ec = scene.split(":", 2)
            emode = parts_ec[1] if len(parts_ec) > 1 else ""
            ecol = parts_ec[2] if len(parts_ec) > 2 and parts_ec[2] else None
            if emode == "static" and ecol:
                res = client.rgb_static(ecol)
            else:
                res = client.rgb_effect(emode, hex_color=ecol)
            if res is None or getattr(res, "returncode", 0) == 0:
                applied.append(f"ec:{emode}" + (f":{ecol}" if ecol else ""))
            else:
                errors.append(f"ec({emode}) failed")
        else:
            sname = scene.split(":", 1)[1] if scene.startswith("scene:") else scene
            res = client.unified_apply(sname)
            if res is None or getattr(res, "returncode", 0) == 0:
                applied.append(f"scene:{sname}")
            else:
                errors.append(f"scene({sname}) failed")

    if fan_mode in ("auto", "max"):
        if fan_info.get("available"):
            res = set_fan_control_mode(fan_mode, fan_info)
            if getattr(res, "returncode", 0) == 0:
                applied.append(f"fan:{fan_mode}")
            else:
                msg = (getattr(res, "stderr", "") or getattr(res, "stdout", "") or "").strip() or f"exit {res.returncode}"
                errors.append(f"fan({fan_mode}): {msg}")
        else:
            errors.append("fan control unavailable")

    name = rule.get("name") or rule.get("process")
    summary = " · ".join(applied) if applied else "no action"
    if errors:
        _log_event(f"Matched '{name}' → {summary} (warn: {'; '.join(errors)})")
    else:
        _log_event(f"Matched '{name}' → {summary}")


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
    pre_overlay: str | None = None
    overlay_hidden = False
    miss_ticks = 0
    _write_state(None, None, None)

    while not stop["flag"]:
        try:
            cfg = load_game_sync()
            fan_info = detect_fan_control()
            if not cfg.get("enabled"):
                if active_rule is not None:
                    if bool(active_rule.get("restore_on_exit", True)):
                        if overlay_hidden:
                            _restore_overlay(pre_overlay, pre_rgb)
                        _restore_state(
                            client, active_rule, pre_profile, pre_fan_mode, pre_rgb, fan_info,
                            reason="Disabled during",
                        )
                    active_rule = None
                    pre_profile = None
                    pre_fan_mode = None
                    pre_rgb = None
                    pre_overlay = None
                    overlay_hidden = False
                    miss_ticks = 0
                    _write_state(None, None, None)
                time.sleep(_POLL_SECONDS)
                continue

            matched = find_matching_game_rule(cfg.get("rules") or [])
            if matched is not None:
                miss_ticks = 0
                if active_rule != matched:
                    if active_rule is None:
                        pre_profile = client.get_power_profile()
                        pre_fan_mode = fan_info.get("mode") if fan_info.get("available") else None
                        pre_rgb = _snapshot_rgb()
                        pre_overlay = _snapshot_overlay()
                    if matched.get("scene"):
                        _hide_overlay()
                        overlay_hidden = True
                    active_rule = matched
                    _write_state(active_rule, pre_profile, pre_fan_mode)
                    _apply_rule(client, matched, fan_info)
            elif active_rule is not None:
                miss_ticks += 1
                if miss_ticks < _EXIT_GRACE_TICKS:
                    time.sleep(_POLL_SECONDS)
                    continue
                miss_ticks = 0
                if bool(active_rule.get("restore_on_exit", True)):
                    if overlay_hidden:
                        _restore_overlay(pre_overlay, pre_rgb)
                    _restore_state(
                        client, active_rule, pre_profile, pre_fan_mode, pre_rgb, fan_info,
                        reason="Exited",
                    )
                active_rule = None
                pre_profile = None
                pre_fan_mode = None
                pre_rgb = None
                pre_overlay = None
                overlay_hidden = False
                _write_state(None, None, None)
        except Exception as exc:
            sys.stderr.write(f"predatorsense-gamesyncd: {exc}\n")

        time.sleep(_POLL_SECONDS)

    _write_state(None, None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
