import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TUI_DIR = PROJECT_ROOT / "tui"
if str(TUI_DIR) not in sys.path:
    sys.path.insert(0, str(TUI_DIR))

import client as ps_client


class ClientTests(unittest.TestCase):
    def _make_client(self, root: Path) -> ps_client.PredatorSenseClient:
        kbd = root / "keyboard0"
        (kbd / "info").mkdir(parents=True)
        (kbd / "mode").write_text("static\n")
        (kbd / "color").write_text("#00aaff\n")
        (kbd / "brightness").write_text("128\n")
        (kbd / "info/num_cells").write_text("4\n")
        with mock.patch.object(ps_client, "SYSFS_ROOT", root):
            return ps_client.PredatorSenseClient(cli_path="/bin/true")

    def test_lightbar_modes_include_static(self):
        self.assertIn("static", ps_client.PredatorSenseClient.LIGHTBAR_MODES)

    def test_keyboard_layout_survives_corrupt_keymap(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "keymap.json"
            bad.write_text("{not valid json")
            layout = ps_client.KeyboardLayout(bad, num_cells=4)
            self.assertEqual(layout.num_cells, 4)
            self.assertEqual(layout.keys, {})

    def test_get_brightness_and_effect_id_handle_bad_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = self._make_client(Path(tmp))
            (c.dev / "brightness").write_text("oops\n")
            (c.dev / "effect_id").write_text("oops\n")
            self.assertEqual(c.get_brightness(), 0)
            self.assertEqual(c.get_effect_id(), 0)

    def test_get_temps_keeps_multiple_nvme_sensors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self._make_client(root)
            h1 = root / "hwmon0"
            h2 = root / "hwmon1"
            h1.mkdir(); h2.mkdir()
            (h1 / "name").write_text("nvme\n")
            (h1 / "temp1_input").write_text("41000\n")
            (h2 / "name").write_text("nvme\n")
            (h2 / "temp1_input").write_text("47000\n")
            with mock.patch("glob.glob", return_value=[str(h1), str(h2)]), \
                 mock.patch.object(c, "_acer_hwmon", return_value=None):
                temps = c.get_temps()
            self.assertEqual(temps["nvme"], 41)
            self.assertEqual(temps["nvme1"], 47)

    def test_get_battery_info_reads_energy_and_filters_device_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self._make_client(root)
            fake_dev = root / "BAT0"
            real_bat = root / "BAT1"
            fake_dev.mkdir(); real_bat.mkdir()
            (fake_dev / "type").write_text("Battery\n")
            (fake_dev / "scope").write_text("Device\n")
            (real_bat / "type").write_text("Battery\n")
            (real_bat / "scope").write_text("System\n")
            (real_bat / "capacity").write_text("88\n")
            (real_bat / "energy_full").write_text("72000000\n")
            (real_bat / "power_now").write_text("12000000\n")
            with mock.patch("glob.glob", return_value=[str(fake_dev), str(real_bat)]):
                info = c.get_battery_info()
            self.assertEqual(info["device"], str(real_bat))
            self.assertEqual(info["capacity"], "88")
            self.assertEqual(info["energy_full"], "72000000")
            self.assertEqual(info["power_now"], "12000000")

    def test_list_unified_themes_precedence_user_over_share(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self._make_client(root)
            sys_share = root / "usr_share"
            local_share = root / "local_share"
            user_cfg = root / "user_cfg"
            for base, content in (
                (sys_share / "designs/unified", "sys"),
                (local_share / "designs/unified", "local"),
                (user_cfg / "designs/unified", "user"),
            ):
                base.mkdir(parents=True)
                (base / "ocean.json").write_text(content)
            (sys_share / "designs/unified/sysonly.json").write_text("s")
            (local_share / "designs/unified/localonly.json").write_text("l")
            with mock.patch.object(ps_client, "SHARE_DIRS", [local_share, sys_share]), \
                 mock.patch.object(ps_client, "USER_CONFIG", user_cfg), \
                 mock.patch.object(ps_client, "_SHARE_DIR", root / "none"):
                themes = c.list_unified_themes()
            self.assertEqual(themes["ocean"].read_text(), "user")
            self.assertEqual(themes["localonly"].read_text(), "l")
            self.assertEqual(themes["sysonly"].read_text(), "s")


if __name__ == "__main__":
    unittest.main()
