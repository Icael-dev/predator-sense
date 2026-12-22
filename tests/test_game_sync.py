# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Game Sync rule persistence, filtering, and /proc matching."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.data import (
    find_matching_game_rule,
    list_running_apps,
    list_running_processes,
    load_game_sync,
    save_game_sync,
)


class GameSyncTests(unittest.TestCase):
    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game-sync.json"
            cfg = {
                "enabled": True,
                "rules": [
                    {
                        "name": "CS2",
                        "process": "cs2",
                        "profile": "performance",
                        "scene": "red-alert",
                        "fan_mode": "max",
                        "enabled": True,
                        "restore_on_exit": True,
                    },
                    {
                        "name": "Blender",
                        "process": "blender",
                        "profile": "balanced",
                        "scene": "",
                        "fan_mode": "",
                        "enabled": False,
                        "restore_on_exit": False,
                    },
                ],
            }
            save_game_sync(cfg, path)
            self.assertEqual(load_game_sync(path), cfg)

    def test_load_corrupt_returns_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game-sync.json"
            path.write_text("not json")
            self.assertEqual(load_game_sync(path), {"enabled": False, "rules": []})

    def test_find_matching_game_rule_skips_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            p1 = proc / "1234"
            p1.mkdir()
            (p1 / "comm").write_text("python3\n")
            (p1 / "cmdline").write_bytes(b"/usr/bin/cs2\x00-novid\x00")

            rules = [
                {"name": "CS2 Off", "process": "cs2", "profile": "performance", "enabled": False},
                {"name": "CS2 On", "process": "cs2", "profile": "performance", "scene": "red-alert", "enabled": True},
            ]
            hit = find_matching_game_rule(rules, proc_root=proc)
            self.assertEqual(hit["name"], "CS2 On")

    def test_list_running_processes_filters_system_noise(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            for pid, name, cmd in (
                (1, "systemd", b"/sbin/init\x00"),
                (2, "cs2", b"/usr/bin/cs2\x00"),
                (3, "blender", b"/usr/bin/blender\x00"),
                (4, "card1-crtc0", b""),
            ):
                d = proc / str(pid)
                d.mkdir()
                (d / "comm").write_text(f"{name}\n")
                (d / "cmdline").write_bytes(cmd)
            self.assertEqual(
                list_running_processes(proc_root=proc, only_current_uid=False),
                ["blender", "cs2"],
            )

    def test_list_running_apps_uses_hyprctl_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            p_code = proc / "200"
            p_code.mkdir()
            (p_code / "comm").write_text("codium\n")
            fake_clients = json.dumps([
                {"class": "google-chrome", "mapped": True, "pid": 100},
                {"class": "codium", "mapped": True, "pid": 200},
                {"class": "codium", "mapped": True, "pid": 200},
                {"class": "io.github.predatorsense.app", "mapped": True, "pid": 300},
            ])
            fake_res = mock.Mock(returncode=0, stdout=fake_clients)
            with mock.patch("app.data.shutil.which", return_value="/usr/bin/hyprctl"), \
                 mock.patch.dict("app.data.os.environ", {"HYPRLAND_INSTANCE_SIGNATURE": "test"}), \
                 mock.patch("app.data.subprocess.run", return_value=fake_res):
                apps = list_running_apps(proc_root=proc)
            self.assertEqual(apps, [
                {"label": "codium", "process": "codium"},
                {"label": "google-chrome", "process": "google-chrome"},
            ])

    def test_list_running_apps_falls_back_to_desktop_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "proc"
            apps_dir = root / "apps"
            proc.mkdir()
            apps_dir.mkdir()
            for pid, name in ((10, "firefox"), (11, "random-daemon")):
                d = proc / str(pid)
                d.mkdir()
                (d / "comm").write_text(f"{name}\n")
                (d / "cmdline").write_bytes(f"/usr/bin/{name}\x00".encode())
            (apps_dir / "firefox.desktop").write_text(
                "[Desktop Entry]\nName=Firefox\nExec=/usr/lib/firefox/firefox %u\n"
            )
            with mock.patch("app.data.shutil.which", return_value=None), \
                 mock.patch.dict("app.data.os.environ", {}, clear=True):
                apps = list_running_apps(proc_root=proc, desktop_dirs=(apps_dir,))
            self.assertEqual(apps, [{"label": "Firefox", "process": "firefox"}])


if __name__ == "__main__":
    unittest.main()
