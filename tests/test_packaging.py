import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class StagedInstallTests(unittest.TestCase):
    def test_arch_style_staging_uses_usr_paths_without_host_side_effects(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            stage = Path(temporary_directory)
            subprocess.run(
                [
                    "make",
                    "install",
                    f"DESTDIR={stage}",
                    "PREFIX=/usr",
                    "UDEVDIR=/usr/lib/udev/rules.d",
                    "SYSTEMD_USER_DIR=/usr/lib/systemd/user",
                    "SYSTEMD_SYSTEM_DIR=/usr/lib/systemd/system",
                    "MODULES_LOAD_DIR=/usr/lib/modules-load.d",
                ],
                cwd=PROJECT_ROOT,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

            self.assertTrue((stage / "usr/bin/predatorsense").is_file())
            self.assertTrue((stage / "usr/bin/predatorsense-app").is_file())
            self.assertTrue((stage / "usr/share/predatorsense/VERSION").is_file())
            self.assertTrue((stage / "usr/share/predatorsense/predatorsense_devices.py").is_file())
            self.assertTrue((stage / "usr/share/predatorsense/app/main.py").is_file())
            self.assertTrue((stage / "usr/share/predatorsense/app/pages/dashboard.py").is_file())
            self.assertTrue((stage / "usr/share/applications/predatorsense.desktop").is_file())
            self.assertTrue(
                (stage / "usr/share/icons/hicolor/256x256/apps/predatorsense.png").is_file()
            )
            self.assertTrue(
                (stage / "usr/share/predatorsense/assets/predatorsense-logo.png").is_file()
            )
            self.assertTrue(
                (stage / "usr/share/predatorsense/assets/predator-emblem.png").is_file()
            )
            self.assertFalse((stage / "usr/share/predatorsense/tui/desktop.py").exists())
            self.assertFalse((stage / "usr/share/predatorsense/tui/tui.py").exists())
            self.assertTrue((stage / "usr/share/predatorsense/tui/client.py").is_file())
            self.assertTrue((stage / "usr/share/predatorsense/tui/tui_common.py").is_file())
            self.assertTrue((stage / "usr/share/predatorsense/keymaps/04f2-0117.json").is_file())
            for unit in (
                "predatorsense-restore.service",
                "predatorsense-powerwatch.service",
            ):
                contents = (stage / "usr/lib/systemd/user" / unit).read_text()
                self.assertIn("ExecStart=/usr/bin/predatorsense ", contents)
                self.assertNotIn("@PREDATORSENSE_BIN@", contents)


if __name__ == "__main__":
    unittest.main()
