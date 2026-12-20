import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import data as app_data


class AppDataTests(unittest.TestCase):
    def test_read_app_version_matches_version_file(self):
        expected = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(app_data.read_app_version(), expected)

    def test_format_battery_capacity_energy_and_charge(self):
        cur, des, pct = app_data.format_battery_capacity(
            {"energy_full": "72000000", "energy_full_design": "90000000"}
        )
        self.assertEqual(cur, "72.0 Wh")
        self.assertEqual(des, "90.0 Wh")
        self.assertAlmostEqual(pct, 80.0)

        cur, des, pct = app_data.format_battery_capacity(
            {"charge_full": "4000000", "charge_full_design": "5000000"}
        )
        self.assertEqual(cur, "4000 mAh")
        self.assertEqual(des, "5000 mAh")
        self.assertAlmostEqual(pct, 80.0)

        self.assertEqual(app_data.format_battery_capacity({}), ("Unavailable", "Unavailable", None))

    def test_read_gaming_misc_and_bg_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gdir = root / "gaming0"
            gdir.mkdir()
            (gdir / "lcd_overdrive").write_text("1\n")
            (gdir / "boot_sound").write_text("0\n")
            log_file = root / "background.log"
            log_file.write_text("a\nb\nc\n")
            link = root / "link.log"
            link.symlink_to(log_file)

            with mock.patch.object(app_data, "GAMING_SYSFS", gdir):
                self.assertEqual(app_data.read_gaming_misc(), {"lcd_overdrive": 1, "boot_sound": 0})
            with mock.patch.object(app_data, "BG_LOG_PATH", log_file):
                self.assertEqual(app_data.read_bg_log(lines=2), "b\nc")
            with mock.patch.object(app_data, "BG_LOG_PATH", link):
                self.assertIn("no background worker logs", app_data.read_bg_log())

    def test_collect_snapshot_monitoring_only_without_client(self):
        monitor = app_data.SystemMonitor()
        with mock.patch.object(app_data, "read_gaming_misc", return_value={}):
            snap = app_data.collect_snapshot(None, monitor)
        self.assertIn("metrics", snap)
        self.assertEqual(snap["temps"], {})
        self.assertEqual(snap["choices"], [])
        self.assertFalse(snap["lightbar_present"])


if __name__ == "__main__":
    unittest.main()
