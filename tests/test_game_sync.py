# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for Game Sync rule persistence and /proc matching."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.data import find_matching_game_rule, load_game_sync, save_game_sync


class GameSyncTests(unittest.TestCase):
    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game-sync.json"
            cfg = {
                "enabled": True,
                "rules": [
                    {"process": "cs2", "profile": "performance", "scene": "red-alert"},
                    {"process": "blender", "profile": "balanced", "scene": ""},
                ],
            }
            save_game_sync(cfg, path)
            self.assertEqual(load_game_sync(path), cfg)

    def test_load_corrupt_returns_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game-sync.json"
            path.write_text("not json")
            self.assertEqual(load_game_sync(path), {"enabled": False, "rules": []})

    def test_find_matching_game_rule_matches_comm_and_cmdline(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            p1 = proc / "1234"
            p1.mkdir()
            (p1 / "comm").write_text("python3\n")
            (p1 / "cmdline").write_bytes(b"/usr/bin/cs2\x00-novid\x00")

            rules = [
                {"process": "cyberpunk", "profile": "performance", "scene": ""},
                {"process": "cs2", "profile": "performance", "scene": "red-alert"},
            ]
            hit = find_matching_game_rule(rules, proc_root=proc)
            self.assertEqual(hit, rules[1])

            none_hit = find_matching_game_rule([rules[0]], proc_root=proc)
            self.assertIsNone(none_hit)


if __name__ == "__main__":
    unittest.main()
