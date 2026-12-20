import tempfile
import unittest
from pathlib import Path

from predatorsense_devices import (
    device_display_name,
    device_profile_path,
    device_num_cells,
)


class DeviceProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.device = self.root / "keyboard0"
        self.info = self.device / "info"
        self.info.mkdir(parents=True)
        self.keymaps = self.root / "keymaps"
        self.keymaps.mkdir()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_selects_bundled_keymap_by_usb_ids(self):
        (self.info / "dev_vendor").write_text("04f2\n")
        (self.info / "dev_product").write_text("0117\n")
        profile = self.keymaps / "04f2-0117.json"
        profile.touch()

        self.assertEqual(device_profile_path(self.device, self.keymaps), profile)

    def test_does_not_select_profile_without_a_matching_device(self):
        (self.info / "dev_vendor").write_text("1234\n")
        (self.info / "dev_product").write_text("5678\n")
        (self.keymaps / "04f2-0117.json").touch()

        self.assertIsNone(device_profile_path(self.device, self.keymaps))

    def test_reads_cell_count_from_sysfs_without_a_model_default(self):
        (self.info / "num_cells").write_text("96\n")
        self.assertEqual(device_num_cells(self.device), 96)

        (self.info / "num_cells").write_text("invalid\n")
        self.assertIsNone(device_num_cells(self.device))

    def test_display_name_uses_generic_usb_identity_not_model_name(self):
        (self.info / "dev_vendor").write_text("04f2\n")
        (self.info / "dev_product").write_text("0117\n")
        (self.info / "dev_name").write_text("AcerUSBKeyboard Example-71\n")

        self.assertEqual(device_display_name(self.device), "USB keyboard 04f2:0117")
        self.assertNotIn("Example-71", device_display_name(self.device))


if __name__ == "__main__":
    unittest.main()